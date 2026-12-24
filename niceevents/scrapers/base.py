"""Scraper base classes + registry.

Two flavours:
  HttpScraper      — source ships real HTML/JSON. Fast, no browser.
  BrowserScraper   — source renders in JS. Needs Playwright.

A scraper that raises is logged and skipped; one broken source must never take
the whole run down.
"""
from __future__ import annotations

import logging
import os
import time
from abc import ABC, abstractmethod
from contextlib import contextmanager
from typing import Iterator, Optional

import httpx

from ..models import Event

log = logging.getLogger(__name__)

UA = ("Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
      "(KHTML, like Gecko) Chrome/124.0 Safari/537.36")


def _proxy() -> Optional[str]:
    """A proxy URL to route scraping through, if one is configured.

    Several big French event sites (nice.fr, OpenAgenda, Explore Côte d'Azur…)
    block requests coming from datacenter IPs like the GitHub Actions runner,
    returning 403 no matter how browser-like the request is. Routing through a
    residential/French proxy is the reliable way past that. Set SCRAPER_PROXY
    (a GitHub secret) to e.g. http://user:pass@host:port and every source uses
    it; leave it unset and everything works exactly as before, no proxy.
    """
    return (os.environ.get("SCRAPER_PROXY") or "").strip() or None

REGISTRY: dict[str, type["Scraper"]] = {}


def register(cls):
    REGISTRY[cls.name] = cls
    return cls


class Scraper(ABC):
    name: str = "base"
    label: str = "Base"
    needs_browser: bool = False
    #: be a good citizen — seconds between requests to the same host
    delay: float = 1.0
    #: Does every run return this source's COMPLETE listing?
    #:
    #: Only then can "the source lists this show on other dates now" be read as
    #: "the date moved", which is what lets db.reconcile_dates delete the old row
    #: (see it for why that matters). A paginated or partial source must leave
    #: this False: there, a missing date means "not in this page", not "moved",
    #: and sweeping would delete real events. Default off on purpose — turn it on
    #: only for a source you have checked returns everything, every time.
    reconciles_dates: bool = False

    #: Why the source could not be read, set by the HTTP layer on the first
    #: failed request. A scraper that returns nothing AND has this set did not
    #: find "nothing on": it could not read its source at all, and those two
    #: are not the same news.
    #:
    #: This exists because of 7 August 2026. The Supabase service key had
    #: expired, every submissions read came back HTTP 401, and sources.json
    #: reported the source as `status: "empty", error: null` for days, which is
    #: what a quiet Tuesday looks like. The failure was written in the Action
    #: log and nowhere a person would ever look. A source that cannot be read
    #: has to say so on the dashboard, in words.
    fetch_error: Optional[str] = None
    #: How many requests failed. One dud detail page is noise; every request
    #: failing is the story. Only used for the log line.
    fetch_failures: int = 0

    def note_fetch_failure(self, detail: str) -> None:
        """Record a failed request. The FIRST one is kept: later failures are
        usually knock-ons of the same cause, and the first names it."""
        self.fetch_failures += 1
        if self.fetch_error is None:
            self.fetch_error = detail[:160]

    @abstractmethod
    def fetch(self) -> Iterator[Event]:
        ...


class HttpScraper(Scraper):
    """HTTP-backed source.

    The httpx client is built on first use, not in __init__. Constructing a
    scraper should be free: merely naming one shouldn't open a connection pool,
    read proxy environment variables, or import optional transport backends.
    (It used to, which made the pure mapping logic untestable — instantiating a
    scraper inside a test blew up on a SOCKS proxy var that had nothing to do
    with the code under test.)
    """

    #: Route this source's requests through SCRAPER_PROXY when one is set. On by
    #: default — public venue sites need it to dodge datacenter-IP 403s. Turn it
    #: OFF for a source that talks to our OWN backend (Supabase): proxying our own
    #: authenticated API adds nothing but a failure surface, and doing so silently
    #: broke the submissions read for weeks.
    use_proxy: bool = True

    def __init__(self, timeout: float = 30.0):
        self._timeout = timeout
        self._client: Optional[httpx.Client] = None
        self._last = 0.0

    @property
    def client(self) -> httpx.Client:
        if self._client is None:
            kw = dict(
                timeout=self._timeout,
                follow_redirects=True,
                headers={
                    "User-Agent": UA,
                    "Accept-Language": "fr-FR,fr;q=0.9,en;q=0.8",
                    "Accept": "text/html,application/xhtml+xml,application/json;q=0.9,*/*;q=0.8",
                },
            )
            proxy = _proxy()
            if proxy and self.use_proxy:
                kw["proxy"] = proxy       # route past datacenter-IP blocks
            self._client = httpx.Client(**kw)
        return self._client

    def get(self, url: str, **kw) -> Optional[httpx.Response]:
        gap = time.monotonic() - self._last
        if gap < self.delay:
            time.sleep(self.delay - gap)
        try:
            r = self.client.get(url, **kw)
            self._last = time.monotonic()
            if r.status_code >= 400:
                log.warning("%s: %s -> HTTP %s", self.name, url, r.status_code)
                self.note_fetch_failure(f"HTTP {r.status_code} on {url}")
                return None
            return r
        except httpx.HTTPError as e:
            log.warning("%s: %s -> %s", self.name, url, e)
            self.note_fetch_failure(f"{type(e).__name__} on {url}")
            return None

    def close(self):
        # Don't touch the property — closing a scraper that never fetched
        # anything shouldn't create a client just to shut it again.
        if self._client is not None:
            self._client.close()
            self._client = None


class BrowserScraper(Scraper):
    """Playwright-backed. Import is lazy so the static scrapers run without it."""
    needs_browser = True
    delay = 2.0

    def __init__(self, headless: bool = True, timeout_ms: int = 45000):
        self.headless = headless
        self.timeout_ms = timeout_ms

    def _check(self, response, url: str) -> None:
        """Record a refusal. Without this a site that blocks us and a site with
        nothing on both read as "empty" on the dashboard: Resident Advisor did,
        from its very first run."""
        status = getattr(response, "status", None)
        if status and status >= 400:
            log.warning("%s: %s -> HTTP %s", self.name, url, status)
            self.note_fetch_failure(f"HTTP {status} on {url}")

    def _launch_kwargs(self) -> dict:
        launch_kw: dict = {"headless": self.headless}
        proxy = _proxy()
        if proxy:
            from urllib.parse import urlsplit
            u = urlsplit(proxy)
            server = f"{u.scheme}://{u.hostname}" + (f":{u.port}" if u.port else "")
            launch_kw["proxy"] = {"server": server}
            if u.username:
                launch_kw["proxy"]["username"] = u.username
            if u.password:
                launch_kw["proxy"]["password"] = u.password
        return launch_kw

    @contextmanager
    def _session(self):
        """One browser, many pages — yields a `get(url, ...) -> html | None`.

        _page_text launches and tears down a whole Chromium per call, which is
        fine for a scraper that fetches three URLs and ruinous for one that
        fetches a hundred: the launch alone costs more than the page load. A
        source that pages through results should open a session once and pull
        every URL through it.

        The page is reused across URLs too. That keeps the browser's connection
        to the host warm and, incidentally, keeps whatever cookie banner the
        site sets after the first navigation, instead of meeting a fresh one
        every time.
        """
        from playwright.sync_api import sync_playwright  # noqa: local import on purpose

        with sync_playwright() as p:
            browser = p.chromium.launch(**self._launch_kwargs())
            ctx = browser.new_context(
                user_agent=UA,
                locale="fr-FR",
                viewport={"width": 1440, "height": 1000},
            )
            page = ctx.new_page()

            last = [0.0]

            def get(url: str, wait_for: Optional[str] = None,
                    scroll: int = 0) -> Optional[str]:
                # Pace the session. `delay` was declared on this class but only
                # ever enforced by HttpScraper.get, which did not matter while a
                # browser scraper fetched three pages; it matters for one
                # sweeping a hundred. A page load already costs a second or two,
                # so this usually adds nothing — it just guarantees a floor.
                gap = time.monotonic() - last[0]
                if gap < self.delay:
                    time.sleep(self.delay - gap)
                try:
                    self._check(page.goto(url, timeout=self.timeout_ms, wait_until="domcontentloaded"), url)
                    if wait_for:
                        try:
                            page.wait_for_selector(wait_for, timeout=15000)
                        except Exception:
                            log.warning("%s: selector %r never appeared on %s",
                                        self.name, wait_for, url)
                    for _ in range(scroll):
                        page.mouse.wheel(0, 4000)
                        page.wait_for_timeout(900)
                    return page.content()
                except Exception as e:
                    log.warning("%s: render failed for %s -> %s", self.name, url, e)
                    self.note_fetch_failure(f"{type(e).__name__} on {url}")
                    return None
                finally:
                    last[0] = time.monotonic()

            try:
                yield get
            finally:
                ctx.close()
                browser.close()

    def _page_text(self, url: str, wait_for: Optional[str] = None,
                   scroll: int = 0) -> Optional[str]:
        """Render a page and hand back its HTML."""
        from playwright.sync_api import sync_playwright  # noqa: local import on purpose

        launch_kw: dict = {"headless": self.headless}
        proxy = _proxy()
        if proxy:
            from urllib.parse import urlsplit
            u = urlsplit(proxy)
            server = f"{u.scheme}://{u.hostname}" + (f":{u.port}" if u.port else "")
            launch_kw["proxy"] = {"server": server}
            if u.username:
                launch_kw["proxy"]["username"] = u.username
            if u.password:
                launch_kw["proxy"]["password"] = u.password

        with sync_playwright() as p:
            browser = p.chromium.launch(**launch_kw)
            ctx = browser.new_context(
                user_agent=UA,
                locale="fr-FR",
                viewport={"width": 1440, "height": 1000},
            )
            page = ctx.new_page()
            try:
                self._check(page.goto(url, timeout=self.timeout_ms, wait_until="domcontentloaded"), url)
                if wait_for:
                    try:
                        page.wait_for_selector(wait_for, timeout=15000)
                    except Exception:
                        log.warning("%s: selector %r never appeared on %s",
                                    self.name, wait_for, url)
                for _ in range(scroll):
                    page.mouse.wheel(0, 4000)
                    page.wait_for_timeout(900)
                page.wait_for_timeout(1200)
                return page.content()
            except Exception as e:
                log.warning("%s: render failed for %s -> %s", self.name, url, e)
                self.note_fetch_failure(f"{type(e).__name__} on {url}")
                return None
            finally:
                ctx.close()
                browser.close()
