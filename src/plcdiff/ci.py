"""plc-diff ci: diff the exports a PR changed and post one sticky comment.

The only part that runs git.
"""
import http.client
import json
import os
import subprocess
import sys
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path

import plcmodel
from plcdiff.diff import ChangeSet, diff
from plcdiff.hosts import MARKER, GitHubHost, GitLabHost, Host, token_transport, upsert
from plcdiff.render import MAX_CHARS, render


class CIError(Exception):
    """Something the person who set up the job has to fix."""


def _git(repo, *args) -> bytes:
    try:
        return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True).stdout
    except FileNotFoundError as e:
        raise CIError("git is not installed") from e
    except subprocess.CalledProcessError as e:
        raise CIError(e.stderr.decode(errors="replace").strip() or f"git {args[0]} failed") from e


def _merge_base(repo, base, head) -> str:
    try:
        return _git(repo, "merge-base", base, head).decode().strip()
    except CIError as e:
        raise CIError(
            f"can't compare {base} with {head}: {e}. If the checkout is shallow, fetch the full "
            "history (GitHub: actions/checkout with `fetch-depth: 0`; GitLab: `GIT_DEPTH: 0`)") from e


def _changed(repo, old, new, paths):
    """Yield (file name, old blob or None, new blob or None) under paths."""
    raw = _git(repo, "diff", "--raw", "-z", "--no-abbrev", "--no-renames", old, new, "--", *paths)
    fields = raw.split(b"\0")
    for meta, name in zip(fields[::2], fields[1::2]):
        old_mode, new_mode, old_blob, new_blob, _ = meta.decode().lstrip(":").split()
        # Mode 0 is a side without the file, 160000 a submodule.
        yield (os.fsdecode(name), *(blob if mode.startswith("1") and mode != "160000" else None
                                    for mode, blob in ((old_mode, old_blob), (new_mode, new_blob))))


def _check_paths(repo, base, head, paths):
    """A mistyped folder would read as "no changes" for ever."""
    empty = _git(repo, "hash-object", "-t", "tree", os.devnull).decode().strip()
    for path in paths:
        if path != "." and not any(_git(repo, "diff", "--name-only", empty, rev, "--", path)
                                   for rev in (head, base)):
            raise CIError(f"nothing in this repository matches --paths {path}")


def compare(repo, base, head, paths) -> ChangeSet:
    """What head changed in the exports under paths since it left base."""
    base = _merge_base(repo, base, head)
    _check_paths(repo, base, head, paths)
    with tempfile.TemporaryDirectory() as tmp:
        sides = Path(tmp, "old"), Path(tmp, "new")
        for side in sides:
            side.mkdir()
        for name, *blobs in _changed(repo, base, head, paths):
            for side, blob in zip(sides, blobs):
                if blob:
                    target = side / name
                    target.parent.mkdir(parents=True, exist_ok=True)
                    target.write_bytes(_git(repo, "cat-file", "blob", blob))
        return diff(*plcmodel.load_pair([sides[0]], [sides[1]]))


def _comment(changes: ChangeSet) -> str:
    return MARKER + "\n" + render(changes, MAX_CHARS)


def _post(host: Host, changes: ChangeSet):
    # A PR that touches no export gets no comment, but an old one is updated.
    touched = any(p.source_format or p.unmodelled for p in (changes.old, changes.new))
    upsert(host, _comment(changes), create=touched)


def run_ci(repo, base, head, paths, host=None) -> str:
    """Diff exports changed between base and head; upsert the comment."""
    changes = compare(repo, base, head, paths)
    if host is not None:
        _post(host, changes)
    return _comment(changes)


@dataclass
class Job:
    """The pull or merge request this CI job runs for."""
    base: str | None = None
    head: str | None = None
    host: Host | None = None
    fork: bool = False
    note: str = ""  # why there is no host, if that needs saying


def _github_job(env) -> Job:
    pr = json.loads(Path(env["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8")).get("pull_request")
    if not pr:
        return Job()
    head_repo = pr["head"].get("repo") or {}  # null when the fork was deleted
    job = Job(pr["base"]["sha"], pr["head"]["sha"],
              fork=head_repo.get("full_name") != pr["base"]["repo"]["full_name"])
    token = env.get("GITHUB_TOKEN", "").strip()
    if token:
        job.host = GitHubHost(env["GITHUB_REPOSITORY"], pr["number"],
                              token_transport(GitHubHost.headers(token)),
                              env.get("GITHUB_API_URL") or "https://api.github.com")
    else:
        job.note = "GITHUB_TOKEN is not set, so no comment was posted"
    return job


def _gitlab_job(env) -> Job:
    iid = env.get("CI_MERGE_REQUEST_IID")
    if not iid:
        return Job()
    # The source branch SHA is only set in merged results pipelines, where
    # CI_COMMIT_SHA is a temporary merge commit.
    job = Job(env.get("CI_MERGE_REQUEST_DIFF_BASE_SHA"),
              env.get("CI_MERGE_REQUEST_SOURCE_BRANCH_SHA") or env.get("CI_COMMIT_SHA"))
    token = env.get("PLC_DIFF_GITLAB_TOKEN", "").strip()
    if token:
        # In a fork's pipeline CI_PROJECT_ID is the fork, not where the MR is.
        project = env.get("CI_MERGE_REQUEST_PROJECT_ID") or env["CI_PROJECT_ID"]
        job.host = GitLabHost(env["CI_API_V4_URL"], project, iid,
                              token_transport(GitLabHost.headers(token)))
    else:
        job.note = ("PLC_DIFF_GITLAB_TOKEN is not set (or this branch is not protected and the "
                    "variable is), so no comment was posted")
    return job


def _job(env) -> Job:
    if env.get("GITHUB_EVENT_PATH"):
        return _github_job(env)
    if env.get("GITLAB_CI"):
        return _gitlab_job(env)
    return Job()


def _log(text: str):
    """Print the diff. On GitHub, program text must not run as a workflow command."""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        token = uuid.uuid4().hex
        text = f"::stop-commands::{token}\n{text.rstrip()}\n::{token}::\n"
    sys.stdout.write(text)
    sys.stdout.flush()


def _warn(message: str):
    print(f"plc-diff ci: {message}", file=sys.stderr)


def run_from_env(base, head, paths, dry_run=False) -> int:
    """Read the PR or MR from the CI environment, print its diff and post it."""
    job = _job(os.environ)
    base, head = base or job.base, head or job.head
    if not (base and head):
        _warn("give --base and --head, or run on a pull or merge request")
        return 2
    try:
        changes = compare(os.getcwd(), base, head, paths)
    except CIError as e:
        _warn(str(e))
        return 2
    _log(render(changes))
    if dry_run:
        return 0
    if job.host is None:
        if job.note:
            _warn(job.note)
        return 0
    try:
        _post(job.host, changes)
    except (OSError, ValueError, http.client.HTTPException) as e:
        # Refused, unreachable, or an answer that isn't JSON. Only OSErrors are
        # printed: a ValueError can quote the header that holds the token.
        why = str(e) if isinstance(e, OSError) else type(e).__name__
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write(_comment(changes))
        where = "the job summary and the log above" if summary else "the log above"
        if job.fork:  # GitHub gives a fork's PR a read-only token
            _warn(f"can't comment on a pull request from a fork ({why}); the diff is in {where}")
            return 0
        _warn(f"couldn't post the comment ({why}); the diff is in {where}. The token needs "
              "`pull-requests: write` on GitHub, or the `api` scope on GitLab")
        return 2
    return 0
