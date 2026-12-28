# plc-diff

Readable diffs of PLC programs for review in a pull request, built on a vendor-neutral model of the program.

## Inputs

**Export**:
A text file (or folder of files) that a vendor's engineering tool writes out from a project, such as TIA Openness XML, PLCopen XML or L5X.
_Avoid_: dump, backup, source

**Project file**:
The vendor tool's own binary save (.ap*, .ACD, .project). Not read in Bet 1; a later **Export agent** turns it into an **Export**.
_Avoid_: archive (except for TIA's own .zap archives)

**Export agent**:
The program that runs on a Windows PC with the vendor's tool and turns a **Project file** into an **Export**. For TIA it is `tia-export`.
_Avoid_: converter, runner

**Export report**:
The file `tia-export.xml` an **Export agent** adds to its **Export**: each **Controller**, the files written, and what the vendor's tool would not export.
_Avoid_: manifest, log

**Tier**:
How hard a format is to read: A, a text **Export** read directly; B, a **Project file** that needs the vendor tool to export; C, a binary read with no vendor tool.

**Adapter**:
The code that reads one format of **Export** into the **Program model**, removing that format's **Noise**.
_Avoid_: parser, importer, plugin

## The model

**Program model**:
The vendor-neutral description of one program version: its **Controllers**, **Blocks**, **Tags** and any **Unmodelled** content.
_Avoid_: AST, project model, IR

**Controller**:
The PLC a program runs on, with its model, **Firmware** and **Safety signature**.
_Avoid_: CPU, device, PLC (in code)

**Firmware**:
The controller's operating-system version as the **Export** records it.

**Safety signature**:
The checksum a vendor tool computes over a safety program (Siemens F-signature, Rockwell safety task signature, CODESYS Safety), recorded as the **Export** gives it.
_Avoid_: CRC, collective signature (Siemens-only term)

**Block**:
A unit of program code or data with a name: OB, FB, FC, DB, POU, routine, AOI or UDT.
_Avoid_: module, routine (as the general word), POU (as the general word)

**Network**:
One numbered piece of a **Block**'s logic: a network in TIA, a rung in Logix, a body section in PLCopen.
_Avoid_: rung (as the general word), segment

**Tag**:
A named variable, global or in a **Block**'s interface.
_Avoid_: variable, symbol, member

**Key**:
The name or path that identifies an item across two **Exports** of the same program, never a GUID, UId or file position.

**Unmodelled**:
Content an **Adapter** found but cannot yet place in the model, kept as canonical text so its changes still show.
_Avoid_: unknown, other, raw

**Noise**:
Differences between two **Exports** that are not program changes: element order, GUIDs, UIds, drawing positions, timestamps.

**Tag value**:
What a **Tag** held at the moment of the **Export** (Rockwell). Not part of the program: a running **Controller** changes it by itself.
_Avoid_: initial value, start value (those are program)

**Copy**:
A type or FB written again inside something that uses it. A change in one is counted with the original's, not listed again.

## Output

**Change set**:
The list of added, removed and changed items between two **Program models**.
_Avoid_: delta, patch

**Sticky comment**:
The one PR or MR comment plc-diff owns, updated on each push instead of adding a new one.
