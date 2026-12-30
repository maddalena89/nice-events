"""A folder in static/ is a page with its own address.

/sitehistory/ is the first: one finished HTML file, made outside this
repository from its own commit history and copied in whole. The build used to
copy only the files directly inside static/, so a folder was silently left out
and its address would have been a 404.
"""
from pathlib import Path

STATIC = Path(__file__).resolve().parent.parent / "static"


def _build(tmp_path):
    from niceevents import db
    from niceevents.site import build
    out = tmp_path / "dist"
    with db.connect(tmp_path / "t.db") as conn:
        build(conn, out_dir=str(out))
    return out


def test_static_folders_are_copied_whole(tmp_path):
    out = _build(tmp_path)
    folders = [f for f in STATIC.iterdir() if f.is_dir()]
    assert folders, "static/ has no folder left to check"
    for folder in folders:
        for src in folder.rglob("*"):
            if src.is_file():
                built = out / src.relative_to(STATIC)
                assert built.is_file(), f"not copied to the site: {src.relative_to(STATIC)}"
                assert built.read_bytes() == src.read_bytes()


def test_site_history_is_a_page_and_names_nobody(tmp_path):
    """The history page is public. The site is published anonymously (see
    privacy.html), so the notes on it must not name the person who runs it."""
    html = (_build(tmp_path) / "sitehistory" / "index.html").read_text(encoding="utf-8")
    assert html.lstrip().lower().startswith("<!doctype html>")
    assert "</html>" in html
    assert 'name="robots" content="noindex"' in html
    notes = html.split('"commits":', 1)[1]
    for line in notes.split('"r":0')[1:]:
        assert "maddalena" not in line.split('"r":1')[0].lower()


def test_site_history_stays_out_of_the_sitemap(tmp_path):
    sitemap = (_build(tmp_path) / "sitemap.xml").read_text(encoding="utf-8")
    assert "sitehistory" not in sitemap


def test_not_found_page_never_sends_an_address_to_itself():
    """whatsonnice.com/sitehistory/ was opened before its page had been built.
    404.html read the last path segment as the slug; an address ending in a
    slash has none, so it redirected to the same missing address and the page
    reloaded 179 times in five seconds. The slash is dropped first now, and a
    redirect to the address already showing goes to the home page instead."""
    script = (STATIC / "404.html").read_text(encoding="utf-8")
    assert 'location.pathname.replace(/\\/+$/, "")' in script
    assert "target === location.pathname + location.search + location.hash" in script
    assert ': dir;' not in script
