"""Two descriptions for every event, made the same way at every build.

The line under the title, and the text behind it that the event's page opens
(published as descriptions.json). These check the rules that decide which of
a source's texts each one comes from, and that the build really publishes them.
"""
import json
from datetime import date, timedelta

from niceevents import db, quality
from niceevents import site as S
from niceevents.models import Event, classify, stage_or_concert

SOON = date.today() + timedelta(days=3)

LONG = ("Le quatuor Voce joue les deux derniers quatuors de Schubert dans la grande salle du musée.\n"
        "Le concert est suivi d'une rencontre avec les musiciens.\nRéservation conseillée au 04 93 00 00 00.")
FIRST_TWO = ("Le quatuor Voce joue les deux derniers quatuors de Schubert dans la grande salle du musée. "
             "Le concert est suivi d'une rencontre avec les musiciens.")


def _run(**kw):
    e = {"fingerprint": "f1", "title": "Soirée", "source": "nice_fr", "town": "Nice", "category": "concert"}
    e.update(kw)
    full = S._clean_notes([e])
    return e, full.get("f1")


# ------------------------------------------------- where the line comes from

def test_a_blurb_somebody_wrote_is_the_line_and_the_long_text_is_behind_it():
    e, full = _run(note="Le quatuor Voce joue Schubert au musée", _desc=LONG)
    assert e["note"] == "Le quatuor Voce joue Schubert au musée."
    assert full.splitlines()[0] == "Le quatuor Voce joue Schubert au musée."
    assert full.endswith("Réservation conseillée au 04 93 00 00 00.")


def test_a_blurb_that_is_the_long_text_cut_off_gives_way_to_it():
    cut = "Le quatuor Voce joue les deux derniers quatuors de Schubert dans la grande salle du"
    e, full = _run(note=cut, _desc=LONG)
    assert e["note"] == FIRST_TWO
    assert full == LONG                              # once, not the cut copy and then the whole


def test_a_blurb_about_booking_is_not_the_line_and_goes_last_on_the_page():
    booking = "Inscription obligatoire dans vos maisons des seniors, à l’OMNS (04 89 04 65 03)"
    e, full = _run(note=booking, _desc=LONG)
    assert e["note"] == FIRST_TWO
    assert full.splitlines()[0].startswith("Le quatuor Voce") and full.splitlines()[-1].startswith("Inscription")
    # …and when booking is all a listing has, it is still better than nothing.
    e, full = _run(note=booking)
    assert e["note"].startswith("Inscription obligatoire") and full is None


def test_no_blurb_at_all_the_long_text_gives_both():
    e, full = _run(_desc=LONG)
    assert e["note"] == FIRST_TWO and full == LONG


def test_a_line_that_says_it_all_has_nothing_to_open():
    e, full = _run(note="Le quatuor Voce joue Schubert au musée")
    assert e["note"] == "Le quatuor Voce joue Schubert au musée." and full is None


def test_our_own_tail_stays_last_and_takes_no_stop_in_front():
    e, _ = _run(note="Le quatuor Voce joue Schubert au musée · Also on 10 Apr", _desc=LONG)
    assert e["note"] == "Le quatuor Voce joue Schubert au musée · Also on 10 Apr"


def test_a_label_is_left_a_label():
    e, _ = _run(note="Concert Funk")
    assert e["note"] == "Concert Funk"


def test_what_cleaning_removed_still_answers_in_search():
    e, _ = _run(note="Visite guidée · Le quatuor Voce joue Schubert au musée et raconte l'histoire de la salle.")
    assert e["note"] == "Le quatuor Voce joue Schubert au musée et raconte l'histoire de la salle."
    assert e["q"] == "guidee visite"


def test_the_working_fields_never_leave_the_function():
    e, _ = _run(note="Un texte", _desc=LONG, _credit=True)
    assert not [k for k in e if k.startswith("_")]


# ----------------------------------------------------------- reading the row

def test_a_note_cut_at_the_scraper_s_limit_says_so():
    cut = "x" * 370 + " Open the link and choose a se"
    assert len(cut) == 400
    assert S._mark_cut(cut).endswith("Open the link and choose a…")
    # Only the last segment has to be as long as a limit: the rest is ours.
    seg = "Milonga du jeudi · " + "y" * 220 + " Open the link and choose a se"
    assert S._mark_cut(seg).endswith("choose a…")
    # A note that ends where its author ended it is left alone, whatever its length.
    assert S._mark_cut("Un texte court qui finit bien.") == "Un texte court qui finit bien."
    assert S._mark_cut("y" * 399 + ".") == "y" * 399 + "."
    assert S._mark_cut("Label") == "Label" and S._mark_cut(None) is None


def test_the_shortener_does_not_stop_after_an_initial_or_one_word_into_a_sentence():
    t = ("Aujourd’hui, le Cirque Phénix et Alain M. Pacherie présentent la nouvelle création des Étoiles du "
         "Cirque de Pékin, un spectacle familial. Une suite qui dépasse largement la limite fixée pour la ligne.")
    assert S._shorten(t, 150).endswith("un spectacle familial.")
    t = ("La Chine a inventé les arts de l’acrobatie il y a 5000 ans. Aujourd’hui, le Cirque Phénix et Alain "
         "M. Pacherie présentent la nouvelle création des Étoiles du Cirque de Pékin, un spectacle familial.")
    assert S._shorten(t, 150) == "La Chine a inventé les arts de l’acrobatie il y a 5000 ans."


def _row(conn, **kw):
    base = dict(title="Sortie en mer", start=SOON, town="Nice", source="meetup", category="sport",
                time="10:00", url="https://example.org/x")
    base.update(kw)
    db.upsert(conn, [Event(**base)])
    return S._row_to_dict(conn.execute("SELECT * FROM events").fetchone())


def test_a_region_typed_where_the_town_goes_is_resolved_from_the_venue_or_title(tmp_path):
    with db.connect(tmp_path / "t.db") as conn:
        d = _row(conn, title="Sailing Villefranche-StJean Cap Ferrat", town="Provence-Alpes-Côte d'Azur",
                 venue="Plage des Marinieres")
    assert d["town"] == "Villefranche-sur-Mer"


def test_the_long_text_travels_with_the_row_and_can_set_the_price(tmp_path):
    with db.connect(tmp_path / "t.db") as conn:
        d = _row(conn, source="nice_fr", category="concert", title="Récital",
                 description="Un récital de piano.\nTarif : 12 €")
    assert d["_desc"].startswith("Un récital de piano.") and d["price"] == "12 €"
    assert "description" not in d


# ------------------------------------------------------------------- merging

def test_a_merge_keeps_the_text_the_price_and_free_from_whichever_row_had_them():
    base = {"title": "Récital", "note": "", "venue": "Opéra"}
    other = {"title": "Récital", "note": "88 Production 3-1118485", "_credit": True, "_desc": LONG, "price": "12 €"}
    S._fill_gaps(base, other, ("venue", "note"))
    assert base["_desc"] == LONG and base["price"] == "12 €" and base["_credit"] is True
    assert base["free"] is False
    paid = {"title": "x", "price": "12 €"}
    S._fill_gaps(paid, {"title": "x", "free": True}, ())
    assert paid["free"] is True and "price" not in paid        # one or the other, never both


# ---------------------------------------------------------------- categories

def test_a_singer_s_tour_is_a_concert_and_a_musical_is_counted_once():
    text = ("Priscilla - Best Of Tour 2028\nSuite à un passage télé remarqué, l’ascension de Priscilla, 11 ans, "
            "est fulgurante ! Disques d’or, tournées à guichet fermé, films, séries, comédie musicale…")
    assert stage_or_concert(text) == "concert"
    play = ("Une comédie musicale pour toute la famille : la compagnie raconte l'histoire d'un clown "
            "qui a perdu son rire, dans une mise en scène pleine de surprises.")
    assert stage_or_concert(play) == "scene"
    assert stage_or_concert("Trop court") is None


def test_polytech_is_not_tech():
    assert classify("Don du sang - Polytech Nice Sophia") != "business"
    assert classify("French Tech Côte d'Azur meetup") == "business"
    assert classify("Fintech breakfast") == "business"


# ------------------------------------------------------------ the real build

def _build(tmp_path, events):
    out = tmp_path / "dist"
    with db.connect(tmp_path / "t.db") as conn:
        db.upsert(conn, events)
        S.build(conn, out_dir=str(out))
    feed = json.loads((out / "events.json").read_text(encoding="utf-8"))
    return out, {e["title"]: e for e in feed["events"]}


def test_the_build_publishes_the_long_texts_beside_the_feed(tmp_path):
    out, by = _build(tmp_path, [
        Event(title="Quatuor Voce", start=SOON, town="Nice", source="nice_fr", category="concert", time="20:00",
              url="https://example.org/voce", venue="Musée Matisse", note="Le quatuor Voce joue Schubert au musée",
              description=LONG),
        Event(title="Marché aux fleurs", start=SOON, town="Nice", source="nice_fr", category="marche",
              time="08:00", url="https://example.org/fleurs", venue="Cours Saleya", note="Fleurs et plantes"),
    ])
    e = by["Quatuor Voce"]
    assert e["note"] == "Le quatuor Voce joue Schubert au musée."
    assert not [k for k in e if k.startswith("_")] and "description" not in e
    doc = json.loads((out / "descriptions.json").read_text(encoding="utf-8"))
    assert doc["count"] == 1 and set(doc["descriptions"]) == {e["fingerprint"]}
    assert doc["descriptions"][e["fingerprint"]].endswith("Réservation conseillée au 04 93 00 00 00.")
    # The report says how many listings have something to read, and to open.
    rep = json.loads((out / "quality.json").read_text(encoding="utf-8"))
    assert rep["descriptions"] == {"with": 2, "without": 0, "full": 1}


def test_the_report_counts_descriptions_without_touching_the_old_block():
    events = [{"title": "A", "start": SOON.isoformat(), "source": "x", "fingerprint": "a", "note": "Un texte."},
              {"title": "B", "start": SOON.isoformat(), "source": "x", "fingerprint": "b"}]
    rep = quality.report(events, descriptions={"a": "Un texte plus long."})
    assert rep["descriptions"] == {"with": 1, "without": 1, "full": 1}
    assert set(rep["missing"]) == {"time", "venue", "link", "price"}


# ------------------------------------------------- the page and its 64 files

TEMPLATE = (__import__("pathlib").Path(__file__).resolve().parents[1] / "templates" / "index.html.jinja")


def test_every_text_is_in_the_file_the_page_will_ask_for(tmp_path):
    events = [Event(title=f"Concert numéro {i}", start=SOON, town="Nice", source="nice_fr", category="concert",
                    time="20:00", url=f"https://example.org/{i}", venue="Opéra",
                    note="Un concert de plus", description=LONG) for i in range(12)]
    out, by = _build(tmp_path, events)
    files = sorted((out / "d").glob("*.json"), key=lambda p: int(p.stem))
    # All 64, empty or not: the page never asks for a file that is not there.
    assert [int(p.stem) for p in files] == list(range(S.DESC_SHARDS))
    for e in by.values():
        assert e["more"] == 1
        part = json.loads((out / "d" / f"{S.desc_shard(e['fingerprint'])}.json").read_text(encoding="utf-8"))
        assert part[e["fingerprint"]].startswith("Le quatuor Voce joue les deux derniers quatuors")


def test_the_page_computes_the_file_the_way_the_build_does():
    src = TEMPLATE.read_text(encoding="utf-8")
    # The same arithmetic on both sides: the sum of the id's character codes,
    # modulo the number of files. Change one and this fails until the other follows.
    assert f"n += fp.charCodeAt(i); return n % {S.DESC_SHARDS}; }}" in src
    assert 'new URL("d/" + k + ".json", SITE)' in src
    assert S.desc_shard("ab") == (ord("a") + ord("b")) % S.DESC_SHARDS


def test_a_card_opens_its_page_on_a_computer_too():
    src = TEMPLATE.read_text(encoding="utf-8")
    start = src.index("// A click anywhere on a card opens the event page.")
    handler = src[start:src.index("// ---------- a light tick", start)]
    # No phone-only gate left in front of it, and the title is only let through
    # to the source on a phone or with a modifier key.
    assert "if(!PHONE.matches) return;" not in handler
    assert "ev.metaKey || ev.ctrlKey" in handler and "openEvent(row.dataset.fp, true)" in handler
    # The window has a close button, and the styles are not inside the phone block.
    assert 'id="ev-x"' in src
    phone_block = src.index("/* ---------- phone event cards + event page (step 2) ----------")
    assert src.index(".ev-facts{border-top") < phone_block
    # Nothing still sends a click on an event straight out to the source site.
    assert "window.open(e.url" not in src and "window.open(eggPick.url" not in src


def test_the_flag_is_only_set_when_there_is_more_to_read():
    e, full = _run(note="Le quatuor Voce joue Schubert au musée")
    assert full is None and "more" not in e
    e, full = _run(_desc=LONG)
    assert full and e["more"] == 1


def test_a_number_the_cleaner_took_out_does_not_come_back_through_the_fallback():
    from niceevents import site
    events = [
        {"fingerprint": "a1", "title": "Soirée au bar", "source": "lazonme", "note": "Mika pote 0686414833"},
        {"fingerprint": "b2", "title": "Coffee morning", "source": "meetup",
         "note": "Come and join us for a relaxing morning coffee in the old town. "
                 "Call or text me if there is a problem 06 12 34 56 78"},
    ]
    site._clean_notes(events)
    for e in events:
        printed = " ".join(str(v) for v in e.values())
        assert "0686414833" not in printed and "06 12 34 56 78" not in printed
    assert "note" not in events[0]
    assert events[1]["note"].startswith("Come and join us")


def test_a_webinar_whose_link_was_cut_is_still_hidden(tmp_path):
    from niceevents import noise
    # 250 characters, cut inside the link: the scraper's limit, as stored.
    note = ("REGISTER HERE[ now](https://us02web.zoom.us/webinar/register/8917794475141/WN_" + "x" * 250)[:250]
    with db.connect(tmp_path / "e.db") as conn:
        d = _row(conn, title="Passive A.I Income: 7 Ways To Monetise A.I", note=note, category="social")
    assert "webinar" not in d["note"]           # the broken link is off the line that is shown
    assert noise.why(d) == "trading / sales webinar"
