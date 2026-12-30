import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"


def _read(name):
    return (FRONTEND / name).read_text()


def _luminance(hex_color):
    rgb = [int(hex_color[i:i + 2], 16) / 255 for i in (1, 3, 5)]
    rgb = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * rgb[0] + 0.7152 * rgb[1] + 0.0722 * rgb[2]


def _contrast(a, b):
    la, lb = _luminance(a), _luminance(b)
    hi, lo = max(la, lb), min(la, lb)
    return (hi + 0.05) / (lo + 0.05)


def test_toggle_in_header_beside_menu_accessible():
    index = _read("index.html")
    assert 'id="theme-toggle"' in index
    assert 'aria-pressed="true"' in index
    assert 'aria-label="Switch to light mode"' in index
    assert "icon-sun" in index and "icon-moon" in index
    assert 'class="theme-toggle-label"' in index
    # Toggle sits immediately after the menu wrap, before header status.
    assert index.index('id="main-menu"') < index.index('id="theme-toggle"')
    assert index.index('id="theme-toggle"') < index.index('class="header-status"')
    assert "<button" in index[index.index('id="theme-toggle"') - 60:
                               index.index('id="theme-toggle"')]


def test_no_flash_script_before_stylesheet_and_persistence():
    index = _read("index.html")
    assert index.index("catalyst-radar-theme") < index.index('rel="stylesheet"')
    assert "prefers-color-scheme: light" in index
    assert "localStorage.getItem" in index
    app = _read("app.js")
    assert 'const KEY="catalyst-radar-theme"' in app
    assert "localStorage.setItem(KEY, theme)" in app
    assert 'button.setAttribute("aria-pressed"' in app
    assert "catalyst-theme-change" in app
    assert 'matchMedia("(prefers-color-scheme: light)")' in app


def test_light_theme_variables_and_coverage():
    css = _read("styles.css")
    assert ":root{color-scheme:dark}" in css
    light = css[css.index(':root[data-theme="light"]{'):]
    for token in ("color-scheme:light", "--void:#f4f7fb", "--panel:#ffffff",
                  "--text:#0b2239", "--cyan:#0369a1", "--gold:#92400e"):
        assert token in light, token
    for selector in (".site-header", ".main-nav", ".globe-hero", ".globe-panel",
                     ".globe-tooltip", ".globe-hud", ".search-desk", ".lead",
                     ".rail", ".story", ".site-footer", ".footer-form input",
                     ".report-image-fallback", ".button-primary",
                     ".heat-watch", "canvas:focus-visible"):
        assert f':root[data-theme="light"] {selector}' in css or \
            f':root[data-theme="light"]' in css and selector in light, selector
    # Icon swap + mobile icon-only toggle.
    assert ':root[data-theme="light"] .theme-toggle .icon-sun{display:none}' in css
    assert ".theme-toggle-label{display:none}" in css


def test_light_text_contrast_aa():
    # Body/secondary/muted/accent text on light page and panel backgrounds.
    for fg in ("#0b2239", "#274b66", "#47657e", "#0369a1", "#92400e",
               "#047857", "#b45309", "#b91c1c"):
        for bg in ("#f4f7fb", "#ffffff", "#eef4fa"):
            assert _contrast(fg, bg) >= 4.5, (fg, bg, _contrast(fg, bg))
    # White text on light-mode primary buttons.
    assert _contrast("#ffffff", "#0369a1") >= 4.5


def test_globe_palette_adapts_to_theme():
    globe = _read("globe.js")
    for token in ("isLightTheme", "palette(light)", "catalyst-theme-change",
                  'light ? "source-over" : "lighter"',
                  "heatColor(point, light ? 0.38", "pal.calloutBg", "pal.labelBg",
                  "pal.nigeria", "pal.ocean"):
        assert token in globe, token
    script = """
const g = require(process.argv[1]);
const assert = require('assert');
const light = g.palette(true), dark = g.palette(false);
assert.notStrictEqual(light.bgEdge, dark.bgEdge);
assert.notStrictEqual(light.land, dark.land);
assert.strictEqual(g.heatColor({heat:9}, 1, true), 'rgba(185,28,28,1)');
assert.strictEqual(g.heatColor({heat:9}, 1, false), 'rgba(255,72,48,1)');
assert.strictEqual(g.heatColor({heat:1}, 1, true), 'rgba(3,105,161,1)');
console.log('globe theme ok');
"""
    result = subprocess.run(["node", "-e", script, str(FRONTEND / "globe.js")],
                            capture_output=True, text=True, timeout=30)
    assert result.returncode == 0, result.stderr
    assert "globe theme ok" in result.stdout
