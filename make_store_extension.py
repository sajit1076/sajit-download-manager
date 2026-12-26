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
manifest["content_scripts"][0]["exclude_matches"] = SITES
background = swap(read("background.js"), "async function post(data) {\n", """\
const BLOCKED = /^https?:\\/\\/([^/]+\\.)?(youtube\\.com|youtube-nocookie\\.com|youtu\\.be)([:/?#]|$)/i;

async function post(data) {
  if (BLOCKED.test(data.url)) return { ok: false, error: "Not available on this site" };
""")
background = swap(background, "  // YouTube videos play from blob: addresses, so send the page link instead\n",
                  "  // blob: addresses only work inside the page, so send the page link instead\n")
content = read("content.js")
start = content.index("// Read the quality list early")
content = content[:start] + content[content.index("setInterval(", start):]
content = swap(content, "  prefetch();\n", "")

OUT.mkdir(exist_ok=True)
target = OUT / "SDM-extension-store.zip"
with zipfile.ZipFile(target, "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("manifest.json", json.dumps(manifest, indent=2))
    z.writestr("background.js", background)
    z.writestr("content.js", content)
    for icon in sorted((SOURCE / "icons").glob("*.png")):
        z.write(icon, f"icons/{icon.name}")
print("Made", target)
