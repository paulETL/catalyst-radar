import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def test_zoom_math_reaches_community_and_respects_precision():
    script = """
const g = require(process.argv[1]);
const assert = require('assert');
assert(g.MAX_ZOOM >= 300, 'zoom must reach community scale');
assert.strictEqual(g.levelForZoom(1), 'Globe');
assert.strictEqual(g.levelForZoom(5), 'Country');
assert.strictEqual(g.levelForZoom(20), 'State / region');
assert.strictEqual(g.levelForZoom(80), 'City');
assert.strictEqual(g.levelForZoom(300), 'Community');
assert(g.zoomForPrecision('reported coordinates') > g.zoomForPrecision('named place'));
assert(g.zoomForPrecision('named place') > g.zoomForPrecision('country'));
assert(g.zoomForPrecision('country') < 9, 'country-only must not fake town precision');
assert(g.precisionText({location_precision:'country'}).includes('Country'));
console.log('zoom helpers ok');
"""
    result = subprocess.run(
        ["node", "-e", script, str(FRONTEND / "globe.js")],
        capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "zoom helpers ok" in result.stdout


def test_deep_map_asset_has_nigeria_states_and_world_places():
    text = (FRONTEND / "deep-map-data.js").read_text()
    payload = json.loads(text[text.index("=") + 1:].rstrip().rstrip(";"))
    countries = payload["countries"]
    admin = payload["admin1"]
    places = payload["places"]
    assert len(admin) > 4000
    nigeria = [f for f in admin if countries[f[1]] == "Nigeria"]
    assert len(nigeria) == 37  # 36 states + FCT
    names = {f[0] for f in nigeria}
    assert {"Lagos", "Kaduna State", "Benue State", "Federal Capital Territory"} <= names
    assert len(places) > 7000
    assert any(p[0] == "Lagos" and countries[p[1]] == "Nigeria" for p in places)
    # Lazy asset: present on disk, absent from first-paint HTML.
    assert len(text) < 2_900_000
    index = (FRONTEND / "index.html").read_text()
    assert "deep-map-data.js" not in index
    globe = (FRONTEND / "globe.js").read_text()
    assert 'script.src = "deep-map-data.js"' in globe
    assert "loadDeep" in globe and "focusPoint" in globe


def test_logo_and_brand_lockup():
    logo = (FRONTEND / "logo.svg").read_text()
    assert "<svg" in logo and "eagle" in logo.lower()
    assert "radar" in logo.lower() and "satellite" in logo.lower()
    assert (FRONTEND / "favicon.svg").exists()
    index = (FRONTEND / "index.html").read_text()
    assert 'rel="icon" href="favicon.svg"' in index
    assert 'class="brand-logo" src="logo.svg"' in index
    assert "The watchdog globe" in index
    assert 'property="og:image" content="logo.svg"' in index
    app = (FRONTEND / "app.js").read_text()
    assert "loading-logo" in app and "hero-brand" in app


def test_header_menu_is_accessible_dropdown():
    index = (FRONTEND / "index.html").read_text()
    assert 'id="menu-button"' in index
    assert 'aria-expanded="false"' in index
    assert 'aria-controls="main-menu"' in index
    assert 'id="main-menu"' in index and "hidden" in index
    for label in ("Globe", "Nigeria exposure", "World map", "Watchlists",
                  "How we judge", "Data health"):
        assert label in index
    app = (FRONTEND / "app.js").read_text()
    for token in ("aria-expanded", "Escape", "ArrowDown", "closest(\".menu-wrap\")"):
        assert token in app
    styles = (FRONTEND / "styles.css").read_text()
    assert ".main-nav{position:absolute" in styles
    assert "overflow-x:hidden" in styles
