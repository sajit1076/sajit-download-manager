"""Video pages: list qualities with yt-dlp, download with our engine, merge with FFmpeg."""
import json, os, shutil, signal, subprocess, threading, time, hashlib
from pathlib import Path
import engine
from tools import TOOLS, NOWIN, tool

GROUP = {"creationflags": NOWIN} if os.name == "nt" else {"start_new_session": True}
_cache = {}
_locks = {}


class Job:
    def __init__(self):
        self.stop, self.proc, self.info = threading.Event(), None, {}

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
                        "audio": sound, "size": total, "label": f"MP4 video, {height}p{fps}"})
    if audio:
        for kind, label in (("audio", f"Audio only ({audio.get('ext', 'm4a')})"),
                            ("mp3", "Audio only (MP3)")):
            choices.append({"id": kind, "kind": kind, "height": 0, "video": None, "audio": audio,
                            "size": size(audio), "label": label})
    if not choices:
        choices.append({"id": "best", "kind": "video", "height": 0, "video": None,
                        "audio": None, "size": 0, "label": "Best available"})
    for c in choices:
        if c["size"]:
            c["label"] += f"  -  {c['size'] / 1048576:.1f} MB"
    return choices


def lookup(url, fresh=False):
    with _locks.setdefault(url, threading.Lock()):
        return _lookup(url, fresh)


def _lookup(url, fresh):
    """Return (title, choices). Results are kept for 10 minutes."""
    old = _cache.get(url)
    if old and not fresh and time.time() - old[0] < 600:
        return old[1], old[2]
    if not tool("yt-dlp").exists():
        raise IOError("Video tools are not installed. Click Update Tools first.")
    run = subprocess.run(base_command() + ["-J", "--no-playlist", "--", url], capture_output=True,
                         stdin=subprocess.DEVNULL, encoding="utf-8", errors="replace",
                         timeout=90, creationflags=NOWIN)
    if run.returncode:
        errors = [l for l in run.stderr.splitlines() if l.startswith("ERROR")]
        raise IOError(errors[-1] if errors else "Could not read this video")
    data = json.loads(run.stdout)
    title, choices = data.get("title") or "video", make_choices(data)
    _cache[url] = (time.time(), title, choices)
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


def temp_dir(url, choice_id, folder):
    return Path(folder) / (".sdm_" + hashlib.sha1((url + choice_id).encode()).hexdigest()[:10])


def engine_download(job, url, choice, title, folder, conns, kbps):
    streams = [f for f in (choice["video"], choice["audio"]) if f]
    if not streams or any(f.get("protocol") not in ("http", "https") for f in streams):
        raise IOError("this video has no direct link")
    temp = temp_dir(url, choice["id"], folder)
    job.info.update(total=sum(f.get("filesize") or f.get("filesize_approx") or 0
                              for f in streams), base=0, resume=True)
    limiter, files = engine.Limiter(kbps), []
    for f in streams:
        part = {"limiter": limiter}
        job.info.update(stream=part, limiter=limiter)
        files.append(engine.download(
            f["url"], temp, min(conns, 8), stop=job.stop, sort=False, info=part,
            headers=f.get("http_headers"), filename=f"{f['format_id']}.{f['ext']}",
            key=f"{url}#{f['format_id']}") if not (temp / f"{f['format_id']}.{f['ext']}").exists()
            else temp / f"{f['format_id']}.{f['ext']}")
        job.info["base"] += files[-1].stat().st_size
        job.info.pop("stream")
    job.info.update(total=job.info["base"], status="Joining video and audio...")
    kind = choice["kind"]
    ext = "mp3" if kind == "mp3" else choice["audio"]["ext"] if kind == "audio" else "mp4"
    final = engine.unique(Path(folder) / engine.safe_name(f"{title}.{ext}"))
    if kind == "mp3":
        run_ffmpeg(job, ["-i", str(files[0]), "-vn", "-codec:a", "libmp3lame", "-q:a", "2", str(final)])
    elif len(files) == 2:
        run_ffmpeg(job, ["-i", str(files[0]), "-i", str(files[1]), "-map", "0:v:0",
                         "-map", "1:a:0", "-c", "copy", str(final)])
    else:
        files[0].replace(final)
    shutil.rmtree(temp, ignore_errors=True)
    return final


def ytdlp_download(job, url, choice_id, folder, conns, kbps, playlist):
    if choice_id in ("audio", "mp3"):
        select = ["-f", "ba/b", "-x"] + (["--audio-format", "mp3"] if choice_id == "mp3" else [])
    else:
        height = f"[height<={choice_id[1:]}]" if choice_id[1:].isdigit() else ""
        select = ["-f", f"bv*{height}+ba/b{height}/b", "--merge-output-format", "mp4",
                  "-S", "res,vcodec:h264,acodec:m4a"]
    cmd = base_command() + select + [
        "--newline", "--progress", "--no-quiet", "-N", "1" if kbps else str(min(conns, 8)),
        "--yes-playlist" if playlist else "--no-playlist",
        "--progress-template",
        "download:SDM|%(progress.downloaded_bytes)s|%(progress.total_bytes,progress.total_bytes_estimate)s",
        "--print", "after_move:FILE|%(filepath)s",
        "-P", str(folder), "-o", "%(title).150s.%(ext)s"]
    if kbps:
        cmd += ["--limit-rate", f"{kbps}K"]
    job.info.clear()
    job.proc = subprocess.Popen(cmd + ["--", url], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, encoding="utf-8", errors="replace",
                                **GROUP)
    if job.stop.is_set():
        job.cancel()
    final, error = None, ""
    for line in job.proc.stdout:
        line = line.strip()
        if line.startswith("SDM|"):
            done, total = (int(float(x)) if x.replace(".", "").isdigit() else 0
                           for x in line.split("|")[1:3])
            job.info.update(got=done, total=total)
        elif line.startswith("FILE|"):
            final = Path(line[5:])
        elif line.startswith("ERROR"):
            error = line
        elif line.startswith("[Merger]") or line.startswith("[ExtractAudio]"):
            job.info["status"] = "Joining video and audio..."
    if job.proc.wait() or not final:
        if job.stop.is_set():
            raise engine.Stopped
        raise IOError(error or "Download failed")
    return final


def download(job, url, choice_id, folder, conns, kbps, playlist=False):
    Path(folder).mkdir(parents=True, exist_ok=True)
    if not playlist:
        job.info["status"] = "Getting video information..."
        title, choices = lookup(url)
        if job.stop.is_set():
            raise engine.Stopped
        choice = pick(choices, choice_id)
        job.info.pop("status")
        try:
            return engine_download(job, url, choice, title, folder, conns, kbps)
        except engine.Stopped:
            raise
        except Exception:
            if job.stop.is_set():
                raise engine.Stopped
            _cache.pop(url, None)
            shutil.rmtree(temp_dir(url, choice["id"], folder), ignore_errors=True)
            choice_id = choice["id"]
    return ytdlp_download(job, url, choice_id, folder, conns, kbps, playlist)
