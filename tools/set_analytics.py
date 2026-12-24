#!/usr/bin/env python3
"""Put the analytics beacon on every page, or take it off every page.

WHY THERE WAS NONE. The site carried no analytics of any kind — no beacon, no
Search Console tag, nothing. "I should be getting way more traffic" was
therefore unanswerable: no way to see which queries already show the site and
get no click, which page people land on and leave, or whether any change
helped. You cannot improve what you cannot see.

WHICH ONE. Cloudflare Web Analytics, because the site is already on Cloudflare
Pages: it is free, it sets no cookies and stores no personal data, so it needs
no consent banner in the EU or the UK — and a consent banner on a download
page costs more conversions than the analytics are worth.

    python3 tools/set_analytics.py <token>   # stamp it on every page
    python3 tools/set_analytics.py --off     # take it off every page

The token is NOT a secret: Cloudflare's beacon token is public by design and
is visible in the page source of every site that uses it. Get it from
Cloudflare dashboard -> Web Analytics -> your site -> the snippet.

THE ZERO-CODE ALTERNATIVE: for a Pages project, Cloudflare can inject this
beacon itself (Web Analytics -> Enable automatic setup). If you do that, do
NOT also run this tool — two beacons on a page count every visit twice.
"""
from __future__ import annotations

import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
BEACON = ('<!-- analytics: cookieless, no personal data, no consent banner needed. '
          'tools/set_analytics.py -->\n'
          '<script defer src="https://static.cloudflareinsights.com/beacon.min.js" '
          'data-cf-beacon=\'{{"token": "{token}"}}\'></script>\n')
MARK = "static.cloudflareinsights.com/beacon.min.js"
GEN = ROOT / "tools" / "generate_manuals.py"


def pages() -> list[pathlib.Path]:
    # The generated manuals get theirs from the generator, not from here, or
    # the next regeneration drops it and test_manuals_render.py fails.
    generated = {f"{m.stem}-manual.html" for m in (ROOT / "manuals").glob("*.md")
                 if m.stem != "README"}
    return [p for p in sorted(ROOT.glob("*.html")) if p.name not in generated]


def strip(text: str) -> str:
    text = re.sub(r"<!-- analytics:[^>]*-->\n?", "", text)
    return re.sub(r'<script defer src="https://static\.cloudflareinsights\.com[^>]*></script>\n?',
                  "", text)


def apply(token: str | None) -> int:
    n = 0
    for p in pages():
        s = before = p.read_text(encoding="utf-8")
        s = strip(s)
        if token:
            # Last thing before the close, so it can never delay first paint.
            if "</body>" in s:
                s = s.replace("</body>", BEACON.format(token=token) + "</body>", 1)
            else:
                s = s.rstrip() + "\n" + BEACON.format(token=token)
        if s != before:
            p.write_text(s, encoding="utf-8")
            n += 1

    # And the manuals, through their generator — never by editing their output,
    # which the next regeneration would overwrite anyway.
    #
    # ALWAYS BACK TO THE BARE FORM FIRST, then re-stamp. An earlier version
    # stripped the VALUE and left `ANALYTICS =` dangling, which is a syntax
    # error: the generator then refused to run, every manual kept the beacon it
    # already had, and --off reported success. Removing a whole line and
    # restoring a known-good anchor cannot half-finish like that.
    BARE = '"</footer></body></html>"'
    USED = '"</footer>" + ANALYTICS + "</body></html>"'
    g = GEN.read_text(encoding="utf-8")
    g2 = g.replace(USED, BARE)
    g2 = re.sub(r"^ANALYTICS = .*\n", "", g2, flags=re.M)
    if token:
        assert g2.count(BARE) == 1, "the generator's tail moved"
        g2 = g2.replace(BARE, USED, 1)
        g2 = g2.replace('SITE = "https://sysible.com"',
                        'SITE = "https://sysible.com"\n'
                        f"ANALYTICS = {BEACON.format(token=token)!r}", 1)
    if g2 != g:
        # It has to still be valid Python, or nothing regenerates and the
        # manuals quietly keep whatever they had.
        compile(g2, str(GEN), "exec")
        GEN.write_text(g2, encoding="utf-8")
        n += 1
    return n


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    arg = argv[1]
    if arg == "--off":
        print(f"removed the beacon from {apply(None)} file(s)")
        return 0
    if not re.fullmatch(r"[0-9a-f]{32}", arg):
        print("that does not look like a Cloudflare beacon token "
              "(32 hex characters). Dashboard -> Web Analytics -> your site.",
              file=sys.stderr)
        return 1
    print(f"stamped the beacon onto {apply(arg)} file(s) — "
          "now run tools/generate_manuals.py")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
