"""The app page (what the ingress panel opens): the map editor and the robot list for a phone, in German.

Plain HTML, CSS and vanilla JS modules with relative URLs only (ingress prefixes the path): "/" and "/app" are the page,
"/app/<file>" its files. Loading it only reads; every change is a button press.
- core.js    pure functions: outlines of the rooms, the view, the editable items and the request bodies (tests run it)
- ui.js      the one fetch() (it adds robot=), sheets, messages, icons
- editor.js  the map: view, items, rooms, saved maps
- robots.js  the robots of this add-on, and moving here from another install
- main.js    the tabs
The page uses the routes of ui.map.MapPage, mapedit.MapEdit, rooms.Rooms, gallery.Gallery (path and history),
robots.Robots, migrate.Migrate, and the restart of the setup page. The older pages stay: "/setup" (first setup) and
"/map" (shortcuts, cruise schedules, do not disturb, room walls, temporary map).
"""
from pathlib import Path

_DIR = Path(__file__).parent / "app"
_CSP = "default-src 'self'; object-src 'none'; base-uri 'none'"  # the page has no inline script or style
_TYPES = {"html": "text/html", "css": "text/css", "js": "text/javascript"}
FILES = ("app.css", "core.js", "ui.js", "editor.js", "robots.js", "frame.js", "main.js")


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
