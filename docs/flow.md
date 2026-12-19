# How a diff flows through the parts

The parts chart is in [architecture.md](architecture.md#shape-of-the-system).
This page follows one run of the walking skeleton through them.

## `plc-diff diff old new`

```mermaid
flowchart LR
  A[/"old and new exports<br/>(files or folders)"/] --> L["plcmodel.load<br/>sniff each file's root element,<br/>skip what no adapter accepts"]
  L --> P["PLCopen adapter<br/>POUs, interfaces, ST bodies, global tags;<br/>the rest kept as Unmodelled text;<br/>timestamps dropped"]
  P --> C["canonical()<br/>sort every list by key"]
  C --> D["plcdiff.diff<br/>added / removed / changed by key;<br/>networks aligned by content"]
  D --> R["plcdiff.render<br/>Markdown, flagged changes first,<br/>capped at 60,000 characters"]
  R --> O[/"stdout; exit 0 same, 1 changed, 2 error"/]
```

## `plc-diff ci` on a pull request

```mermaid
sequenceDiagram
  participant J as CI job (container image)
  participant G as git checkout
  participant M as plcmodel + plcdiff
  participant H as GitHub REST
  J->>J: base and head SHAs from the PR event
  J->>G: git diff --name-only base...head -- paths
  J->>G: git show base:file and head:file into two temp folders
  J->>M: load both folders, diff, render
  J->>H: list PR comments, look for <!-- plc-diff -->
  alt found
    J->>H: PATCH that comment
  else none
    J->>H: POST a new comment
  end
```

Tested at each seam: `tests/test_plcopen_adapter.py` (fixture to model
snapshot, re-export noise to an equal model), `tests/test_diff_render.py`
(model pair to golden Markdown), `tests/test_cli.py` (subprocess, exit
codes) and `tests/test_ci.py` (temporary git repo and a fake host, plus the
GitHub host with a fake transport).
