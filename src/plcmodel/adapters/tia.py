"""Siemens TIA Portal Openness XML adapter.

One file per block, data type or tag table. Element names are matched
without their namespace, because the namespace carries a version that
changes with the TIA release while the elements stay the same.

Noise removed: ID and UId numbers, export time, installed products,
compile and modification dates, and anything the export itself marks as
Informative dates. Everything else is modelled or kept as Unmodelled.
"""
import posixpath
import re

from plcmodel.adapters.graph import Node, Src, Unsupported, to_text
from plcmodel.adapters.xmltext import canonical_xml, local
from plcmodel.model import Block, Network, Program, Tag, Unmodelled

FORMAT = "TIA Openness XML"

# Numbering that a re-export may change, and dates.
NOISE_ATTRS = {"ID", "UId", "CompositionName"}
NOISE_ATTRIBUTES = {
    "CompileDate", "CreationDate", "ModifiedDate", "InterfaceModifiedDate",
    "CodeModifiedDate", "ParameterModified", "StructureModified", "IsConsistent",
}
BLOCK_KINDS = {
    "SW.Blocks.OB": "OB", "SW.Blocks.FB": "FB", "SW.Blocks.FC": "FC",
    "SW.Blocks.GlobalDB": "DB", "SW.Blocks.InstanceDB": "DB", "SW.Blocks.ArrayDB": "DB",
    "SW.TechnologicalObjects.TechnologicalInstanceDB": "DB",
    "SW.Types.PlcStruct": "UDT",
}
COMPARE = {"Eq": "=", "Ne": "<>", "Gt": ">", "Lt": "<", "Ge": ">=", "Le": "<="}
GATES = {"O": "OR", "A": "AND", "X": "XOR"}
COILS = {"Coil": ":=", "SCoil": "S=", "RCoil": "R="}


def accepts(root) -> bool:
    return root.tag == "Document" and any(c.tag.startswith("SW.") for c in root)


def _child(el, name):
    return next((c for c in _kids(el) if local(c.tag) == name), None)


def _children(el, name):
    return [c for c in _kids(el) if local(c.tag) == name]


def _kids(el) -> list:
    return list(el) if el is not None else []


def _text(el) -> str:
    return (el.text or "").replace("\r\n", "\n") if el is not None else ""


def _by_language(pairs) -> str:
    """One text, or one line per language when a project has several."""
    pairs = [(lang, text.strip("\n")) for lang, text in pairs if text.strip()]
    if len(pairs) == 1:
        return pairs[0][1]
    return "\n".join(f"{lang}: {text}" for lang, text in sorted(pairs))


def _multilingual(obj_list, name) -> str:
    """The Title or Comment MultilingualText in an ObjectList."""
    for text in _children(obj_list, "MultilingualText"):
        if text.get("CompositionName") == name:
            pairs = []
            for item in _children(_child(text, "ObjectList"), "MultilingualTextItem"):
                attrs = _child(item, "AttributeList")
                pairs.append((_text(_child(attrs, "Culture")), _text(_child(attrs, "Text"))))
            return _by_language(pairs)
    return ""


# --- interfaces ---

def _comment(el) -> str:
    return _by_language(
        (t.get("Lang", ""), _text(t)) for t in _children(el, "MultiLanguageText"))


def _member(member, scope, prefix, tags, origin):
    """One interface member, then the members nested in it.

    `origin` is (type name, path inside it) when the member is part of the
    expanded copy of a UDT or FB that TIA writes into everything using it.
    """
    name = prefix + member.get("Name", "")
    attributes = {k: v for k, v in member.attrib.items() if k not in {"Name", "Datatype"}}
    initial = comment = None
    nested, elements = [], []  # elements: start values and comments in an array
    for child in member:
        kind = local(child.tag)
        if kind == "StartValue":
            initial = _text(child) or child.get("ConstantName")
        elif kind == "Comment":
            comment = _comment(child) or None
        elif kind == "AttributeList":
            for attr in child:
                attributes[attr.get("Name", local(attr.tag))] = _text(attr)
        elif kind == "Member":
            nested.append(child)
        elif kind == "Sections":
            for section in _children(child, "Section"):
                nested += _children(section, "Member")
        elif kind == "Subelement":
            line = f"[{child.get('Path', '')}]"
            for part in child:
                if local(part.tag) == "StartValue":
                    line += f" = {_text(part) or part.get('ConstantName', '')}"
                elif local(part.tag) == "Comment":
                    line += f" // {_comment(part)}"
                else:
                    line += f" {' '.join(canonical_xml(part, NOISE_ATTRS).split())}"
            elements.append(line)
        else:
            attributes[kind] = canonical_xml(child, NOISE_ATTRS)
    if elements:
        attributes["elements"] = "\n".join(elements)
    datatype = member.get("Datatype", "")
    tags.append(Tag(scope=scope, name=name, data_type=datatype, initial=initial,
                    comment=comment, attributes=attributes, from_type=origin))
    expands = _child(member, "Sections") is not None
    for child in nested:
        if expands:  # the innermost type wins: it's the one that would change
            named = re.search(r'"([^"]+)"$', datatype)  # also Array[..] of "Type"
            inner = (named.group(1) if named else datatype, child.get("Name", ""))
        elif origin:
            inner = (origin[0], f"{origin[1]}.{child.get('Name', '')}")
        else:
            inner = None
        _member(child, scope, name + ".", tags, inner)


def _interface(el, instance_of) -> tuple[list[Tag], list[str]]:
    tags: list[Tag] = []

    def section(sec):
        for item in sec:
            if local(item.tag) == "Member":
                origin = (instance_of, item.get("Name", "")) if instance_of else None
                # A data type has one section, named None.
                scope = sec.get("Name", "").replace("None", "")
                _member(item, scope, "", tags, origin)
            elif local(item.tag) == "Sections":  # GRAPH's Base section
                for inner in _children(item, "Section"):
                    section(inner)

    for sections in _children(el, "Sections"):
        for sec in _children(sections, "Section"):
            section(sec)
    return tags, [t.full_name for t in tags]


# --- operands ---

def _quoted(name: str) -> str:
    return name if name.replace("_", "a").isalnum() and not name[:1].isdigit() else f'"{name}"'


def _component(comp, first_global) -> str:
    name = comp.get("Name", "")
    quoted = any(local(b.tag) == "BooleanAttribute" and b.get("Name") == "HasQuotes"
                 for b in comp)
    text = f'"{name}"' if first_global or quoted else _quoted(name)
    index = [_operand(c) for c in comp if local(c.tag) == "Access"]
    if index:
        text += f"[{', '.join(index)}]"
    if comp.get("SliceAccessModifier"):
        text += f".%{comp.get('SliceAccessModifier').upper()}"
    known = {"Name", "UId", "AccessModifier", "SliceAccessModifier"}
    other = [f"{k}={v}" for k, v in comp.attrib.items() if k not in known]
    return text + (f"{{{', '.join(other)}}}" if other else "")


def _path(components, scope) -> str:
    is_global = scope == "GlobalVariable"
    parts = [_component(c, is_global and i == 0) for i, c in enumerate(components)]
    return ("" if is_global else "#") + ".".join(parts)


def _constant(el) -> str:
    if el.get("Name"):
        return _quoted(el.get("Name"))
    value, kind = _text(_child(el, "ConstantValue")), _text(_child(el, "ConstantType"))
    # Say the type only where the value's own spelling doesn't.
    # (5 may be an Int or a DInt: TIA shows no difference either.)
    plain = {"", "Int", "DInt", "Bool", "String", "Time", "Char"}
    return value if kind in plain else f"{value}{{{kind}}}"


def _operand(access) -> str:
    """An Access element as TIA shows it: #local.x, "DB".x[1], 5, T#1s."""
    scope = access.get("Scope", "")
    for el in access:
        kind = local(el.tag)
        if kind == "Symbol":
            return _path(_children(el, "Component"), scope)
        if kind == "Constant":
            return ("#" if scope == "LocalConstant" else "") + _constant(el)
        if kind == "Label":
            return el.get("Name", "")
        if kind == "Address":
            return "%" + " ".join(f"{k}={v}" for k, v in sorted(el.attrib.items()) if k != "UId")
    return " ".join(canonical_xml(access, NOISE_ATTRS).split())


def _instance(el) -> str:
    return _path(_children(el, "Component"), el.get("Scope", ""))


# --- LAD and FBD ---

def _options(part) -> list[str]:
    """Everything about a part that isn't a wire, as short text."""
    out = []
    if part.get("Version"):
        out.append(f"V{part.get('Version')}")
    if part.get("DisabledENO") == "true":
        out.append("no ENO")
    out += [f"{k}={v}" for k, v in sorted(part.attrib.items())
            if k not in {"Name", "UId", "Version", "DisabledENO"}]
    if part.get("DisabledENO") not in (None, "true"):
        out.append(f"DisabledENO={part.get('DisabledENO')}")
    for child in part:
        kind = local(child.tag)
        if kind == "TemplateValue":
            type_like = child.get("Type") == "Type"
            value = _text(child)
            if not (child.get("Type") == "Cardinality" and value == "1"):
                out.append(value if type_like else f"{child.get('Name')}={value}")
        elif kind == "AutomaticTyped":
            out.append(f"auto {child.get('Name')}")
        elif kind == "Equation":
            out.append(_text(child))
        elif kind == "Comment":
            if _comment(child):
                out.append(f"comment: {_comment(child)}")
        elif kind not in {"Negated", "Instance"}:
            raise Unsupported(f"{kind} in part {part.get('Name')}")
    return out


def _call_parts(call):
    info = _child(call, "CallInfo")
    if info is None:
        raise Unsupported("call without CallInfo")
    name = f'"{info.get("Name", "")}"'
    instance = _child(info, "Instance")
    params = [f"{p.get('Section', '')} {p.get('Name', '')} : {p.get('Type', '')}"
              for p in _children(info, "Parameter")]
    known = {"IntegerAttribute", "DateAttribute", "Instance", "Parameter"}
    if any(local(c.tag) not in known for c in info):
        raise Unsupported("unknown content in a call")
    return name, instance, params


def _part_node(uid, el, negated, calls) -> Node:
    """The node for a Part or Call; its pins are wired afterwards."""
    if local(el.tag) == "Call":
        name, instance, params = _call_parts(el)
        calls[name] = "\n".join(params)
        if any(local(c.tag) != "CallInfo" for c in el):
            raise Unsupported("unknown content next to CallInfo")
        extra = [f"{k}={v}" for k, v in sorted(el.attrib.items()) if k != "UId"]
        if instance is not None:
            return Node(uid, "box", _instance(instance), title=name, extra=extra)
        return Node(uid, "box", name, extra=extra)
    name = el.get("Name", "")
    extra = _options(el)
    instance = _child(el, "Instance")
    if instance is not None:
        return Node(uid, "box", _instance(instance), title=name, extra=extra)
    if name in COMPARE:
        return Node(uid, "compare", COMPARE[name], extra=extra)
    if name in GATES:
        # Card is the number of inputs, which the wires already show.
        rest = [e for e in extra if not e.startswith("Card=")]
        if not rest:
            return Node(uid, "gate", GATES[name])
    if name == "Not" and not extra:
        return Node(uid, "not")
    return Node(uid, "box", name, extra=extra)


def _simplify(node: Node, name: str, operands: dict[str, str]):
    """Contacts and coils read better as terms and assignments than boxes."""
    pins = set(node.pins)
    if node.extra or node.kind != "box" or node.title:
        return

    def operand(pin):
        srcs = node.pins.get(pin, [])
        return operands.get(srcs[0].node) if len(srcs) == 1 else None

    target = operand("operand")
    if target is None:
        return
    negated = "NOT" in node.mods.get("operand", [])
    if name == "Contact" and pins <= {"in", "operand"} and set(node.mods) <= {"operand"}:
        node.kind, node.text = "contact", ("NOT " if negated else "") + target
        node.pins = {"in": node.pins.get("in", [])}
        node.mods = {}
    elif name in ("PContact", "NContact") and pins <= {"pre", "bit", "operand"} and operand("bit"):
        edge = f"{name[0]}({'NOT ' if negated else ''}{target}, {operand('bit')})"
        node.kind, node.text, node.stateful = "contact", edge, True
        node.pins = {"in": node.pins.get("pre", [])}
        node.mods = {"in": node.mods["pre"]} if "pre" in node.mods else {}
    elif name in COILS and pins <= {"in", "operand"}:
        node.kind, node.text, node.op = "assign", target, COILS[name]
        node.pins = {"in": node.pins.get("in", [])}
        node.mods = {"in": node.mods.get("in", []) + (["NOT"] if negated else [])}


def flgnet_text(net, calls: dict[str, str]) -> str:
    """A FlgNet (LAD or FBD network) as canonical text."""
    lines = []
    nodes: dict[str, Node] = {}
    names: dict[str, str] = {}
    operands: dict[str, str] = {}
    known = {"Parts", "Wires", "Labels"}
    if any(local(c.tag) not in known for c in net):
        raise Unsupported("unknown content in a network")
    for label in _children(_child(net, "Labels"), "LabelDeclaration"):
        lines += [f"{lab.get('Name', '')}:" for lab in _children(label, "Label")]
    parts = _child(net, "Parts")
    for el in _kids(parts):
        uid, kind = el.get("UId", ""), local(el.tag)
        if uid in nodes:
            raise Unsupported("two parts share a UId")
        if kind == "Access":
            operands[uid] = _operand(el)
            nodes[uid] = Node(uid, "operand", operands[uid])
        elif kind in ("Part", "Call"):
            negated = {n.get("Name", "") for n in _children(el, "Negated")}
            nodes[uid] = _part_node(uid, el, negated, calls)
            nodes[uid].mods = {pin: ["NOT"] for pin in negated}
            names[uid] = el.get("Name", "")
        else:
            raise Unsupported(f"{kind} in a network")
    feeds: dict[str, list[tuple[str, str]]] = {}  # part -> (its pin, part it feeds)
    written = set()  # operands that only receive a value
    wires = _child(net, "Wires")
    for i, wire in enumerate(_kids(wires)):
        ends = [(local(c.tag), c.get("UId", ""), c.get("Name", "")) for c in wire]
        if not ends:
            continue
        for kind, uid, _ in ends:
            if kind not in {"Powerrail", "IdentCon", "NameCon", "OpenCon"}:
                raise Unsupported(f"{kind} on a wire")
            if kind in {"IdentCon", "NameCon"} and uid not in nodes:
                raise Unsupported("wire to an unknown part")
        kind, uid, pin = ends[0]
        if kind == "Powerrail":
            uid = f"rail{i}"
            nodes[uid] = Node(uid, "rail")
        for to_kind, to_uid, to_pin in ends[1:]:
            feeds.setdefault(uid, []).append((pin, to_uid))
            if to_kind == "NameCon":
                pins = nodes[to_uid].pins.setdefault(to_pin, [])
                if kind != "OpenCon":
                    pins.append(Src(uid, pin))
            elif to_kind == "IdentCon":
                if kind != "NameCon":
                    raise Unsupported("operand wired to an operand")
                source = nodes[uid]
                if source.kind == "box":
                    source.outs.append((pin, operands[to_uid]))
                    written.add(to_uid)
                else:  # an FBD gate written straight to a variable
                    nid = f"out{i}.{to_uid}"
                    nodes[nid] = Node(nid, "assign", operands[to_uid], pins={"in": [Src(uid, pin)]})
                    written.add(to_uid)
    read = {s.node for n in nodes.values() for srcs in n.pins.values() for s in srcs}
    for uid in written - read:
        del nodes[uid]
    for uid, node in nodes.items():
        unknown = set(node.mods) - set(node.pins)
        if unknown:  # negated outputs, or a negated pin with no wire
            node.extra += [f"NOT {pin}" for pin in sorted(unknown)]
            node.mods = {k: v for k, v in node.mods.items() if k not in unknown}
            if node.kind != "box":
                raise Unsupported("negation on a pin without a wire")
        if node.kind == "gate" and not node.pins:
            raise Unsupported("gate without inputs")
        if node.kind == "compare" and not set(node.pins) <= {"pre", "in1", "in2"}:
            raise Unsupported("unknown pin on a comparison")
        if uid in names:
            _simplify(node, names[uid], operands)
    kept = {s.node for n in nodes.values() for srcs in n.pins.values() for s in srcs}
    folded = read - kept  # operands now written inside a contact or coil
    # A wire lists its branches top to bottom; the parts are in no set order.
    branches = {uid: [to for _, to in sorted(ends, key=lambda e: e[0])] for uid, ends in feeds.items()}
    text = to_text([n for uid, n in nodes.items() if uid not in folded or uid not in operands], branches)
    return "\n".join(lines + ([text] if text else []))


# --- SCL (StructuredText token stream) ---

def _call_options(el) -> list[str]:
    """What an instruction or call in SCL or STL says about itself."""
    version = [f"V{el.get('Version')}"] if el.get("Version") else []
    return version + [f"{k}={v}" for k, v in sorted(el.attrib.items())
                      if k not in {"Name", "UId", "BlockType", "Version"}]


def scl_text(el) -> str:
    """SCL source as typed, rebuilt from TIA's token stream."""
    kind = local(el.tag)
    if kind == "Token":
        return el.get("Text", "")
    if kind == "Blank":
        return " " * int(el.get("Num", "1"))
    if kind == "NewLine":
        return "\n" * int(el.get("Num", "1"))
    if kind == "Text":
        return _text(el)
    if kind == "LineComment":
        body = "".join(scl_text(c) for c in el)
        return f"(*{body}*)" if el.get("Inserted") == "true" else f"//{body}"
    if kind == "Comment":
        body = _comment(el)
        return f"(/*{body}*/)" if el.get("Inserted") == "true" else f"///{body}"
    if kind == "Access":
        scope = el.get("Scope", "")
        body = "".join(scl_text(c) for c in el)
        return f"#{body}" if scope in {"LocalVariable", "LocalConstant"} else body
    if kind == "Address":
        return "%" + " ".join(f"{k}={v}" for k, v in sorted(el.attrib.items()) if k != "UId")
    if kind == "Component":
        name = el.get("Name", "")
        quoted = any(b.get("Name") == "HasQuotes" and _text(b) == "true" for b in el)
        text = f'"{name}"' if quoted else name
        if el.get("SliceAccessModifier"):
            text += f".%{el.get('SliceAccessModifier').upper()}"
        return text + "".join(scl_text(c) for c in el if local(c.tag) != "BooleanAttribute")
    if kind == "Constant":
        if el.get("Name"):
            return f'"{el.get("Name")}"'
        return _text(_child(el, "ConstantValue"))
    if kind in {"CallInfo", "Instruction"}:
        name = el.get("Name", "")
        name = f'"{name}"' if kind == "CallInfo" and name else name
        options = _call_options(el) + [f"{t.get('Name')}={_text(t)}" for t in _children(el, "TemplateValue")]
        skip = {"TemplateValue", "IntegerAttribute", "DateAttribute"}
        rest = "".join(scl_text(c) for c in el if local(c.tag) not in skip)
        return name + (f"{{{', '.join(options)}}}" if options else "") + rest
    if kind == "Instance":
        prefix = "#" if el.get("Scope") == "LocalVariable" else ""
        return prefix + "".join(scl_text(c) for c in el)
    if kind in {"Parameter", "PredefinedVariable"}:
        return el.get("Name", "") + "".join(scl_text(c) for c in el)
    if kind in {"Symbol", "NamelessParameter", "StructuredText"}:
        return "".join(scl_text(c) for c in el)
    if kind in {"DataType", "Label"}:
        return el.get("Name", "") + _text(el)
    if kind == "BooleanAttribute":
        return ""
    raise Unsupported(f"{kind} in SCL")


def stl_text(el) -> str:
    """STL, one statement a line."""
    lines = []
    for statement in el:
        if local(statement.tag) != "StlStatement":
            raise Unsupported(f"{local(statement.tag)} in STL")
        label = token = comment = ""
        operands = []
        for part in statement:
            kind = local(part.tag)
            if kind == "StlToken":
                token += part.get("Text", "")
            elif kind == "Access":
                operands.append(_stl_call(part) if part.get("Scope") == "Call" else _operand(part))
            elif kind == "LabelDeclaration":
                label = "".join(la.get("Name", "") for la in _children(part, "Label")) + ": "
            elif kind in {"LineComment", "Comment"}:
                comment = scl_text(part)
            else:
                raise Unsupported(f"{kind} in an STL statement")
        token = {"COMMENT": "", "EMPTY_LINE": "", "Assign": "="}.get(token, token)
        parts = [" ".join([token, *operands]).strip(), comment]
        lines.append(label + "  ".join(p for p in parts if p))
    return "\n".join(lines)


def _stl_call(access) -> str:
    if len(access) != 1 or local(access[0].tag) not in {"CallInfo", "Instruction"}:
        raise Unsupported("unknown call in STL")
    info = access[0]
    text = f'"{info.get("Name", "")}"' if local(info.tag) == "CallInfo" else info.get("Name", "")
    args = _call_options(info)
    for part in info:
        kind = local(part.tag)
        if kind == "Instance":
            text += f", {_instance(part)}"
        elif kind == "TemplateValue":
            args.append(f"{part.get('Name')}={_text(part)}")
        elif kind == "Parameter":
            declared = " ".join(part.get(k, "") for k in ("Section", "Type")).strip()
            args.append(f"{part.get('Name')} := {', '.join(map(_operand, part)) or '?'}"
                        + (f" {{{declared}}}" if declared else ""))
        elif kind not in {"IntegerAttribute", "DateAttribute"}:
            raise Unsupported(f"{kind} in an STL call")
    return text + "".join(f"\n    {a}" for a in args)


# --- blocks ---

def _source_text(el, calls) -> str:
    """NetworkSource content as text; canonical XML for anything unusual."""
    kind = local(el.tag)
    try:
        if kind == "FlgNet":
            return flgnet_text(el, calls)
        if kind == "StructuredText":
            text = scl_text(el)
            return "\n".join(line.rstrip() for line in text.split("\n")).strip("\n")
        if kind == "StatementList":
            return stl_text(el)
    except (Unsupported, ValueError):
        if kind != "FlgNet":
            return canonical_xml(el, NOISE_ATTRS)
        # Wires are meaningless without ids: number them in order of appearance.
        ids: dict[str, str] = {}
        for part in el.iter():
            if "UId" in part.attrib:
                part.set("UId", ids.setdefault(part.get("UId"), str(len(ids) + 1)))
        return canonical_xml(el)
    return _nested_text(el, calls)


def _nested_text(el, calls) -> str:
    """GRAPH, STL and the like: canonical XML, with the LAD/FBD networks and
    SCL snippets inside it as text."""
    return canonical_xml(el, NOISE_ATTRS, replace=lambda c: (
        _source_text(c, calls) if local(c.tag) in {"FlgNet", "StructuredText"} else None))


def _compile_unit(unit, index, language, calls) -> Network:
    attrs, objects = _child(unit, "AttributeList"), _child(unit, "ObjectList")
    texts = []
    for attr in _kids(attrs):
        kind = local(attr.tag)
        if kind == "NetworkSource":
            texts += [_source_text(source, calls) for source in attr]
        elif kind == "ProgrammingLanguage":
            if _text(attr) != language:  # an SCL network in a LAD block
                texts.insert(0, f"// {_text(attr)}")
        else:
            texts.append(f"// {kind}: {_text(attr) or canonical_xml(attr, NOISE_ATTRS)}")
    for obj in _kids(objects):
        known = local(obj.tag) == "MultilingualText" and obj.get("CompositionName") in {"Title", "Comment"}
        if not known:
            texts.append(canonical_xml(obj, NOISE_ATTRS))
    return Network(index=index, title=_multilingual(objects, "Title"),
                   comment=_multilingual(objects, "Comment"), text="\n".join(t for t in texts if t))


def _block(el, name, program: Program):
    attrs, objects = _child(el, "AttributeList"), _child(el, "ObjectList")
    values = {local(a.tag): a for a in _kids(attrs)}
    block_name = _text(values.pop("Name", None))
    language = _text(values.pop("ProgrammingLanguage", None))
    number = _text(values.pop("Number", None))
    namespace = _text(values.pop("Namespace", None))
    interface = values.pop("Interface", None)
    attributes = {}
    for key, value in values.items():
        if key not in NOISE_ATTRIBUTES:
            attributes[key] = canonical_xml(value, NOISE_ATTRS) if len(value) else _text(value)
    if namespace:
        attributes["Namespace"] = namespace
    instance_of = attributes.get("InstanceOfName")
    tags, order = _interface(interface, instance_of)
    calls: dict[str, str] = {}
    body = []
    path = f"{name}:{block_name}"
    for obj in _kids(objects):
        kind = local(obj.tag)
        if kind == "SW.Blocks.CompileUnit":
            body.append(_compile_unit(obj, len(body) + 1, language, calls))
        elif kind == "MultilingualText" and obj.get("CompositionName") in {"Title", "Comment"}:
            which = obj.get("CompositionName")
            text = _multilingual(objects, which)
            if text:
                attributes[which.lower()] = text
        else:
            program.unmodelled.append(Unmodelled(f"{path}/{kind}", _nested_text(obj, calls)))
    # What each call expects: a stale caller shows here when an FB changes.
    for callee, params in calls.items():
        attributes[f"call interface of {callee}"] = params
    kind = BLOCK_KINDS[local(el.tag)]
    block = Block(
        kind=kind, name=block_name, language=language,
        number=int(number) if number.isdigit() else None,
        interface=tags, member_order=order, body=body, attributes=attributes,
        safety=language.startswith("F_") or attributes.get("IsFailsafeCompliant") == "true",
        container=posixpath.dirname(name),
    )
    (program.types if kind == "UDT" else program.blocks).append(block)


def _tag_table(el, name, program: Program):
    table = _text(_child(_child(el, "AttributeList"), "Name"))
    folder = posixpath.dirname(name)
    scope = f"{folder}/{table}" if folder else table
    path = f"{name}:{table}"
    attributes = [canonical_xml(a, NOISE_ATTRS) for a in _kids(_child(el, "AttributeList"))
                  if local(a.tag) != "Name"]
    if attributes:
        program.unmodelled.append(Unmodelled(f"{path}/AttributeList", "\n".join(attributes)))
    for obj in _kids(_child(el, "ObjectList")):
        if local(obj.tag) not in {"SW.Tags.PlcTag", "SW.Tags.PlcUserConstant", "SW.Tags.PlcSystemConstant"}:
            program.unmodelled.append(
                Unmodelled(f"{path}/{local(obj.tag)}", canonical_xml(obj, NOISE_ATTRS)))
            continue
        values = {local(a.tag): _text(a) for a in _kids(_child(obj, "AttributeList"))}
        program.tags.append(Tag(
            scope=scope, name=values.pop("Name", ""), data_type=values.pop("DataTypeName", ""),
            initial=values.pop("Value", None), address=values.pop("LogicalAddress", None),
            comment=_multilingual(_child(obj, "ObjectList"), "Comment") or None, attributes=values))


def read(root, name: str) -> Program:
    program = Program(source_format=FORMAT)
    for child in root:
        kind = local(child.tag)
        if kind == "Engineering":
            program.source_version = f"TIA Portal {child.get('version', '')}".strip()
        elif kind == "DocumentInfo":
            continue
        elif kind in BLOCK_KINDS:
            _block(child, name, program)
        elif kind == "SW.Tags.PlcTagTable":
            _tag_table(child, name, program)
        else:
            program.unmodelled.append(Unmodelled(f"{name}:{kind}", canonical_xml(child, NOISE_ATTRS)))
    return program
