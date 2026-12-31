"""hours.py: opening hours in the same clock as every other time on the site.

Each line on the left is one Explore Nice's pages printed on 31 Dec 2026.
"""
import pytest

from niceevents import details, hours


@pytest.mark.parametrize("said,shown", [
    ("On Tuesday, Wednesday, Thursday, Friday and weekends between 11 am and 6 pm",
     "Tue–Fri & weekends 11:00–18:00"),
    ("From Monday to Saturday between 9 am and 1 pm and between 2 pm and 5 pm",
     "Mon–Sat 09:00–13:00 & 14:00–17:00"),
    ("On Monday, Tuesday and Thursday between 3 pm and 7 pm. On Friday between 3 pm and 6 pm",
     "Mon, Tue, Thu 15:00–19:00 · Fri 15:00–18:00"),
    ("Daily between 2 pm and 9 pm. Closed on December 24", "Daily 14:00–21:00 · closed 24 Dec"),
    ("On Monday, Wednesday, Thursday, Friday and weekends between 10 am and 5 pm. Closed on Tuesday. "
     "Last entrance at 4.30 pm", "Mon, Wed–Fri & weekends 10:00–17:00 · closed Tue · last entry 16:30"),
    ("Between 8 am and 11 pm", "08:00–23:00"),
    ("On Wednesday between 3.15 pm and 5 pm", "Wed 15:15–17:00"),
    ("Weekends from 10 am", "Weekends from 10:00"),
    ("On Saturday at 8 pm. On Sunday at 5 pm", "Sat at 20:00 · Sun at 17:00"),
])
def test_the_sentences_explore_writes_become_one_compact_line(said, shown):
    assert hours.tidy(said) == shown


def test_noon_is_twelve_and_midnight_is_zero():
    assert hours.tidy("Between 10 am and 12 pm") == "10:00–12:00"
    assert hours.tidy("Friday 12 February 2027, between 7.30 pm and 12 am") == "Friday 12 Feb 2027, 19:30–00:00"


def test_two_sentences_that_are_one_fact_are_joined():
    said = ("Daily. 10 a.m.–12 p.m. and 2 p.m.–5 p.m. From 01/04 to 31/05/2027, daily. "
            "10 a.m.–12 p.m. and 2 p.m.–6 p.m")
    assert hours.tidy(said) == ("Daily 10:00–12:00 & 14:00–17:00 · "
                                "From 01/04 to 31/05/2027, daily 10:00–12:00 & 14:00–18:00")


def test_words_it_does_not_know_are_kept_and_still_get_the_clock():
    said = "From Monday to Friday between 1.15 pm and 4 pm. 45-minute class"
    assert hours.tidy(said) == "Mon–Fri 13:15–16:00 · 45-minute class"
    said = ("On Tuesday, Wednesday, Thursday, Friday and Saturday between 2 pm and 7 pm. Closed on Monday "
            "and Sunday. Opening reception: Saturday, December 12, from 2:00 p.m. to 8:00 p.m")
    assert hours.tidy(said) == ("Tue–Sat 14:00–19:00 · closed Mon, Sun · "
                                "Opening reception: Saturday, 12 Dec, 14:00–20:00")


def test_days_with_no_times_stay_days():
    assert hours.tidy("On Monday, Wednesday, Thursday, Friday and weekends") == "Mon, Wed–Fri & weekends"


def test_a_list_of_past_closing_days_is_dropped():
    said = "Sunday 10 January 2027, between 3 pm and 5 pm. Exceptional closure(s) 01/01/2026 06/04/2026"
    assert hours.tidy(said) == "Sunday 10 Jan 2027, 15:00–17:00"


def test_nothing_in_nothing_out_and_no_twelve_hour_clock_survives():
    assert hours.tidy("") is None and hours.tidy(None) is None
    for said in ("At 8 pm", "From 2:00 p.m. to 8:00 p.m.", "Open until 11.30 pm on Saturdays"):
        assert "pm" not in hours.tidy(said) and "p.m" not in hours.tidy(said)


def test_a_bare_number_is_never_turned_into_a_time():
    # "from 7" could be either half of the day; guessing is how a matinee
    # becomes an evening.
    assert hours.tidy("Saturday, from 7") == "Saturday, from 7"


def test_the_build_shows_hours_in_this_form():
    page = {"times": {}, "venue": None, "seen_on": "2026-12-30", "days": [], "gone": False, "dates": None,
            "hours": "Daily between 2 pm and 11 pm"}
    e = {"url": "u", "start": "2026-12-04", "end": "2027-01-03"}
    details.apply([e], {"u": page})
    assert e["hours"] == "Daily 14:00–23:00"
