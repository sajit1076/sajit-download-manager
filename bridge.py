"""Local bridge: lets the browser extension hand links to the app (127.0.0.1 only)."""
import json, socketserver, threading, urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import engine, media

PORT = 47821


class Server(ThreadingHTTPServer):
    def server_bind(self):
        """Without the name lookup of HTTPServer: a Mac asks for "local network" access because of it."""
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def show_running():
    """Ask an already running SDM to show its window. False if none is running."""
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"http://127.0.0.1:{PORT}/", data=b'{"action": "show"}', timeout=2) as r:
            return json.load(r).get("ok") is True
    except (OSError, ValueError):
        return False


def start(inbox, handler=None, show=None):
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
            if not self.headers.get("Origin", "").startswith(("chrome-extension://", "moz-extension://")):
                return self.send_error(403)
            try:
                length = int(self.headers.get("Content-Length", 0))
                data = json.loads(self.rfile.read(min(length, 20000)))
                url = str(data["url"])
                if not url.startswith(("http://", "https://")):
                    raise ValueError
                size = int(data.get("size") or 0)
            except (ValueError, KeyError, TypeError):
                return self.send_error(400)
            if data.get("action") == "formats":  # quality list for the video button
                try:
                    title, choices = media.lookup(url)
                    return self.answer({"ok": True, "choices": [
                        {"id": c["id"], "label": c["label"]} for c in choices]})
                except Exception as e:
                    return self.answer({"ok": False, "error": str(e)[:200]})
            reply, answered = {"ok": False}, threading.Event()
            usable = True
            if data.get("direct") and size > 0:
                try:  # a login-only link gives a different size: leave it to the browser
                    usable = engine.probe(url)[1] == size
                except Exception:
                    usable = False
            if usable:
                inbox.put(({"url": url, "direct": bool(data.get("direct")),
                            "choice": str(data.get("choice") or "")}, answered, reply))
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
