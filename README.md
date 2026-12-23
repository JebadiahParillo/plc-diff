# plc-diff

Readable diffs and pull-request review for PLC programs, in the Git host a
team already uses, plus (later) recovery of lost projects into Git.

Status: **walking skeleton.** PLCopen XML with Structured Text bodies goes
end to end; TIA V20 Openness XML and L5X adapters, graphical bodies and
GitLab come in the Bet 1 scopes.

## Run it locally

Needs Python 3.12+ and [uv](https://docs.astral.sh/uv/).

```sh
uv sync
uv run plc-diff diff tests/fixtures/plcopen/sample-a tests/fixtures/plcopen/sample-b
```

`plc-diff diff OLD NEW` takes two exports (files or folders) and prints the
changes as Markdown. Exit code 0 means no changes, 1 changes, 2 an error.

`plc-diff ci` runs in a pull request: it diffs the exports changed between
the PR's base and head and keeps one comment on the PR up to date. On GitHub
it reads the PR from the Actions event and posts with `GITHUB_TOKEN`
(`permissions: pull-requests: write`; check out with `fetch-depth: 0`).
Elsewhere, or with `--dry-run`, give `--base` and `--head` and it prints the
comment instead.

## Check

```sh
scripts/check          # everything CI runs
scripts/check --quick  # the tests only (the Stop hook runs this)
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
