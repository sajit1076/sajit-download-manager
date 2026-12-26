"""Chrome with the SDM extension on a Mac: does a click in the browser reach the running SDM.app?"""
import functools, http.server, subprocess, sys, tempfile, threading, time
from pathlib import Path
from playwright.sync_api import sync_playwright

extension, pictures = Path(sys.argv[1]).resolve(), Path(sys.argv[2])
ffmpeg = Path.home() / "Library/Application Support/SDM/tools/ffmpeg"
site = Path(tempfile.mkdtemp())
subprocess.run([str(ffmpeg), "-loglevel", "error", "-f", "lavfi", "-i", "testsrc=size=640x360:rate=25:duration=20",
                "-pix_fmt", "yuv420p", str(site / "clip.mp4")], check=True)
(site / "report.zip").write_bytes(b"SDM test " * 200000)
(site / "index.html").write_text("""<!doctype html><title>SDM test page</title><h1>SDM test page</h1>
<video src="clip.mp4" width="640" height="360" muted autoplay loop></video><p><a href="report.zip" download>Download report.zip</a>""")
handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(site))
server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
threading.Thread(target=server.serve_forever, daemon=True).start()
page_url = f"http://127.0.0.1:{server.server_port}/index.html"


def picture(name):
    subprocess.run(["screencapture", "-x", str(pictures / f"{name}.png")])


with sync_playwright() as p:
    browser = p.chromium.launch_persistent_context(
        tempfile.mkdtemp(), headless=False, channel="chromium", viewport={"width": 900, "height": 560},
        args=[f"--disable-extensions-except={extension}", f"--load-extension={extension}"])
    worker = browser.service_workers[0] if browser.service_workers else browser.wait_for_event("serviceworker")
    print("ok extension loaded:", worker.url.split("/")[-1], flush=True)
    page = browser.new_page()
    page.goto(page_url)
    button = page.get_by_role("button", name="Download this video")
    button.wait_for(state="visible", timeout=15000)
    picture("20-browser-button")
    button.click()
    choice = page.get_by_text("1. ", exact=False).first
    choice.wait_for(state="visible", timeout=60000)
    print("ok quality list:", choice.inner_text(), flush=True)
    picture("21-browser-quality-list")
    choice.click()
    time.sleep(6)
    picture("22-browser-video-in-sdm")
    page.get_by_text("Download report.zip").click()
    time.sleep(6)
    picture("23-browser-file-in-sdm")
    browser.close()
print("BROWSER TEST PASSED", flush=True)
