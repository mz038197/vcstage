"""A disabled button on a large area (.panel) still looks like a button, in each style and on the example page of the template."""

import re

import pytest

import test_styles_1_to_3 as first
import test_styles_4_to_6 as last
from shell import look

STYLES = {name: styles for styles in (first, last) for name in styles.STYLES}
EDGE = 1.2   # the fill, the border or the ring against the panel. Below this the button is only a sign, such as 「−」


def edges(body):
    """The colours that show where a button ends."""
    ring = re.fullmatch(r"inset 0 0 0 \d+px (.+)", body.get("box-shadow", ""))
    return [value for value in (body.get("background"), body.get("border-color"), ring and ring[1]) if value]


def clearest(body, panel, now):
    return max(first.contrast(first.colour(value, now), first.colour(panel, now)) for value in edges(body))


@pytest.mark.parametrize("mode", look.SETS)
@pytest.mark.parametrize("name", STYLES)
def test_you_can_see_a_disabled_button_on_a_panel_in_each_style(name, mode):
    now = look.ORIGINAL[mode] | look.from_student(STYLES[name].settings_of(name).get(mode, {}))
    body, panel = {}, None
    for selector, one in STYLES[name].rules(name):
        parts = selector.split(",")
        if {"button:disabled", ".panel button:disabled"} & set(parts):
            body |= one
        if ".panel" in parts and "background" in one:
            panel = one["background"]
    assert clearest(body, panel, now) >= EDGE
    assert body["cursor"] == "default"   # and it does not look like one that you can press


@pytest.mark.parametrize("mode", look.SETS)
def test_you_can_see_each_disabled_button_on_the_example_page(mode):
    page = first.text_of(first.REPO / "stage" / "agent-example.html")
    found = dict(re.findall(r"^\s*([#.][\w -]+:disabled)\{([^{}]*)\}", page, re.MULTILINE))
    assert set(found) == {".amount button:disabled", "#ask:disabled"}
    for selector, text in found.items():
        body = dict(one.split(":", 1) for one in text.split(";"))
        assert clearest(body, "var(--page-panel)", look.ORIGINAL[mode]) >= EDGE, selector
