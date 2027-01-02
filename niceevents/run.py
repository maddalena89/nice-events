"""CLI.

    python -m niceevents.run scrape                 # every source
    python -m niceevents.run scrape --only brocabrac tango
    python -m niceevents.run scrape --no-browser    # skip Playwright sources
    python -m niceevents.run scrape --headful       # watch the browser work
    python -m niceevents.run build                  # generate dist/
    python -m niceevents.run stats
    python -m niceevents.run pending                # review submissions
"""
from __future__ import annotations

import argparse
import logging
import os
import re
import sys
import time
import traceback
from datetime import date, datetime, timedelta

from . import db
from .models import CATEGORIES, is_nonevent
from .scrapers import REGISTRY

log = logging.getLogger("niceevents")

#: Optional work stops once the scrape command has been going this long
#: (seconds). Two steps at the end of a run are optional, and both give way:
#: reading event pages (details.py) and finding where a venue is (geocode.py).
#:
#: GitHub stops the nightly job after 60 minutes (timeout-minutes in
#: .github/workflows/scrape.yml). A stopped job publishes nothing and saves
#: nothing, so the next night starts from the same place and is stopped again:
#: the site would quietly stop updating.
#:
#: The sources themselves take 37 to 39 minutes. On 31 Dec 2026 two runs took
#: 52: 250 pages read for their descriptions added about five and a half
#: minutes, and 117 map lookups added about six and a half. Neither has to
#: happen on a given night, and both pick up where they stopped.
RUN_LIMIT_S = 48 * 60


def _load_proxy_from_supabase() -> None:
    """Pick up the scrape proxy from Supabase so no workflow edit is needed.

    Editing the GitHub workflow needs a token permission we don't have, so
    instead the proxy lives in a one-row Supabase table `app_config`
    (key='scraper_proxy'). We already hold the Supabase service key in the run,
    so we read it here and set SCRAPER_PROXY for every scraper. An explicit env
    var still wins; a missing table or row is a silent no-op.
    """
    if os.environ.get("SCRAPER_PROXY"):
        return
    base = re.sub(r"/rest(/v1)?$", "", (os.environ.get("SUPABASE_URL") or "").rstrip("/"))
    key = os.environ.get("SUPABASE_SERVICE_KEY") or ""
    if not base or not key:
        return
    try:
        import httpx
        r = httpx.get(
            f"{base}/rest/v1/app_config",
            params={"key": "eq.scraper_proxy", "select": "value"},
            headers={"apikey": key, "Authorization": f"Bearer {key}"},
            timeout=15,
        )
        rows = r.json() if r.status_code == 200 else []
        val = (rows[0].get("value") or "").strip() if rows else ""
        if val:
            os.environ["SCRAPER_PROXY"] = val
            log.info("proxy loaded from Supabase app_config")
    except Exception as e:
        log.warning("could not read proxy from Supabase: %s", e)


def _setup_logging(verbose: bool) -> None:
    logging.basicConfig(
        level=logging.DEBUG if verbose else logging.INFO,
        format="%(levelname)-7s %(name)s │ %(message)s",
        stream=sys.stdout,
    )
    logging.getLogger("httpx").setLevel(logging.WARNING)


def cmd_scrape(args) -> int:
    deadline = time.monotonic() + RUN_LIMIT_S       # for the optional work at the end
    _load_proxy_from_supabase()
    log.info("scrape start · proxy %s", "ON" if os.environ.get("SCRAPER_PROXY") else "off")
    names = args.only or list(REGISTRY)
    unknown = [n for n in names if n not in REGISTRY]
    if unknown:
        print(f"Unknown scraper(s): {', '.join(unknown)}")
        print(f"Available: {', '.join(sorted(REGISTRY))}")
        return 2

    total_added = total_found = 0
    failures: list[str] = []

    with db.connect(args.db) as conn:
        for name in names:
            cls = REGISTRY[name]
            if cls.needs_browser and args.no_browser:
                log.info("%-16s skipped (--no-browser)", name)
                continue

            kwargs = {}
            if cls.needs_browser:
                kwargs["headless"] = not args.headful

            log.info("%-16s starting%s", name, " [browser]" if cls.needs_browser else "")
            try:
                scraper = cls(**kwargs)
                events = list(scraper.fetch())
                if hasattr(scraper, "close"):
                    scraper.close()

                # Drop club admin (subscriptions, AGMs, school recitals). Human
                # submissions are exempt — a person already vetted those, and the
                # filter must never override a human's judgement.
                kept = [e for e in events
                        if e.submitted_by or not is_nonevent(e.title)]
                junk = len(events) - len(kept)
                if junk:
                    log.info("%-16s filtered %d non-event(s)", name, junk)
                events = kept

                added, merged = db.upsert(conn, events)
                # Sources that publish a complete listing every run can also tell
                # us a show has MOVED, which upsert alone cannot: the new date
                # arrives as a new row and the old one lingers. Opt-in per
                # scraper — see Scraper.reconciles_dates.
                if cls.reconciles_dates:
                    moved = db.reconcile_dates(conn, name, events)
                    if moved:
                        log.info("%-16s dropped %d row(s) whose date moved", name, moved)
                    renamed = db.reconcile_titles(conn, name, events)
                    if renamed:
                        log.info("%-16s dropped %d row(s) since renamed", name, renamed)
                # "Found nothing" and "could not read the source" look identical
                # from here, and only one of them is your problem. If the scraper
                # came back empty AND its HTTP layer recorded a failure, say so
                # in the runs table, because that is what sources.json publishes
                # and it is the only place a person will see it. A source that
                # returned events is fine even if one detail page 404'd.
                read_error = getattr(scraper, "fetch_error", None)
                if not events and read_error:
                    failures.append(name)
                    db.log_run(conn, name, ok=False, found=0, error=read_error)
                    log.error("%-16s could not read its source: %s (%d failed request(s))",
                              name, read_error, getattr(scraper, "fetch_failures", 1))
                else:
                    db.log_run(conn, name, ok=True, found=len(events), added=added)
                total_added += added
                total_found += len(events)
                log.info("%-16s %3d found · %3d new · %3d merged",
                         name, len(events), added, merged)
                if not events and not read_error:
                    log.warning("%-16s returned NOTHING — likely broken, check with -v", name)
            except Exception as e:
                failures.append(name)
                db.log_run(conn, name, ok=False, error=f"{type(e).__name__}: {e}")
                log.error("%-16s FAILED: %s", name, e)
                if args.verbose:
                    traceback.print_exc()

        if not args.keep_past:
            pruned = db.prune_past(conn)
            if pruned:
                log.info("pruned %d past events", pruned)
            # A full run (not --only) knows the complete active source list, so
            # it can safely clear rows left by scrapers we've since removed.
            if not args.only:
                retired = db.prune_retired(conn, set(REGISTRY))
                if retired:
                    log.info("pruned %d event(s) from retired sources", retired)

        # Fold away same-night, same-venue duplicates a submission created (its
        # title dodged the fingerprint). Runs every scrape, cheap, submission-scoped.
        collapsed = db.collapse_venue_duplicates(conn)
        if collapsed:
            log.info("collapsed %d duplicate submission(s) into an existing listing", collapsed)

        s = db.stats(conn)

    print()
    print(f"  {total_found} scraped · {total_added} new · {s['total']} upcoming in db")
    print(f"  {s['towns']} towns")
    for cat, n in s["by_category"].items():
        print(f"    {CATEGORIES.get(cat, cat):<28} {n:>4}")
    if s["pending"]:
        print(f"\n  {s['pending']} submission(s) awaiting review — `run.py pending`")
    # Start times that only exist on each event's own page (details.py).
    if not getattr(args, "only", None):
        try:
            from . import details
            with db.connect(args.db) as conn:
                details.prune(conn)
                # Optional work, so it stops when the run is short of time: a
                # job that GitHub stops at its limit publishes nothing at all.
                read, hits = details.fetch_missing(conn, deadline=deadline)
            print(f"  {read} event page(s) read for a time, {hits} had one")
        except Exception as e:                 # never let this stop a scrape
            log.warning("details: skipped (%s)", e)

    # New venues get a point on the map, a few per run. Only on a full scrape:
    # the fast submissions-only run must stay a couple of minutes, and one
    # lookup a second is the rule OpenStreetMap asks us to keep.
    if not getattr(args, "only", None):
        # Its own connection. This block used to run on `conn` from the main
        # `with` above, which closes at the end of that block — so every call
        # raised "Cannot operate on a closed database", the except swallowed it
        # as a one-line warning, and the scrape still reported success. Nothing
        # was written to the places table between 5 October and 30 December
        # 2026: more than half the pins on the map sit on the middle of a town
        # because of it. The details block above always did this correctly.
        try:
            from . import geocode
            with db.connect(args.db) as conn:
                cache = geocode.load(conn)
                pairs = [(r["venue"], r["town"]) for r in conn.execute(
                    "SELECT DISTINCT venue, town FROM events "
                    "WHERE start >= date('now') AND venue IS NOT NULL AND venue <> '' "
                    "AND town <> 'Online'")]
                towns = [r["town"] for r in conn.execute(
                    "SELECT DISTINCT town FROM events WHERE start >= date('now')")]
                # Each lookup puts a new entry in the cache, so comparing with a
                # copy says what was looked up. Counting the entries did not:
                # a venue that was missed before and is asked about again keeps
                # its key, so a night with only those saved nothing and asked
                # the same questions again the next night.
                before = dict(cache)
                cache = geocode.lookup_towns(towns, cache, deadline=deadline)
                cache = geocode.lookup_missing(pairs, cache, budget=120, deadline=deadline)
                # The venues still without a point, by their street: the name
                # is not on the map, the door usually is.
                from . import site
                streets = site.wanted_addresses(conn, cache)
                cache = geocode.lookup_addresses(streets, cache, deadline=deadline)
                asked = [k for k, v in cache.items() if before.get(k) is not v]
                if asked:
                    geocode.save(cache, conn)
                    placed = sum(1 for k in asked if cache[k].get("lat") is not None)
                    print(f"  {placed} new venue(s) placed on the map, {len(asked) - placed} not found")
        except OSError as e:
            # OpenStreetMap unreachable or slow. Genuinely fine to skip.
            log.warning("geocode: skipped, network (%s)", e)
        except Exception:
            # Anything else is our own fault and must not be a quiet one-liner
            # again. Still does not stop the scrape — events matter more than
            # pins — but it prints, and the traceback goes to the log.
            log.exception("geocode: FAILED")
            print("  map lookup FAILED — see the log (events are unaffected)")

    if failures:
        print(f"\n  FAILED: {', '.join(failures)}")
        return 1
    return 0


def cmd_build(args) -> int:
    from .site import build
    from .weather import fetch_forecast
    weather = fetch_forecast()                 # {} on any failure; never stops a build
    with db.connect(args.db) as conn:
        n, out = build(conn, out_dir=args.out, weather=weather)
    print(f"  built {out}/index.html with {n} events")
    from .indexnow import announce
    print("  " + announce(out))
    return 0


def cmd_stats(args) -> int:
    with db.connect(args.db) as conn:
        s = db.stats(conn)
        print(f"\n  {s['total']} upcoming · {s['towns']} towns · {s['pending']} pending\n")
        for cat, n in s["by_category"].items():
            print(f"    {CATEGORIES.get(cat, cat):<28} {n:>4}")

        print("\n  last run per source:")
        rows = conn.execute("""
            SELECT scraper, MAX(started_at) at, ok, found, error
            FROM runs GROUP BY scraper ORDER BY scraper
        """).fetchall()
        for r in rows:
            mark = "ok  " if r["ok"] else "FAIL"
            extra = f" — {r['error'][:60]}" if r["error"] else f" · {r['found']} found"
            print(f"    {mark} {r['scraper']:<16} {r['at']}{extra}")
    return 0


def cmd_pending(args) -> int:
    """Review community submissions."""
    with db.connect(args.db) as conn:
        rows = conn.execute(
            "SELECT * FROM events WHERE approved = 0 ORDER BY first_seen"
        ).fetchall()
        if not rows:
            print("  nothing pending")
            return 0
        for r in rows:
            print(f"\n  [{r['fingerprint']}] {r['title']}")
            print(f"    {r['start']} · {r['town']} · {r['venue'] or '—'}")
            print(f"    proof: {r['url'] or ('image attached' if r['image'] else 'NONE')}")
            print(f"    by:    {r['submitted_by'] or 'anonymous'}")
        print(f"\n  approve:  run.py approve <fingerprint>")
        print(f"  reject:   run.py reject <fingerprint>")
    return 0


def cmd_approve(args) -> int:
    with db.connect(args.db) as conn:
        n = conn.execute("UPDATE events SET approved=1 WHERE fingerprint=?",
                         (args.fingerprint,)).rowcount
    print(f"  approved {n}")
    return 0 if n else 1


def cmd_reject(args) -> int:
    with db.connect(args.db) as conn:
        n = conn.execute("DELETE FROM events WHERE fingerprint=? AND approved=0",
                         (args.fingerprint,)).rowcount
    print(f"  rejected {n}")
    return 0 if n else 1


def cmd_digest(args) -> int:
    """Preview — or, with --send, actually send — the weekly email.

    Sending is opt-in on purpose. Every other command here can be re-run after a
    mistake; this one puts something in other people's inboxes, so the default
    stays a dry run and the real thing needs saying out loud.
    """
    from . import digest

    with db.connect(args.db) as conn:
        events = digest.collect(conn, days=args.days)

    print(f"\n  {len(events)} new in the last {args.days} days\n")
    for e in events:
        print(f"    {e['start']}  {e['town']:<22} {e['title'][:60]}")

    if not args.send and not args.to:
        print("\n  (--send to email the list, --to you@example.com to test on yourself)\n")
        return 0

    if args.to:
        # A test send to one address, using a fake token. The unsubscribe link
        # will land on the "that link looks broken" page, which is correct: this
        # address is not on the list and has nothing to unsubscribe from.
        people = [{"email": args.to, "token": "00000000-0000-0000-0000-000000000000"}]
        print(f"\n  Test send to {args.to}")
    else:
        people = digest.recipients()
        print(f"\n  Sending to {len(people)} subscriber(s)")

    sent, failed = digest.send(events, people, dry_run=False, force=args.force)
    print(f"  {sent} sent, {failed} failed\n")
    return 1 if failed and not sent else 0


def main(argv=None) -> int:
    # Global flags live on a parent parser so they work on BOTH sides of the
    # subcommand: `run.py -v scrape` and `run.py scrape -v` are equivalent.
    # (Without this, argparse only accepts them before the subcommand, which is
    # not how anyone actually types.)
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument("--db", default=None, help="path to sqlite file")
    common.add_argument("-v", "--verbose", action="store_true", help="show every request")

    p = argparse.ArgumentParser(prog="niceevents", description="Nice/06 events scraper",
                                parents=[common])
    sub = p.add_subparsers(dest="cmd", required=True)

    def add(name, **kw):
        return sub.add_parser(name, parents=[common], **kw)

    s = add("scrape", help="run scrapers")
    s.add_argument("--only", nargs="+", metavar="NAME",
                   help=f"subset of: {', '.join(sorted(REGISTRY))}")
    s.add_argument("--no-browser", action="store_true", help="skip Playwright sources")
    s.add_argument("--headful", action="store_true", help="show the browser")
    s.add_argument("--keep-past", action="store_true", help="don't prune finished events")
    s.set_defaults(func=cmd_scrape)

    b = add("build", help="generate the static site")
    b.add_argument("--out", default="dist")
    b.set_defaults(func=cmd_build)

    add("stats", help="what's in the db").set_defaults(func=cmd_stats)
    add("pending", help="review submissions").set_defaults(func=cmd_pending)

    a = add("approve"); a.add_argument("fingerprint"); a.set_defaults(func=cmd_approve)
    j = add("reject");  j.add_argument("fingerprint"); j.set_defaults(func=cmd_reject)

    d = add("digest", help="preview (or send) the weekly email")
    d.add_argument("--days", type=int, default=7)
    d.add_argument("--send", action="store_true",
                   help="actually email the subscriber list (default is a dry run)")
    d.add_argument("--to", metavar="EMAIL",
                   help="send one test copy to this address instead of the list")
    d.add_argument("--force", action="store_true",
                   help="send even if the digest is suspiciously large")
    d.set_defaults(func=cmd_digest)

    args = p.parse_args(argv)
    _setup_logging(args.verbose)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
