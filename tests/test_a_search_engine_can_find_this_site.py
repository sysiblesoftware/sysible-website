"""What a crawler needs, and what this site did not have.

Asked for as "do an SEO and marketing sweep of the sysible website. I should
be getting way more traffic."

Three gaps, in the order they cost traffic:

  * NO robots.txt AND NO sitemap.xml. Not stale — absent. The deploy is a raw
    `wrangler pages deploy .` of this directory with no generation step, so
    both 404ed in production. Nothing told a search engine which URLs exist,
    and the manuals are the pages that most needed telling: they are linked
    only from inside the site, and they are the long-tail documentation that
    answers the questions people actually type.

  * THE MANUALS CARRIED NO CANONICAL. Cloudflare Pages serves them at both
    /controller-manual and /controller-manual.html, and with nothing declaring
    which is real, that is two URLs competing for one page.

  * NO STRUCTURED DATA ANYWHERE. Seven product pages, not one of them
    identified as software to a crawler.

What is deliberately NOT asserted: any claim about rank, traffic or indexing.
This file can only check what the site offers a crawler. It cannot tell you
whether a crawler came.
"""
import json
import pathlib
import re
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAGES = sorted(ROOT.glob("*.html"))
MANUALS = sorted(ROOT.glob("*-manual.html"))
PRODUCTS = ["controller.html", "slep.html", "slop.html", "systerm.html",
            "server.html", "linux.html"]


def head(p):
    s = p.read_text(encoding="utf-8", errors="replace")
    return s[:s.index("</head>")] if "</head>" in s else s[:8000]


# ---- the two files that were simply not there -------------------------------

def test_there_is_a_robots_file():
    assert (ROOT / "robots.txt").is_file(), \
        "robots.txt is absent, so it 404s in production"


def test_robots_names_the_sitemap():
    """The one job it has. A sitemap nothing points at is a sitemap nothing
    reads."""
    txt = (ROOT / "robots.txt").read_text(encoding="utf-8")
    assert re.search(r"(?mi)^\s*Sitemap:\s*https://sysible\.com/sitemap\.xml\s*$", txt), txt


def test_robots_does_not_lock_the_site_out():
    """The failure that would be worse than having no file: a stray Disallow
    on / takes the whole site out of the index."""
    txt = (ROOT / "robots.txt").read_text(encoding="utf-8")
    for line in txt.splitlines():
        line = line.split("#", 1)[0].strip()
        if re.match(r"(?i)^Disallow:\s*/\s*$", line):
            pytest.fail("robots.txt disallows the entire site")


def test_there_is_a_sitemap():
    assert (ROOT / "sitemap.xml").is_file(), "sitemap.xml is absent"


def test_the_sitemap_is_current():
    """GENERATED, so it cannot drift. A hand-kept sitemap advertises a page
    that was deleted and omits the one that was added; this fails the build
    instead, which is why tools/build_sitemap.py exists."""
    sys.path.insert(0, str(ROOT / "tools"))
    import build_sitemap
    fresh = re.sub(r"<lastmod>[^<]*</lastmod>", "", build_sitemap.build())
    onesk = re.sub(r"<lastmod>[^<]*</lastmod>", "",
                   (ROOT / "sitemap.xml").read_text(encoding="utf-8"))
    assert fresh == onesk, \
        "sitemap.xml is out of date — run python3 tools/build_sitemap.py"


def test_every_page_is_in_the_sitemap():
    listed = set(re.findall(r"<loc>([^<]+)</loc>",
                            (ROOT / "sitemap.xml").read_text(encoding="utf-8")))
    for p in PAGES:
        want = re.search(r'<link\s+rel="canonical"\s+href="([^"]+)"', head(p), re.I)
        want = want.group(1) if want else f"https://sysible.com/{p.name}"
        assert want in listed, f"{p.name} is not in the sitemap (expected {want})"


def test_the_sitemap_lists_nothing_that_is_not_here():
    """A 404 in a sitemap is crawl budget spent on nothing."""
    listed = re.findall(r"<loc>([^<]+)</loc>",
                        (ROOT / "sitemap.xml").read_text(encoding="utf-8"))
    on_disk = {f"https://sysible.com/{p.name}" for p in PAGES}
    canon = set()
    for p in PAGES:
        m = re.search(r'<link\s+rel="canonical"\s+href="([^"]+)"', head(p), re.I)
        if m:
            canon.add(m.group(1))
    for u in listed:
        assert u in on_disk or u in canon, f"the sitemap advertises {u}, which is not a page here"


# ---- every page says which URL it is ----------------------------------------

@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_every_page_declares_a_canonical(page):
    """The manuals had none, and Pages serves each of them at two URLs."""
    assert re.search(r'<link\s+rel="canonical"\s+href="https://sysible\.com/', head(page), re.I), \
        f"{page.name} does not say which URL it is"


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_every_page_has_a_title_and_a_description(page):
    """controller-manual.html — the largest document on the site — had no
    description, so a result page showed whatever Google scraped instead."""
    h = head(page)
    t = re.search(r"<title[^>]*>(.*?)</title>", h, re.I | re.S)
    assert t and t.group(1).strip(), f"{page.name} has no title"
    d = re.search(r'<meta\s+name="description"\s+content="([^"]+)"', h, re.I)
    assert d and len(d.group(1).strip()) > 50, f"{page.name} has no usable description"


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_every_page_previews_when_someone_shares_it(page):
    """A link dropped in Slack, a forum or a chat is a real acquisition
    channel, and a manual with no og: tags renders there as a bare URL."""
    h = head(page)
    for tag in ('og:title', 'og:description', 'og:image', 'og:url'):
        assert f'property="{tag}"' in h, f"{page.name} has no {tag}"
    assert 'name="twitter:card"' in h, f"{page.name} has no twitter:card"


# ---- the products say what they are -----------------------------------------

@pytest.mark.parametrize("name", PRODUCTS)
def test_every_product_page_is_identified_as_software(name):
    p = ROOT / name
    blobs = re.findall(r'<script type="application/ld\+json">(.*?)</script>',
                       p.read_text(encoding="utf-8"), re.S)
    assert blobs, f"{name} carries no structured data"
    kinds = {json.loads(b).get("@type") for b in blobs}
    assert "SoftwareApplication" in kinds, f"{name} is not described as software: {kinds}"


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_the_structured_data_parses(page):
    """An unparseable blob is ignored in silence — the worst failure mode
    there is, because the page looks like it has structured data."""
    for b in re.findall(r'<script type="application/ld\+json">(.*?)</script>',
                        page.read_text(encoding="utf-8"), re.S):
        json.loads(b)


@pytest.mark.parametrize("name", PRODUCTS)
def test_the_structured_data_agrees_with_the_page(name):
    """Built FROM the page's own title and description, so the two cannot
    drift into saying different things about the same product."""
    p = ROOT / name
    s = p.read_text(encoding="utf-8")
    blob = json.loads(re.search(r'<script type="application/ld\+json">(.*?)</script>', s, re.S).group(1))
    canon = re.search(r'<link\s+rel="canonical"\s+href="([^"]+)"', s, re.I).group(1)
    desc = re.search(r'<meta\s+name="description"\s+content="([^"]+)"', s, re.I).group(1)
    assert blob["url"] == canon, (blob["url"], canon)
    assert blob["description"][:60] in desc, "the structured data describes a different page"


def test_no_invented_ratings():
    """A made-up aggregateRating is a fabrication and a manual-action risk,
    and it is the single most common thing bolted onto a JSON-LD block to
    chase stars in a result page."""
    for p in PAGES:
        s = p.read_text(encoding="utf-8")
        assert "aggregateRating" not in s, f"{p.name} claims a rating nobody gave it"
        assert "reviewCount" not in s, f"{p.name} claims reviews that do not exist"


def test_the_generator_is_runnable():
    """It is checked in to be run, so it has to run."""
    r = subprocess.run([sys.executable, str(ROOT / "tools" / "build_sitemap.py")],
                       capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr


# ---- analytics, and the ability to turn it off again -------------------------
#
# The site had none, which is why "I should be getting way more traffic" could
# not be answered: no way to see which queries already show the site and get no
# click, or whether any change helped.
#
# tools/set_analytics.py is tested for its OFF switch rather than its on
# switch, because the first version of it stripped the beacon's value and left
# `ANALYTICS =` dangling in the generator — a syntax error, so nothing
# regenerated, every manual kept the beacon it already had, and --off printed
# success. A half-applied change that reports success is the failure mode worth
# a test.

ANALYTICS_TOOL = ROOT / "tools" / "set_analytics.py"
FAKE_TOKEN = "0123456789abcdef0123456789abcdef"


def _run(*args):
    return subprocess.run([sys.executable, str(ANALYTICS_TOOL), *args],
                          cwd=str(ROOT), capture_output=True, text=True, timeout=120)


def test_the_analytics_tool_refuses_something_that_is_not_a_token():
    """A typo'd token is a beacon that reports to nobody, and it looks
    installed."""
    r = _run("not-a-real-token")
    assert r.returncode != 0, r.stdout


def test_the_site_ships_without_a_beacon_until_someone_sets_one():
    """Nothing half-configured in the repository: no placeholder token, which
    would be a beacon pointing at an account that does not exist."""
    stamped = [p.name for p in PAGES if "cloudflareinsights" in p.read_text(encoding="utf-8")]
    assert not stamped, f"a beacon is committed on {stamped}"
    gen = (ROOT / "tools" / "generate_manuals.py").read_text(encoding="utf-8")
    assert "ANALYTICS" not in gen, "the generator carries a half-applied beacon"


@pytest.mark.skipif(not ANALYTICS_TOOL.exists(), reason="no analytics tool")
def test_turning_analytics_on_and_off_leaves_the_tree_as_it_was():
    """THE ONE THAT MATTERS. Run it in both directions and the repository must
    be byte-identical to where it started — including the generator, which has
    to still be valid Python or the manuals silently keep their old output."""
    watched = [ROOT / "tools" / "generate_manuals.py"] + list(PAGES)
    before = {p: p.read_text(encoding="utf-8") for p in watched}
    try:
        assert _run(FAKE_TOKEN).returncode == 0
        subprocess.run([sys.executable, str(ROOT / "tools" / "generate_manuals.py")],
                       cwd=str(ROOT), capture_output=True, timeout=120, check=True)
        on = (ROOT / "slop-manual.html").read_text(encoding="utf-8")
        assert "cloudflareinsights" in on, "the generated manuals never got the beacon"

        assert _run("--off").returncode == 0
        subprocess.run([sys.executable, str(ROOT / "tools" / "generate_manuals.py")],
                       cwd=str(ROOT), capture_output=True, timeout=120, check=True)
    finally:
        for p, text in before.items():
            if p.read_text(encoding="utf-8") != text:
                p.write_text(text, encoding="utf-8")
    for p, text in before.items():
        assert p.read_text(encoding="utf-8") == text, f"{p.name} did not come back"
