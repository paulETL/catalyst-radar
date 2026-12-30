from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
HTML = (ROOT / "frontend/index.html").read_text()
CSS = (ROOT / "frontend/styles.css").read_text()
JS = (ROOT / "frontend/app.js").read_text()

def test_switcher_markup():
    assert 'id="switcher-button"' in HTML
    assert 'aria-expanded="false"' in HTML and 'aria-controls="switcher-menu"' in HTML
    assert 'id="switcher-menu"' in HTML and "hidden" in HTML
    assert HTML.count('class="switcher-row"') == 3
    assert 'class="switcher-row soon" aria-disabled="true"' in HTML
    assert 'aria-current="page"' in HTML and "Current" in HTML
    assert 'class="switcher-name"' in HTML and 'class="switcher-desc"' in HTML
    assert "styles.css?v=switcher-" in HTML and "app.js?v=switcher-" in HTML

def test_switcher_overlay_css():
    assert ".site-header{height:68px;max-height:68px" in CSS
    assert "#switcher-button{display:inline-flex" in CSS and "white-space:nowrap" in CSS
    assert "#switcher-menu{position:absolute" in CSS
    assert "#switcher-menu[hidden]{display:none!important}" in CSS
    assert "#switcher-menu .switcher-row{display:grid" in CSS
    assert "background:var(--panel)" in CSS
    assert "@media(max-width:640px)" in CSS
    assert "#switcher-menu{position:fixed;top:76px;left:1rem;right:1rem" in CSS
    assert "overflow-x:hidden" in CSS

def test_switcher_close_behaviour():
    assert 'aria-expanded' in JS
    assert 'closest("a")' in JS
    assert 'closest(".switcher")' in JS
    assert '"Escape"' in JS
