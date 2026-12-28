# plc-diff

Readable diffs of PLC programs for PR review. Personal project of Jeb's,
closed source. Brief: docs/brief.md; architecture: docs/architecture.md,
ADRs in docs/adr/; words: GLOSSARY.md.

# Commands
- Check everything: scripts/check (fast: scripts/check --quick; the Stop hook runs that)
- Run one test file: uv run pytest -q tests/test_plcopen_adapter.py
- Install: uv sync (Python 3.12+, uv)
- Try it: uv run plc-diff diff tests/fixtures/plcopen/sample-a tests/fixtures/plcopen/sample-b
- Refresh a golden file after an intended output change: rerun that command
  into tests/golden/plcopen-a-b.md and read the diff before committing.
  Same for tia, l5x and codesys (names in scripts/done-check).
- Windows export agent (agent/, C#): scripts/check-agent (.NET SDK, plus mono off Windows); CI runs it on Windows
- Done check, one sample pair per format: scripts/done-check uv run --quiet plc-diff

# Rules
- Write the failing test first. Never delete, skip or weaken a test to make it pass.
- Show the command you ran and its output before saying something works.
- Use the simplest approach that passes the test; no unrequested abstractions.
- Runtime dependencies (the agent too: .NET Framework only): stdlib plus defusedxml only. Ask before adding one.

# Gotchas
- `plcmodel` must never import `plcdiff` (ADR 0002); tests/test_library_boundary.py fails if it does.
- Adapters never drop content: anything not modelled goes to `Unmodelled`
  (ADR 0003). Only true noise (timestamps, GUIDs/UIds, order, editor zoom) is removed.
- `plc-diff diff` exits 1 when there are changes (like `diff`), 2 on errors.
- Fixtures in tests/fixtures/{plcopen,tia,l5x} are hand-written, not real
  exports. tests/fixtures/public holds real pairs from public MIT repos, each
  with its licence. Real V20 Openness, PLCopen and L5X exports come from Jeb.
- Graphical logic goes through plcmodel/adapters/graph.py (ADR 0004). When it
  can't show something, raise Unsupported; never guess.
- A tag's `value` (L5X) is what the controller held, not program; it is listed
  last and not counted. `initial` is program.
- tia-export calls TIA Openness by name (ADR 0005), so a wrong member name only
  fails at run time. agent/fake-openness must copy the real API's names; it can't
  prove how TIA behaves. Never open a user's project itself, only a copy.
- The container image ships the PyInstaller binary only, never the source.

# Decisions made outside the repo
- Closed source for the market test; nothing goes public (ghcr.io package,
  binaries, landing page) without Jeb's yes. A public ghcr.io package can't go private again.
- Siemens work targets TIA V20 Openness XML (Jeb's licence); V21 samples come from test users.
- Tracker: GitHub Issues on this repo (.claude/tracker.md).
