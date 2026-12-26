"""Lets the browser start SDM by itself (native messaging).

The browser runs SDM with its own arguments and sends one message. SDM then starts the real
program in the background and answers. The files go only to browsers of this user.
"""
import hashlib, json, os, re, struct, subprocess, sys, time
from pathlib import Path
import bridge
from tools import APP, DATA, MAC

NAME = "io.github.sajit1076.sdm"
FIREFOX_ID = "sdm@sajithasan"
WINDOWS_KEYS = (r"Software\Google\Chrome", r"Software\Microsoft\Edge", r"Software\Chromium",
                r"Software\BraveSoftware\Brave-Browser")
MAC_FOLDERS = ("Google/Chrome", "Microsoft Edge", "Chromium", "BraveSoftware/Brave-Browser", "Vivaldi")


def called(args):
    """Did a browser start us? Chrome passes the extension's address, Firefox its ID."""
    return any(a.startswith("chrome-extension://") or a == FIREFOX_ID for a in args[1:])


def folder_id(folder):
    """The ID Chrome gives to an extension that was loaded from this folder."""
    path = str(folder)
    if os.name == "nt":
        path = path[:1].upper() + path[1:]
    digest = hashlib.sha256(path.encode("utf-16-le" if os.name == "nt" else "utf-8")).hexdigest()[:32]
    return "".join(chr(ord("a") + int(c, 16)) for c in digest)


def valid_id(text):
    return bool(re.fullmatch(r"[a-p]{32}", text))


def register(ids, program=None):
    """Tell the browsers where SDM is. Only the installed program can be started this way."""
    if program is None and not getattr(sys, "frozen", False):
        return
    default = Path.home() / "Documents" / "SDM Browser Extension" if MAC else APP / "extension"
    ids = sorted({folder_id(default), *filter(valid_id, ids)})
    base = {"name": NAME, "description": "Sajit Download Manager", "type": "stdio",
            "path": str(program or sys.executable)}
    chrome = json.dumps(dict(base, allowed_origins=[f"chrome-extension://{i}/" for i in ids]))
    firefox = json.dumps(dict(base, allowed_extensions=[FIREFOX_ID]))
    if MAC:
        support = Path.home() / "Library" / "Application Support"
        for name in MAC_FOLDERS:
            if (support / name).is_dir():
                write(support / name / "NativeMessagingHosts" / f"{NAME}.json", chrome)
        if (support / "Firefox").is_dir():
            write(support / "Mozilla" / "NativeMessagingHosts" / f"{NAME}.json", firefox)
    elif os.name == "nt":
        import winreg
        files = {"chrome": DATA / "browser-host.json", "firefox": DATA / "browser-host-firefox.json"}
        write(files["chrome"], chrome)
        write(files["firefox"], firefox)
        for key in (*WINDOWS_KEYS, r"Software\Mozilla"):
            target = files["firefox" if key.endswith("Mozilla") else "chrome"]
            winreg.SetValue(winreg.HKEY_CURRENT_USER, rf"{key}\NativeMessagingHosts\{NAME}",
                            winreg.REG_SZ, str(target))


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists() or path.read_text(encoding="utf-8") != text:
        path.write_text(text, encoding="utf-8")


def start_sdm():
    if bridge.running():
        return True
    env = {k: v for k, v in os.environ.items() if not k.startswith("_PYI")}
    env["PYINSTALLER_RESET_ENVIRONMENT"] = "1"
    options = dict(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, env=env)
    command = [sys.executable, "--minimized"]
    if os.name == "nt":  # the browser may stop everything it started, SDM should live on
        breakaway, detached = 0x01000000, 0x00000008
        try:
            subprocess.Popen(command, creationflags=breakaway | detached, **options)
        except OSError:
            subprocess.Popen(command, creationflags=detached, **options)
    else:
        subprocess.Popen(command, start_new_session=True, **options)
    end = time.monotonic() + 25
    while time.monotonic() < end:
        if bridge.running():
            return True
        time.sleep(0.2)
    return False


def read_exactly(fd, count):
    data = b""
    while len(data) < count:
        chunk = os.read(fd, count - len(data))
        if not chunk:
            return b""
        data += chunk
    return data


def run():
    """Answer the browser's message. A windowed program has no sys.stdin, so use the pipes."""
    if os.name == "nt":
        import ctypes, msvcrt
        get = ctypes.windll.kernel32.GetStdHandle
        get.restype = ctypes.c_void_p
        inbox = msvcrt.open_osfhandle(get(ctypes.c_ulong(-10)), os.O_RDONLY | os.O_BINARY)
        outbox = msvcrt.open_osfhandle(get(ctypes.c_ulong(-11)), os.O_BINARY)
    else:
        inbox, outbox = 0, 1
    head = read_exactly(inbox, 4)
    if len(head) < 4:
        return 1
    size = struct.unpack("=I", head)[0]
    if size > 65536:
        return 1
    try:
        wanted = json.loads(read_exactly(inbox, size)).get("action") == "start"
    except (ValueError, AttributeError):
        wanted = False
    body = json.dumps({"ok": wanted and start_sdm()}).encode()
    os.write(outbox, struct.pack("=I", len(body)) + body)
    return 0
