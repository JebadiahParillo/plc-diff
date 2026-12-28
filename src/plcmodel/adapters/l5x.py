"""Rockwell L5X adapter: Studio 5000 Logix Designer exports, whole projects
and single components (a routine, an Add-On Instruction, a data type...).

Element and attribute meanings: Rockwell publication 1756-RM014A, "Logix 5000
Controllers Import/Export".

Modelled: controller, safety signature, data types, Add-On Instructions,
programs, routines (ladder and structured text as text, function block sheets
as statements, sequential charts as steps and links), tags, tasks, modules.
Everything else (trends, data logs, ...) is kept as canonical text.

Noise removed: export and edit dates, scan times, element ids, drawing
positions, and lists that only repeat what the program says (dependencies,
where a BOOL is packed). What a tag held at export time is `Tag.value`, apart
from the program, because an online controller changes it by running.
"""
import hashlib
import re
from xml.etree import ElementTree  # to build elements; defusedxml does the parsing

from plcmodel.adapters.graph import Node, Src, Unsupported, to_text
from plcmodel.adapters.xmltext import canonical_xml
from plcmodel.model import Block, Controller, Network, Program, Tag, Unmodelled

FORMAT = "Rockwell L5X"

# Attributes that change without anyone changing the program.
NOISE = {
    "Use", "UId", "ParentUId", "DataTypeUId", "Verified", "ExportDate", "LastModifiedDate",
    "EditedDate", "EditedBy", "SoftwareRevision", "LastScanTime", "MaxScanTime",
}
LAYOUT = {
    "X", "Y", "Width", "Height", "HideDesc", "DescX", "DescY", "DescWidth", "ShowActions",
    "VisiblePins", "Show", "SheetSize", "SheetOrientation",
}
# Encrypted, but still nobody's business in a PR comment.
SECRETS = {"SafetyLockPassword", "SafetyUnlockPassword"}
# Repeats what the component itself says: the names it uses.
DERIVED = {"Dependencies"}
# Containers for what has no folder of its own in Studio 5000's export.
AOI, IO, TASKS = "Add-On Instructions", "I/O", "Tasks"


def accepts(root) -> bool:
    return root.tag == "RSLogix5000Content"


# --- small readers ---

def _text(el) -> str:
    """An element's text, one line per language where it is translated."""
    if el is None:
        return ""
    translated = [c for c in el if c.get("Lang")]
    if translated:
        return "\n".join(f"{c.get('Lang')}: {_text(c)}" for c in translated)
    raw = "".join(el.itertext()).replace("\r\n", "\n")
    return "\n".join(line.rstrip() for line in raw.split("\n")).strip("\n")


def _attributes(el, *known) -> dict[str, str]:
    out = {}
    for k, v in el.attrib.items():
        if k in SECRETS:
            out[k] = f"(not shown, sha256 {hashlib.sha256(v.encode()).hexdigest()[:12]})"
        elif k not in NOISE and k not in known:
            out[k] = v
    return out


def _options(attributes: dict[str, str]) -> str:
    return ", ".join(f"{k}={v}" for k, v in sorted(attributes.items()))


def _xml(el) -> str:
    return canonical_xml(el, NOISE)


def _lines(el) -> str:
    """Structured text, one <Line> element per line."""
    lines = (("".join(line.itertext())).strip("\r\n").rstrip() for line in el.findall("Line"))
    return "\n".join(lines).strip("\n")


# --- tag data ---

def _members(el, path) -> list[tuple[str, str, str | None]]:
    """(path, value, forced value) of everything in a Decorated data element."""
    name = path + el.get("Index", "")
    if el.tag.endswith("Member"):
        name = f"{path}.{el.get('Name', '')}" if path else el.get("Name", "")
    value = el.get("Value")
    if value is None and not len(el):
        value = (el.text or "").strip() or None
    if value is not None:
        return [(name, value, el.get("ForceValue"))]
    return [m for child in el for m in _members(child, name)]


def _listed(members) -> str:
    """`path = value` lines, with runs of equal array elements on one line."""
    if len(members) == 1 and not members[0][0]:
        return members[0][1]
    lines: list[list] = []  # [array, first index, last index, value]
    for path, value in members:
        array, _, index = path[:-1].rpartition("[") if path.endswith("]") else (path, "", "")
        n = int(index) if index.isdigit() else None
        last = lines[-1] if lines else None
        if last and n is not None and last[2] is not None and (last[0], last[3]) == (array, value) \
                and last[2] + 1 == n:
            last[2] = n
        else:
            lines.append([array if n is not None else path, n, n, value])
    return "\n".join(
        (array if a is None else f"{array}[{a}]" if a == b else f"{array}[{a}..{b}]") + f" = {value}"
        for array, a, b, value in lines)


def _data(el, tag="Data") -> dict[str, str]:
    """What an export says a tag holds: "value", "forced", "configuration".

    The same data comes in up to three formats; the readable one wins.
    """
    found = {d.get("Format", ""): d for d in el.findall(tag)}
    if "Decorated" in found:
        members = [m for child in found["Decorated"] for m in _members(child, "")]
        out = {"value": _listed([(p, v) for p, v, _ in members])}
        forced = [(p, f) for p, _, f in members if f is not None]
        raw = next((_text(d) for d in reversed(el.findall("ForceData"))), "")
        if forced:
            out["forced"] = _listed(forced)
        elif re.search("[1-9a-fA-F]", raw):
            out["forced"] = " ".join(raw.split())
        return out
    if "String" in found:
        return {"value": _text(found["String"]).strip()}
    named = [d for f, d in found.items() if f not in {"", "L5K"}]
    if named:  # messages, alarms, axes: settings, not a running value
        return {"configuration": "\n".join(_xml(c) for d in named for c in d)}
    for form in ("L5K", ""):  # no readable copy, or too long for Studio 5000 to write one
        if form in found:
            value = " ".join(_text(found[form]).split())
            # A long list goes one item a line, so a diff shows just the one.
            out = {"value": value.replace(",", ",\n") if len(value) > 200 else value}
            forces = {d.get("Format", ""): d for d in el.findall("ForceData")}
            if form in forces:
                out["forced"] = " ".join(_text(forces[form]).split())
            return out
    return {}


# --- tags, parameters and members ---

def _type(el) -> str:
    kind = el.get("DataType") or ("alias" if el.get("AliasFor") else "")
    size = el.get("Dimensions") or el.get("Dimension") or "0"
    kind = "BOOL" if kind == "BIT" else kind
    return kind if size == "0" else f"{kind}[{','.join(size.split())}]"


def _tag(el, scope, running=True) -> Tag:
    """A tag, parameter or type member. `running` data may change by itself."""
    attributes = _attributes(el, "Name", "DataType", "Dimensions", "Dimension", "AliasFor", "Usage")
    data = _data(el) or _data(el, "DefaultData")
    for child in el:
        if child.tag in {"Description", "Data", "DefaultData", "ForceData"}:
            continue
        operands = [c for c in child if c.get("Operand") is not None]
        if operands and len(operands) == len(child):  # comments, units, limits per operand
            for c in operands:
                attributes[f"{c.tag.lower()} {c.get('Operand')}"] = _text(c)
        elif len(child) or (child.text or "").strip():
            attributes[child.tag] = _xml(child)
        else:
            attributes[child.tag] = _options(_attributes(child))
    for key in ("forced", "configuration"):
        if data.get(key):
            attributes[key] = data[key]
    fixed = not running or el.get("Constant") == "true"
    return Tag(
        scope=scope, name=el.get("Name", ""), data_type=_type(el), address=el.get("AliasFor"),
        initial=data.get("value") if fixed else None, value=None if fixed else data.get("value"),
        comment=_text(el.find("Description")) or None, attributes=attributes,
        safety=el.get("Class") == "Safety")


# --- ladder ---

def rung_text(neutral: str) -> str:
    """A rung's neutral text with every branch leg on its own line. Text that
    doesn't parse is returned as it is."""
    neutral = neutral.strip()
    out, depth, parens, i = [""], 0, 0, 0
    while i < len(neutral):
        c = neutral[i]
        if parens:
            if c == "'":  # a string literal; $' is a quote inside it
                end = re.compile(r"(?:[^'$]|\$.)*'", re.S).match(neutral, i + 1)
                if not end:
                    return neutral
                out[-1] += neutral[i:end.end()]
                i = end.end()
                continue
            parens += (c == "(") - (c == ")")
            out[-1] += c
        elif c == "(":
            parens = 1
            out[-1] += c
        elif c in "[,]":
            if c == "]" or c == ",":
                if not depth:
                    return neutral
            depth += (c == "[") - (c == "]")
            if c == "]":
                out[-1] = out[-1].rstrip()
                out += ["  " * depth + "]", "  " * depth]
            else:
                pad = "  " * (depth - 1)
                out.append(f"{pad}{c} ")
        elif c.isspace():
            pass
        else:
            if c != ";" and out[-1].endswith(")"):
                out[-1] += " "
            out[-1] += c
        i += 1
    lines = [line.rstrip() for line in out if line.strip()]
    text = "\n".join(lines)
    text = re.sub(r"\n\s*;$", ";", text)
    same = re.sub(r"\s", "", text) == re.sub(r"\s", "", neutral)
    return text if same and not depth and not parens else neutral


def _rungs(content) -> list[Network]:
    out = []
    for position, rung in enumerate(content.findall("Rung")):
        kind = rung.get("Type", "N")
        number = rung.get("Number", "")
        out.append(Network(
            index=int(number) if number.isdigit() else position,
            title="" if kind == "N" else f"online edit, rung type {kind}",
            comment=_text(rung.find("Comment")), text=rung_text(_text(rung.find("Text")))))
    return out


# --- function block diagrams ---

# Elements that call or access something instead of holding a tag of their own.
CALLS = {"JSR": "Routine", "SBR": "Routine", "RET": "Routine", "GSV": "Object", "SSV": "Object"}


def _sheet_node(el) -> Node | None:
    nid, kind = el.get("ID", ""), el.tag
    if kind in {"IRef", "ICon"}:
        name = (el.get("Operand") or "?") if kind == "IRef" else f">{el.get('Name')}<"
        node = Node(nid, "operand", name)
    elif kind in {"ORef", "OCon"}:
        name = (el.get("Operand") or "?") if kind == "ORef" else f">{el.get('Name')}<"
        node = Node(nid, "assign", name)
    elif kind == "Function":
        node = Node(nid, "call", el.get("Type", ""))
    elif kind in {"Block", "AddOnInstruction"}:
        name = el.get("Type") or el.get("Name", "")
        node = Node(nid, "box", el.get("Operand") or name, title=name if el.get("Operand") else "")
    elif kind in CALLS:
        node = Node(nid, "box", f"{kind} {el.get(CALLS[kind], '')}".strip())
    else:
        raise Unsupported(kind)
    shown = {"ID", "Operand", "Name", "Type", CALLS.get(kind, ""), *LAYOUT}
    node.extra = [f"{k}={v}" for k, v in sorted(_attributes(el, *shown).items())]
    if node.extra and kind not in {"Block", "AddOnInstruction", "Function", *CALLS}:
        raise Unsupported(f"unknown option on {kind}")
    return node


def _source_text(nodes, node) -> list[str]:
    return sorted(f"{pin} {nodes[s.node].text}" for pin, srcs in node.pins.items() for s in srcs)


def _sheet_text(sheet) -> str:
    """One sheet as statements, in an order that no drawing position or id
    can change: Logix runs wired blocks in wire order."""
    nodes: dict[str, Node] = {}
    notes = []
    for el in sheet:
        if el.tag in {"Description", "Attachment", "Wire", "FeedbackWire"}:
            continue  # an Attachment only ties a text box to a part
        if el.tag == "TextBox":
            notes += [f"// {line}" for line in _text(el.find("Text")).strip().splitlines()]
            continue
        node = _sheet_node(el)
        if node.id in nodes:
            raise Unsupported("two parts share an id")
        nodes[node.id] = node
        for arg in el:  # tags passed by reference
            if arg.tag not in {"Array", "InOutParameter"} or set(arg.attrib) - {"Name", "Operand", "Argument"}:
                raise Unsupported(f"{arg.tag} in {el.tag}")
            ref = f"{node.id} {arg.get('Name')}"
            nodes[ref] = Node(ref, "operand", arg.get("Operand") or arg.get("Argument") or "?")
            node.pins[arg.get("Name", "")] = [Src(ref)]
    for wire in sheet:
        if wire.tag not in {"Wire", "FeedbackWire"}:
            continue
        source, target = nodes.get(wire.get("FromID")), nodes.get(wire.get("ToID"))
        if source is None or target is None or _attributes(wire, "FromID", "ToID", "FromParam", "ToParam"):
            raise Unsupported("a wire to nothing")
        pin = wire.get("ToParam") or "in"
        if pin in target.pins:
            raise Unsupported("two wires into one pin")
        target.pins[pin] = [Src(source.id, wire.get("FromParam", ""))]
        if wire.tag == "FeedbackWire":  # read from the previous scan
            target.mods[pin] = ["FEEDBACK"]
    order = sorted(nodes.values(), key=lambda n: (
        n.kind == "assign", n.text, n.title, _source_text(nodes, n)))
    return "\n".join([*sorted(notes), to_text(order)]).strip("\n")


def _sheets(content) -> list[Network]:
    out = []
    for position, sheet in enumerate(content.findall("Sheet"), 1):
        try:
            text = _sheet_text(sheet)
        except Unsupported:
            text = canonical_xml(sheet, NOISE | LAYOUT)
        number = sheet.get("Number", "")
        out.append(Network(index=int(number) if number.isdigit() else position,
                           title="", comment=_text(sheet.find("Description")), text=text))
    return out


# --- sequential function charts ---

def _chart_part(el, name) -> list[str]:
    """A step, transition or anything else on a chart, with what's in it."""
    options = {k: v for k, v in _attributes(el, "ID", "Operand", *LAYOUT).items() if v != "false"}
    lines = [f"{el.tag} {name}".strip() + (f" {{{_options(options)}}}" if options else "")]
    if (el.text or "").strip():
        lines += ["  " + line for line in _text(el).strip().splitlines()]
    for child in el:
        if child.tag == "STContent":
            lines += [f"  | {line}" for line in _lines(child).splitlines()]
        elif child.tag == "Body":
            for part in child:
                lines += [f"  | {line}" for line in (
                    _lines(part) if part.tag == "STContent" else _xml(part)).splitlines()]
        else:
            lines += ["  " + line for line in _chart_part(child, child.get("Operand", ""))]
    return lines


def _chart_text(content) -> str:
    """Steps and transitions by name, then the links between them. Branches
    have no name of their own, so they get one from what leads into them."""
    links = [(el.get("FromID"), el.get("ToID")) for el in content if el.tag == "DirectedLink"]
    names, legs, branches, parts, notes = {}, {}, {}, [], []
    for el in content:
        if el.tag == "Branch":
            branches[el.get("ID")] = el
            for n, leg in enumerate(el.findall("Leg"), 1):
                legs[leg.get("ID")] = (el.get("ID"), n)
        elif el.tag == "TextBox":
            notes += [f"// {line}" for line in _text(el.find("Text")).strip().splitlines()]
        elif el.tag not in {"DirectedLink", "Attachment"}:
            name = el.get("Operand") or f"{el.tag} without a name"
            names[el.get("ID")] = name
            parts.append((el.tag, name, "\n".join(_chart_part(el, el.get("Operand", "")))))

    def branch_name(bid, seen=()):
        kind = f"{branches[bid].get('BranchType', '')} {branches[bid].get('BranchFlow', '')}".strip()
        if bid in seen:
            return kind
        ends = {bid, *(leg for leg, (owner, _) in legs.items() if owner == bid)}
        before = []
        for source, target in links:
            if target in ends:
                owner = source if source in branches else legs.get(source, (None,))[0]
                before.append(branch_name(owner, (*seen, bid)) if owner else names.get(source, "?"))
        return f"{kind} after {' and '.join(sorted(before)) or 'nothing'}"

    taken: dict[str, int] = {}
    for bid, el in branches.items():
        name = branch_name(bid)
        taken[name] = taken.get(name, 0) + 1
        names[bid] = f"[{name}]" if taken[name] == 1 else f"[{name}]#{taken[name]}"
        options = _attributes(el, "ID", "BranchType", "BranchFlow", *LAYOUT)
        count = f"{len(el.findall('Leg'))} legs"
        for n, leg in enumerate(el.findall("Leg"), 1):
            if _attributes(leg, "ID", *LAYOUT) or len(leg):
                count += f"; leg {n} " + " ".join(_xml(leg).split()).replace(f' ID="{leg.get("ID")}"', "")
        parts.append(("Branch", name, f"Branch {names[bid]} {count}"
                      + (f" {{{_options(options)}}}" if options else "")))
    for leg, (owner, n) in legs.items():
        names[leg] = f"{names[owner]} leg {n}"
    rank = {"Step": 0, "Transition": 1, "Branch": 2, "Stop": 3}
    parts.sort(key=lambda p: (rank.get(p[0], 4), p[1], p[2]))
    linked = sorted(f"Link {names.get(a, '?')} -> {names.get(b, '?')}" for a, b in links)
    return "\n".join([*sorted(notes), *(p[2] for p in parts), *linked])


# --- routines ---

def _protected(el) -> str:
    """Source-protected content: only whether it changed can be said. Studio
    5000 encrypts it anew on every export, so where there is an edit date,
    that is the sign of a change and the encrypted text is not."""
    if el.get("EditedDate"):
        return f"Source protected: only its owner can read it.\nLast edited {el.get('EditedDate')}"
    code = "".join((el.text or "").split()) + "".join("".join((c.tail or "").split()) for c in el)
    return ("Source protected: only its owner can read it. It has no edit date, and the encrypted\n"
            "text differs after every export, so this may not be a change.\n"
            f"sha256 {hashlib.sha256(code.encode()).hexdigest()}")


def _content(el) -> list[Network]:
    """The networks in one <...Content> element of a routine."""
    if el.tag == "RLLContent":
        networks = _rungs(el)
    elif el.tag == "STContent":
        networks = [Network(1, "", "", _lines(el))]
    elif el.tag == "FBDContent":
        networks = _sheets(el)
    else:
        networks = [Network(1, "", "", _chart_text(el))]
    edit = el.get("OnlineEditType") or "Original"
    if edit != "Original":  # a second copy of the logic, waiting to be accepted
        for network in networks:
            network.title = "; ".join(t for t in (f"online edit: {edit}", network.title) if t)
    return networks


class _Reader:
    """Reads one file into a Program."""

    def __init__(self, root, name):
        self.file = name
        self.whole = root.get("TargetType", "Controller") == "Controller"
        # An export of one component also holds a copy of every type and AOI
        # it uses, as they were that day. Kept apart, so that a copy can't be
        # taken for the original.
        self.copies = f"copies in {root.get('TargetName', name)}"
        self.program = Program(source_format=FORMAT, copies=[] if self.whole else [self.copies])
        self.root = root

    def place(self, el, container="") -> str:
        """The container of an item: under `copies` if it is only context."""
        if self.whole or el.get("Use") == "Target":
            return container
        return "/".join(p for p in (self.copies, container) if p)

    def keep(self, el, path):
        """What has no place in the model stays as text."""
        self.program.unmodelled.append(Unmodelled(f"{self.file}:{path}", _xml(el)))

    def rest(self, el, path, *known):
        for child in el:
            if child.tag not in known and child.tag not in DERIVED:
                label = f"[{child.get('Name')}]" if child.get("Name") else ""
                self.keep(child, f"{path}/{child.tag}{label}")

    def block(self, el, kind, container, language="", known=(), **fields) -> Block:
        attributes = _attributes(el, "Name", "Type", "Class", *known)
        if el.get("Class") and el.get("Class") != "Standard":
            attributes["Class"] = el.get("Class")
        if _text(el.find("Description")):
            attributes["comment"] = _text(el.find("Description"))
        attributes.update(fields.pop("attributes", {}))
        block = Block(kind=kind, name=el.get("Name", ""), language=language, container=container,
                      attributes=attributes, safety=el.get("Class") == "Safety", **fields)
        return block

    # --- the parts of a controller ---

    def data_type(self, el):
        hidden = {m.get("Name") for m in el.iter("Member") if m.get("Hidden") == "true"}
        packed = {m.get("Target") for m in el.iter("Member")} & hidden
        tags = []
        for m in el.iter("Member"):
            if m.get("Name") in packed:
                continue  # the byte Studio 5000 adds to hold BOOLs
            tag = _tag(m, "", running=False)
            if tag.attributes.get("Hidden") == "false":
                del tag.attributes["Hidden"]
            if m.get("Target") in packed:  # which bit: follows from the order
                tag.attributes.pop("Target")
                tag.attributes.pop("BitNumber", None)
            tags.append(tag)
        block = self.block(el, "UDT", self.place(el), interface=tags,
                           member_order=[t.full_name for t in tags])
        properties = el.find("CustomProperties")
        if properties is not None:
            block.attributes["CustomProperties"] = _xml(properties)
        self.rest(el, f"type[{block.name}]", "Members", "Description", "CustomProperties")
        self.program.types.append(block)

    def instruction(self, el):
        """An Add-On Instruction, readable or source protected."""
        tags = []
        for parameter in el.findall("Parameters/Parameter"):
            tags.append(_tag(parameter, parameter.get("Usage", ""), running=False))
        for local in el.findall("LocalTags/LocalTag"):
            tags.append(_tag(local, "Local", running=False))
        container = self.place(el, AOI)
        block = self.block(el, "AOI", container, interface=tags,
                           known=("EncodedType", "EncryptionConfig"),
                           member_order=[t.full_name for t in tags if t.scope != "Local"])
        for note in ("RevisionNote", "AdditionalHelpText"):
            if _text(el.find(note)):
                block.attributes[note] = _text(el.find(note))
        history = el.find("SignatureHistory")
        if history is not None:
            block.attributes["SignatureHistory"] = "\n".join(
                " ".join([_options(_attributes(h)), _text(h.find("Description"))]).strip() for h in history)
        if el.tag == "EncodedData":
            block.language = "protected"
            block.body = [Network(1, "", "", _protected(el))]
        self.program.blocks.append(block)
        path = f"{container}/{block.name}"
        self.routines(el, path, block.safety)
        self.rest(el, f"aoi[{block.name}]", "Description", "Parameters", "LocalTags", "Routines",
                  "RevisionNote", "AdditionalHelpText", "SignatureHistory")

    def routines(self, owner, container, safety):
        for el in owner.iterfind("Routines/*"):
            language = el.get("Type", "")
            block = self.block(el, "Routine", container, language, known=("EncodedType", "EncryptionConfig"))
            block.safety = block.safety or safety
            if el.tag == "EncodedData":
                block.body = [Network(1, "", "", _protected(el))]
            for child in el:
                if child.tag in {"RLLContent", "STContent", "FBDContent", "SFCContent"}:
                    block.body += _content(child)
                    inside = {"RLLContent": "Rung", "STContent": "Line", "FBDContent": "Sheet"}.get(child.tag)
                    if inside:
                        self.rest(child, f"routine[{container}/{block.name}]", inside)
                elif child.tag != "Description":
                    self.keep(child, f"routine[{container}/{block.name}]/{child.tag}")
            self.program.blocks.append(block)

    def program_(self, el):
        context = el.get("Use") == "Context"
        block = self.block(el, "Program", self.place(el), interface=[
            _tag(t, t.get("Usage", "")) for t in (*el.iterfind("Tags/Tag"), *el.iterfind("LocalTags/LocalTag"),
                                                  *el.iterfind("Parameters/Parameter"))])
        children = [c.get("Name", "") for c in el.iterfind("ChildPrograms/ChildProgram")]
        if children:
            block.attributes["child programs"] = "\n".join(sorted(children))
        if not context or block.interface or block.attributes:
            self.program.blocks.append(block)
        # The routine or rung that was exported is the target, wherever it sits.
        container = block.name if self.whole or context or not block.container else f"{block.container}/{block.name}"
        self.routines(el, container, block.safety)
        self.rest(el, f"program[{block.name}]", "Description", "Tags", "LocalTags", "Parameters",
                  "Routines", "ChildPrograms")

    def task(self, el):
        scheduled = [p.get("Name", "") for p in el.iterfind("ScheduledPrograms/ScheduledProgram")]
        extra = {"type": el.get("Type", "")}
        if el.find("EventInfo") is not None:
            extra.update(_attributes(el.find("EventInfo")))
        self.program.blocks.append(self.block(
            el, "Task", self.place(el, TASKS), attributes=extra,
            body=[Network(1, "Scheduled programs, in order", "", "\n".join(scheduled))]))
        self.rest(el, f"task[{el.get('Name')}]", "Description", "ScheduledPrograms", "EventInfo")

    def module(self, el):
        def running(child):
            if child.tag in {"InputTag", "OutputTag"}:  # what the I/O read when exported
                forced = _data(child).get("forced")
                for data in [d for d in child if d.tag in {"Data", "ForceData"}]:
                    child.remove(data)
                if forced:
                    ElementTree.SubElement(child, "Forced").text = "; ".join(forced.splitlines())
            elif child.tag == "ConfigTag":
                readable = _data(child)
                note = [f"{k}: {v}" if "\n" not in v else f"{k}:\n{v}" for k, v in readable.items()]
                note += [_xml(c) for c in child if c.tag not in {"Data", "ForceData"}]
                return "\n".join([f"<ConfigTag {_options(_attributes(child))}>", *note])
            return None

        body = [Network(i, child.tag, "", canonical_xml(child, NOISE, replace=running))
                for i, child in enumerate((c for c in el if c.tag not in {"Description", "EKey"}), 1)]
        block = self.block(el, "Module", self.place(el, IO), body=body)
        if not block.name:  # a drive's own peripherals have no name, only a port
            address = next((p.get("Address") for p in el.iter("Port") if p.get("Upstream") == "true"), "?")
            block.name = f"{el.get('ParentModule', '')} port {address}".strip()
        key = el.find("EKey")
        if key is not None:
            block.attributes["electronic keying"] = " ".join(key.attrib.values())
        block.safety = block.safety or el.get("SafetyEnabled") == "true" or bool(el.get("SafetyNetwork"))
        self.program.blocks.append(block)

    def controller(self, el):
        ctrl = Controller(el.get("Name", ""), model=el.get("ProcessorType"))
        if el.get("MajorRev"):
            ctrl.firmware = f"{el.get('MajorRev')}.{el.get('MinorRev', '0')}"
        ctrl.attributes = _attributes(el, "Name", "ProcessorType", "MajorRev", "MinorRev")
        if _text(el.find("Description")):
            ctrl.attributes["comment"] = _text(el.find("Description"))
        readers = {
            "DataTypes": self.data_type, "AddOnInstructionDefinitions": self.instruction,
            "Programs": self.program_, "Tasks": self.task, "Modules": self.module,
            "Tags": lambda t: self.program.tags.append(_tag(t, self.place(t))),
        }
        expected = {
            "DataTypes": {"DataType"}, "AddOnInstructionDefinitions": {"AddOnInstructionDefinition", "EncodedData"},
            "Programs": {"Program"}, "Tasks": {"Task"}, "Modules": {"Module"}, "Tags": {"Tag"},
        }
        for part in el:
            if part.tag == "Description":
                continue
            if part.tag in readers:
                for item in part:
                    if item.tag in expected[part.tag]:
                        readers[part.tag](item)
                    else:
                        self.keep(item, f"{part.tag}/{item.tag}[{item.get('Name', '')}]")
            elif part.tag == "SafetyInfo":
                info = _attributes(part)
                ctrl.safety_signature = info.pop("SafetySignature", None)
                ctrl.attributes.update({k if "safety" in k.lower() else f"Safety {k}": v for k, v in info.items()})
                for child in part:
                    ctrl.attributes[child.tag] = "\n".join(
                        sorted(p.strip() for p in _text(child).split(",") if p.strip())) or _xml(child)
            elif not len(part) and not (part.text or "").strip():  # plain settings
                ctrl.attributes.update({f"{part.tag} {k}": v for k, v in _attributes(part).items()})
            else:
                named = [c for c in part if c.get("Name")]
                if len(named) == len(part) and named:
                    self.rest(part, part.tag)
                else:
                    self.keep(part, part.tag)
        if self.whole or ctrl.model:
            self.program.controllers.append(ctrl)

    def read(self) -> Program:
        self.program.source_version = f"Logix Designer {self.root.get('SoftwareRevision', '')}".strip()
        for child in self.root:
            if child.tag == "Controller":
                self.controller(child)
            elif child.tag == "Module":
                self.module(child)
            else:
                self.keep(child, child.tag)
        return self.program


def read(root, name: str) -> Program:
    return _Reader(root, name).read()
