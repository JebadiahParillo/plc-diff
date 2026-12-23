# Architecture: plc-diff

- From: [docs/brief.md](brief.md) (shaping skipped; the brief's budget and
  circuit breaker are the bet) and the
  [scoped plan](https://claude.ai/artifact/TgoSnvtYC5U36NBboqifja), Bet 1
- Verified on: 2026-12-19 (see the table at the end)
- Designed for Bet 1 only: three Tier A text formats, a CLI, and a PR comment
  on GitHub and GitLab. Later bets plug in as new adapters or new inputs to
  the same library.

## Shape of the system

One process, run by a person on their laptop or by the team's CI. Nothing is
hosted and nothing is stored between runs.

```mermaid
flowchart LR
  exports[/"Exports in the team's repo<br/>TIA V20 Openness XML · PLCopen XML · L5X"/]
  subgraph lib ["plcmodel (library)"]
    adapters["Adapters<br/>one per format: read files,<br/>drop GUIDs, timestamps, order"]
    model["Program model<br/>controllers, blocks, networks/rungs,<br/>tags, versions, safety signature"]
  end
  subgraph app ["plcdiff (app)"]
    diff["Differ + Markdown renderer<br/>model vs model to a change set"]
    cli["CLI and CI runner<br/>picks base/head from git,<br/>posts one sticky comment"]
  end
  host[("GitHub or GitLab<br/>PR / MR comment API")]
  exports --> adapters --> model --> diff --> cli --> host
  kit["Compliance kit (later)"] -.imports.-> model
```

| Part | Owns |
| ---- | ---- |
| Adapters (`plcmodel.adapters`) | Reading one export format into the model. Knows every quirk of its format; nothing outside it does. Everything it can't model goes into `unmodelled` as canonical text, never dropped. |
| Program model (`plcmodel`) | The vendor-neutral types and their canonical form (stable keys, sorted children). Pure data, no I/O beyond the adapters. Importable without anything in `plcdiff` ([ADR 0002](adr/0002-library-and-app-split.md)). |
| Differ and renderer (`plcdiff.diff`, `plcdiff.render`) | Comparing two models into a change set, and the change set into Markdown. Never looks at XML ([ADR 0003](adr/0003-diff-the-model-not-the-files.md)). |
| CLI and CI runner (`plcdiff.cli`, `plcdiff.hosts`) | `plc-diff diff <old> <new>` for people; `plc-diff ci` for pipelines: finds changed exports between the PR's base and head, runs the diff, creates or updates one comment. The only part that touches git, the network or tokens. |
| Git host (outside) | GitHub REST or GitLab REST, only to list and write the tool's own PR comment. |

### Main flow (`plc-diff ci`)

```mermaid
sequenceDiagram
  participant CI as CI job
  participant R as plcdiff runner
  participant G as git (local checkout)
  participant L as plcmodel
  participant H as GitHub/GitLab API
  CI->>R: plc-diff ci (base, head from CI variables)
  R->>G: changed files base...head under the configured paths
  R->>G: read each export at base and at head
  R->>L: load(base files), load(head files)
  L-->>R: two Program models
  R->>R: diff, then render Markdown
  R->>H: find comment with the plc-diff marker
  alt found
    R->>H: update it
  else none
    R->>H: create it
  end
```

## Stack

| Part | Choice | Why | Rejected |
| ---- | ------ | --- | -------- |
| Language | Python 3.12+ | Jeb knows it; the compliance kit can import the library; Bet 3's S7-300 upload uses python-snap7 (Python); stdlib XML is enough ([ADR 0001](adr/0001-python-shipped-as-binary-and-image.md)) | Go: one static binary and harder to decompile, but a second language for Jeb and no snap7 binding of the same standing. Rust: same, and slower to build |
| XML parsing | stdlib `xml.etree.ElementTree` through `defusedxml` | Boring, no C extension to build per OS, blocks entity-expansion and external-entity tricks in files from strangers | `lxml`: faster and has XPath, but a compiled dependency in every PyInstaller build; revisit only if large L5X files are too slow |
| Diff of ordered lists (networks, rungs, statements) | stdlib `difflib.SequenceMatcher` on canonical content | Already there, aligns inserted or moved networks so one insert isn't reported as N changes | A hand-written LCS: no gain |
| Tests | `pytest` (dev only) | Fixture-driven tests read well; the runner everyone knows | stdlib `unittest`: fine, but parametrised fixture tests are clumsier |
| Packaging | One repo, two import packages in one `pyproject.toml` (`plcmodel`, `plcdiff`); dependency rule checked by a test | Library stays separate without the cost of two repos | Two repos: double the CI and release work for one person |
| Shipping (closed source) | PyInstaller binaries (Linux, Windows, macOS) for the CLI; a public container image on ghcr.io for CI, used as `uses: docker://ghcr.io/...` on GitHub and `image:` on GitLab | No public source needed for either CI host ([ADR 0001](adr/0001-python-shipped-as-binary-and-image.md)) | A JavaScript or composite GitHub Action: needs a public repo holding the action code. PyPI wheel: ships the source |
| Repo CI | GitHub Actions on the private repo | Already there; the same platform the product targets | GitLab CI: only needed as a target, tested with a sample project |

## Data

Nothing is stored between runs. The only lasting output is the tool's own PR
or MR comment, found again by a hidden marker line (`<!-- plc-diff -->`).

The program model is the core data. Every item has a **key** that stays the
same across exports of the same program (a name or a path, never a GUID, UId,
file position or timestamp); children are kept sorted by key, so two models
compare equal when the programs are equal.

| Type | Fields (Bet 1) | Key |
| ---- | -------------- | --- |
| `Program` | `source_format`, `source_version` (e.g. TIA V20, L5X schema rev), `controllers`, `blocks`, `tags`, `types`, `unmodelled` | one per diff side |
| `Controller` | `name`, `model` (e.g. CPU order number, `ProcessorType`), `firmware`, `safety_signature` (or `None` when the export doesn't carry one) | name |
| `Block` | `kind` (OB, FB, FC, DB, POU, routine, AOI, UDT), `name`, `number`, `language` (LAD, FBD, ST/SCL, STL, SFC, IL), `interface` (list of `Tag`), `body` (list of `Network`), `attributes` (dict of vendor fields kept for diff), `safety` (bool), `container` (program or folder path) | container + name |
| `Network` (network in TIA, rung in Logix, a body section in PLCopen) | `index`, `title`, `comment`, `text` (canonical text of the logic: ST as written; LAD/FBD as a canonical wire list until Bet 2 draws it) | position, aligned by content |
| `Tag` | `scope` (global, block interface section, program), `name`, `data_type`, `initial`, `address`, `comment`, `attributes` | scope + name |
| `Unmodelled` | `path` (file and element path), `text` (canonical, pretty-printed XML with noise removed) | path |

The change set (output of the differ) is a list of `Change(kind=added |
removed | changed, path, field, before, after)`, grouped by controller, block
and tag table for the renderer. Changes to blocks with `safety=True`, to a
controller's firmware or safety signature, and any `Unmodelled` change are
listed first.

Domain words are in [GLOSSARY.md](../GLOSSARY.md).

## Outside services

| Service | Used for | Limits and cost | Sandbox? | Verified |
| ------- | -------- | --------------- | -------- | -------- |
| GitHub REST (issue comments on a PR) | Create or update the sticky comment | Free; needs `pull-requests: write` on `GITHUB_TOKEN`. Comment size limit not confirmed: the renderer caps at 60,000 characters and links to the job log for the rest | A throwaway private sample repo | 2026-12-19, partly (see table) |
| GitLab REST (MR notes) | Same, on GitLab | Free on gitlab.com; the job token's write access to MR notes is not confirmed, so the job reads a token from a CI/CD variable `PLC_DIFF_GITLAB_TOKEN` (project access token, `api` scope) | A free gitlab.com sample project | 2026-12-19, not confirmed |
| ghcr.io (container registry) | Public image the CI job runs | Free for public images; a public package can sit under a private repo; **making it public can't be undone** | Push a private test tag first | 2026-12-19 |
| PyInstaller | Build the CLI binaries | GPL v2+ with an exception that lets bundled apps ship under any licence, closed source included; latest 6.22.3. Built once per OS on CI runners (macOS runners use more of the private repo's free minutes) | n/a | 2026-12-19 |
| defusedxml | Safe XML parsing | PSF licence; latest release 0.7.1 (2021, stable) | n/a | 2026-12-19 |
| Vendor export formats | Adapter input | Read only, files the user exported; no vendor software in the pipeline | Fixture exports in `tests/fixtures/` | Partly, see below |

## Seams and the done check

| Part | Highest seam | Test |
| ---- | ------------ | ---- |
| Adapters | `plcmodel.load(paths) -> Program` | Each fixture export loads into a model that matches a checked-in JSON snapshot. "Noise" fixtures (same program re-exported, reordered, new GUIDs and timestamps) load to equal models. |
| Differ and renderer | `plcdiff.diff(old: Program, new: Program) -> ChangeSet` and `render(ChangeSet) -> str` | Model pairs to golden Markdown. |
| CLI | `plc-diff diff <old> <new>` as a subprocess | Fixture pairs to golden output, exit codes. |
| CI runner and hosts | `plcdiff.hosts.Host` interface with a fake in tests; the real ones get the HTTP transport injected | Create-then-update of the sticky comment against a fake; one manual run on a sample repo per host before a release. |
| Library boundary | A test that imports `plcmodel` and fails if any `plcdiff` module was loaded | Enforces [ADR 0002](adr/0002-library-and-app-split.md). |

Walking skeleton done check (phase 4), one command:

```sh
plc-diff diff tests/fixtures/plcopen/sample-a tests/fixtures/plcopen/sample-b | diff - tests/golden/plcopen-a-b.md
```

plus a PR that edits `staging/` and gets the same Markdown as a comment
from the container image. Bet 1 is done when the brief's circuit-breaker check
passes on two real exports in each of the three formats.

## Secrets and risk

- **Keys.** `GITHUB_TOKEN` is the job's own token (no secret to store).
  GitLab needs `PLC_DIFF_GITLAB_TOKEN` as a masked CI/CD variable in the
  user's project. The tool reads tokens only from the environment and never
  prints them. This repo holds no keys; its own release job uses the built-in
  `GITHUB_TOKEN` to push to ghcr.io.
- **PLC code stays with the user.** The tool sends nothing anywhere except the
  comment to the user's own Git host. No telemetry, no licence check, no
  network call in `plc-diff diff`.
- **What a bug costs.** A missed change means a reviewer approves logic they
  never saw, and it goes to a machine. Guards:
  - Adapters never drop content: anything they can't model is diffed as
    `Unmodelled` text and listed first.
  - Safety blocks, firmware and safety-signature changes are listed first,
    with a plain warning.
  - Each adapter has a "round-trip" fixture: an edit in TIA, Studio 5000 or
    CODESYS that changes one thing must give exactly one change.
  - The comment says which formats and versions were read and how many files
    were skipped as unrecognised.
- **Hostile files.** Exports come from strangers' repos: `defusedxml` blocks
  entity expansion and external entities; file size is capped (default
  200 MB per file).
- **Forked PRs** on GitHub get a read-only token, so the comment can't be
  posted there; the job then writes the Markdown to the job summary instead
  (not confirmed from the GitHub token reference; to check in scope 2).
- Nothing here spends money or writes to a PLC.

## Deploy

- **Where it runs:** on the user's machine (binary) and in the user's CI
  (container image). Nothing is hosted, so there is no staging server;
  "staging" is the `staging/` folder of this repo on GitHub (a GitLab
  sample project comes with the GitLab host), run against the `:rc` image
  tag. Changed 2026-12-23 from a separate sample repo: same-repo staging
  needs no cross-repo access to a private package.
- **CI of this repo:** GitHub Actions runs `scripts/check` on every PR. A
  version tag builds the three PyInstaller binaries and the container image,
  and pushes the image to ghcr.io.
- **Public steps for Jeb to approve:** making the ghcr.io package public
  (can't be undone), and where the binaries are published for testers (a
  public release-only repo or the landing page). Neither happens before the
  market test is ready.
- **Rollback:** users pin an image tag (`:0.1.2`, not `:latest`); a bad
  release is fixed by re-pointing `:0` to the last good version and
  publishing a patch.

## Format notes for the adapters

What each Bet 1 adapter keys on, and what was checked against real files.

- **TIA Portal Openness XML (V20).** One file per block; root `Document`,
  block element `SW.Blocks.FB` (and FC, OB, GlobalDB, by the same pattern;
  only FB was seen in samples), networks as `SW.Blocks.CompileUnit`. The
  interface section namespace version and whether a block export carries
  the F-signature were not confirmed: the controller's safety signature may
  need a separate export. To check on Jeb's V20 exports in scope 1.
  LAD/FBD networks (`FlgNet`) number their parts with UIds that can change
  between exports; the adapter turns them into a wire list keyed by part
  type and connections, not UId. This is the scope's main rabbit hole.
- **PLCopen XML (TC6 v2.01).** Namespace `http://www.plcopen.org/xml/tc6_0201`
  (seen in real files). Graphical bodies use `localId` numbers, handled the
  same way as TIA UIds.
- **Rockwell L5X.** Root `RSLogix5000Content`; `Controller` has
  `ProcessorType`, `MajorRev`, `MinorRev` (firmware). In a sample safety
  project the signature sits in a `SafetySignaturesHmac` element under
  `Controller`, not a `SafetySignature` attribute; check against a real
  GuardLogix export in scope 3. Rung text is already neutral text.
- **TIA V21 Git export.** Siemens announced a new export format for Git in
  V21 (press release, 2025-11-11) but did not say whether it is Openness XML;
  no adapter until test users send samples.

## Verified on 2026-12-19

| # | Fact | Source | Result | Changed a default? |
| - | ---- | ------ | ------ | ------------------ |
| 1 | GitHub step can run a public registry image with `uses: docker://host/image:tag` | [Workflow syntax](https://docs.github.com/en/actions/writing-workflows/workflow-syntax-for-github-actions) | Confirmed | Yes: CI ships as an image, not an action repo |
| 2 | A ghcr.io package can be public under a private repo; going public is permanent | [Package visibility](https://docs.github.com/en/packages/learn-github-packages/configuring-a-packages-access-control-and-visibility) | Confirmed | Listed as an approval step |
| 3 | PyInstaller lets bundled apps ship under any licence; latest 6.22.3 | [Licence](https://pyinstaller.org/en/stable/license.html), [PyPI](https://pypi.org/project/pyinstaller/) | Confirmed | No |
| 4 | defusedxml: PSF licence, 0.7.1, blocks entities and external entities | [PyPI](https://pypi.org/project/defusedxml/), [README](https://github.com/tiran/defusedxml) | Confirmed | No |
| 5 | PLCopen TC6 v2.01 namespace | Real files (Beremiz, ESBMC repos) | Confirmed from samples, not the spec | No |
| 6 | Openness: `Document` root, `SW.Blocks.FB`, `SW.Blocks.CompileUnit` | Sample exports on GitHub | Partly (FB only) | No |
| 7 | L5X: `RSLogix5000Content`, `ProcessorType`, `MajorRev`/`MinorRev` | Sample L5X files on GitHub | Confirmed from samples | No |
| 8 | L5X safety signature location | Sample file, L5Sharp | Differs from the plan: `SafetySignaturesHmac` element | Adapter reads the element |
| 9 | TIA V21 adds a Git export format | [Siemens press release](https://press.siemens.com/global/en/pressrelease/tia-portal-v21-combines-engineering-efficiency-higher-plant-availability) | Confirmed; format not named | No |
| 10 | GitLab job token can't write MR notes | [Job token docs](https://docs.gitlab.com/ci/jobs/ci_job_token/) | Not confirmed (only read endpoints listed) | Safe default: separate token variable |
| 11 | GitHub comment body limit 65,536 characters | REST docs | Not confirmed | Safe default: cap at 60,000 |
| 12 | Forked-PR `GITHUB_TOKEN` is read-only | [Secure use](https://docs.github.com/en/actions/reference/security/secure-use) | Partly | Fallback to the job summary |
| 13 | Openness block export carries the F-signature | none found | Not confirmed | Field is optional (`None`) |

Unconfirmed facts are not defaults; each has a safe fallback above and a
check in the scope that first needs it.
