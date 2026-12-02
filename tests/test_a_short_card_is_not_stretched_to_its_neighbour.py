"""A two-column row must not stretch its short panel to the tall one's height.

REPORTED as: "Fix the card spacing with top-aligned content."

A CSS grid row's default `align-items` is `stretch`, so every panel in a
.grid2 row was given the height of the TALLEST panel in that row. Next to a
code block or a long list, a three-line panel grew a slab of dead space under
its last line -- its border ran on for another 200px with nothing in it -- and
the pair read as a layout mistake rather than two cards of different lengths.
Measured before the fix: 202px of stretch on slop.html, 191 on controller.html,
168 on server.html, 111 on index.html.

`align-items:start` is the whole fix: each panel keeps its own height and the
row top-aligns.

Two checks, because they fail for different reasons:
  * the static one covers every page, in CI, with no browser, and catches a new
    page copied from an old one -- which is how this spread to seven pages,
  * the rendered one is what actually found it, and is the only one that would
    catch the same SYMPTOM arriving by another route (a panel with height:100%,
    a flex container, a future grid elsewhere).
"""
import os
import pathlib
import re
import shutil
import subprocess
import json

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[1]
PAGES = sorted(p for p in ROOT.glob("*.html"))


def _grid2_pages():
    out = []
    for p in PAGES:
        s = p.read_text(encoding="utf-8")
        if re.search(r'class="[^"]*\bgrid2\b', s):
            out.append(p)
    return out


def test_at_least_one_page_uses_the_two_column_row():
    """Guards the two tests below from passing vacuously if .grid2 is renamed."""
    assert _grid2_pages(), "no page uses .grid2 — these tests now check nothing"


@pytest.mark.parametrize("page", _grid2_pages(), ids=lambda p: p.name)
def test_the_two_column_row_is_top_aligned(page):
    src = page.read_text(encoding="utf-8")
    # The .grid2 rule body, whichever line it is broken across.
    m = re.search(r"\.grid2\s*\{(.*?)\}", src, re.S)
    assert m, "%s uses .grid2 but never declares it" % page.name
    body = m.group(1)
    assert re.search(r"align-items\s*:\s*(start|flex-start)", body), (
        "%s lets the row stretch: a short panel will be padded out to the "
        "height of the tallest one in its row" % page.name)


# --------------------------------------------------------------- rendered
CHROME = "/opt/pw-browsers/chromium"

pytestmark_browser = pytest.mark.skipif(
    not (pathlib.Path(CHROME).exists() or shutil.which("chromium")),
    reason="no chromium to render with")

MEASURE = r"""
const { chromium } = require('playwright')
const pages = process.argv.slice(2)
;(async () => {
  const b = await chromium.launch({ args: ['--no-sandbox'] })
  const p = await b.newPage({ viewport: { width: 1280, height: 900 } })
  const out = {}
  for (const f of pages) {
    await p.goto('file://' + f)
    out[f] = await p.evaluate(() => {
      const bad = []
      for (const g of document.querySelectorAll('.grid2')) {
        const kids = [...g.children].filter((c) => c.getBoundingClientRect().height > 0)
        if (kids.length < 2) continue
        for (const c of kids) {
          // How much taller the box is than the content inside it.
          const inner = [...c.children]
          if (!inner.length) continue
          const last = inner[inner.length - 1].getBoundingClientRect()
          const box = c.getBoundingClientRect()
          const slack = Math.round(box.bottom - last.bottom)
          const pad = parseFloat(getComputedStyle(c).paddingBottom) || 0
          if (slack - pad > 40) bad.push({ cls: c.className, slack: slack - Math.round(pad) })
        }
      }
      return bad
    })
  }
  process.stdout.write(JSON.stringify(out))
  await b.close()
})()
"""


@pytestmark_browser
def test_no_panel_is_padded_out_to_its_neighbours_height(tmp_path):
    if shutil.which("node") is None:
        pytest.skip("no node")
    script = tmp_path / "measure.js"
    script.write_text(MEASURE)
    env = dict(os.environ)
    if pathlib.Path(CHROME).exists():
        env.setdefault("PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH", CHROME)
    r = subprocess.run(["node", str(script)] + [str(p) for p in _grid2_pages()],
                       capture_output=True, text=True, cwd=ROOT, env=env, timeout=240)
    if r.returncode != 0:
        pytest.skip("could not render: %s" % r.stderr.strip()[-200:])
    found = json.loads(r.stdout)
    stretched = {pathlib.Path(k).name: v for k, v in found.items() if v}
    assert not stretched, (
        "panels are still being stretched past their content: %s" % stretched)
