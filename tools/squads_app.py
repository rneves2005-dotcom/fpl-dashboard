#!/usr/bin/env python3
"""
Squads DB Editor — native macOS app wrapper.

Runs the existing stdlib http.server editor (squads_editor.py) and shows it
in a native WebKit window via pywebview, instead of a browser tab. This makes
the editor its own app in the Cmd+Tab switcher / Dock, so you can flip
browser <-> database with a single Cmd+Tab each way.

Launch:  double-click  ~/Desktop/Squads Editor.app
         (or: /usr/bin/python3 tools/squads_app.py)
Quit:    close the window (that also stops the local server it started).

Reuses squads_editor.H / PORT / DB — no duplicated server logic. If an editor
server is already listening on PORT (e.g. a terminal copy), this just opens a
window onto it instead of starting a second one.
"""
import os, sys, socket, threading

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

# In the bundled .app, __file__ lives inside the app, so the editor's repo-relative
# features (Publish to Live -> historical_scorers.json + git push) would point inside
# the bundle. Pin them to the real checkout. (Harmless when run as a plain script.)
os.environ.setdefault("SQUADS_REPO", os.path.expanduser("~/Code/fpl-dashboard"))

import squads_editor as ed  # noqa: E402  (import-time only defines H/PORT/DB; server starts under its own __main__)

URL = f"http://127.0.0.1:{ed.PORT}"


def _port_in_use(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.settimeout(0.3)
        return s.connect_ex(("127.0.0.1", port)) == 0


def _start_server():
    """Start the editor's HTTP server on a daemon thread (no browser popup)."""
    srv = ed.make_server()   # also takes the start-up backup
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv


class Api:
    """Called from the editor page: opens the local Squads page in its own window."""
    def __init__(self):
        self._win = None          # leading underscore keeps pywebview from exposing it

    def open_squads(self):
        import webview
        if self._win is not None:
            self._win.restore()
            self._win.show()
            return
        self._win = webview.create_window(
            "🏟 Local Squads", URL + "/squads", width=1280, height=860, min_size=(900, 560))
        self._win.events.closed += self._gone

    def _gone(self):
        self._win = None

    def close_squads(self):
        if self._win is not None:
            self._win.destroy()


def _set_app_name(name: str = "Squads Editor"):
    """Make the app show as `name` (not 'Python') in the menu bar / Cmd+Tab."""
    try:
        from Foundation import NSBundle
        bundle = NSBundle.mainBundle()
        info = bundle.localizedInfoDictionary() or bundle.infoDictionary()
        if info is not None:
            info["CFBundleName"] = name
            info["CFBundleDisplayName"] = name
    except Exception:
        pass


def main():
    import webview  # imported here so a missing dep fails loudly, not at module load

    _set_app_name()

    if not os.path.exists(ed.DB):
        html = (
            "<body style='font:15px -apple-system;background:#0e1117;color:#e6edf3;"
            "padding:40px'><h2>squads.db not found</h2><p>Expected at:</p>"
            f"<pre style='color:#f5c518'>{ed.DB}</pre>"
            "<p>Is OneDrive still syncing? Open OneDrive, let it finish, then relaunch.</p></body>"
        )
        webview.create_window("Squads DB Editor", html=html, width=720, height=360)
        webview.start()
        return

    if not _port_in_use(ed.PORT):
        try:
            _start_server()
        except OSError:
            pass  # lost a start race; fall through and just open the window

    api = Api()
    win = webview.create_window(
        "⚽ Squads DB Editor",
        URL,
        js_api=api,
        width=1280,
        height=860,
        min_size=(960, 600),
    )
    win.events.closed += api.close_squads   # closing the editor still quits the whole app
    webview.start(private_mode=False)       # so Local Squads remembers your clubs and filters


if __name__ == "__main__":
    main()
