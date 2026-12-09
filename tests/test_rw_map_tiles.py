"""The Restaurant Week map showed "API KEY REQUIRED" on every tile.

CARTO's free basemaps (a/b/c.basemaps.cartocdn.com) began stamping that on each
tile in 2026, so the dashboard's map was a grid of warnings. It now uses
OpenStreetMap's own tiles, like nyc-deals, nyc-eats and omakase. Three things
must agree or the map goes blank again: the tile URL in app.js, the page's CSP
img-src, and a Referer for OSM (this page sends none by default, and OSM's
tile policy asks for one).
"""
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
APP = (ROOT / "docs" / "app.js").read_text(encoding="utf-8")
HTML = (ROOT / "docs" / "restaurant-week.html").read_text(encoding="utf-8")


def img_src():
    csp = re.search(r'http-equiv="Content-Security-Policy" content="(.*?)"', HTML, re.S).group(1)
    return re.search(r"img-src([^;]*);", csp).group(1).split()


def test_no_carto_left():
    assert "cartocdn" not in APP and "cartocdn" not in HTML


def test_the_tile_host_is_allowed_by_the_csp():
    url = re.search(r"const TILE_URL = '([^']+)'", APP).group(1)
    host = re.match(r"https://[^/]+", url).group(0)
    assert "{s}" not in url, "a {s} subdomain would need every host in img-src"
    assert host in img_src()


def test_osm_gets_a_referer():
    assert "referrerPolicy: 'strict-origin-when-cross-origin'" in APP
