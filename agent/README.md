# tia-export

Turns a TIA Portal project, archived (`.zap20`) or not (`.ap20`), into text files
that `plc-diff` and Git can read. It drives the TIA Portal on your own PC.

Status: **tested against a stand-in for TIA only.** It has not run against a
real TIA Portal yet.

## Before the first run

1. TIA Portal V20 (or older) with **TIA Portal Openness**, an option in its setup.
2. Your Windows user in the local group **Siemens TIA Openness** (Computer
   Management > Local Users and Groups). Sign out of Windows and in again.
3. `tia-export.exe`: the `tia-export` artifact of the latest
   [agent run](https://github.com/JebadiahParillo/plc-diff/actions/workflows/agent.yml).
   There is nothing to install.

On the first run TIA shows an "Openness access" window: choose **Yes to all**. A new
version of the exe asks again.

## Use

```bat
tia-export Line3_v2.zap20 C:\repos\line3\plc
```

Commit the output folder. The next version goes into the same folder, and the
pull request then shows what changed. To compare two archives without Git, export
each to its own folder and run `plc-diff diff old new`.

`tia-export --help` lists the options. Exit code 0: everything exported; 1: some
blocks could not be; 2: an error, with the output folder left as it was. (Only a
failure while writing to that folder, such as a full disk, can leave it half done;
run it again or restore it from Git.)

## What it does

- Works on a temporary copy. Your project is never opened, changed or upgraded.
- Uses the TIA version that saved the project if it is installed, else the newest
  one, upgrading the copy. Compare exports made with the same version
  (`--tia-version 20`).
- Exports blocks, PLC data types, tag tables, technology objects and software
  units of every PLC.
- Lists in `tia-export.xml` each PLC's order number and firmware, and every block
  TIA would not export: know-how protected, or not compiled (`--compile` helps
  if the block has no errors). A later change to such a block still shows in the
  diff; where TIA gives no way to tell, the report says so.
- Leaves out: system blocks TIA makes itself, external source files, watch
  and force tables, alarm classes and text lists, hardware configuration beyond the PLC's type, HMI and
  drives.
- Deletes files of blocks that are no longer in the project, but only files an
  earlier run wrote (`tia-export.xml` lists them). It never overwrites or deletes
  a file of yours.

If a project asks for a user name and password, `--show-tia` shows TIA's window
so you can sign in. This is untried.

## Work on it

`scripts/check-agent` builds it and runs the tests (.NET SDK; on Linux and macOS
also mono). Why it is built this way: [ADR 0005](../docs/adr/0005-windows-agent-calls-tia-by-name.md).
