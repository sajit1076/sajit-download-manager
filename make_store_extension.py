"""Makes Output/SDM-extension-store.zip, the version to upload to Edge Add-ons.

The store does not allow unauthorized video downloads, so this version does nothing on YouTube.
"""
import json, zipfile
from pathlib import Path

SOURCE, OUT = Path("extension"), Path("Output")
SITES = ["*://*.youtube.com/*", "*://*.youtube-nocookie.com/*", "*://youtu.be/*"]


def swap(text, old, new):
    assert text.count(old) == 1, old
    return text.replace(old, new)


def read(name):
    return (SOURCE / name).read_text(encoding="utf-8")


manifest = json.loads(read("manifest.json"))
firefox = json.loads(Path("extension-firefox/manifest.json").read_text(encoding="utf-8"))
assert manifest["version"] == firefox["version"], "both extensions need the same version"
manifest["content_scripts"][0]["exclude_matches"] = SITES
background = swap(read("background.js"), "async function post(data, start = true) {\n", """\
const BLOCKED = /^https?:\\/\\/([^/]+\\.)?(youtube\\.com|youtube-nocookie\\.com|youtu\\.be|googlevideo\\.com)([:/?#]|$)/i;

async function post(data, start = true) {
  data.links = data.links && data.links.filter((link) => !BLOCKED.test(link));
  if (BLOCKED.test(data.url)) return { ok: false, error: "Not available on this site" };
""")
content = read("content.js")
start, end = content.index("  // store: start\n"), content.index("  // store: end\n")
content = content[:start] + content[end + len("  // store: end\n"):]

OUT.mkdir(exist_ok=True)
target = OUT / "SDM-extension-store.zip"
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("manifest.json", json.dumps(manifest, indent=2))
    z.writestr("background.js", background)
    z.writestr("content.js", content)
    for name in ("popup.html", "popup.css", "popup.js"):
        z.writestr(name, read(name))
    for icon in sorted((SOURCE / "icons").glob("*.png")):
        z.write(icon, f"icons/{icon.name}")
print("Made", target)
