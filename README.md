# plc-diff

Readable diffs and pull-request review for PLC programs, in the Git host a
team already uses, plus (later) recovery of lost projects into Git.

Status: **MVP built (Bet 1), waiting for its done check on real exports.**
It reads three formats and comments on GitHub pull requests and GitLab merge
requests:

| Format | Read as readable text | Tested on so far |
| ------ | --------------------- | ---------------- |
| Siemens TIA Portal Openness XML | LAD, FBD, SCL, STL; GRAPH as tidied XML; blocks, UDTs, tag tables | a hand-written V20 project; one real V16 edit; public V16 to V21 exports load |
| PLCopen XML (CODESYS, Beremiz) | ST, IL, LD, FBD; SFC as tidied XML | hand-written projects; public CODESYS and Beremiz exports load |
| Rockwell L5X (Studio 5000) | ladder, ST, FBD, SFC; AOIs, UDTs, tags, tasks, I/O modules, safety signature | a hand-written GuardLogix project; one real v37 edit; about 800 public files load |

No export from a project of ours has been through it yet.

TIA archives and projects (`.zap20`, `.ap20`) are binary. On a Windows PC with TIA
Portal, [`tia-export`](agent/README.md) turns one into Openness XML first. It has only
been tested against a stand-in for TIA so far.

## Run it locally

Needs Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run plc-diff diff tests/fixtures/plcopen/sample-a tests/fixtures/plcopen/sample-b
```

`plc-diff diff OLD NEW` takes two exports (files or folders) and prints the
changes as Markdown. Exit code 0 means no changes, 1 changes, 2 an error.

## Run it in CI

`plc-diff ci` diffs the exports that a pull or merge request changed since it
left its base branch, and keeps one comment on it up to date. The job log
always has the full diff; a comment that would be too long is shortened. It
needs the full Git history. A PR that touches no export gets no comment.

The image is private for now, so these work only for accounts that can pull
it (making it public waits for Jeb).

GitHub, `.github/workflows/plc-diff.yml`:

```yaml
on: pull_request
permissions:
  contents: read
  pull-requests: write
jobs:
  plc-diff:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v7
        with: {fetch-depth: 0}
      - uses: docker://ghcr.io/jebadiahparillo/plc-diff:rc
        with: {args: ci --paths plc}
        env:
          GITHUB_TOKEN: ${{ secrets.GITHUB_TOKEN }}
```

A pull request from a fork gets a read-only token, so there the diff goes to
the job summary instead.

GitLab, `.gitlab-ci.yml`:

```yaml
plc-diff:
  image: {name: "ghcr.io/jebadiahparillo/plc-diff:rc", entrypoint: [""]}
  rules: [{if: $CI_PIPELINE_SOURCE == "merge_request_event"}]
  variables: {GIT_DEPTH: 0}
  script: plc-diff ci --paths plc
```

GitLab's own job token can't write comments. Make a project access token with
the `api` scope and store it as the masked CI/CD variable
`PLC_DIFF_GITLAB_TOKEN`. Without it the diff is only in the job log. (Tested
with a fake GitLab, not yet on a real one.)

Elsewhere, give `--base` and `--head` and it prints the diff. `--dry-run`
prints and posts nothing.

## Check

```sh
scripts/check          # everything CI runs
scripts/check --quick  # the tests only (the Stop hook runs this)
scripts/check-agent    # build and test tia-export (.NET SDK, plus mono off Windows)
```

## Where it runs

Nothing is hosted. People run the binary; CI runs the container image built
from `Dockerfile` (the PyInstaller binary only, no source). This repo's CI
builds the image on every PR and runs the done check inside it. Running the
`image` workflow by hand pushes `:rc` to ghcr.io as a private package; a `v*`
tag pushes that version (a `-rc` tag also moves `:rc`). Staging is the `staging/` folder: a PR that edits its sample exports
runs `:rc` the way a user's CI would (see [staging/README.md](staging/README.md)).
Making the image public or publishing binaries waits for Jeb's OK.

## Docs

- [Brief](docs/brief.md), [architecture](docs/architecture.md), decisions in
  [docs/adr/](docs/adr/), words in [GLOSSARY.md](GLOSSARY.md)
- [How a diff flows through the parts](docs/flow.md)
- Plan: [PLC diff tool: scoped plan](https://claude.ai/artifact/TgoSnvtYC5U36NBboqifja)
- Origin: idea 01 of the controls market research
  (JebadiahParillo/controls-opportunity-research, PR 1)
- Workflow: ai-workflow's new-application track; skills in `.claude/skills/`.
