"""Joins the video of one MP4 file and the sound of another without FFmpeg and without changing them.

Video sites send both separately. Windows' Smart App Control can block ffmpeg.exe, SDM itself needs no program for this.
"""
import struct
from itertools import groupby
from pathlib import Path

MOVIE_SCALE = 1000
MOST = 20_000_000  # samples in one track: days of video. A damaged file can ask for billions.


class Unsupported(ValueError):
    pass


def limited(count, already=0):
    if count + already > MOST:
        raise Unsupported("a damaged file")
    return count


def u32(data, at=0):
    return struct.unpack_from(">I", data, at)[0]


def box(kind, *parts):
    data = b"".join(parts)
    return struct.pack(">I4s", len(data) + 8, kind) + data


def full(kind, version, flags, *parts):
    return box(kind, struct.pack(">I", version << 24 | flags), *parts)


def boxes(data, start=0, end=None):
    """(kind, start of its content, its end) of the boxes in data."""
    end = len(data) if end is None else end
    while start + 8 <= end:
        size, kind = struct.unpack_from(">I4s", data, start)
        head = 8
        if size == 1:
            size, head = struct.unpack_from(">Q", data, start + 8)[0], 16
        size = size or end - start
        if size < head or start + size > end:
            raise Unsupported("a damaged file")
        yield kind, start + head, start + size
        start += size


def child(data, *path):
    """The content of the first box on this path, None if there is none."""
    for wanted in path:
        for kind, a, b in boxes(data):
            if kind == wanted:
                data = data[a:b]
                break
        else:
            return None
    return data


def top_boxes(f, length):
    """The same for a whole file, which stays on the disk."""
    at = 0
    while at + 8 <= length:
        f.seek(at)
        head = f.read(16)
        size, kind = struct.unpack_from(">I4s", head)
        skip = 8
        if size == 1:
            size, skip = struct.unpack_from(">Q", head, 8)[0], 16
        size = size or length - at
        if size < skip or at + size > length:
            raise Unsupported("an incomplete file")
        yield kind, at, at + skip, at + size
        at += size


class Track:
    """One track: where its samples are in the file, how long they are and what describes them."""

    def __init__(self, path, wanted):
        self.path, self.offsets, self.sizes, self.times, self.shifts, self.keys = Path(path), [], [], [], [], []
        self.start = 0
        length = self.path.stat().st_size
        with open(path, "rb") as f:
            moov, fragments = None, []
            for kind, at, a, b in top_boxes(f, length):
                if kind in (b"moov", b"moof"):
                    f.seek(a)
                    if kind == b"moov":
                        moov = f.read(b - a)
                    else:
                        fragments.append((at, f.read(b - a)))
        if moov is None:
            raise Unsupported("not an MP4 file")
        for kind, a, b in boxes(moov):
            if kind == b"trak":
                self.trak = moov[a:b]
                self.handler = child(self.trak, b"mdia", b"hdlr")
                if self.handler and self.handler[8:12] == wanted:
                    break
        else:
            raise Unsupported("the track is missing")
        self.head = child(self.trak, b"tkhd")
        self.id = u32(self.head, 20 if self.head[0] else 12)
        self.tail = self.head[-60:]  # layer, volume, rotation, width and height
        mdhd = child(self.trak, b"mdia", b"mdhd")
        self.scale, self.language = u32(mdhd, 20 if mdhd[0] else 12), mdhd[-4:]
        self.media = child(self.trak, b"mdia", b"minf")
        self.table = child(self.media, b"stbl")
        self.describe = child(self.table, b"stsd")
        if not self.scale or self.describe is None or self.describe[12:16] in (b"encv", b"enca"):
            raise Unsupported("a protected or damaged track")
        if fragments:
            self.read_fragments(moov, fragments)
        else:
            self.read_table()
        if not self.sizes or max(o + s for o, s in zip(self.offsets, self.sizes)) > length:
            raise Unsupported("an incomplete file")
        self.duration = sum(self.times)
        self.edits = self.read_edits()

    def read_fragments(self, moov, fragments):
        normal = (0, 0, 0)
        extends = child(moov, b"mvex") or b""
        for kind, a, b in boxes(extends):
            if kind == b"trex" and u32(extends, a + 4) == self.id:
                normal = struct.unpack_from(">III", extends, a + 12)
        clock = None  # where the next sample starts
        for at, moof in fragments:
            for kind, a, b in boxes(moof):
                if kind != b"traf":
                    continue
                traf = moof[a:b]
                info = child(traf, b"tfhd")
                flags, p = u32(info) & 0xFFFFFF, 8
                if u32(info, 4) != self.id:
                    continue
                base, (time, size, mark) = at, normal
                if flags & 1:
                    base, p = struct.unpack_from(">Q", info, p)[0], p + 8
                if flags & 2:
                    p += 4
                if flags & 8:
                    time, p = u32(info, p), p + 4
                if flags & 0x10:
                    size, p = u32(info, p), p + 4
                if flags & 0x20:
                    mark = u32(info, p)
                begin = child(traf, b"tfdt")
                if begin:
                    begin = struct.unpack_from(">Q" if begin[0] else ">I", begin, 4)[0]
                    if clock is None:
                        self.start = clock = begin
                    elif begin > clock:  # a gap: the picture before it stays longer
                        self.times[-1] += begin - clock
                        clock = begin
                position, before = base, len(self.times)
                for kind2, c, d in boxes(traf):
                    if kind2 == b"trun":
                        position = self.read_run(traf[c:d], base, position, time, size, mark)
                clock = (clock or 0) + sum(self.times[before:])

    def read_run(self, run, base, position, time, size, mark):
        flags, count, p = u32(run) & 0xFFFFFF, u32(run, 4), 8
        if flags & 1:
            position, p = base + struct.unpack_from(">i", run, p)[0], p + 4
        first = None
        if flags & 4:
            first, p = u32(run, p), p + 4
        fields = [bool(flags & bit) for bit in (0x100, 0x200, 0x400, 0x800)]
        width = sum(fields)
        limited(count, len(self.sizes))
        values = struct.unpack_from(f">{count * width}I", run, p) if width else ()
        columns, k = [], 0
        for here in fields:
            columns.append(values[k::width] if here else None)
            k += here
        times = columns[0] or (time,) * count
        sizes = columns[1] or (size,) * count
        marks = list(columns[2] or (mark,) * count)
        if first is not None and columns[2] is None and marks:
            marks[0] = first
        for s in sizes:
            self.offsets.append(position)
            position += s
        self.sizes += sizes
        self.times += times
        self.keys += [not m & 0x10000 for m in marks]
        self.shifts += [v - (1 << 32) if v >> 31 else v for v in columns[3]] if columns[3] else (0,) * count
        return position

    def read_table(self):
        part = lambda kind: child(self.table, kind)
        pairs = lambda data, sign="I": struct.iter_unpack(">I" + sign, data[8:8 + 8 * u32(data, 4)])
        stsz, stsc = part(b"stsz"), part(b"stsc")
        places, wide = part(b"stco"), part(b"co64")
        if None in (stsz, stsc, part(b"stts")) or (places is None and wide is None):
            raise Unsupported("a damaged track")
        same, count = u32(stsz, 4), limited(u32(stsz, 8))
        self.sizes = [same] * count if same else list(struct.unpack_from(f">{count}I", stsz, 12))
        for n, time in pairs(part(b"stts")):
            self.times += [time] * limited(n, len(self.times))
        shifts = part(b"ctts")
        for n, shift in pairs(shifts, "i") if shifts else ((count, 0),):
            self.shifts += [shift] * limited(n, len(self.shifts))
        keys = part(b"stss")
        if keys:
            self.keys = [False] * count
            for number in struct.unpack_from(f">{u32(keys, 4)}I", keys, 8):
                self.keys[number - 1] = True
        else:
            self.keys = [True] * count
        data = places or wide
        chunks = struct.unpack_from(f">{u32(data, 4)}{'I' if places else 'Q'}", data, 8)
        rows = list(struct.iter_unpack(">III", stsc[8:8 + 12 * u32(stsc, 4)]))
        if any(row[2] != 1 for row in rows):
            raise Unsupported("a file with several formats")
        sample = 0
        for row, (first, per_chunk, _) in enumerate(rows):
            last = rows[row + 1][0] - 1 if row + 1 < len(rows) else len(chunks)
            for position in chunks[first - 1:last]:
                for s in self.sizes[sample:sample + per_chunk]:
                    self.offsets.append(position)
                    position += s
                sample += per_chunk
        if not len(self.offsets) == len(self.times) == len(self.shifts) == count:
            raise Unsupported("a damaged track")

    def read_edits(self):
        """(pause before the start in seconds, first moment that is shown)"""
        data = child(self.trak, b"edts", b"elst")
        pause, clock, first = 0.0, 0, []
        for time, shift in zip(self.times[:32], self.shifts):
            first.append(clock + shift)
            clock += time
        moment = max(0, min(first))  # without edits: the first picture is the start, as FFmpeg does it
        if data:
            row, at = (">Qq", 20) if data[0] else (">Ii", 12)
            rows = [struct.unpack_from(row, data, 8 + i * at) for i in range(u32(data, 4))]
            real = [m for _, m in rows if m >= 0]
            if len(real) > 1:
                raise Unsupported("a file with cuts")
            moment = real[0] if real else 0
            pause = sum(d for d, m in rows if m < 0) / self.movie_scale()
        return pause + self.start / self.scale, moment

    def movie_scale(self):
        with open(self.path, "rb") as f:
            for kind, _, a, b in top_boxes(f, self.path.stat().st_size):
                if kind == b"moov":
                    f.seek(a)
                    head = child(f.read(b - a), b"mvhd")
                    return u32(head, 20 if head[0] else 12) or MOVIE_SCALE
        return MOVIE_SCALE

    def chunks(self):
        """Groups of samples, about one second each: (time, first sample, sample after the last)"""
        first = clock = 0
        begin = 0
        for i, time in enumerate(self.times):
            clock += time
            if clock - begin >= self.scale or i == len(self.times) - 1:
                yield begin / self.scale, first, i + 1
                first, begin = i + 1, clock

    def header(self, number, pause, places, wide):
        """The trak box. places: where its chunks are in the new file."""
        shown = max(0, self.duration - self.edits[1])
        length = round((pause + shown / self.scale) * MOVIE_SCALE)
        edits = [struct.pack(">IiI", round(pause * MOVIE_SCALE), -1, 0x10000)] if pause >= 0.001 else []
        edits.append(struct.pack(">IiI", round(shown * MOVIE_SCALE / self.scale), self.edits[1], 0x10000))
        rle = lambda values: [(len(list(group)), value) for value, group in groupby(values)]
        times, shifts = rle(self.times), rle(self.shifts)
        table = [full(b"stsd", 0, 0, self.describe[4:]),
                 full(b"stts", 0, 0, struct.pack(">I", len(times)), *(struct.pack(">II", *t) for t in times))]
        if any(self.shifts):
            table.append(full(b"ctts", int(min(self.shifts) < 0), 0, struct.pack(">I", len(shifts)),
                              *(struct.pack(">Ii", *s) for s in shifts)))
        if not all(self.keys):
            keys = [i + 1 for i, key in enumerate(self.keys) if key]
            table.append(full(b"stss", 0, 0, struct.pack(f">I{len(keys)}I", len(keys), *keys)))
        rows = []
        for i, (_, a, b) in enumerate(self.chunks()):
            if not rows or rows[-1][1] != b - a:
                rows.append((i + 1, b - a, 1))
        table += [full(b"stsc", 0, 0, struct.pack(">I", len(rows)), *(struct.pack(">III", *r) for r in rows)),
                  full(b"stsz", 0, 0, struct.pack(f">II{len(self.sizes)}I", 0, len(self.sizes), *self.sizes)),
                  full(b"co64" if wide else b"stco", 0, 0,
                       struct.pack(f">I{len(places)}{'Q' if wide else 'I'}", len(places), *places))]
        media = [box(kind, self.media[a:b]) for kind, a, b in boxes(self.media) if kind != b"stbl"]
        return box(b"trak", full(b"tkhd", 0, 3, struct.pack(">IIIII", 0, 0, number, 0, length), self.tail),
                   box(b"edts", full(b"elst", 0, 0, struct.pack(">I", len(edits)), *edits)),
                   box(b"mdia", full(b"mdhd", 1, 0, struct.pack(">QQIQ", 0, 0, self.scale, self.duration), self.language),
                       box(b"hdlr", self.handler), box(b"minf", *media, box(b"stbl", *table)))), length


def join(video, audio, final, stopped=lambda: False):
    """Write final. Returns False when stopped() said so. Raises Unsupported for files it cannot join."""
    done = False
    try:
        done = write(video, audio, final, stopped)
        return done
    except (struct.error, IndexError, TypeError, OverflowError) as e:
        raise Unsupported(f"a damaged file: {e}") from None
    finally:
        if not done:
            Path(final).unlink(missing_ok=True)


def write(video, audio, final, stopped):
    tracks = [Track(video, b"vide"), Track(audio, b"soun")]
    early = min(t.edits[0] for t in tracks)
    order = sorted((begin, n, a, b) for n, t in enumerate(tracks) for begin, a, b in t.chunks())
    total = sum(sum(t.sizes) for t in tracks)
    wide = total > 0xF0000000

    def head(start):
        places, at = ([], []), start
        for _, n, a, b in order:
            places[n].append(at)
            at += sum(tracks[n].sizes[a:b])
        made = [t.header(n + 1, t.edits[0] - early, places[n], wide) for n, t in enumerate(tracks)]
        length = max(m[1] for m in made)
        matrix = struct.pack(">9I", 0x10000, 0, 0, 0, 0x10000, 0, 0, 0, 0x40000000)
        mvhd = full(b"mvhd", 0, 0, struct.pack(">IIIIIHHII", 0, 0, MOVIE_SCALE, length, 0x10000, 0x100, 0, 0, 0),
                    matrix, bytes(24), struct.pack(">I", 3))
        return (box(b"ftyp", b"isom\0\0\2\0isomiso2mp41") + box(b"moov", mvhd, *(m[0] for m in made))
                + struct.pack(">I4sQ", 1, b"mdat", total + 16))
    start = head(len(head(0)))  # its length does not depend on the places in it
    with open(final, "wb") as out, open(video, "rb") as v, open(audio, "rb") as s:
        out.write(start)
        for _, n, a, b in order:
            if stopped():
                return False
            track, source = tracks[n], (v, s)[n]
            while a < b:  # neighbours are copied together
                first, size = track.offsets[a], 0
                while a < b and track.offsets[a] == first + size:
                    size += track.sizes[a]
                    a += 1
                source.seek(first)
                data = source.read(size)
                if len(data) != size:
                    raise Unsupported("an incomplete file")
                out.write(data)
    return True
