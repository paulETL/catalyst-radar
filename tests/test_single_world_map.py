from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]
FRONTEND = ROOT / "frontend"

def test_single_world_map_nav_entry():
    index = (FRONTEND / "index.html").read_text()
    menu = index.split('id="main-menu"')[1].split('</nav>')[0]
    footer_links = index.split('aria-label="Explore Catalyst Rader"')[1].split('</nav>')[0]
    assert menu.count('href="#/map"') == 1 and ">World map<" in menu
    assert ">Globe<" not in menu and 'data-nav="feed"' not in menu
    assert footer_links.count('href="#/map"') == 1 and ">World map<" in footer_links
    assert ">Briefing<" not in footer_links and ">Globe<" not in footer_links

def test_map_route_reuses_homepage_globe():
    app = (FRONTEND / "app.js").read_text()
    assert "async function viewMap" not in app
    assert 'if (page === "map") return viewFeed({focusMap: true});' in app
    assert app.count('class="globe-hero"') == 1
    assert 'id="world-map"' in app and 'getElementById("world-map")' in app
    # Continent See more sections render under the single homepage experience.
    assert "function continentSections(points)" in app
    assert app.count("continentSections(points)") >= 2
    assert 'section: "map_continent"' in app and "initial: 4" in app
