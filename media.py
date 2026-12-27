"""Video pages: list qualities with yt-dlp, download with our engine, merge with FFmpeg."""
import contextlib, hashlib, json, os, re, shutil, signal, subprocess, tempfile, threading, time
from pathlib import Path
import engine, mp4
from tools import TOOLS, NOWIN, ffmpeg_runs, smart_app_control, tool

GROUP = {"creationflags": NOWIN} if os.name == "nt" else {"start_new_session": True}
NO_MP3 = "Complete as .m4a, Windows blocks FFmpeg"
_cache = {}
_locks = {}


class Job:
    def __init__(self, limiter=None):
        self.stop, self.proc, self.info = threading.Event(), None, {}
        self.whole = limiter  # the limit for all downloads together
        self.now, self.last, self.speed = {}, None, 0.0  # filled by measure()

    def measure(self):
        """Bytes, speed and time left, for the list and the progress window."""
        info, now = self.info, time.monotonic()
        if self.last and now - self.last[0] < 0.4:
            return self.now
        stream = info.get("stream", info)
        size, piece = stream.get("size", 0), stream.get("piece", 0)
        done, active = set(stream.get("done", ())), dict(stream.get("active", {}))
        length = lambda i: min(piece, size - i * piece)
        got = info.get("base", 0) + sum(length(i) for i in done) + sum(a[1] for a in active.values())
        got, total = info.get("got", got), info.get("total") or size
        if self.last:
            self.speed = 0.7 * self.speed + 0.3 * max(0, got - self.last[1]) / (now - self.last[0])
        self.last = (now, got)
        self.now = dict(got=got, total=total, size=size, piece=piece, done=done, active=active, speed=self.speed,
                        percent=min(100.0, got * 100 / total) if total else 0.0,
                        left=(total - got) / self.speed if total > got and self.speed > 1 else None)
        return self.now

    def cancel(self):
        self.stop.set()
        p = self.proc
        if p and p.poll() is None:
            if os.name == "nt":  # also stops child processes
                subprocess.run(["taskkill", "/F", "/T", "/PID", str(p.pid)], creationflags=NOWIN)
            else:
                os.killpg(p.pid, signal.SIGKILL)  # started with GROUP, so this is all of them


def base_command():
    return [str(tool("yt-dlp")), "--encoding", "utf-8", "--ffmpeg-location", str(TOOLS),
            "--js-runtimes", "deno:" + str(tool("deno"))]


@contextlib.contextmanager
def login(auth, stream=False, cookies=True):
    """yt-dlp options with the browser's cookies, which are in a file only while yt-dlp runs."""
    options, file = [], None
    if stream:  # a stream address works only as if it came from its page
        for name, value in engine.browser_headers(auth).items():
            options += ["--add-headers", f"{name}:{value}"]
    jar = engine.cookie_jar(auth["cookies"]) if auth and cookies else None
    try:
        if jar is not None:
            handle, file = tempfile.mkstemp(prefix="sdm-", suffix=".txt")
            os.close(handle)
            jar.save(file, ignore_discard=True, ignore_expires=True)
            options += ["--cookies", file]
        yield options
    finally:
        if file:
            Path(file).unlink(missing_ok=True)


def make_subtitles(data):
    """[(code, label)]: the real ones, and automatic ones in the video's language, English and Bangla."""
    names = {"en": "English", "bn": "Bangla", "hi": "Hindi", "ar": "Arabic", "es": "Spanish", "ur": "Urdu"}
    real = [c for c in data.get("subtitles") or {} if c != "live_chat"]
    label = lambda code, group: next((s["name"] for s in group.get(code) or () if s.get("name")),
                                     names.get(code.split("-")[0], code))
    found = [(c, label(c, data["subtitles"])) for c in real]
    auto = data.get("automatic_captions") or {}
    for code in auto:
        if (code.endswith("-orig") or code in ("en", "bn")) and code not in real:
            found.append((code, label(code, auto) + " (automatic)"))
    return found


def make_choices(data):
    formats = [f for f in data.get("formats", []) if f.get("url")]
    size = lambda f: f.get("filesize") or f.get("filesize_approx") or 0
    plain = lambda f: f.get("protocol") in ("http", "https")
    has = lambda f, k: f.get(k) not in (None, "none")
    audios = [f for f in formats if has(f, "acodec") and not has(f, "vcodec")]
    audio = max(audios, default=None, key=lambda f: (plain(f), f.get("ext") == "m4a",
                                                     f.get("abr") or f.get("tbr") or 0))
    best = {}
    for f in formats:
        if has(f, "vcodec") and f.get("height"):
            # H.264 first: it plays everywhere, AV1 and VP9 fail in Windows Media Player
            h264 = str(f.get("vcodec")).startswith(("avc", "h264"))
            rank = (plain(f), h264, f.get("fps") or 0, f.get("ext") == "mp4", f.get("tbr") or 0)
            if f["height"] not in best or rank > best[f["height"]][0]:
                best[f["height"]] = (rank, f)
    choices = []
    for height in sorted(best, reverse=True):
        video = best[height][1]
        # "unknown" acodec (None) means a ready file with sound on most sites
        sound = audio if video.get("acodec") == "none" else None
        total = size(video) + (size(sound) if sound else 0)
        fps = f" {int(video['fps'])}fps" if (video.get("fps") or 0) > 30 else ""
        if str(video.get("vcodec")).startswith(("av01", "vp")):
            fps += " (needs VLC or PotPlayer)"
        choices.append({"id": f"v{height}", "kind": "video", "height": height, "video": video,
                        "audio": sound, "size": total, "label": f"MP4 video, {height}p{fps}",
                        "short": f"{height}p", "plays": "needs VLC" not in fps})
    if audio:
        for kind, label in (("audio", f"Audio only ({audio.get('ext', 'm4a')})"),
                            ("mp3", "Audio only (MP3)")):
            choices.append({"id": kind, "kind": kind, "height": 0, "video": None, "audio": audio,
                            "size": size(audio), "label": label, "short": "audio"})
    if not choices:
        choices.append({"id": "best", "kind": "video", "height": 0, "video": None,
                        "audio": None, "size": 0, "label": "Best available", "short": ""})
    for c in choices:
        if c["size"]:
            c["label"] += f"  -  {c['size'] / 1048576:.1f} MB"
    return choices


def best(choices):
    """The highest quality that plays everywhere."""
    videos = [c for c in choices if c["kind"] == "video"]
    return next((c for c in videos if c.get("plays", True)), (videos or choices)[0])


def lookup(url, auth=None, stream=False, fresh=False):
    """Return (title, choices). First without the browser's cookies: most videos need no login."""
    with _locks.setdefault(url, threading.Lock()):
        try:
            return _lookup(url, auth, stream, False, fresh)
        except IOError:
            if not (auth and auth.get("cookies")) or not tool("yt-dlp").exists():
                raise
            return _lookup(url, auth, stream, True, True)


def subtitles(url):
    """The subtitles found by the last lookup."""
    old = _cache.get(url)
    return old[3] if old else []


def _lookup(url, auth, stream, cookies, fresh):
    """Results are kept for 10 minutes."""
    old = _cache.get(url)
    if old and not fresh and time.time() - old[0] < 600:
        return old[1], old[2]
    if not tool("yt-dlp").exists():
        raise IOError("SDM is still getting its video tools. Try again in a few minutes.")
    with login(auth, stream, cookies) as options:
        try:
            run = subprocess.run(base_command() + options + ["-J", "--no-playlist", "--", url],
                                 capture_output=True, stdin=subprocess.DEVNULL, encoding="utf-8",
                                 errors="replace", timeout=90, creationflags=NOWIN)
        except subprocess.TimeoutExpired:
            raise IOError("Reading this video timed out") from None
    if run.returncode:
        errors = [l for l in run.stderr.splitlines() if l.startswith("ERROR")]
        raise IOError(errors[-1] if errors else "Could not read this video")
    data = json.loads(run.stdout)
    title, choices = data.get("title") or "video", make_choices(data)
    for c in choices:
        c["login"] = cookies  # the download needs the cookies too
    _cache[url] = (time.time(), title, choices, make_subtitles(data))
    return title, choices


def pick(choices, choice_id):
    for c in choices:
        if c["id"] == choice_id:
            return c
    videos = [c for c in choices if c["kind"] == "video"]
    want = int(choice_id[1:]) if choice_id[1:].isdigit() else 720
    return next((c for c in videos if c["height"] <= want), (videos or choices)[-1])


def run_ffmpeg(job, args):
    job.proc = subprocess.Popen([str(tool("ffmpeg")), "-y", "-loglevel", "error"] + args,
                                stdin=subprocess.DEVNULL, **GROUP)
    if job.proc.wait():
        if job.stop.is_set():
            raise engine.Stopped
        raise IOError("FFmpeg could not join the files")


def join(job, video, sound, final):
    """One file from both. When Windows blocks FFmpeg, SDM does it itself."""
    if smart_app_control() or not ffmpeg_runs():
        try:
            if not mp4.join(video, sound, final, job.stop.is_set):
                raise engine.Stopped
            return
        except mp4.Unsupported as e:
            if not ffmpeg_runs():
                raise IOError(f"Windows blocks FFmpeg, and SDM could not join this video itself ({e})") from None
    run_ffmpeg(job, ["-i", str(video), "-i", str(sound), "-map", "0:v:0", "-map", "1:a:0", "-c", "copy", str(final)])


def temp_dir(url, choice_id, folder):
    return Path(folder) / (".sdm_" + hashlib.sha1((url + choice_id).encode()).hexdigest()[:10])


def engine_download(job, url, choice, title, folder, conns, kbps, auth=None):
    streams = [f for f in (choice["video"], choice["audio"]) if f]
    if not streams or any(f.get("protocol") not in ("http", "https") for f in streams):
        raise IOError("this video has no direct link")
    temp = temp_dir(url, choice["id"], folder)
    job.info.update(total=sum(f.get("filesize") or f.get("filesize_approx") or 0
                              for f in streams), base=0, resume=True)
    limiter, files = engine.Limiter(0, job.whole), []
    jar = engine.cookie_jar(auth["cookies"]) if auth and choice.get("login") else None
    for f in streams:
        part = {"limiter": limiter}
        job.info.update(stream=part, limiter=limiter)
        files.append(engine.download(
            f["url"], temp, min(conns, 8), stop=job.stop, sort=False, info=part,
            headers=f.get("http_headers"), jar=jar, filename=f"{f['format_id']}.{f['ext']}",
            key=f"{url}#{f['format_id']}") if not (temp / f"{f['format_id']}.{f['ext']}").exists()
            else temp / f"{f['format_id']}.{f['ext']}")
        job.info["base"] += files[-1].stat().st_size
        job.info.pop("stream")
    job.info.update(total=job.info["base"], status="Joining video and audio...")
    kind = choice["kind"]
    if kind == "mp3" and not ffmpeg_runs():
        kind, job.info["note"] = "audio", NO_MP3
    ext = "mp3" if kind == "mp3" else choice["audio"]["ext"] if kind == "audio" else "mp4"
    final = engine.unique(Path(folder) / engine.safe_name(f"{title}.{ext}"))
    if kind == "mp3":
        run_ffmpeg(job, ["-i", str(files[0]), "-vn", "-codec:a", "libmp3lame", "-q:a", "2", str(final)])
    elif len(files) == 2:
        join(job, *files, final)
    else:
        files[0].replace(final)
    shutil.rmtree(temp, ignore_errors=True)
    return final


def ytdlp_download(job, url, choice_id, folder, conns, kbps, playlist, auth=None, stream=False,
                   cookies=False, title=""):
    if choice_id in ("audio", "mp3"):
        select = ["-f", "ba/b", "-x"] + (["--audio-format", "mp3"] if choice_id == "mp3" else [])
    else:
        height = f"[height<={choice_id[1:]}]" if choice_id[1:].isdigit() else ""
        select = ["-f", f"bv*{height}+ba/b{height}/b", "--merge-output-format", "mp4",
                  "-S", "res,vcodec:h264,acodec:m4a"]
    blocked = not ffmpeg_runs()
    if blocked and choice_id in ("audio", "mp3"):
        select = ["-f", "ba[ext=m4a]/ba/b"]
    elif blocked:  # yt-dlp leaves both files, SDM joins them
        select[1] = f"bv*{height}[ext=mp4][protocol^=http]+ba[ext=m4a][protocol^=http]/b{height}/b"
    cmd = base_command() + select + [
        "--newline", "--progress", "--no-quiet", "-N", "1" if kbps else str(min(conns, 8)),
        "--yes-playlist" if playlist else "--no-playlist",
        "--progress-template",
        "download:SDM|%(progress.downloaded_bytes)s|%(progress.total_bytes,progress.total_bytes_estimate)s",
        "--print", "after_move:FILE|%(filepath)s",
        "-P", str(folder), "-o", output_name(folder, title)]
    if kbps:
        cmd += ["--limit-rate", f"{kbps}K"]
    job.info.clear()
    with login(auth, stream, cookies) as options:
        final = run_ytdlp(job, cmd + options + ["--", url], blocked)
    if blocked and choice_id == "mp3":
        job.info["note"] = NO_MP3
    return final


def output_name(folder, title):
    """The video's own title, or the page's title for a stream (which is often called "master")."""
    if not title:
        return "%(title).150s.%(ext)s"
    stem = name = engine.safe_name(title + ".x")[:-2]
    n = 1
    while any(p.stem == name for p in Path(folder).glob("*")):
        name = f"{stem} ({n})"
        n += 1
    return name.replace("%", "%%") + ".%(ext)s"


def run_ytdlp(job, cmd, blocked=False):
    job.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                                **GROUP)
    if job.stop.is_set():
        job.cancel()
    final, error, parts = None, "", {}
    for line in job.proc.stdout:
        line = line.strip()
        if line.startswith("SDM|"):
            done, total = (int(float(x)) if x.replace(".", "").isdigit() else 0
                           for x in line.split("|")[1:3])
            job.info.update(got=done, total=total)
        elif line.startswith("FILE|"):
            final = Path(line[5:])
        elif blocked and (part := re.match(r"\[download\] (?:Destination: )?((.+)\.f[\w-]+\.(mp4|m4a))"
                                           r"(?: has already been downloaded)?$", line)):
            parts.setdefault(part[2], {})[part[3]] = Path(part[1])
        elif line.startswith("ERROR"):
            error = line
        elif line.startswith("[Merger]") or line.startswith("[ExtractAudio]"):
            job.info["status"] = "Joining video and audio..."
    if job.proc.wait() or not final:
        if job.stop.is_set():
            raise engine.Stopped
        if blocked and "Requested format" in error:
            error = "This video needs FFmpeg, which Windows blocks on this PC (Smart App Control)"
        raise IOError(error or "Download failed")
    for name, both in parts.items():
        if len(both) == 2 and all(p.exists() for p in both.values()):
            job.info["status"] = "Joining video and audio..."
            final = engine.unique(Path(name + ".mp4"))
            join(job, both["mp4"], both["m4a"], final)
            for p in both.values():
                p.unlink()
    return final


def save_subtitles(url, code, final, auth=None):
    """Puts name.<language>.srt next to the video; players find it by its name."""
    before = set(final.parent.glob("*.srt"))
    with login(auth) as options:
        subprocess.run(base_command() + options + [
            "--no-playlist", "--skip-download", "--write-subs", "--write-auto-subs", "--sub-langs", re.escape(code),
            *(("--convert-subs", "srt") if ffmpeg_runs() else ("--sub-format", "srt/best")), "-P", str(final.parent), "-o", final.stem.replace("%", "%%") + ".%(ext)s",
            "--", url], stdin=subprocess.DEVNULL, capture_output=True, timeout=120, creationflags=NOWIN)
    return bool(set(final.parent.glob("*.srt")) - before)


def download(job, url, choice_id, folder, conns, kbps, playlist=False, auth=None, stream=False, title="", subs=""):
    final = video(job, url, choice_id, folder, conns, kbps, playlist, auth, stream, title)
    if subs and not playlist:
        job.info["status"] = "Getting subtitles..."
        try:
            if not save_subtitles(url, subs, final, auth):
                job.info["note"] = "Complete, no subtitles"
        except (OSError, subprocess.SubprocessError):
            job.info["note"] = "Complete, no subtitles"
    return final


def video(job, url, choice_id, folder, conns, kbps, playlist, auth, stream, name):
    Path(folder).mkdir(parents=True, exist_ok=True)
    cookies = False
    if not playlist:
        job.info["status"] = "Getting video information..."
        title, choices = lookup(url, auth, stream)
        title = name or title
        job.info["title"] = title
        if job.stop.is_set():
            raise engine.Stopped
        choice = pick(choices, choice_id)
        cookies = choice["login"]
        job.info.pop("status")
        try:
            return engine_download(job, url, choice, title, folder, conns, kbps, auth)
        except engine.Stopped:
            raise
        except Exception as e:
            if job.stop.is_set():
                raise engine.Stopped
            if engine.temporary(e):
                raise  # keep the finished parts, SDM tries again later
            _cache.pop(url, None)
            shutil.rmtree(temp_dir(url, choice["id"], folder), ignore_errors=True)
            choice_id = choice["id"]
    return ytdlp_download(job, url, choice_id, folder, conns, kbps, playlist, auth, stream, cookies, name)
