"""Git hosts: find, create and update plc-diff's one sticky comment.

The only module that talks to the network. Tokens come from the
environment and are never printed.
"""
import json
import urllib.request
from typing import Protocol

MARKER = "<!-- plc-diff -->"


class Host(Protocol):
    def find_comment(self, marker: str): ...
    def create_comment(self, body: str): ...
    def update_comment(self, comment_id, body: str): ...


def upsert(host: Host, body: str, create: bool = True):
    """Update the comment that starts with the marker, or create it."""
    cid = host.find_comment(MARKER)
    if cid is not None:
        host.update_comment(cid, body)
    elif create:
        cid = host.create_comment(body)
    return cid


def token_transport(headers: dict):
    """A call(method, url, body) that sends JSON with these headers."""
    def call(method, url, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Content-Type": "application/json", "User-Agent": "plc-diff", **headers})
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read() or b"null")
    return call


def _find(call, url, marker):
    """The id of the first comment in a paged list that starts with marker."""
    page = 1
    while True:
        batch = call("GET", f"{url}?per_page=100&page={page}")
        for comment in batch:
            if (comment.get("body") or "").startswith(marker):
                return comment["id"]
        if len(batch) < 100:
            return None
        page += 1


class GitHubHost:
    """Issue comments on a pull request (needs pull-requests: write)."""

    def __init__(self, repo: str, number: int, transport, api: str = "https://api.github.com"):
        self.base = f"{api}/repos/{repo}"
        self.comments = f"{self.base}/issues/{number}/comments"
        self.call = transport

    @staticmethod
    def headers(token):
        return {"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json",
                "X-GitHub-Api-Version": "2022-11-28"}

    def find_comment(self, marker):
        return _find(self.call, self.comments, marker)

    def create_comment(self, body):
        return self.call("POST", self.comments, {"body": body})["id"]

    def update_comment(self, comment_id, body):
        self.call("PATCH", f"{self.base}/issues/comments/{comment_id}", {"body": body})


class GitLabHost:
    """Notes on a merge request. The CI job token can only read them, so this
    needs a project access token with the `api` scope."""

    def __init__(self, api: str, project: str, iid: str, transport):
        self.notes = f"{api}/projects/{project}/merge_requests/{iid}/notes"
        self.call = transport

    @staticmethod
    def headers(token):
        return {"PRIVATE-TOKEN": token}

    def find_comment(self, marker):
        return _find(self.call, self.notes, marker)

    def create_comment(self, body):
        return self.call("POST", self.notes, {"body": body})["id"]

    def update_comment(self, comment_id, body):
        self.call("PUT", f"{self.notes}/{comment_id}", {"body": body})
