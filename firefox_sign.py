"""Gets the Firefox extension signed by Mozilla: signed/sdm-firefox.xpi (used by GitHub Actions).

Mozilla signs each version number once, so a version that was signed before is downloaded again.
Needs AMO_KEY and AMO_SECRET from https://addons.mozilla.org/developers/addon/api/key/
"""
import base64, hashlib, hmac, json, os, shutil, subprocess, sys, time, uuid, zipfile
import urllib.error, urllib.request
from pathlib import Path

SOURCE, OUT = Path("extension-firefox"), Path("signed")
API = "https://addons.mozilla.org/api/v5/addons/addon/{}/versions/v{}/"


def token(key, secret):
    b64 = lambda data: base64.urlsafe_b64encode(data).rstrip(b"=")
    now = int(time.time())
    body = b".".join(b64(json.dumps(part).encode()) for part in (
        {"alg": "HS256", "typ": "JWT"},
        {"iss": key, "jti": str(uuid.uuid4()), "iat": now, "exp": now + 240}))
    return (body + b"." + b64(hmac.new(secret.encode(), body, hashlib.sha256).digest())).decode()


def get(url, key, secret):
    req = urllib.request.Request(url, headers={"Authorization": "JWT " + token(key, secret)})
    with urllib.request.urlopen(req, timeout=60) as r:
        return r.read()


def same_code(xpi):
    with zipfile.ZipFile(xpi) as z:
        clean = lambda data: data.replace(b"\r\n", b"\n")
        return all(clean(z.read(f.name)) == clean(f.read_bytes()) for f in SOURCE.iterdir()
                   if f.suffix in (".js", ".html", ".css"))


def main():
    key, secret = os.environ["AMO_KEY"], os.environ["AMO_SECRET"]
    manifest = json.loads((SOURCE / "manifest.json").read_text(encoding="utf-8"))
    version, addon = manifest["version"], manifest["browser_specific_settings"]["gecko"]["id"]
    OUT.mkdir(exist_ok=True)
    final = OUT / "sdm-firefox.xpi"
    try:
        info = json.loads(get(API.format(addon, version), key, secret))
    except urllib.error.HTTPError as e:
        if e.code != 404:
            raise
        info = None
    if info:
        if info["file"]["status"] != "public":
            sys.exit(f"Mozilla has not approved version {version} yet, try again later")
        final.write_bytes(get(info["file"]["url"], key, secret))
        if not same_code(final):
            final.unlink()
            sys.exit(f"The code changed: raise the version ({version}) in extension-firefox/manifest.json")
    else:
        env = dict(os.environ, WEB_EXT_API_KEY=key, WEB_EXT_API_SECRET=secret)
        subprocess.run([shutil.which("npx"), "--yes", "web-ext", "sign", "--channel=unlisted",
                        f"--source-dir={SOURCE}", f"--artifacts-dir={OUT}"], check=True, env=env)
        next(OUT.glob("*.xpi")).replace(final)
    print("Signed:", final, version)


if __name__ == "__main__":
    main()
