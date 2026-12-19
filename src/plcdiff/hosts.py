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


def upsert(host: Host, body: str):
    """Update the comment holding the marker, or create it."""
    cid = host.find_comment(MARKER)
    if cid is None:
        return host.create_comment(body)
    host.update_comment(cid, body)
    return cid


def urllib_transport(token: str):
    def call(method, url, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(url, data=data, method=method, headers={
            "Authorization": f"Bearer {token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "plc-diff",
        })
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read() or b"null")
    return call


class GitHubHost:
    """Issue comments on a pull request (needs pull-requests: write)."""

    def __init__(self, repo: str, number: int, token: str, transport=None,
                 api: str = "https://api.github.com"):
        self.base = f"{api}/repos/{repo}"
        self.number = number
        self.call = transport or urllib_transport(token)

    def find_comment(self, marker):
        page = 1
        while True:
            batch = self.call("GET", f"{self.base}/issues/{self.number}/comments"
                                     f"?per_page=100&page={page}")
            for comment in batch:
                if marker in (comment.get("body") or ""):
                    return comment["id"]
            if len(batch) < 100:
                return None
            page += 1

    def create_comment(self, body):
        return self.call("POST", f"{self.base}/issues/{self.number}/comments", {"body": body})["id"]

    def update_comment(self, comment_id, body):
        self.call("PATCH", f"{self.base}/issues/comments/{comment_id}", {"body": body})
