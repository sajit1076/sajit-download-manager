"""SDM --self-test: checks the built app without a person. Used by GitHub Actions."""
import os, re, shutil, subprocess, tempfile, time
from pathlib import Path
import dialogs, engine, media, mp4, tools


def check_tools():
    tools.install(lambda *a: None)
    for name, option in (("yt-dlp", "--version"), ("ffmpeg", "-version"),
                         ("ffprobe", "-version"), ("deno", "--version")):
        out = subprocess.run([str(tools.tool(name)), option], capture_output=True, text=True,
                             timeout=120, check=True).stdout
        print("ok", name, out.splitlines()[0], flush=True)


def check_download(temp):
    """Our own downloader over HTTPS, then an MP3 made with FFmpeg."""
    path = engine.download("https://github.com/sajit1076/sajit-download-manager/raw/main/banner.png",
                           temp, 4, sort=False)
    assert path.stat().st_size == (tools.APP / "banner.png").stat().st_size
    mp3 = temp / "tone.mp3"
    media.run_ffmpeg(media.Job(), ["-f", "lavfi", "-i", "sine=duration=1", str(mp3)])
    assert mp3.stat().st_size > 1000
    print("ok download and MP3", flush=True)


def check_join(temp):
    """The same video joined by FFmpeg and by SDM itself, for computers where Windows blocks FFmpeg."""
    video, sound, final = temp / "v.mp4", temp / "s.m4a", temp / "joined.mp4"
    job = media.Job()
    media.run_ffmpeg(job, ["-f", "lavfi", "-i", "testsrc=duration=3", "-pix_fmt", "yuv420p", "-movflags",
                           "frag_keyframe+empty_moov+default_base_moof", str(video)])
    media.run_ffmpeg(job, ["-f", "lavfi", "-i", "sine=duration=3", str(sound)])
    assert mp4.join(video, sound, final)

    def packets(file, kind):
        out = subprocess.run([str(tools.tool("ffprobe")), "-v", "error", "-select_streams", kind, "-show_entries",
                              "packet=pts_time,data_hash", "-show_data_hash", "md5", "-of", "csv=p=0", str(file)],
                             capture_output=True, text=True, check=True).stdout.splitlines()
        assert len(out) > 50, out
        rows = [(float(line.split(",")[0]), re.search(r"MD5:\w+", line)[0]) for line in out]  # FFmpeg 6 adds columns
        return [(round(time - rows[0][0], 3), data) for time, data in rows]
    assert packets(final, "v") == packets(video, "v"), "the video was changed"
    assert packets(final, "a") == packets(sound, "a"), "the sound was changed"
    print("ok joining without FFmpeg", flush=True)


def check_cancel():
    job = media.Job()
    job.proc = subprocess.Popen([str(tools.tool("ffmpeg")), "-loglevel", "error", "-re", "-f", "lavfi",
                                 "-i", "sine=duration=60", "-f", "null", "-"],
                                stdin=subprocess.DEVNULL, **media.GROUP)
    time.sleep(1)
    job.cancel()
    job.proc.wait(10)
    print("ok cancel", flush=True)


def check_windows(App, temp):
    app, errors = App(), []
    app.report_callback_exception = lambda *e: errors.append(e)
    app.offer_firefox = app.first_guide = app.auto_check = lambda: None
    app.update()
    assert app.table.winfo_ismapped() and app.icons, "the main window is not complete"
    app.settings_dialog()
    dialogs.Complete(app, "https://example.com/banner.png", temp / "banner.png")
    end = time.monotonic() + 3
    while time.monotonic() < end:
        app.update()
        time.sleep(0.05)
    shot = os.environ.get("SDM_SCREENSHOT")
    if shot and tools.MAC:
        subprocess.run(["screencapture", "-x", shot])
    app.hide()
    app.update()
    app.show_window()
    app.update()
    assert app.state() == "normal"
    app.close()
    assert not errors, errors
    print("ok windows", flush=True)


def run(App):
    temp = Path(tempfile.mkdtemp())
    try:
        check_tools()
        check_download(temp)
        check_join(temp)
        check_cancel()
        check_windows(App, temp)
    finally:
        shutil.rmtree(temp, ignore_errors=True)
    print("SELF-TEST PASSED", flush=True)
    return 0
