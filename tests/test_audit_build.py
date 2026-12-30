"""The four audit changes, seen from the outside: what reaches the feed and
the page after a real build. The unit tests beside this one check each rule;
this checks they are actually wired in, which is the part that silently rots.
"""
import json
from datetime import date, timedelta

from niceevents import db
from niceevents.models import Event
from niceevents.site import build

SOON = date.today() + timedelta(days=3)


def _build(tmp_path, events):
    out = tmp_path / "dist"
    with db.connect(tmp_path / "t.db") as conn:
        db.upsert(conn, events)
        build(conn, out_dir=str(out))
    feed = json.loads((out / "events.json").read_text(encoding="utf-8"))
    rows = feed["events"] if isinstance(feed, dict) else feed
    return out, {e["title"]: e for e in rows}


def _ev(title, **kw):
    base = dict(title=title, start=SOON, town="Nice", source="nice_fr", category="atelier",
                time="15:00", url="https://example.org/" + title.replace(" ", "-"))
    base.update(kw)
    return Event(**base)


def test_the_feed_carries_one_venue_name_an_address_a_price_and_who_it_is_for(tmp_path):
    out, by = _build(tmp_path, [
        _ev("Atelier des couleurs", venue="Musée Matisse 164 avenue des Arènes de Cimiez",
            note="Un atelier à partager en famille. À partir de 6 ans.", price="de 5 à 8 euros"),
        _ev("Visite des collections", venue="MUSÉE MATISSE", category="visite", time="11:00",
            note="Visite guidée en anglais."),
        _ev("Initiation au tango", venue="Maison de la Danse", category="danse", time="19:00",
            note="Débutants bienvenus.", price="12€"),
    ])
    a, b, c = by["Atelier des couleurs"], by["Visite des collections"], by["Initiation au tango"]

    assert a["venue"] == b["venue"] == "Musée Matisse"
    assert a["address"] == "164 avenue des Arènes de Cimiez"
    assert "address" not in b
    assert "_venue_raw" not in a                  # a build-time crutch, never published

    assert a["price"] == "5-8 €"
    assert c["price"] == "12 €"

    assert a["aud"] == ["family"]
    assert b["aud"] == ["english"]
    assert c["aud"] == ["beginner"]
    # What it IS has not moved: the audience sits beside the category, not in it.
    assert (a["category"], b["category"], c["category"]) == ("atelier", "visite", "danse")


def test_the_page_has_the_who_for_control_and_keeps_your_place(tmp_path):
    out, _ = _build(tmp_path, [_ev("Atelier des couleurs", venue="Musée Matisse")])
    html = (out / "index.html").read_text(encoding="utf-8")
    for needle in ('id="aud-btn"', 'id="fs-aud"', '"family": "Family"', "function keepPlace()",
                   "sessionStorage.setItem(KEEP"):
        assert needle in html, f"missing from built page: {needle}"


def test_the_gaps_are_written_next_to_the_feed(tmp_path):
    out, _ = _build(tmp_path, [
        _ev("Tout y est", venue="Opéra", price="10 €"),
        _ev("Sans heure", venue="Opéra", time=None),
        _ev("Sans lieu", category="concert"),
    ])
    rep = json.loads((out / "quality.json").read_text(encoding="utf-8"))
    assert rep["events"] == 3
    assert rep["missing"]["time"] == 1 and rep["missing"]["venue"] == 1
    assert {r["title"]: r["missing"] for r in rep["soon"]} == {
        "Sans heure": ["time"], "Sans lieu": ["venue"]}
