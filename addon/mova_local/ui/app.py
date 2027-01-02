"""The app page (what the ingress panel opens): the robots and their connection, for a phone, in German.

Driving the robots, the map and its editor are in the MOVA Cockpit integration (hubelbubel/ha-mova-vacuum-card), which
reads and edits through this add-on's HTTP routes; the page links there.

Plain HTML, CSS and vanilla JS modules with relative URLs only (ingress prefixes the path): "/" and "/app" are the page,
"/app/<file>" its files. Loading it only reads; every change is a button press.
- ui.js      the one fetch(), sheets, messages, icons, the add-on's refusals in German
- robots.js  the robots of this add-on, and moving here from another install
- frame.js   the edges of the screen inside Home Assistant
- main.js    the start
The page uses the routes of robots.Robots, migrate.Migrate, and the restart of the setup page. The older pages stay:
"/setup" (first setup) and "/map" (what the Cockpit does not have: shortcuts, cruise schedules, more do-not-disturb
periods, room walls, floors, mapping again).
"""
from pathlib import Path

_DIR = Path(__file__).parent / "app"
_CSP = "default-src 'self'; object-src 'none'; base-uri 'none'"  # the page has no inline script or style
_TYPES = {"html": "text/html", "css": "text/css", "js": "text/javascript"}
FILES = ("app.css", "ui.js", "robots.js", "frame.js", "main.js")


def _file(name):
    body = (_DIR / name).read_bytes()
    headers = {"Content-Type": f"{_TYPES[name.rsplit('.', 1)[1]]}; charset=utf-8", "Cache-Control": "no-store",
               "X-Content-Type-Options": "nosniff", "Content-Security-Policy": _CSP}

    async def handler(ctx, req, body_):
        return 200, body, headers
    return handler


class AppPage:
    name = "app_page"
    poll = ()
    commands = {}
    send_commands = {}

    def __init__(self):
        html = _file("index.html")
        self.routes = {("GET", "/"): (html, "ingress"), ("GET", "/app"): (html, "ingress"),
                       **{("GET", f"/app/{f}"): (_file(f), "ingress") for f in FILES}}

    def configs(self, ctx):
        return ()

    def states(self, ctx):
        return {}
