#!/usr/bin/env python3
"""Turn a GitHub "release" API object into the compact release-linux.json the
download page reads.

Reads the raw release JSON (the payload of
`/repos/<owner>/<repo>/releases/latest`) on stdin and writes the derived,
deterministically-serialized document on stdout. Run the same way in CI and
locally so the committed seed and the workflow output stay byte-identical:

    curl -sSL -H 'Accept: application/vnd.github+json' \
      https://api.github.com/repos/sysiblesoftware/Sysible-Workstation/releases/latest \
      | python3 tools/build_release_json.py > release-linux.json

IT FAILS CLOSED on a release it cannot describe honestly, and that is the point.

This used to list whatever assets the release happened to have. Sysible Server's
v1.0.11 shows why that is not enough: GitHub returned a transient 500 part way
through uploading `sysible-server-amd64.iso.00.part`, the build went red, and
the release stayed PUBLIC carrying `.01.part` and not `.00.part`. Handed that,
this script would have emitted a one-part amd64 download, every existing check
would have passed -- a tag, an arch, one part, a non-zero size -- and the page
would have offered a file that cannot be reassembled into anything.

Nothing downstream would have caught it either. tests/ does run on push, but
deploy.yml has no `needs:` on CI and fires on the sync's `workflow_run`
completion regardless of conclusion, so a bad release-linux.json reaches
Cloudflare whatever the tests say. Refusing to write one is the only point in
the chain where it can still be stopped.

So a release must be COMPLETE per architecture or nothing is written:

  * assets still in state `starter` are ignored -- a failed upload leaves one
    behind, listed and not downloadable;
  * part indices must run 00, 01, ... with no gap (v1.0.11's hole exactly);
  * every part must carry a positive byte size;
  * the checksum manifests and the REASSEMBLE note must be there, since
    without them the parts cannot be verified or joined;
  * and --require-arches names the architectures a release must offer, so a
    half-done two-run publish fails here rather than quietly dropping one.

On refusal it exits non-zero and writes nothing. The workflow runs under
`set -euo pipefail` and only `mv`s the new file into place on success, so the
download page keeps pointing at the last release that WAS complete.
"""
import argparse
import json
import re
import sys

PART_RE = re.compile(r"^(?P<iso>.+\.iso)\.(?P<idx>\d+)\.part$")
SUMS_RE = re.compile(r"^SHA256SUMS\.(?P<arch>amd64|arm64)$")
PARTSUMS_RE = re.compile(r"^SHA256SUMS\.(?P<arch>amd64|arm64)\.parts$")
REASSEMBLE_RE = re.compile(r"^REASSEMBLE\.(?P<arch>amd64|arm64)\.md$")
CODENAME_RE = re.compile(r"[“”\"']([A-Za-z][A-Za-z0-9 ]+)[“”\"']")


def arch_of(name):
    if "arm64" in name or "aarch64" in name:
        return "arm64"
    if "amd64" in name or "x86_64" in name or "x86-64" in name:
        return "amd64"
    return None


def complaints(tag, arches, require_arches, unfinished):
    """Everything wrong with this release, in plain words, or [] if it is sound.

    Returns a list rather than raising at the first problem: somebody reading a
    failed sync wants to know everything that is wrong with the release, not to
    rerun it five times discovering one fault at a time.
    """
    out = []
    if not tag:
        out.append("the release has no tag_name")
    if not arches:
        out.append("no architecture has any downloadable asset")

    for arch in sorted(arches):
        spec = arches[arch]
        parts = spec["parts"]
        if not parts:
            out.append("%s: no .part files" % arch)
        else:
            # The v1.0.11 check. A lost part leaves the indices with a hole, or
            # starting above zero, and `cat *.part > image.iso` then produces a
            # file that is the right shape and the wrong contents.
            idx = sorted(int(PART_RE.match(p["name"]).group("idx")) for p in parts)
            if idx != list(range(len(idx))):
                have = ", ".join("%02d" % i for i in idx)
                out.append(
                    "%s: part indices are [%s] -- they must start at 00 and run "
                    "consecutively, so at least one part is missing from the "
                    "release and the ISO cannot be reassembled" % (arch, have))
            for part in parts:
                size = part.get("size")
                if not isinstance(size, int) or size <= 0:
                    out.append("%s: %s has size %r" % (arch, part["name"], size))

        if not spec["iso"]:
            out.append("%s: no .part file named the ISO it belongs to" % arch)
        for key, what in (("sums", "SHA256SUMS.%s" % arch),
                          ("partsSums", "SHA256SUMS.%s.parts" % arch),
                          ("reassemble", "REASSEMBLE.%s.md" % arch)):
            if not spec[key]:
                out.append(
                    "%s: %s is not on the release, so the download cannot be "
                    "verified or joined" % (arch, what))

    for arch in require_arches:
        if arch not in arches:
            out.append(
                "%s was required and is not on the release -- a release cut by "
                "two separate runs can land half done, and the page would then "
                "quietly offer one architecture" % arch)

    if out and unfinished:
        out.append("assets ignored because their upload never completed: %s"
                   % ", ".join(sorted(unfinished)))
    return out


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--require-arches", default="",
                    help="comma-separated architectures this release must "
                         "offer, e.g. amd64,arm64. Empty means accept whatever "
                         "complete architectures the release has.")
    args = ap.parse_args()
    require_arches = [a for a in (x.strip() for x in args.require_arches.split(",")) if a]

    rel = json.load(sys.stdin)
    tag = rel.get("tag_name") or ""
    version = tag[1:] if tag.startswith("v") else tag

    codename = ""
    m = CODENAME_RE.search(rel.get("body") or "")
    if m:
        codename = m.group(1).strip()

    arches = {}

    def arch_entry(arch):
        return arches.setdefault(
            arch,
            {"iso": "", "parts": [], "sums": None, "partsSums": None, "reassemble": None},
        )

    unfinished = []
    for a in rel.get("assets", []):
        name = a.get("name") or ""
        url = a.get("browser_download_url") or ""
        arch = arch_of(name)
        if arch is None:
            continue
        # GitHub leaves a partial asset behind in state `starter` when an upload
        # dies: it is listed, it is not downloadable, and linking to it gives a
        # visitor a dead URL. Treat it as absent -- the completeness checks
        # below then report the hole it leaves, rather than this passing a
        # broken link through as if it were a file.
        state = a.get("state")
        if state is not None and state != "uploaded":
            unfinished.append("%s (state=%s)" % (name, state))
            continue
        entry = arch_entry(arch)
        pm = PART_RE.match(name)
        if pm:
            entry["iso"] = pm.group("iso")
            entry["parts"].append({"name": name, "url": url, "size": a.get("size")})
        elif PARTSUMS_RE.match(name):
            entry["partsSums"] = {"name": name, "url": url}
        elif SUMS_RE.match(name):
            entry["sums"] = {"name": name, "url": url}
        elif REASSEMBLE_RE.match(name):
            entry["reassemble"] = {"name": name, "url": url}

    for entry in arches.values():
        entry["parts"].sort(key=lambda p: p["name"])

    bad = complaints(tag, arches, require_arches, unfinished)
    if bad:
        sys.stderr.write(
            "refusing to describe release %s as a download:\n%s\n\n"
            "Nothing was written, so the download page keeps pointing at the "
            "last complete release. Fix the release (re-run its publish job to "
            "upload what is missing) and run this again.\n"
            % (tag or "<untagged>", "\n".join("  - " + b for b in bad)))
        return 1

    doc = {
        "version": version,
        "tag": tag,
        "codename": codename,
        "name": rel.get("name") or "",
        "published_at": rel.get("published_at") or "",
        "html_url": rel.get("html_url") or "",
        "arches": arches,
    }
    json.dump(doc, sys.stdout, indent=2, sort_keys=True, ensure_ascii=False)
    sys.stdout.write("\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
