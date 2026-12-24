"""An in-page link that points at an id nothing has.

Found by making it. Reordering the home page's sections sliced on the
<section> tags alone — and `<span id="download">`, the anchor marking the top
of the run of installable images, sits BETWEEN two sections, not inside
either. It was dropped, and both the hero's primary green button and the
nav's "Download" item were left pointing at an id that no longer existed
anywhere on the page.

Nothing failed. Every one of the 282 tests passed, the page rendered
perfectly, and the most prominent button on the site silently did nothing.
That is the whole argument for this file: a dead in-page link has no visible
symptom until somebody clicks it and the page just sits there.

Checked for every page, not just the one that broke, because the next reorder
will be somewhere else.
"""
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAGES = sorted(ROOT.glob("*.html"))


def _ids(src):
    return set(re.findall(r'id="([^"]+)"', src))


def _fragment_links(src):
    # Same-page fragments only: href="#thing". Not "#" on its own, which is a
    # deliberate no-op, and not cross-page links, which the next test covers.
    return {m for m in re.findall(r'href="#([^"]*)"', src) if m}


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_every_in_page_link_lands_on_something(page):
    src = page.read_text(encoding="utf-8", errors="replace")
    ids = _ids(src)
    dead = sorted(f for f in _fragment_links(src) if f not in ids)
    assert not dead, (
        f"{page.name} links to {dead}, and nothing on the page has that id — "
        "the link does nothing when clicked")


@pytest.mark.parametrize("page", PAGES, ids=lambda p: p.name)
def test_no_id_is_declared_twice(page):
    """Two elements with one id makes the link land on whichever comes first,
    which is a coin toss nobody intended."""
    src = page.read_text(encoding="utf-8", errors="replace")
    found = re.findall(r'id="([^"]+)"', src)
    dupes = sorted({i for i in found if found.count(i) > 1})
    assert not dupes, f"{page.name} declares {dupes} more than once"


def test_links_between_pages_reach_a_real_file():
    """A /slop or /controller-manual.html that is not there is a 404 the site
    links to itself."""
    served = {p.name for p in PAGES} | {p.name.replace(".html", "") for p in PAGES}
    served |= {"", "/"}
    missing = {}
    for page in PAGES:
        src = page.read_text(encoding="utf-8", errors="replace")
        for href in re.findall(r'href="(/[^"#?]*)"', src):
            target = href.lstrip("/")
            if target in served:
                continue
            # Real files that are not pages: assets, keys, the feed.
            if (ROOT / target).exists():
                continue
            missing.setdefault(page.name, set()).add(href)
    assert not missing, f"links to nothing: { {k: sorted(v) for k, v in missing.items()} }"
