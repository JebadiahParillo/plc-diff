# How a diff flows through the parts

The parts chart is in [architecture.md](architecture.md#shape-of-the-system).
This page follows one run through them.

## `plc-diff diff old new`

```mermaid
flowchart LR
  A[/"old and new exports<br/>(files or folders)"/] --> L["plcmodel.load<br/>sniff each file's root element,<br/>skip what no adapter accepts"]
  L --> P["One adapter per format (TIA, PLCopen, L5X)<br/>blocks, interfaces, logic as text, tags;<br/>the rest kept as Unmodelled text;<br/>ids, positions, dates dropped"]
  P --> C["canonical()<br/>sort every list by key"]
  C --> D["plcdiff.diff<br/>added / removed / changed by key;<br/>networks aligned by content;<br/>copies folded into the original"]
  D --> R["plcdiff.render<br/>Markdown, flagged changes first,<br/>tag values last"]
  R --> O[/"stdout; exit 0 same, 1 changed, 2 error"/]
```

## `tia-export project.zap20 folder`

```mermaid
flowchart LR
  Z[/".zap20 or .ap20"/] --> T["temporary copy<br/>upgraded if older"]
  T --> O["TIA Portal, hidden, through Openness<br/>each block, type and tag table to XML"]
  O --> S["drop the export time;<br/>note what TIA refused, with its checksum"]
  S --> F["update the output folder:<br/>changed files written, its own old ones deleted,<br/>tia-export.xml"]
  F --> G[/"commit it; plc-diff reads it<br/>like any other export"/]
```

An error before files are written leaves the output folder as it was.

## `plc-diff ci` on a pull or merge request

```mermaid
sequenceDiagram
  participant J as CI job (container image)
  participant G as git checkout
  participant M as plcmodel + plcdiff
  participant H as GitHub or GitLab REST
  J->>J: base and head from the PR event or CI variables
  J->>G: merge base, then git diff --raw base head -- paths
  J->>G: write both versions of each file into two temp folders
  J->>M: load both folders, diff, render
  J->>J: print the full diff to the job log
  J->>H: list comments, look for one starting with <!-- plc-diff -->
  alt found
    J->>H: update that comment (capped at 60,000 characters)
  else none, and an export changed
    J->>H: create a comment
  else refused on a fork's PR
    J->>J: write it to the job summary
  end
```

Tested at each seam: `tests/test_{plcopen,tia,l5x}_adapter.py` (fixture
to model, re-export noise to an equal model, a pair to golden Markdown),
`tests/test_graph.py` (parts and wires to statements), `tests/test_diff_render.py`
(model pair to golden Markdown), `tests/test_cli.py` (subprocess, exit
codes) and `tests/test_ci.py` (temporary git repo, plus both hosts with a
fake transport).
