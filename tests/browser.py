"""The extension in a real Chromium, with a small web site and SDM: videos, logins, hidden streams.

python tests/browser.py <folder with yt-dlp and ffmpeg> <folder for pictures>
"""
import http.server, json, os, shutil, subprocess, sys, tempfile, threading, time
from pathlib import Path
from playwright.sync_api import sync_playwright

root, tools, pictures = Path(__file__).parents[1], Path(sys.argv[1]), Path(sys.argv[2])
pictures.mkdir(parents=True, exist_ok=True)
work = Path(tempfile.mkdtemp()).resolve()
exe = ".exe" if os.name == "nt" else ""
os.environ["SDM_PORT"] = PORT = "47999"  # not the SDM that somebody uses on this computer
sys.path.insert(0, str(root))
import host

site = work / "site"
site.mkdir()
ffmpeg = [str(tools / f"ffmpeg{exe}"), "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=12",
          "-pix_fmt", "yuv420p"]
subprocess.run(ffmpeg + [str(site / "clip.mp4")], check=True)
subprocess.run(ffmpeg + ["-hls_time", "3", "-hls_list_size", "0", str(site / "live.m3u8")], check=True)
SECRET = b"only for members " * 60000
VIDEO = '<video src="clip.mp4" width="640" height="360" muted autoplay loop></video>'
PAGES = {
    "/video.html": f"<title>Test video</title><h1>Video</h1>{VIDEO}<div style='height:1500px'></div>",
    # nothing in this page tells yt-dlp where the video is: only the browser sees the stream
    "/hidden.html": """<title>Hidden concert</title><h1>Hidden</h1><video width="640" height="360" style="background:#246"></video>
        <script>fetch(["/li", "ve.m3", "u8"].join(""))</script>""",
    "/members.html": "<title>Members</title><a id=file href='/members/report.zip' download>report</a>",
    "/links.html": "<title>Links</title><p id=all>" + " ".join(f"<a href='/plain-{i}.zip'>file {i}</a>" for i in range(3)) + "</p>",
}


class Site(http.server.SimpleHTTPRequestHandler):
    def __init__(self, *args):
        super().__init__(*args, directory=str(site))

    def log_message(self, *args):
        pass

    def reply(self, body, kind, *headers):
        self.send_response(200)
        for name, value in (("Content-Type", kind), ("Content-Length", str(len(body))), *headers):
            self.send_header(name, value)
        self.end_headers()
        # Files come slowly, like from the internet: a browser finishes a small local file before anyone can take it.
        step = 100000 if kind == "application/zip" else len(body)
        try:
            for start in range(0, len(body), step):
                self.wfile.write(body[start:start + step])
                time.sleep(0.2 if step < len(body) else 0)
        except OSError:
            pass  # the browser cancelled, SDM has it now

    def do_GET(self):
        path = self.path.split("?")[0]
        if path in PAGES:
            return self.reply(PAGES[path].encode(), "text/html", ("Set-Cookie", "sid=member; HttpOnly; Path=/"))
        if path.startswith("/members/") and "sid=member" not in self.headers.get("Cookie", ""):
            return self.send_error(403)
        if path.endswith(".m3u8") and "hidden.html" not in self.headers.get("Referer", ""):
            return self.send_error(403)
        if path.endswith(".zip"):
            return self.reply(SECRET, "application/zip")
        super().do_GET()


class Server(http.server.ThreadingHTTPServer):
    def server_bind(self):
        http.server.socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


server = Server(("127.0.0.1", 0), Site)
threading.Thread(target=server.serve_forever, daemon=True).start()
address = f"http://127.0.0.1:{server.server_port}"


def extension(name, everything):
    """A copy for the test port. everything: as if the user clicked Turn on in the popup."""
    folder = work / name
    shutil.copytree(root / "extension", folder)
    script = folder / "background.js"
    script.write_text(script.read_text(encoding="utf-8").replace("47821", PORT), encoding="utf-8")
    if everything:
        manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
        manifest["permissions"] += manifest.pop("optional_permissions")
        manifest["host_permissions"] = manifest.pop("optional_host_permissions")
        (folder / "manifest.json").write_text(json.dumps(manifest), encoding="utf-8")
    return folder


def picture(name, page):
    if sys.platform == "darwin":
        subprocess.run(["screencapture", "-x", str(pictures / f"{name}.png")])
    else:
        page.screenshot(path=str(pictures / f"{name}.png"))


def wait(ready, seconds, what):
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        found = ready()
        if found:
            return found
        time.sleep(0.3)
    raise SystemExit("FAILED, waited too long for: " + what)


def saved(pattern, data=None):
    """A finished file in SDM's folder."""
    for file in (data_folder / "files").rglob(pattern):
        if file.suffix not in (".part", ".state") and (data is None or file.read_bytes() == data):
            return file


data_folder = work / "sdm"
data_folder.mkdir()
if os.name == "nt":  # a link needs no copy of the big files
    subprocess.run(["cmd", "/c", "mklink", "/J", str(data_folder / "tools"), str(tools)], check=True, stdout=subprocess.DEVNULL)
else:
    (data_folder / "tools").symlink_to(tools)
sdm = subprocess.Popen([sys.executable, str(root / "tests/sdm_answers.py"), str(root)],
                       env=dict(os.environ, SDM_TEST_DATA=str(data_folder)))
try:
    with sync_playwright() as p:
        for everything in (True, False):
            folder = extension(f"extension-{everything}", everything)
            browser = p.chromium.launch_persistent_context(
                str(work / f"profile-{everything}"), headless=False, channel="chromium", viewport={"width": 900, "height": 620},
                args=[f"--disable-extensions-except={folder}", f"--load-extension={folder}"])
            worker = browser.service_workers[0] if browser.service_workers else browser.wait_for_event("serviceworker")
            assert host.folder_id(folder) == worker.url.split("/")[2], "SDM computes another extension ID than the browser"
            page = browser.new_page()
            if not everything:  # without the extra access: ordinary files still go to SDM
                page.goto(address + "/links.html")
                page.get_by_text("file 2").click()
                wait(lambda: saved("plain-2*.zip", SECRET), 30, "a plain file")
                print("ok plain file without extra access", flush=True)
                popup = browser.new_page()
                popup.goto(worker.url.replace("background.js", "popup.html"))
                popup.get_by_role("button", name="Turn on").wait_for(state="visible")
                popup.get_by_text("is running").wait_for(state="visible", timeout=5000)
                picture("24-popup-first", popup)
                browser.close()
                continue

            page.goto(address + "/video.html")
            button = page.locator("sdm-video-button button").first
            page.mouse.move(850, 600)
            time.sleep(1)
            assert not button.is_visible(), "the button must come with the mouse"
            page.mouse.move(300, 250)
            page.mouse.move(320, 260)
            button.wait_for(state="visible", timeout=5000)
            picture("20-button", page)
            page.mouse.wheel(0, 60)
            time.sleep(0.5)
            box, video = button.bounding_box(), page.locator("video").bounding_box()
            assert 0 <= box["y"] - video["y"] < 30 or video["y"] < 0, "the button did not follow the video"
            page.locator("sdm-video-button button").nth(1).click()
            choice = page.locator("sdm-video-button").get_by_text("1. ")
            choice.wait_for(state="visible", timeout=60000)
            print("ok quality list:", choice.inner_text(), flush=True)
            picture("21-qualities", page)
            page.locator("sdm-video-button button").nth(1).click()
            button.click()
            page.get_by_text("Added to SDM").wait_for(state="visible", timeout=60000)
            picture("22-added", page)
            wait(lambda: saved("*.mp4"), 60, "the video")
            print("ok one click video", flush=True)
            time.sleep(3)
            page.mouse.move(850, 600)
            wait(lambda: not button.is_visible(), 10, "the button to go away")

            page.goto(address + "/members.html")
            page.locator("#file").click()
            try:
                wait(lambda: saved("report*.zip", SECRET), 30, "the file behind the login")
            except SystemExit:
                print("the browser says:", worker.evaluate("chrome.downloads.search({}).then((d) => d.map((x) => [x.filename, x.state, x.error, x.paused]))"))
                raise
            state = wait(lambda: worker.evaluate("chrome.downloads.search({}).then((d) => 1 + d.filter((x) => x.state === 'in_progress').length)"), 5, "the list")
            assert state == 1, "the browser still downloads it too"
            print("ok login file", flush=True)

            page.goto(address + "/hidden.html")
            time.sleep(1)
            page.mouse.move(300, 250)
            page.mouse.move(320, 260)
            button.wait_for(state="visible", timeout=5000)
            button.click()
            page.get_by_text("Added to SDM").wait_for(state="visible", timeout=90000)
            film = wait(lambda: saved("Hidden concert*.mp4"), 60, "the hidden stream")
            assert film.stat().st_size > 20000
            picture("23-hidden", page)
            print("ok hidden stream:", film.name, flush=True)

            page.goto(address + "/links.html")
            page.evaluate("getSelection().selectAllChildren(document.getElementById('all'))")
            links = worker.evaluate("""async () => {
                const [tab] = await chrome.tabs.query({ url: "*://*/links.html" });
                const links = await chrome.tabs.sendMessage(tab.id, { action: "links" });
                await post({ action: "links", links });
                return links;
            }""")
            assert len(links) == 3, links
            for i in range(3):
                wait(lambda: saved(f"plain-{i}*.zip", SECRET), 30, "the links")
            print("ok selected links", flush=True)
            for file in list((data_folder / "files").rglob("plain-*")):
                file.unlink()
            browser.close()
    history = (data_folder / "history.json").read_text(encoding="utf-8")
    assert "sid" not in history and "member;" not in history, "a cookie was saved"
    assert not list(Path(tempfile.gettempdir()).glob("sdm-*.txt")), "a cookie file was left behind"
finally:
    sdm.kill()
    if os.name == "nt":
        os.rmdir(data_folder / "tools")  # only the link
    server.shutdown()
    shutil.rmtree(work, ignore_errors=True)
print("BROWSER TEST PASSED", flush=True)
