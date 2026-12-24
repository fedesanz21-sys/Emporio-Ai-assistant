"""The Silver theme and the new look: picked by voice, known everywhere, and the UI files exist."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from emporio import brain, core, focus, free_brain, quick

UI = Path(core.__file__).parent / "ui"


def test_silver_is_a_theme_everywhere():
    assert "silver" in core.THEMES and "silver" in focus.THEMES
    assert "silver" in free_brain._EN_THEME and "silver" in free_brain._ES_THEME
    assert "silver" in brain.system_prompt()


@pytest.mark.parametrize("said", [
    "Emporio, silver mode",
    "Emporio switch to silver theme",
    "Emporio, pon el modo plata",
    "Emporio, cambia al tema plateado",
])
def test_silver_by_voice(said):
    found = quick.match(said)
    assert found and found.tool == "set_theme" and found.args == {"theme": "silver"}


def test_ui_knows_silver_and_loads_the_3d_orb():
    html = (UI / "index.html").read_text(encoding="utf-8")
    assert 'data-theme-opt="silver"' in html and '<canvas id="silver"' in html
    assert '/ui/silver.js' in html and 'type="module" src="/ui/orb3d.js"' in html
    assert "family=Gloock" in html
    assert '"silver"' in (UI / "app.js").read_text(encoding="utf-8")
    for f in ("orb3d.js", "silver.js", "vendor/three.module.min.js", "vendor/RoomEnvironment.js"):
        assert (UI / f).is_file(), f


def test_type_is_one_solid_color():
    css = (UI / "styles.css").read_text(encoding="utf-8")
    tail = css[css.index("Type: Gloock"):]
    assert '--serif: "Gloock"' in tail and "-webkit-text-fill-color: currentColor" in tail


def test_droplets_layout_has_every_place_and_file():
    html = (UI / "index.html").read_text(encoding="utf-8")
    for node in ("mailCard", "hwCard", "weather", "chatCard", "messages", "composer", "muteBtn", "stopBtn", "themeBtn"):
        assert f'id="{node}"' in html, node
    assert '/ui/layout.css' in html and '/ui/drops.js' in html
    for f in ("layout.css", "drops.js", "metal.js"):
        assert (UI / f).is_file(), f
    # Everything the script looks up by id is on the page.
    ids = set(re.findall(r'\$\("(\w+)"\)', (UI / "app.js").read_text(encoding="utf-8")))
    assert ids and all(f'id="{i}"' in html for i in ids), [i for i in ids if f'id="{i}"' not in html]
