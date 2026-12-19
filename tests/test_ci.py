"""plc-diff ci: changed exports between two commits to one sticky comment."""
import shutil
import subprocess

from plcdiff.ci import run_ci
from plcdiff.hosts import MARKER, GitHubHost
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

    host = GitHubHost("o/r", 12, token="t", transport=transport)
    from plcdiff.hosts import upsert
    upsert(host, MARKER + "\nfirst")
    upsert(host, MARKER + "\nsecond")
    assert ("POST", "https://api.github.com/repos/o/r/issues/12/comments") in calls
    assert ("PATCH", "https://api.github.com/repos/o/r/issues/comments/7") in calls
    assert [m for m, _ in calls].count("POST") == 1
