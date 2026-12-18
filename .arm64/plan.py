"""Decide what the daily ARM64 sync builds (run by .github/workflows/arm64-sync.yml).

Reads the official repository (walidboulanouar/freefall) and this fork's
.arm64/state.json, and writes GitHub Actions outputs:
  stop       true when the official latest release already ships a Windows
             ARM64 installer: the sync is no longer needed
  targets    JSON list of builds: {"kind", "ref", "tag", "label"}
             - release: the official latest release tag, when this fork has
               no <tag>-arm64 release yet
             - nightly: the official main branch, when it moved since the last
               nightly build
  keepalive  true when state.json was last written more than 30 days ago
             (GitHub turns off scheduled workflows after 60 quiet days)
Standard library only. Needs GH_TOKEN and GITHUB_REPOSITORY.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

UPSTREAM = os.environ.get("UPSTREAM", "walidboulanouar/freefall")
OWN = os.environ["GITHUB_REPOSITORY"]
STATE = Path(__file__).with_name("state.json")


def api(path: str) -> dict | None:
    req = urllib.request.Request(
        f"https://api.github.com/{path}",
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {os.environ['GH_TOKEN']}",
            "X-GitHub-Api-Version": "2022-11-28",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def ships_arm64(release: dict | None) -> bool:
    for asset in (release or {}).get("assets", []):
        name = asset["name"].lower()
        if name.endswith(".msi") and ("arm64" in name or "aarch64" in name):
            return True
    return False


def main() -> int:
    state = json.loads(STATE.read_text()) if STATE.exists() else {}
    # A changed ARM64 patch rebuilds both the latest release and the nightly,
    # even when the official code has not moved.
    patch = hashlib.sha256(STATE.with_name("windows-arm64.patch").read_bytes()).hexdigest()
    rebuild = patch != state.get("patch_sha")
    latest = api(f"repos/{UPSTREAM}/releases/latest")
    stop = ships_arm64(latest)

    targets = []
    if not stop:
        if latest and not latest.get("draft"):
            tag = latest["tag_name"]
            if rebuild or api(f"repos/{OWN}/releases/tags/{tag}-arm64") is None:
                targets.append({"kind": "release", "ref": tag, "tag": f"{tag}-arm64", "label": tag})
        main_sha = api(f"repos/{UPSTREAM}/commits/main")["sha"]
        if rebuild or main_sha != state.get("nightly_sha"):
            targets.append(
                {"kind": "nightly", "ref": main_sha, "tag": "nightly-arm64", "label": f"main@{main_sha[:7]}"}
            )

    updated = state.get("updated")
    keepalive = not updated or (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(updated)) > dt.timedelta(
        days=30
    )

    out = {
        "stop": json.dumps(stop),
        "targets": json.dumps(targets),
        "keepalive": json.dumps(keepalive),
        "patch_sha": patch,
    }
    print(json.dumps(out, indent=2))
    if "GITHUB_OUTPUT" in os.environ:
        with open(os.environ["GITHUB_OUTPUT"], "a") as f:
            for k, v in out.items():
                f.write(f"{k}={v}\n")
    return 0


if __name__ == "__main__":
    sys.exit(main())
