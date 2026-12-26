"""Does the installed SDM start when a browser asks for it, and is it registered with the browsers?

python tests/start_by_browser.py <installed SDM program>. SDM must have been started once before.
"""
import json, os, socket, struct, subprocess, sys, time
from pathlib import Path

program = Path(sys.argv[1])
NAME = "io.github.sajit1076.sdm"


def running():
    try:
        socket.create_connection(("127.0.0.1", 47821), timeout=1).close()
        return True
    except OSError:
        return False


def stop():
    command = ["taskkill", "/F", "/IM", "SDM.exe"] if os.name == "nt" else ["pkill", "-x", "SDM"]
    subprocess.run(command, capture_output=True)
    time.sleep(2)


if os.name == "nt":
    import winreg
    files = [Path(winreg.QueryValue(winreg.HKEY_CURRENT_USER, rf"Software\{key}\NativeMessagingHosts\{NAME}"))
             for key in (r"Google\Chrome", r"Microsoft\Edge", "Mozilla")]
else:
    support = Path.home() / "Library/Application Support"
    (support / "Google/Chrome").mkdir(parents=True, exist_ok=True)  # as if Chrome had been used
    stop()
    subprocess.run(["open", "/Applications/SDM.app"], check=True)
    time.sleep(8)
    files = [support / f"Google/Chrome/NativeMessagingHosts/{NAME}.json"]
for file in files:
    data = json.loads(file.read_text(encoding="utf-8"))
    assert Path(data["path"]).samefile(program), data
    assert data.get("allowed_origins") or data.get("allowed_extensions"), data
print("ok registered:", len(files))

stop()
assert not running(), "SDM should be closed now"
message = json.dumps({"action": "start"}).encode()
command = [str(program), "chrome-extension://abcdefghijklmnopabcdefghijklmnop/"]
if os.name == "nt":  # the way Chrome does it
    command = f'cmd /d /s /c ""{command[0]}" {command[1]} --parent-window=0"'
started = time.monotonic()
process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE)
process.stdin.write(struct.pack("=I", len(message)) + message)
process.stdin.flush()
size = struct.unpack("=I", process.stdout.read(4))[0]
answer = json.loads(process.stdout.read(size))
assert answer == {"ok": True}, answer
process.stdin.close()
process.wait(20)
time.sleep(2)
assert running(), "SDM must go on after the browser's helper has ended"
print(f"ok a browser started SDM in {time.monotonic() - started - 2:.1f} s")
stop()
