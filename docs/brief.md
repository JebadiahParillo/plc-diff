# Brief: plc-diff

- Written: 2026-12-18 by Claude for Jeb, from the [scoped plan](https://claude.ai/artifact/TgoSnvtYC5U36NBboqifja) and research idea 01 (JebadiahParillo/controls-opportunity-research, PR 1)
- MVP budget: up to 3 scopes (small batch, the plan's Bet 1); 2 sessions per scope
- Circuit breaker: done means two real exports of one project, in each of TIA V20 Openness XML, PLCopen XML and L5X, give a PR comment that names every changed block, network or rung, and tag, with no false changes from reordering, timestamps or GUIDs; trips if the 3 scopes are spent, a scope is still uphill after 2 sessions, or the usage cap is hit
- Lead times: none to build. TIA V21 Git export samples depend on test users; no date
- Grilled: 2026-12-19 with Jeb (story, done check, closed source, personal)
- Shaping: skipped. The plan already fixes the problem, the done check and the three scopes; Bet 1 is software only, one job, and reads documented text exports. Fast path fits: run architecture, repo setup and the scopes back to back

## Who and what job

A controls engineer at a small integrator or OEM machine builder whose team
already keeps PLC projects in GitHub or GitLab. The one job: review a
colleague's PLC change in the pull request, before it goes to a machine.

Jeb's own team saves Siemens project archives to a SharePoint page, with
letters and numbers in the file name as the only version history. Nobody can
see what changed between two of them without opening both in TIA Portal. He
also inherits projects built for old systems that have to be read and
understood before anyone can touch them.

Where teams do use Git, it shows binary project files or exploded XML where
the real change is buried in reordering and timestamps, so nobody reviews it.
One CODESYS team built its own VS Code extension and CI because nothing
existed (CODESYS Forge, 2026-06-11).

Known gap: TIA archives are binary, so in the MVP someone exports Openness
XML by hand before the diff can read them. The Windows export agent (Bet 2,
scope 5; Jeb moved its TIA part ahead of the market test on 2026-12-28) does that
step; turning a folder of old archives into
a Git history is the archaeology import (Bet 3, scope 8).

## Why build it

- Copia and octoplant: own platform or plant backup, enterprise sales, no
  review in the team's own Git host.
- Vendor compare (TIA compare, Logix Compare): inside one vendor's IDE, no
  review workflow.
- Rockwell `l5xplode`, `logix-workbench`, rungdiff, TIA add-ins: one vendor
  or one language each, hobby maintenance, noisy.

Stable text exports only arrived in the last year (TIA V21 Git export, Nov
2025; Rockwell's tools), so a light tool that reads exports in CI, across
vendors, is newly possible. The same shared model later carries every other
format and lost-project recovery (plan, Bets 2 and 3).

## Success

The market test from the research (Gate 1): 30+ sign-ups, 3+ people running
it on their own project, and 1+ pre-order or written commitment to a paid
pilot. Kill: under 10 sign-ups and nobody tries it on their own project.

## Constraints

- Budget: no hosting; it runs as a CLI and in the customer's CI. A landing
  page with a pre-order for the test.
- Platforms: CLI on Linux, Windows and macOS; GitHub Action; GitLab CI job.
  No vendor software needed (Tier A text exports only).
- Data and accounts: reads the user's exports in their own repo and CI; PLC
  code never leaves their control. No API keys in the MVP. Only the CI
  token to post the PR comment.
- Ownership: Jeb's personal project, not his employer's. Closed source for
  the market test; the free CLI ships as a binary, not as public code.
- Rules: read only, never touches a PLC. Siemens support is built and tested
  on TIA V20 Openness XML (Jeb's licence is V20 or older); V21 comes from
  test users' samples.
- Design: parsers and the shared program model are a library of their own,
  importable without the diff and PR layer (the compliance kit reuses them).
  Where an export carries them, the model exposes controller and firmware
  versions and the safety signature (F-signature, Rockwell safety task
  signature, CODESYS Safety) as fields.

## Non-goals for the first version

- LAD and FBD rendering (Bet 2, scope 4); ST and networks show as text.
- Binary project files (.ap*, .ACD, .project) and the Windows export agent
  (Tier B); readers for old binaries (Tier C).
- Lost-project recovery: archaeology import and PLC upload (Bet 3).
- Anything live: backups, uploads, writing to a PLC.
- AI change summary, hosted Git, editing code, licence keys.
- TIA V21 Git export adapter, until test users send samples.
