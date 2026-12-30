"""Cheap structural checks on the page's JavaScript.

There is no JS runtime in this project's test environment, so these are not a
substitute for driving the page. They catch one specific class of mistake that
is invisible until the page is open and then breaks ALL of it: a second
top-level declaration of a name that already exists. `const SPLIT = ...` was
added beside the search while a `var SPLIT` for the tablet media query already
existed 1,500 lines below; the whole script failed to parse, every control went
dead, and the build said nothing.
"""
import re
from pathlib import Path

TEMPLATE = Path(__file__).resolve().parents[1] / "templates" / "index.html.jinja"


def _script() -> str:
    """The page's main inline script, as the template writes it."""
    src = TEMPLATE.read_text(encoding="utf-8")
    start = src.index("const EVENTS")
    return src[start:src.index("</script>", start)]


def test_no_name_is_declared_twice_at_the_top_level():
    # Top level only: an indented declaration is inside a function and shadows
    # deliberately, which is fine.
    decls: dict[str, int] = {}
    for m in re.finditer(r"^(?:const|let|var)\s+([A-Za-z_$][\w$]*)", _script(), re.M):
        decls[m.group(1)] = decls.get(m.group(1), 0) + 1
    twice = sorted(n for n, c in decls.items() if c > 1)
    # `var` may legally repeat; flag it anyway, because the two uses are then
    # one variable and almost certainly not what was meant.
    assert not twice, f"declared more than once at the top level: {twice}"
