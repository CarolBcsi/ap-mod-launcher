"""Create and verify the GitHub Release and its downloadable assets.

This deliberately treats a tag without a GitHub Release as incomplete. Authentication
uses GITHUB_TOKEN or the existing Git Credential Manager entry for github.com; secrets
are never printed.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import mimetypes
import os
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
_version_ns: dict = {}
exec((ROOT / "src" / "ap_modding" / "version.py").read_text(encoding="utf-8"), _version_ns)
VERSION = _version_ns["VERSION"]


def credential() -> str:
    if os.environ.get("GITHUB_TOKEN"):
        return os.environ["GITHUB_TOKEN"]
    proc = subprocess.run(
        ["git", "credential", "fill"],
        input="protocol=https\nhost=github.com\n\n",
        text=True,
        capture_output=True,
        check=False,
    )
    values = dict(line.split("=", 1) for line in proc.stdout.splitlines() if "=" in line)
    if proc.returncode or not values.get("password"):
        raise RuntimeError("GitHub credentials were not found (set GITHUB_TOKEN or sign in to Git)")
    return values["password"]


class GitHub:
    def __init__(self, repo: str, token: str):
        self.repo = repo
        self.token = token

    def request(self, method: str, path: str, data=None, content_type="application/json"):
        body = None
        if data is not None:  # a file's bytes as they are (also a .json asset), else JSON
            body = data if isinstance(data, (bytes, bytearray)) else json.dumps(data).encode()
        request = urllib.request.Request(
            path if path.startswith("https://") else "https://api.github.com" + path,
            data=body,
            method=method,
            headers={
                "Accept": "application/vnd.github+json",
                "Authorization": f"Bearer {self.token}",
                "X-GitHub-Api-Version": "2022-11-28",
                "Content-Type": content_type,
                "User-Agent": "ap-mod-launcher-release",
            },
        )
        try:
            with urllib.request.urlopen(request) as response:
                raw = response.read()
                return json.loads(raw) if raw else None
        except urllib.error.HTTPError as exc:
            if exc.code == 404:
                return None
            detail = exc.read().decode("utf-8", "replace")
            raise RuntimeError(f"GitHub API {method} {path} failed ({exc.code}): {detail}") from exc

    def release(self, tag: str):
        quoted = urllib.parse.quote(tag, safe="")
        return self.request("GET", f"/repos/{self.repo}/releases/tags/{quoted}")

    def latest(self):
        return self.request("GET", f"/repos/{self.repo}/releases/latest")


def verify_release(api: GitHub, tag: str, assets: list[Path]) -> dict:
    release = api.release(tag)
    if not release or release.get("draft") or release.get("prerelease"):
        raise RuntimeError(f"{tag} has no published GitHub Release")
    latest = api.latest()
    if not latest or latest.get("tag_name") != tag:
        raise RuntimeError(f"{tag} is published but is not GitHub's latest release")
    remote = {asset["name"]: asset for asset in release.get("assets", [])}
    for path in assets:
        asset = remote.get(path.name)
        if not asset or asset.get("size") != path.stat().st_size:
            raise RuntimeError(f"release asset is missing or has the wrong size: {path.name}")
        digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
        if asset.get("digest") and asset["digest"] != digest:
            raise RuntimeError(f"release asset differs from the local file: {path.name}")
    return release


def upload_asset(api: GitHub, release_id: int, path: Path, attempts: int = 3) -> None:
    """Upload one asset. An asset with the same sha256 that finished uploading (in an
    earlier, interrupted run, or a try whose answer was lost) is kept; anything else under
    that name is replaced. A dropped connection is retried."""
    digest = "sha256:" + hashlib.sha256(path.read_bytes()).hexdigest()
    for attempt in range(1, attempts + 1):
        assets = api.request("GET", f"/repos/{api.repo}/releases/{release_id}/assets?per_page=100")
        found = next((a for a in assets or [] if a["name"] == path.name), None)
        if found and found.get("state") == "uploaded" and found.get("digest") == digest:
            print(f"  {path.name}: already uploaded")
            return
        if found:
            api.request("DELETE", f"/repos/{api.repo}/releases/assets/{found['id']}")
        query = urllib.parse.urlencode({"name": path.name})
        content_type = mimetypes.guess_type(path.name)[0] or "application/octet-stream"
        upload = f"https://uploads.github.com/repos/{api.repo}/releases/{release_id}/assets?{query}"
        try:
            api.request("POST", upload, path.read_bytes(), content_type)
            print(f"  {path.name}: uploaded")
            return
        except (urllib.error.URLError, ConnectionError, TimeoutError) as exc:
            if attempt == attempts:
                raise
            print(f"  {path.name}: upload interrupted ({exc}), trying again")
            time.sleep(10 * attempt)


def publish(api: GitHub, tag: str, title: str, notes: str, assets: list[Path]) -> dict:
    """A new release stays a draft until every asset is up: the launchers' update check
    (selfupdate.py) only sees published releases, so nobody gets a half-uploaded one."""
    release = api.release(tag) or next(
        (
            r
            for r in api.request("GET", f"/repos/{api.repo}/releases?per_page=100") or []
            if r.get("draft") and r.get("tag_name") == tag
        ),
        None,
    )  # a draft left by an earlier, interrupted run
    payload = {"tag_name": tag, "name": title, "body": notes, "prerelease": False}
    if release:
        release = api.request("PATCH", f"/repos/{api.repo}/releases/{release['id']}", payload)
    else:
        release = api.request("POST", f"/repos/{api.repo}/releases", {**payload, "draft": True})
    for path in assets:
        upload_asset(api, release["id"], path)
    api.request(
        "PATCH",
        f"/repos/{api.repo}/releases/{release['id']}",
        {"draft": False, "make_latest": "true"},
    )
    return verify_release(api, tag, assets)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", default="ph1-st/ap-mod-launcher")
    parser.add_argument("--tag", default=f"v{VERSION}")
    parser.add_argument("--title", default=f"AP Mod Launcher {VERSION}")
    parser.add_argument("--notes", type=Path, default=ROOT / "docs" / f"RELEASE_NOTES_{VERSION}.md")
    parser.add_argument("--asset", type=Path, action="append", required=True)
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()
    missing = [str(path) for path in [args.notes, *args.asset] if not path.is_file()]
    if missing:
        parser.error("missing file(s): " + ", ".join(missing))
    api = GitHub(args.repo, credential())
    if args.check:
        release = verify_release(api, args.tag, args.asset)
    else:
        release = publish(
            api, args.tag, args.title, args.notes.read_text(encoding="utf-8"), args.asset
        )
    print(f"Verified GitHub Release: {release['html_url']}")
    for asset in release.get("assets", []):
        if any(asset["name"] == path.name for path in args.asset):
            print(f"  {asset['name']} ({asset['size']} bytes)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
