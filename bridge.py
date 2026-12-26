"""Local bridge: lets the browser extension hand links to the app (127.0.0.1 only)."""
import json, os, socket, socketserver, threading, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import engine, media

PORT = int(os.environ.get("SDM_PORT", 47821))  # another one only for tests


class Server(ThreadingHTTPServer):
    def server_bind(self):
        """Without the name lookup of HTTPServer: a Mac asks for "local network" access because of it."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def running():
    """Is SDM there? Says nothing to it."""
    try:
        socket.create_connection(("127.0.0.1", PORT), timeout=1).close()
        return True
    except OSError:
        return False


def text(value, longest):
    """One line of text from the browser."""
    return "".join(c for c in str(value or "") if c.isprintable())[:longest]


def clean_auth(data):
    """The page of the link, the browser's name and its cookies. Kept in memory only."""
    data = data if isinstance(data, dict) else {}
    cookies = []
    for c in (data.get("cookies") or [])[:300]:
        name, value, domain = str(c.get("name", "")), str(c.get("value", "")), text(c.get("domain"), 255)
        if not domain or any(ch in name + value for ch in "\r\n\t\0;"):
            continue
        expires = c.get("expires")
        cookies.append({"name": name, "value": value, "domain": domain, "path": text(c.get("path"), 1000) or "/",
                        "secure": bool(c.get("secure")), "hostOnly": bool(c.get("hostOnly")),
                        "expires": int(expires) if expires else None})
    return {"referer": text(data.get("referer"), 2000), "agent": text(data.get("agent"), 400), "cookies": cookies}


def is_link(url):
    return isinstance(url, str) and url.startswith(("http://", "https://")) and url.isprintable() and " " not in url


def show_running():
    """Ask an already running SDM to show its window. False if none is running."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{PORT}/", data=b'{"action": "show"}', timeout=2) as r:
            return json.load(r).get("ok") is True
    except (OSError, ValueError):
        return False


def start(inbox, handler=None, show=None, seen=None, version=""):
    """Put (request, answered event, reply) on inbox; the app sets reply['ok']."""
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_POST(self):
            # Browsers always send Origin on POST, so no Origin means a local program.
            if show and not self.headers.get("Origin"):
                if self.rfile.read(min(int(self.headers.get("Content-Length", 0)), 100)) != b'{"action": "show"}':
                    return self.send_error(403)
                inbox.put(show)
                return self.answer({"ok": True})
            # Web pages cannot fake Origin, so only browser extensions get through.
            origin = self.headers.get("Origin", "")
            if not origin.startswith(("chrome-extension://", "moz-extension://")):
                return self.send_error(403)
            if seen and origin.startswith("chrome-extension://"):
                inbox.put(lambda: seen(origin.split("/")[2]))
            try:
                length = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(min(length, 1000000)))
                action = data.get("action")
                if action == "hello":
                    return self.answer({"ok": True, "version": version})
                auth = clean_auth(data.get("auth"))
                if action == "links":
                    links = [u for u in data["links"][:1000] if is_link(u)]
                    if links:
                        inbox.put(({"links": links, "auth": auth}, threading.Event(), {}))
                    return self.answer({"ok": bool(links)})
                url = data["url"]
                if not is_link(url):
                    raise ValueError
                size = int(data.get("size") or 0)
                stream = bool(data.get("stream"))
            except (ValueError, KeyError, TypeError, AttributeError):
                return self.send_error(400)
            if action == "formats":  # quality list for the video button
                try:
                    title, choices = media.lookup(url, auth, stream)
                    best = media.best(choices)
                    return self.answer({"ok": True, "best": best["id"], "bestLabel": best["short"], "choices": [
                        {"id": c["id"], "label": c["label"]} for c in choices]})
                except Exception as e:
                    return self.answer({"ok": False, "error": str(e)[:200]})
            reply, answered = {"ok": False}, threading.Event()
            usable = True
            if data.get("direct") and size > 0:
                try:  # a login-only link gives a different size: leave it to the browser
                    usable = engine.probe(url, engine.browser_headers(auth),
                                          engine.cookie_jar(auth["cookies"]))[1] == size
                except Exception:
                    usable = False
            if usable:
                inbox.put(({"url": url, "direct": bool(data.get("direct")),
                            "choice": str(data.get("choice") or ""), "auth": auth, "stream": stream,
                            "quick": bool(data.get("quick")), "size": size,
                            "title": text(data.get("title"), 150)}, answered, reply))
                answered.wait(60)
            self.answer(reply)

        def answer(self, reply):
            body = json.dumps(reply).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    server = Server(("127.0.0.1", PORT), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    return server
