"""plc-diff ci: changed exports between two commits to one sticky comment."""
import io
import json
import shutil
import subprocess
import urllib.error

import pytest

from plcdiff import ci
from plcdiff.ci import run_ci, run_from_env
from plcdiff.hosts import MARKER, GitHubHost, GitLabHost, upsert
from conftest import GOLDEN


class FakeHost:
    def __init__(self):
        self.comments = {}

    def find_comment(self, marker):
        for cid, body in self.comments.items():
            if marker in body:
                return cid
        return None

    def create_comment(self, body):
        cid = len(self.comments) + 1
        self.comments[cid] = body
        return cid

    def update_comment(self, cid, body):
        self.comments[cid] = body


def git(repo, *args):
    out = subprocess.run(["git", "-C", str(repo), *args], check=True,
                         capture_output=True, text=True)
    return out.stdout.strip()


def make_repo(tmp_path, plcopen):
    repo = tmp_path / "repo"
    (repo / "plc").mkdir(parents=True)
    git(repo, "init", "-q", "-b", "main")
    git(repo, "config", "user.email", "t@example.com")
    git(repo, "config", "user.name", "t")
    (repo / "README.md").write_text("x\n")
    shutil.copy(plcopen / "sample-a" / "project.xml", repo / "plc" / "project.xml")
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", "a")
    base = git(repo, "rev-parse", "HEAD")
    shutil.copy(plcopen / "sample-b" / "project.xml", repo / "plc" / "project.xml")
    (repo / "README.md").write_text("y\n")
    git(repo, "commit", "-qam", "b")
    return repo, base, git(repo, "rev-parse", "HEAD")


def test_creates_then_updates_one_sticky_comment(tmp_path, plcopen):
    repo, base, head = make_repo(tmp_path, plcopen)
    host = FakeHost()
    body = run_ci(repo, base, head, paths=["plc"], host=host)
    # Paths in the comment are relative to the repo root.
    golden = (GOLDEN / "plcopen-a-b.md").read_text().replace("`project.xml:", "`plc/project.xml:")
    assert body == MARKER + "\n" + golden
    assert list(host.comments.values()) == [body]

    run_ci(repo, base, head, paths=["plc"], host=host)
    assert len(host.comments) == 1


def test_github_host_creates_then_updates(monkeypatch):
    calls = []
    existing = []

    def transport(method, url, body=None):
        calls.append((method, url))
        if method == "GET":
            return existing if url.endswith("page=1") else []
        if method == "POST":
            existing.append({"id": 7, "body": body["body"]})
            return existing[-1]
        return {"id": 7}

    host = GitHubHost("o/r", 12, transport=transport)
    upsert(host, MARKER + "\nfirst")
    upsert(host, MARKER + "\nsecond")
    assert ("POST", "https://api.github.com/repos/o/r/issues/12/comments") in calls
    assert ("PATCH", "https://api.github.com/repos/o/r/issues/comments/7") in calls
    assert [m for m, _ in calls].count("POST") == 1


def commit(repo, message="c"):
    git(repo, "add", "-A")
    git(repo, "commit", "-qm", message)
    return git(repo, "rev-parse", "HEAD")


def test_file_names_with_spaces_and_umlauts_are_compared(tmp_path, plcopen):
    repo, _, _ = make_repo(tmp_path, plcopen)
    export = repo / "Program blocks" / "Förderband 1.xml"
    export.parent.mkdir()
    shutil.copy(plcopen / "sample-a" / "project.xml", export)
    base = commit(repo)
    shutil.copy(plcopen / "sample-b" / "project.xml", export)
    body = run_ci(repo, base, commit(repo), paths=["Program blocks"])
    assert body == MARKER + "\n" + (GOLDEN / "plcopen-a-b.md").read_text().replace(
        "`project.xml:", "`Program blocks/Förderband 1.xml:")


def test_changes_made_on_the_base_branch_meanwhile_are_not_shown(tmp_path, plcopen):
    repo, base, head = make_repo(tmp_path, plcopen)
    git(repo, "checkout", "-q", "-b", "other", base)
    export = repo / "plc" / "project.xml"
    export.write_text(export.read_text().replace("Motor", "Engine"))
    assert run_ci(repo, commit(repo), head, ["plc"]) == run_ci(repo, base, head, ["plc"])


def test_a_renamed_file_with_the_same_program_is_no_change(tmp_path, plcopen):
    repo, _, head = make_repo(tmp_path, plcopen)
    git(repo, "mv", "plc/project.xml", "plc/line 2.xml")
    export = repo / "plc" / "line 2.xml"
    assert export.exists()
    body = run_ci(repo, head, commit(repo), paths=["plc"])
    assert "**changed**" not in body


def test_no_comment_when_no_export_changed(tmp_path, plcopen):
    repo, _, head = make_repo(tmp_path, plcopen)
    (repo / "README.md").write_text("z\n")
    new = commit(repo)
    host = FakeHost()
    run_ci(repo, head, new, ["."], host)
    assert host.comments == {}
    # A comment from an earlier push must not go stale.
    host.create_comment(MARKER + "\nold")
    run_ci(repo, head, new, ["."], host)
    assert "No PLC program changes" in host.comments[1]


def test_a_shallow_checkout_says_how_to_fix_it(tmp_path, plcopen, capsys, monkeypatch):
    repo, base, head = make_repo(tmp_path, plcopen)
    shallow = tmp_path / "shallow"
    subprocess.run(["git", "clone", "-q", "--depth", "1", f"file://{repo}", str(shallow)], check=True)
    monkeypatch.chdir(shallow)
    assert run_from_env(base, head, ["plc"]) == 2
    err = capsys.readouterr().err
    assert "fetch-depth: 0" in err and "GIT_DEPTH" in err


def test_an_unknown_commit_is_an_error_not_a_traceback(tmp_path, plcopen, capsys, monkeypatch):
    repo, base, _ = make_repo(tmp_path, plcopen)
    monkeypatch.chdir(repo)
    assert run_from_env(base, "0" * 40, ["plc"]) == 2
    assert "0000000" in capsys.readouterr().err


# --- reading the CI environment -------------------------------------------

CI_VARIABLES = ("GITHUB_EVENT_PATH", "GITHUB_ACTIONS", "GITHUB_TOKEN", "GITHUB_REPOSITORY",
                "GITHUB_API_URL", "GITHUB_STEP_SUMMARY", "GITLAB_CI", "PLC_DIFF_GITLAB_TOKEN")


@pytest.fixture
def clean_env(monkeypatch):
    for name in CI_VARIABLES:
        monkeypatch.delenv(name, raising=False)
    return monkeypatch


def refuse(code):
    def transport(method, url, body=None):
        raise urllib.error.HTTPError(url, code, "no", {}, io.BytesIO(b""))
    return transport


def github(env, tmp_path, repo, base, head, transport, fork=False):
    event = tmp_path / "event.json"
    event.write_text(json.dumps({"pull_request": {
        "number": 12,
        "base": {"sha": base, "repo": {"full_name": "o/r"}},
        "head": {"sha": head, "repo": {"full_name": "someone/r" if fork else "o/r"}}}}))
    summary = tmp_path / "summary.md"
    env.setenv("GITHUB_ACTIONS", "true")
    env.setenv("GITHUB_EVENT_PATH", str(event))
    env.setenv("GITHUB_REPOSITORY", "o/r")
    env.setenv("GITHUB_TOKEN", "s3cret")
    env.setenv("GITHUB_STEP_SUMMARY", str(summary))
    env.setattr(ci, "token_transport", lambda headers: transport)
    env.chdir(repo)
    return summary


def test_forked_pr_falls_back_to_the_job_summary(tmp_path, plcopen, clean_env, capsys):
    repo, base, head = make_repo(tmp_path, plcopen)
    summary = github(clean_env, tmp_path, repo, base, head, refuse(403), fork=True)
    assert run_from_env(None, None, ["plc"]) == 0
    assert "speed" in summary.read_text().lower()
    out = capsys.readouterr()
    assert "403" in out.err and "s3cret" not in out.err + out.out


def test_a_refused_comment_on_an_own_pr_fails_the_job(tmp_path, plcopen, clean_env, capsys):
    repo, base, head = make_repo(tmp_path, plcopen)
    summary = github(clean_env, tmp_path, repo, base, head, refuse(403))
    assert run_from_env(None, None, ["plc"]) == 2
    assert summary.read_text()
    assert "pull-requests: write" in capsys.readouterr().err


def test_job_log_gets_the_full_diff_that_the_comment_cuts(tmp_path, plcopen, clean_env, capsys):
    repo, base, head = make_repo(tmp_path, plcopen)
    posted = []

    def transport(method, url, body=None):
        if method == "GET":
            return []
        posted.append(body["body"])
        return {"id": 1}

    github(clean_env, tmp_path, repo, base, head, transport)
    clean_env.setattr(ci, "MAX_CHARS", 700)
    assert run_from_env(None, None, ["plc"]) == 0
    log = capsys.readouterr().out
    golden = (GOLDEN / "plcopen-a-b.md").read_text().replace("`project.xml:", "`plc/project.xml:")
    assert golden in log and len(posted[0]) <= 700 + len(MARKER) + 1
    # Program text must not be read as Actions workflow commands.
    stop, *_, resume = log.splitlines()
    assert stop.startswith("::stop-commands::") and resume == f"::{stop.split('::')[2]}::"


def gitlab(env, repo, base, head):
    for name, value in {
        "GITLAB_CI": "true", "CI_API_V4_URL": "https://git.example/api/v4", "CI_PROJECT_ID": "99",
        "CI_MERGE_REQUEST_PROJECT_ID": "5", "CI_MERGE_REQUEST_IID": "3",
        "CI_MERGE_REQUEST_DIFF_BASE_SHA": base, "CI_MERGE_REQUEST_SOURCE_BRANCH_SHA": "",
        "CI_COMMIT_SHA": head,
    }.items():
        env.setenv(name, value)
    env.chdir(repo)


def test_gitlab_merge_request_gets_one_note(tmp_path, plcopen, clean_env):
    repo, base, head = make_repo(tmp_path, plcopen)
    gitlab(clean_env, repo, base, head)
    clean_env.setenv("PLC_DIFF_GITLAB_TOKEN", "s3cret")
    calls, notes, headers = [], [], []

    def transport(method, url, body=None):
        calls.append((method, url))
        if method == "GET":
            return list(notes)
        if method == "POST":
            notes.append({"id": 8, "body": body["body"]})
        return {"id": 8}

    clean_env.setattr(ci, "token_transport", lambda h: headers.append(h) or transport)
    assert run_from_env(None, None, ["plc"]) == 0
    assert run_from_env(None, None, ["plc"]) == 0
    notes_url = "https://git.example/api/v4/projects/5/merge_requests/3/notes"
    assert [c for c in calls if c[0] != "GET"] == [("POST", notes_url), ("PUT", f"{notes_url}/8")]
    assert headers[0] == {"PRIVATE-TOKEN": "s3cret"}


def test_gitlab_without_a_token_prints_and_says_so(tmp_path, plcopen, clean_env, capsys):
    repo, base, head = make_repo(tmp_path, plcopen)
    gitlab(clean_env, repo, base, head)
    assert run_from_env(None, None, ["plc"]) == 0
    out = capsys.readouterr()
    assert "Speed" in out.out or "speed" in out.out
    assert "PLC_DIFF_GITLAB_TOKEN" in out.err


@pytest.mark.parametrize("make", [
    lambda t: GitHubHost("o/r", 12, transport=t), lambda t: GitLabHost("https://g/api/v4", "5", "3", transport=t)])
def test_finds_its_comment_on_a_later_page_and_ignores_quotes_of_it(make):
    def transport(method, url, body=None):
        assert method == "GET"
        if url.endswith("&page=1"):
            return [{"id": n, "body": f"> {MARKER}"} for n in range(100)]
        return [{"id": 555, "body": MARKER + "\nmine"}]
    assert make(transport).find_comment(MARKER) == 555


def test_a_mistyped_path_is_an_error(tmp_path, plcopen, clean_env, capsys):
    repo, base, head = make_repo(tmp_path, plcopen)
    clean_env.chdir(repo)
    assert run_from_env(base, head, ["plcc"]) == 2
    assert "plcc" in capsys.readouterr().err


def test_a_token_never_reaches_the_log(tmp_path, plcopen, clean_env, capsys):
    repo, base, head = make_repo(tmp_path, plcopen)
    gitlab(clean_env, repo, base, head)
    clean_env.setenv("CI_API_V4_URL", "http://127.0.0.1:9")
    clean_env.setenv("PLC_DIFF_GITLAB_TOKEN", "s3c\nret\n")  # http.client quotes a bad header in its error
    assert run_from_env(None, None, ["plc"]) == 2
    out = capsys.readouterr()
    assert "s3c" not in out.out + out.err
