"""Segmented HTTP downloader: many connections, dynamic pieces, resume."""
import collections, json, os, re, threading, time, urllib.request
from email.message import Message
from pathlib import Path
from urllib.parse import unquote, urlparse

UA = {"User-Agent": "Mozilla/5.0 SajitDownloadManager", "Accept-Encoding": "identity"}
CATEGORIES = {
    "Video": "mp4 mkv avi mov webm flv", "Music": "mp3 m4a flac wav ogg opus",
    "Compressed": "zip rar 7z gz tar xz", "Programs": "exe msi apk iso dmg",
    "Documents": "pdf doc docx xls xlsx ppt pptx txt epub",
    "Pictures": "jpg jpeg png gif webp"}


class Stopped(Exception):
    pass


def category(name):
    ext = Path(name).suffix.lower().lstrip(".")
    return next((c for c, e in CATEGORIES.items() if ext in e.split()), "Others")


def safe_name(name):
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    if re.match(r"(?i)^(con|prn|aux|nul|com\d|lpt\d)(\.|$)", name):
        name = "_" + name
    stem, ext = os.path.splitext(name)
    return (stem[:150] + ext[:20]) or "download"


def unique(path):
    n, result = 1, path
    while result.exists():
        result = path.with_name(f"{path.stem} ({n}){path.suffix}")
        n += 1
    return result


def open_url(url, start=None, end=None, extra=None):
    headers = dict(UA, **(extra or {}))
    if start is not None:
        headers["Range"] = f"bytes={start}-{end}"
    return urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30)


def probe(url, headers=None):
    """Return (file name, size, supports_ranges, version tag)."""
    with open_url(url, 0, 0, headers) as r:
        msg = Message()
        msg["content-disposition"] = r.headers.get("Content-Disposition", "")
        name = msg.get_filename() or unquote(urlparse(r.geturl()).path.rsplit("/", 1)[-1])
        found = re.search(r"/(\d+)$", r.headers.get("Content-Range", ""))
        ranged = r.status == 206 and bool(found)
        size = int(found.group(1)) if ranged else int(r.headers.get("Content-Length") or 0)
        tag = r.headers.get("ETag") or r.headers.get("Last-Modified") or ""
        return safe_name(name), size, ranged, tag


class Limiter:
    def __init__(self, kbps):
        self.rate, self.lock, self.next = kbps * 1024, threading.Lock(), 0.0

    def wait(self, n):
        if not self.rate:
            return
        with self.lock:
            now = time.monotonic()
            self.next = max(self.next, now) + n / self.rate
            delay = self.next - now
        time.sleep(delay)


def download(url, folder, connections=16, kbps=0, stop=None, progress=lambda d, t: None,
             sort=True, piece_size=None, info=None,
             headers=None, filename=None, key=None):
    stop = stop or threading.Event()
    name, size, ranged, tag = probe(url, headers)
    name = safe_name(filename) if filename else name
    folder = Path(folder) / category(name) if sort else Path(folder)
    folder.mkdir(parents=True, exist_ok=True)
    part, state = folder / (name + ".part"), folder / (name + ".state")
    info = {} if info is None else info  # live state for the progress window
    info.update(path=folder / name, size=size, resume=bool(ranged and size),
                piece=0, done=set(), active={})
    limit = info.setdefault("limiter", Limiter(kbps))  # rate can change while running

    if not (ranged and size):  # server cannot split: one connection
        got = 0
        with open_url(url, extra=headers) as r, open(part, "wb") as f:
            while chunk := r.read(65536):
                if stop.is_set():
                    raise Stopped
                f.write(chunk)
                got += len(chunk)
                limit.wait(len(chunk))
                info["active"][1] = (0, got, "Receiving data...")
                progress(got, size)
        if size and got != size:
            raise IOError("download incomplete")
    else:
        piece = piece_size or max(256 * 1024, min(4 << 20, size // (connections * 8)))
        meta = {"url": key or url, "size": size, "tag": tag, "piece": piece}
        done = set()
        try:
            old = json.loads(state.read_text())
            if part.exists() and all(old[k] == meta[k] for k in ("url", "size") + (() if key else ("tag",))):
                piece = meta["piece"] = old["piece"]
                done = set(old["done"])
        except (OSError, ValueError, KeyError):
            pass
        if not done:
            with open(part, "wb") as f:
                f.truncate(size)
        todo = collections.deque(i for i in range((size + piece - 1) // piece) if i not in done)
        length = lambda i: min(piece, size - i * piece)
        got = [sum(length(i) for i in done)]
        lock, errors = threading.Lock(), []
        info.update(piece=piece, done=done)
        active = info["active"]

        def save():
            state.write_text(json.dumps(dict(meta, done=sorted(done))))

        def worker(number):
            fails = 0
            with open(part, "r+b", buffering=0) as f:
                while not stop.is_set() and fails < 5:
                    try:
                        i = todo.popleft()
                    except IndexError:
                        return
                    first, count = i * piece, 0
                    active[number] = (i, 0, "Send GET...")
                    try:
                        with open_url(url, first, first + length(i) - 1, headers) as r:
                            sent = r.headers.get("Content-Range", "")
                            if r.status != 206 or not sent.startswith(f"bytes {first}-"):
                                raise IOError("server ignored the range request")
                            f.seek(first)
                            while count < length(i) and not stop.is_set():
                                chunk = r.read(min(65536, length(i) - count))
                                if not chunk:
                                    raise IOError("connection closed early")
                                f.write(chunk)
                                count += len(chunk)
                                active[number] = (i, count, "Receiving data...")
                                with lock:
                                    got[0] += len(chunk)
                                limit.wait(len(chunk))
                        if count < length(i):
                            raise Stopped
                        with lock:
                            done.add(i)
                            save()
                        active.pop(number, None)
                        fails = 0
                    except Exception as e:
                        with lock:
                            got[0] -= count
                        todo.appendleft(i)
                        if not isinstance(e, Stopped):
                            fails += 1
                            errors.append(str(e))
                            active[number] = (i, count, "Error, abar chesta...")
                            stop.wait(min(fails, 5))

        threads = [threading.Thread(target=worker, args=(n,), daemon=True)
                   for n in range(1, min(connections, len(todo)) + 1)]
        for t in threads:
            t.start()
        while any(t.is_alive() for t in threads):
            progress(got[0], size)
            time.sleep(0.3)
        if stop.is_set():
            raise Stopped
        if len(done) * piece < size:
            raise IOError(errors[-1] if errors else "download incomplete")
        progress(size, size)

    final = unique(folder / name)
    part.replace(final)
    state.unlink(missing_ok=True)
    return final
