"""The download page must never be pointed at a release you cannot download.

Sysible Server's v1.0.11 is the case. GitHub answered one of seven amd64 asset
uploads with a transient 500 part way through `sysible-server-amd64.iso.00.part`
(~1.9 GB). The build went red, and the release -- published three minutes
earlier by the arm64 run -- stayed PUBLIC carrying `.01.part`, both checksum
manifests and both signatures, and not `.00.part`. The amd64 image could not be
reassembled by anyone who downloaded it.

Handed that release, tools/build_release_json.py would have written a one-part
amd64 download and every existing check would have passed: there is a tag, there
are arches, there is at least one part, and its size is non-zero.
test_the_download_page_follows_the_release.py asserts exactly those things, and
not one of them is false here. The page would have offered `.01.part` and a
`cat` command, and `sha256sum -c` would have failed on the visitor's machine.

Nothing downstream was going to catch it either, which is why the refusal has to
live in the builder:

  * tests/ runs on push, but deploy.yml has no `needs:` on CI;
  * deploy.yml fires on this sync's `workflow_run` with types: [completed],
    which fires on failure too.

So a bad release-linux.json reaches Cloudflare whatever the tests say. The only
moment it can still be stopped is before it is written -- hence a builder that
exits non-zero and writes nothing, leaving the previous complete release in
place for the page to keep advertising.

Run: pytest tests/test_the_sync_refuses_an_incomplete_release.py
"""
import json
import pathlib
import re
import subprocess
import sys

import pytest

REPO = pathlib.Path(__file__).resolve().parents[1]
BUILDER = REPO / "tools" / "build_release_json.py"
SYNC = REPO / ".github/workflows/sync-linux-release.yml"


def _asset(name, size=1992294400, state="uploaded"):
    return {
        "name": name,
        "size": size,
        "state": state,
        "browser_download_url":
            "https://github.com/sysiblesoftware/Sysible-Workstation/releases/"
            "download/v1.0.14/" + name,
    }


def _release(assets, tag="v1.0.14"):
    return {
        "tag_name": tag,
        "name": "Sysible Workstation %s" % tag,
        "body": 'Sysible Workstation %s \u201cIgnition\u201d' % tag,
        "published_at": "2026-12-22T13:05:40Z",
        "html_url": "https://github.com/sysiblesoftware/Sysible-Workstation/"
                    "releases/tag/" + tag,
        "assets": assets,
    }


def _complete(arches=("amd64", "arm64"), parts=2):
    out = []
    for arch in arches:
        for i in range(parts):
            out.append(_asset("sysible-workstation-%s.iso.%02d.part" % (arch, i)))
        out.append(_asset("SHA256SUMS.%s" % arch, size=96))
        out.append(_asset("SHA256SUMS.%s.parts" % arch, size=312))
        out.append(_asset("SHA256SUMS.%s.gpg" % arch, size=228))
        out.append(_asset("SHA256SUMS.%s.parts.gpg" % arch, size=228))
        out.append(_asset("REASSEMBLE.%s.md" % arch, size=1094))
    return out


def build(release, *args):
    """Run the real builder the way the workflow does. -> (rc, stdout, stderr)"""
    proc = subprocess.run(
        [sys.executable, str(BUILDER), *args],
        input=json.dumps(release), capture_output=True, text=True)
    return proc.returncode, proc.stdout, proc.stderr


REQUIRE = ("--require-arches", "amd64,arm64")


# ---------------------------------------------------------------------------
# the green case -- without which everything below proves nothing
# ---------------------------------------------------------------------------
def test_a_complete_release_is_still_described():
    rc, out, err = build(_release(_complete()), *REQUIRE)
    assert rc == 0, err
    doc = json.loads(out)
    assert doc["tag"] == "v1.0.14"
    assert set(doc["arches"]) == {"amd64", "arm64"}
    assert len(doc["arches"]["amd64"]["parts"]) == 2
    assert doc["codename"] == "Ignition"


def test_the_committed_release_json_is_what_the_builder_produces():
    """The seed in the repo and this script must not drift apart; if they do,
    the next sync rewrites the page for reasons nobody asked for."""
    committed = json.loads((REPO / "release-linux.json").read_text(encoding="utf-8"))
    parts = {a: len(s["parts"]) for a, s in committed["arches"].items()}
    assert parts, committed
    # Rebuilt from a release of the same shape, it agrees on the structure.
    rc, out, _ = build(_release(_complete(parts=max(parts.values()))), *REQUIRE)
    assert rc == 0
    assert set(json.loads(out)["arches"]) == set(committed["arches"])


# ---------------------------------------------------------------------------
# v1.0.11, exactly
# ---------------------------------------------------------------------------
def test_a_missing_part_is_refused():
    """THE BUG. Drop `.00.part` and keep everything else, which is precisely
    what v1.0.11's amd64 half was."""
    assets = [a for a in _complete()
              if a["name"] != "sysible-workstation-amd64.iso.00.part"]
    rc, out, err = build(_release(assets), *REQUIRE)
    assert rc == 1, out
    assert out == "", "a release missing a part was still described"
    assert "amd64" in err and "part indices" in err, err
    assert "cannot be reassembled" in err


def test_a_gap_in_the_middle_is_refused():
    """00 and 02 present, 01 gone -- `cat *.part` yields a file of plausible
    size and wrong contents, which is worse than one that fails to download."""
    assets = [a for a in _complete(parts=3)
              if a["name"] != "sysible-workstation-amd64.iso.01.part"]
    rc, _, err = build(_release(assets), *REQUIRE)
    assert rc == 1
    assert "00, 02" in err, err


def test_an_upload_that_never_finished_is_not_linked():
    """GitHub leaves a partial asset in state `starter`: listed, not
    downloadable. Linking it hands a visitor a dead URL."""
    assets = _complete()
    for a in assets:
        if a["name"] == "sysible-workstation-amd64.iso.00.part":
            a["state"] = "starter"
    rc, out, err = build(_release(assets), *REQUIRE)
    assert rc == 1, out
    assert "state=starter" in err, err
    assert "never completed" in err


def test_a_zero_byte_part_is_refused():
    assets = _complete()
    for a in assets:
        if a["name"] == "sysible-workstation-arm64.iso.01.part":
            a["size"] = 0
    rc, _, err = build(_release(assets), *REQUIRE)
    assert rc == 1
    assert "arm64" in err and "size 0" in err, err


def test_a_part_with_no_size_at_all_is_refused():
    """`"size": null` would reach the page as null and break the existing
    `p["size"] > 0` guard with a TypeError rather than a clear failure."""
    assets = _complete()
    for a in assets:
        if a["name"] == "sysible-workstation-amd64.iso.00.part":
            a["size"] = None
    rc, _, err = build(_release(assets), *REQUIRE)
    assert rc == 1
    assert "size None" in err, err


# ---------------------------------------------------------------------------
# the things a visitor needs in order to trust the download
# ---------------------------------------------------------------------------
@pytest.mark.parametrize("missing,needle", [
    ("SHA256SUMS.amd64", "SHA256SUMS.amd64 is not on the release"),
    ("SHA256SUMS.amd64.parts", "SHA256SUMS.amd64.parts is not on the release"),
    ("REASSEMBLE.amd64.md", "REASSEMBLE.amd64.md is not on the release"),
])
def test_a_release_without_its_manifests_is_refused(missing, needle):
    assets = [a for a in _complete() if a["name"] != missing]
    rc, _, err = build(_release(assets), *REQUIRE)
    assert rc == 1, err
    assert needle in err, err


def test_one_architecture_is_refused_when_both_are_required():
    """A release published by two separate runs can land half done. The page
    would then quietly offer one architecture -- and because the sync commits
    before CI reports, it would already be live."""
    rc, _, err = build(_release(_complete(arches=("amd64",))), *REQUIRE)
    assert rc == 1
    assert "arm64 was required" in err, err


def test_without_require_arches_a_single_arch_release_is_allowed():
    """The architecture policy belongs to the caller, not to this script: it
    is stated in the workflow where somebody can see it."""
    rc, out, err = build(_release(_complete(arches=("amd64",))))
    assert rc == 0, err
    assert set(json.loads(out)["arches"]) == {"amd64"}


def test_an_untagged_release_is_refused():
    rc, _, err = build(_release(_complete(), tag=""), *REQUIRE)
    assert rc == 1
    assert "no tag_name" in err


def test_a_release_with_nothing_downloadable_is_refused():
    rc, out, err = build(_release([]), *REQUIRE)
    assert rc == 1, out
    assert "no architecture has any downloadable asset" in err


def test_every_fault_is_reported_not_just_the_first():
    """Somebody reading a failed sync should learn everything wrong with the
    release, not rerun it discovering one fault at a time."""
    assets = [a for a in _complete()
              if a["name"] not in ("sysible-workstation-amd64.iso.00.part",
                                   "REASSEMBLE.arm64.md")]
    rc, _, err = build(_release(assets), *REQUIRE)
    assert rc == 1
    assert "part indices" in err and "REASSEMBLE.arm64.md" in err, err


# ---------------------------------------------------------------------------
# and the workflow has to actually ask for it
# ---------------------------------------------------------------------------
def test_the_sync_workflow_requires_both_architectures():
    """The builder defaults to accepting a single-arch release, so the guard is
    only in force if the workflow passes the flag."""
    s = SYNC.read_text(encoding="utf-8")
    assert re.search(r"--require-arches\s+amd64,arm64", s), (
        "sync-linux-release.yml does not pass --require-arches, so a half-done "
        "two-run publish would sync and go live offering one architecture")


def test_the_sync_still_refuses_to_overwrite_on_failure():
    """The whole design rests on this: the builder writes to a .new file and the
    step only moves it into place on success."""
    s = SYNC.read_text(encoding="utf-8")
    assert "release-linux.json.new" in s
    assert re.search(r"mv release-linux\.json\.new release-linux\.json", s)
    assert "set -euo pipefail" in s, (
        "without set -e a non-zero builder would not stop the mv, and the "
        "refusal would achieve nothing")
