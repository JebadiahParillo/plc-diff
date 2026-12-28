# A small .NET program exports TIA projects, calling TIA by name

A .zap or .ap file can only be read by TIA Portal itself, through its Openness API. `agent/tia-export` is a C# console program for .NET Framework 4.8, which Openness needs and Windows already has. It looks up Openness types and members by name while it runs, instead of being compiled against `Siemens.Engineering.dll`: that file isn't ours to pass on, so without it neither GitHub nor a cloud session could build the agent. It writes ordinary Openness XML plus a report, `tia-export.xml`, so plc-diff needs no knowledge of the agent beyond one small adapter.

## Considered options

- **Python with pythonnet**, to stay in one language: a new dependency and a much bigger exe, and it still needs the .NET side.
- **Compiling against Siemens' assembly**: catches a mistyped name at build time, but builds only on a PC with TIA Portal.
- **A PowerShell script**: no build, but company PCs often block scripts, and TIA's access window would ask about PowerShell as a whole.

## Consequences

- A wrong member name shows only when it runs: as an error, or for the few parts older versions lack (technology objects, software units) as a warning. The tests run the real exe against a stand-in (`agent/fake-openness`) that copies the real API's names; only a run on a PC with TIA proves the rest.
- It always works on a temporary copy and never saves, so it can't harm a project, and an older project can be upgraded without asking.
- What TIA refuses to export is listed in the report with TIA's checksums (or the date of the last edit, where it has one), so a change in it still shows in the diff.
- The export time is removed from each file, so exporting an unchanged project changes nothing in Git.
- V21 split the API into several assemblies; the agent stops at V20 until someone needs V21.
