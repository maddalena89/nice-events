"""Tell Bing that the pages changed, instead of waiting for it to look.

IndexNow is one request: here is my site, here is a key that proves it is mine
(a small file at the root with the same key in it), here are the addresses that
are new. Bing, Yandex, Seznam and Naver share what they receive. Google does not
take part; it has the sitemap. It matters here because ChatGPT and Copilot
answer "what's on in Nice this weekend" out of Bing's index, and in November 2026
Bing had found these pages and not read them.

The key is not a secret. It is published on purpose, and all it allows is
saying "come and read whatsonnice.com again".

Runs only in the nightly build on GitHub, never from a computer: a local build
has published nothing. It goes out a minute or two before the new pages do,
which is sooner than anyone comes to read them.
"""
from __future__ import annotations

import os
import re
from pathlib import Path

import httpx

KEY = "3d6c6b1469a97ee7296544647c566e8c"
ENDPOINT = "https://api.indexnow.org/indexnow"


def addresses(out: Path) -> list[str]:
    """What to announce: what the sitemap lists, less the pages that never change."""
    try:
        xml = (out / "sitemap.xml").read_text(encoding="utf-8")
    except OSError:
        return []
    return [u for u, rest in re.findall(r"<loc>([^<]+)</loc>(.*?)</url>", xml, re.S)
            if "<lastmod>" in rest]


def announce(out_dir: str, post=httpx.post) -> str:
    """Returns a line for the build log. Never raises: a search engine being
    unreachable is no reason for the site not to be published."""
    if os.environ.get("GITHUB_ACTIONS") != "true":
        return "not announced to Bing: this is not the published build"
    urls = addresses(Path(out_dir))
    if not urls:
        return "nothing to announce to Bing"
    host = urls[0].split("/")[2]
    try:
        r = post(ENDPOINT, timeout=15, json={
            "host": host, "key": KEY, "keyLocation": f"https://{host}/{KEY}.txt",
            "urlList": urls})
        return f"{len(urls)} page(s) announced to Bing: HTTP {r.status_code}"
    except Exception as e:
        return f"could not reach Bing: {type(e).__name__}"
