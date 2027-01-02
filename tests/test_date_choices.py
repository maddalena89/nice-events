"""The home page offers four dates and a calendar, and nothing under the search.

Maddalena, 2 Jan 2027: "the dates should be only today tomorrow weekend, any
date and the picker", and the "Try tango, bibliotheque or exposition" line goes.
"""
import re
from pathlib import Path

PAGE = (Path(__file__).parent.parent / "templates" / "index.html.jinja").read_text()


def test_phone_buttons():
    row = PAGE[PAGE.index('id="whenrow"'):PAGE.index('id="town-wrap"')]
    assert re.findall(r'data-w="([^"]*)"', row) == ["today", "tomorrow", "weekend", "", "pick"]


def test_desktop_menu_matches_the_buttons():
    menu = re.search(r'<select id="when">(.*?)</select>', PAGE, re.S).group(1)
    assert re.findall(r'<option value="([^"]*)"', menu) == ["today", "tomorrow", "weekend", "", "pick"]
    assert re.search(r'<option value="" selected>', menu)


def test_nothing_falls_back_to_a_choice_that_is_gone():
    # Setting a <select> to a value it does not have leaves it blank, silently.
    given = set(re.findall(r'\$\("when"\)\.value\s*=(?!=)\s*"([^"]*)"', PAGE))
    assert given <= {"today", "tomorrow", "weekend", "", "pick"}


def test_no_suggested_searches():
    assert 'id="qtip"' not in PAGE and "search_tips" not in PAGE
