#!/usr/bin/env python3
"""Write sitemap.xml from the pages that are actually on disk.

GENERATED, NOT HAND-KEPT. A sitemap maintained by hand is a sitemap that is
wrong a month later: it keeps advertising a page that was deleted and never
mentions the one that was added. The same reason tools/stamp_icons.py exists.

The URL of a page is the one its <link rel="canonical"> declares, so the
sitemap and the canonical can never disagree — a sitemap listing a URL that
canonicalises somewhere else is a crawl budget spent on a redirect. A page
with no canonical is listed at the path it is linked by, which for the
manuals is the .html form every page in the site uses.

Run: python3 tools/build_sitemap.py   (and the test beside it checks the
result is current, so a forgotten run fails CI rather than shipping).
"""
from __future__ import annotations

import datetime
import pathlib
import re
import sys

SITE = "https://sysible.com"
ROOT = pathlib.Path(__file__).resolve().parent.parent

# Pages that exist to be found. branding/ is internal working material and the
# manuals' markdown sources are the input to the HTML, not a second copy to
# index.
SKIP = {"branding"}


def _canonical(page: pathlib.Path) -> str:
    head = page.read_text(encoding="utf-8", errors="replace")[:8000]
    m = re.search(r'<link\s+rel=["\']canonical["\']\s+href=["\']([^"\']+)', head, re.I)
    if m:
        return m.group(1)
    return f"{SITE}/{page.name}"


def urls() -> list[str]:
    pages = sorted(p for p in ROOT.glob("*.html") if p.parent.name not in SKIP)
    out = []
    for p in pages:
        u = _canonical(p)
        if u not in out:
            out.append(u)
    # The home page sorts under "index.html"; put it first, where it belongs.
    out.sort(key=lambda u: (u != f"{SITE}/", u))
    return out


def build() -> str:
    today = datetime.date.today().isoformat()
    lines = ['<?xml version="1.0" encoding="UTF-8"?>',
             '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">']
    for u in urls():
        # No <priority>: Google has ignored it for years, and a made-up number
        # is worse than none. <lastmod> is the build date, which is honest for
        # a site redeployed on every push.
        lines += ["  <url>", f"    <loc>{u}</loc>",
                  f"    <lastmod>{today}</lastmod>", "  </url>"]
    lines.append("</urlset>")
    return "\n".join(lines) + "\n"


if __name__ == "__main__":
    out = ROOT / "sitemap.xml"
    out.write_text(build(), encoding="utf-8")
    print(f"wrote {out} with {len(urls())} urls")
    sys.exit(0)
