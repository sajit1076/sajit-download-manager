"""Tray icon next to the clock, so SDM can keep running with its window closed."""
from tools import APP, MAC


def start(ui_queue, show, quit_app):
    """Return the icon, or None if it cannot be created (then the window only minimizes)."""
    if MAC:  # SDM stays in the Dock instead
        return None
    try:
        import pystray
        from PIL import Image
        menu = pystray.Menu(
            pystray.MenuItem("Open SDM", lambda: ui_queue.put(show), default=True),
            pystray.MenuItem("Exit", lambda: ui_queue.put(quit_app)))
        icon = pystray.Icon("SDM", Image.open(APP / "logo.png"), "Sajit Download Manager", menu)
        icon.run_detached()
        return icon
    except Exception:
        return None
