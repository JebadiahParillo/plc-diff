"""plc-diff ci: diff the exports a PR changed and post one sticky comment.

The only part that runs git.
"""
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import plcmodel
from plcdiff.diff import diff
from plcdiff.hosts import MARKER, GitHubHost, upsert
from plcdiff.render import render


def _git(repo, *args, binary=False):
    out = subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True)
    return out.stdout if binary else out.stdout.decode()


def _snapshot(repo, rev, files, dest: Path):
    """Write each file as it is at `rev` (if it exists there) under dest."""
    for name in files:
        try:
            data = _git(repo, "show", f"{rev}:{name}", binary=True)
        except subprocess.CalledProcessError:
            continue  # added or deleted in this PR
        target = dest / name
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)


def run_ci(repo, base, head, paths, host=None) -> str:
    """Diff exports changed between base and head; upsert the comment."""
    changed = _git(repo, "diff", "--name-only", f"{base}...{head}", "--", *paths).split()
    with tempfile.TemporaryDirectory() as tmp:
        old_dir, new_dir = Path(tmp, "old"), Path(tmp, "new")
        old_dir.mkdir()
        new_dir.mkdir()
        _snapshot(repo, base, changed, old_dir)
        _snapshot(repo, head, changed, new_dir)
        body = MARKER + "\n" + render(diff(plcmodel.load([old_dir]), plcmodel.load([new_dir])))
    if host is not None:
        upsert(host, body)
    return body


def run_from_env(base, head, paths, dry_run=False) -> int:
    """Read the PR from the CI environment (GitHub Actions for now)."""
    host = None
    event_path = os.environ.get("GITHUB_EVENT_PATH")
    if event_path:
        pr = json.loads(Path(event_path).read_text()).get("pull_request") or {}
        base = base or pr.get("base", {}).get("sha")
        head = head or pr.get("head", {}).get("sha")
        token = os.environ.get("GITHUB_TOKEN")
        if pr and token and not dry_run:
            host = GitHubHost(os.environ["GITHUB_REPOSITORY"], pr["number"], token)
    if not (base and head):
        print("plc-diff ci: give --base and --head, or run on a pull request", file=sys.stderr)
        return 2
    body = run_ci(os.getcwd(), base, head, paths, host)
    if host is None:
        sys.stdout.write(body)
    return 0
