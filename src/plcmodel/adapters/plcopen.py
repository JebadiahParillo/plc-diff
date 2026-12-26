"""PLCopen XML (IEC 61131-10 / TC6) adapter: CODESYS, Beremiz and others.

Modelled: POUs, actions, transitions and methods; their interfaces; ST and
IL bodies as text, LD and FBD bodies as statements (adapters/graph.py);
global variables. Data types, tasks, SFC charts and vendor extras are kept
as canonical text, so their changes still show.

Noise removed: export and save times, editor positions and sizes, object
GUIDs, the project tree, and localId numbers.
"""
import re

from plcmodel.adapters.graph import Node, Src, Unsupported, to_text
from plcmodel.adapters.xmltext import canonical_xml, local
from plcmodel.model import Block, Controller, Network, Program, Tag, Unmodelled

FORMAT = "PLCopen XML"

# Tools write tc6_0200, tc6_0201 and others; the elements used here match.
ROOT = re.compile(r"\{http://www\.plcopen\.org/xml/tc6[^}]*\}project$")

# Attributes that change on every export and carry no program meaning.
# (contentHeader/coordinateInfo, the editor's zoom, is skipped as well.)
NOISE = {"creationDateTime", "modificationDateTime", "ObjectId"}
LAYOUT = {"position", "relPosition", "coordinateInfo"}
LAYOUT_ATTRS = {"width", "height"}
# Vendor data (last part of its URL) that says nothing about the program:
# object GUIDs and the project tree.
NOISE_DATA = {"objectid", "projectstructure"}
# Pin types copied from the called block, and what the call's name shows.
DERIVED_DATA = {"inputparamtypes", "outputparamtypes"}

POU_KINDS = {"program": "PRG", "functionBlock": "FB", "function": "FC"}
VAR_SECTIONS = {
    "inputVars", "outputVars", "inOutVars", "localVars", "tempVars",
    "externalVars", "globalVars", "accessVars",
}
TEXT_LANGUAGES = {"ST", "IL"}
GATES = {"AND", "OR", "XOR"}
EDGES = {"rising": "P", "falling": "N"}
STORAGE = {"set": "S=", "reset": "R="}


def accepts(root) -> bool:
    return bool(ROOT.match(root.tag))


def _data_name(el) -> str:
    return el.get("name", "").rsplit("/", 1)[-1]


def _clean(root):
    """Drop namespaces and noise in place, so the rest reads plainly."""
    for el in root.iter():
        el.tag = local(el.tag)
    for el in list(root.iter()):
        for child in list(el):
            if child.tag == "data" and _data_name(child) in NOISE_DATA:
                el.remove(child)
        for child in list(el):
            if child.tag == "addData" and len(child) == 0:
                el.remove(child)


def _xml(el) -> str:
    return canonical_xml(el, NOISE)


def _text(el) -> str:
    """Text inside an element, including xhtml wrappers, tidied."""
    if el is None:
        return ""
    if len(el) == 1 and not (el.text or "").strip():
        el = el[0]  # the xhtml wrapper; its own indentation isn't code
    raw = "".join(el.itertext())
    lines = [line.rstrip() for line in raw.replace("\r\n", "\n").split("\n")]
    return "\n".join(lines).strip("\n")


# --- interfaces ---

def _type(t) -> str:
    """A type element as IEC text; canonical XML when it's unusual."""
    kind = t.tag
    if kind == "derived" and not len(t):
        return t.get("name", "")
    if len(t) == 0 and not t.attrib:
        return kind
    if kind in {"string", "wstring"} and set(t.attrib) == {"length"} and not len(t):
        return f"{kind.upper()}({t.get('length')})"
    base = t.find("baseType")
    if kind == "array" and base is not None and len(base) == 1 and not t.attrib:
        dims = [d for d in t if d.tag == "dimension"]
        if len(dims) + 1 == len(t):
            spans = ", ".join(f"{d.get('lower')}..{d.get('upper')}" for d in dims)
            return f"ARRAY[{spans}] OF {_type(base[0])}"
    if kind == "pointer" and base is not None and len(t) == 1 and len(base) == 1:
        return f"POINTER TO {_type(base[0])}"
    return " ".join(_xml(t).split())


def _type_name(type_el) -> str:
    return _type(type_el[0]) if type_el is not None and len(type_el) else ""


def _initial(var) -> str | None:
    init = var.find("initialValue")
    if init is None:
        return None
    simple = init.find("simpleValue")
    if simple is not None and len(init) == 1:
        return simple.get("value")
    return _xml(init)


def _tags(section, scope) -> list[Tag]:
    tags = []
    known = {"type", "initialValue", "documentation"}
    for var in section.findall("variable"):
        attributes = dict(section.attrib)
        attributes.update({k: v for k, v in var.attrib.items() if k not in {"name", "address"}})
        for other in var:
            if other.tag not in known:
                attributes[other.tag] = _xml(other)
        tags.append(Tag(
            scope=scope,
            name=var.get("name", ""),
            data_type=_type_name(var.find("type")),
            initial=_initial(var),
            address=var.get("address"),
            comment=_text(var.find("documentation")) or None,
            attributes=attributes,
        ))
    return tags


def _section(section, scope, path, program) -> list[Tag]:
    """A variable list's tags; whatever else it holds becomes Unmodelled."""
    for other in section:
        if other.tag != "variable":
            program.unmodelled.append(Unmodelled(f"{path}/{other.tag}", _xml(other)))
    return _tags(section, scope)


# --- LD and FBD bodies ---

def _allow(el, *children):
    allowed = {"position", "connectionPointIn", "connectionPointOut", "addData", *children}
    for child in el:
        if child.tag not in allowed:
            raise Unsupported(f"{child.tag} in {el.tag}")


def _other_attrs(el, *known) -> list[str]:
    """Attributes that mean something but have no place of their own."""
    skip = {"localId", "negated", "edge", "storage", *LAYOUT_ATTRS, *known}
    empty = {"none", "", "false"}
    out = [f"{k}={v}" for k, v in sorted(el.attrib.items())
           if k not in skip and k != "executionOrderId" and v not in empty]
    if el.get("executionOrderId", "0") != "0":
        out.append(f"order {el.get('executionOrderId')}")
    return out


def _mods(el) -> list[str]:
    """What happens to a value on its way into this pin."""
    mods = [EDGES[el.get("edge")]] if el.get("edge") in EDGES else []
    return mods + (["NOT"] if el.get("negated") == "true" else [])


def _add_data(el) -> tuple[list[str], str]:
    """Vendor data on a part: (options, source code held inside it)."""
    extra, code = [], ""
    for data in el.findall("addData/data"):
        name = _data_name(data)
        if name == "stcode":
            code = _text(data)
        elif name == "fbdcalltype":
            if _text(data) not in {"function", "functionblock", "operator", "execute"}:
                extra.append(_text(data))
        elif name not in DERIVED_DATA:
            extra.append(" ".join("".join(_xml(c) for c in data).split()))
    return extra, code


class _Body:
    """Turns one network's elements into graph nodes."""

    def __init__(self, elements, rails):
        self.nodes: list[Node] = []
        self.reads: dict[str, str] = {}  # localId -> node read from it
        self.outputs: dict[str, list[str]] = {}
        self.comments: list[str] = []
        ordered = sorted(enumerate(elements), key=lambda p: (*self.position(p[1]), p[0]))
        elements = [el for _, el in ordered]
        inside = {el.get("localId") for el in elements}
        for el in elements:
            if el.tag == "block":
                self.outputs[el.get("localId")] = [
                    v.get("formalParameter", "") for v in el.findall("outputVariables/variable")]
        for rail in rails:
            if rail not in inside:
                self.nodes.append(Node(rail, "rail"))
        for el in elements:
            self.add(el)
        if [n for n in self.nodes if n.kind == "rail"]:
            used = {s.node for n in self.nodes for srcs in n.pins.values() for s in srcs}
            self.nodes = [n for n in self.nodes if n.kind != "rail" or n.id in used]
        for node in self.nodes:
            for srcs in node.pins.values():
                for src in srcs:
                    src.node = self.reads.get(src.node, src.node)

    @staticmethod
    def position(el):
        pos = el.find("position")
        if pos is None:
            return 0.0, 0.0
        return float(pos.get("y", 0)), float(pos.get("x", 0))

    def sources(self, point) -> list[Src]:
        out = []
        for conn in point.findall("connection"):
            ref = conn.get("refLocalId", "")
            pin = ""
            if ref in self.outputs:
                pins = self.outputs[ref]
                pin = conn.get("formalParameter") or (pins[0] if len(pins) == 1 else "")
            out.append(Src(ref, pin))
        return out

    def inputs(self, el) -> dict[str, list[Src]]:
        points = el.findall("connectionPointIn")
        return {"in": [s for p in points for s in self.sources(p)]}

    def add(self, el):
        nid, kind = el.get("localId", ""), el.tag
        extra, code = _add_data(el)
        if kind == "leftPowerRail":
            self.nodes.append(Node(nid, "rail"))
        elif kind == "rightPowerRail":
            return
        elif kind == "contact":
            _allow(el, "variable")
            if extra or _other_attrs(el) or el.get("storage", "none") != "none":
                raise Unsupported("unknown option on a contact")
            text = _text(el.find("variable"))
            text = f"NOT {text}" if el.get("negated") == "true" else text
            edge = EDGES.get(el.get("edge", ""))
            self.nodes.append(Node(nid, "contact", f"{edge}({text})" if edge else text,
                                   pins=self.inputs(el), stateful=bool(edge)))
        elif kind in {"coil", "outVariable", "inOutVariable", "connector"}:
            _allow(el, "variable", "expression")
            name = _text(el.find("variable" if kind == "coil" else "expression"))
            if kind == "connector":
                name = f">{el.get('name')}<"
            mods = _mods(el)
            if el.get("negatedIn") == "true":
                mods.append("NOT")
            self.nodes.append(Node(
                nid, "assign", name, op=STORAGE.get(el.get("storage", ""), ":="),
                pins=self.inputs(el), mods={"in": mods} if mods else {},
                extra=extra + _other_attrs(el, "negatedIn", "negatedOut", "name")))
            if kind == "inOutVariable":  # what follows reads the variable
                read = f"(NOT {name})" if el.get("negatedOut") == "true" else name
                self.nodes.append(Node(f"{nid} read", "operand", read))
                self.reads[nid] = f"{nid} read"
        elif kind in {"inVariable", "continuation"}:
            _allow(el, "expression")
            text = _text(el.find("expression")) if kind == "inVariable" else f">{el.get('name')}<"
            for mod in _mods(el):
                text = f"(NOT {text})" if mod == "NOT" else f"{mod}({text})"
            options = extra + _other_attrs(el, "name")
            self.nodes.append(Node(nid, "operand", text + (f"{{{', '.join(options)}}}" if options else "")))
        elif kind in {"jump", "return"}:
            _allow(el)
            name = "RETURN" if kind == "return" else f"JUMP {el.get('label')}"
            self.nodes.append(Node(nid, "box", name, pins=self.inputs(el),
                                   mods={"in": _mods(el)}, extra=extra + _other_attrs(el, "label")))
        elif kind == "label":
            self.nodes.append(Node(nid, "label", f"{el.get('label')}:"))
        elif kind == "comment":
            self.comments += [f"// {line}" for line in _text(el.find("content")).splitlines()]
        elif kind == "block":
            self.block(el, nid, extra, code)
        else:
            raise Unsupported(kind)

    def block(self, el, nid, extra, code):
        _allow(el, "inputVariables", "inOutVariables", "outputVariables", "documentation")
        extra = extra + _other_attrs(el, "typeName", "instanceName")
        if _text(el.find("documentation")):
            extra.append(f"comment: {_text(el.find('documentation'))}")
        pins, mods, outs = {}, {}, []
        variables = el.findall("inputVariables/variable") + el.findall("inOutVariables/variable")
        for i, var in enumerate(variables):
            pin = var.get("formalParameter") or f"#{i + 1}"
            if pin in pins:
                raise Unsupported("two pins share a name")
            point = var.find("connectionPointIn")
            pins[pin] = self.sources(point) if point is not None else []
            literal = _text(point.find("expression")) if point is not None else ""
            if literal and not pins[pin]:
                lid = f"{nid} {pin}"
                self.nodes.append(Node(lid, "operand", literal))
                pins[pin] = [Src(lid)]
            if _mods(var):
                mods[pin] = _mods(var)
        for var in el.findall("outputVariables/variable") + el.findall("inOutVariables/variable"):
            pin = var.get("formalParameter", "")
            target = _text(var.find("connectionPointOut/expression"))
            if target:
                outs.append((pin, target))
            if var in el.findall("outputVariables/variable"):
                options = ["NOT"] if var.get("negated") == "true" else []
                options += [var.get(k) for k in ("edge", "storage") if var.get(k, "none") != "none"]
                if options:
                    extra.append(f"{pin} {' '.join(options)}")
        name, instance = el.get("typeName", ""), el.get("instanceName")
        plain = not (instance or extra or outs or code) and pins and len(self.outputs[nid]) == 1
        if plain and name in GATES and not {p.upper() for p in pins} & {"EN"}:
            self.nodes.append(Node(nid, "gate", name, pins=pins, mods=mods))
        elif plain and name == "NOT" and len(pins) == 1 and not mods:
            self.nodes.append(Node(nid, "not", pins={"in": next(iter(pins.values()))}))
        else:
            self.nodes.append(Node(nid, "box", instance or name, title=name if instance else "",
                                   pins=pins, mods=mods, outs=outs, extra=extra, code=code))

    def text(self) -> str:
        return "\n".join(t for t in (*self.comments, to_text(self.nodes)) if t)


def _is_title(el) -> bool:
    return el.tag == "vendorElement" and any(
        _data_name(d) == "fbdelementtype" and _text(d) == "networktitle"
        for d in el.findall("addData/data"))


def _split(elements):
    """(title, comment, elements) per network. CODESYS marks each network
    with a comment and a title element; elsewhere a body is one network."""
    networks = [("", "", [])]
    for el in elements:
        if _is_title(el):
            before = networks[-1][2]
            comment = _text(before.pop().find("content")) if before and before[-1].tag == "comment" else ""
            networks.append((_text(el.find("alternativeText")), comment, []))
        else:
            networks[-1][2].append(el)
    first = networks[0]
    if len(networks) > 1 and all(e.tag == "leftPowerRail" for e in first[2]):
        networks.pop(0)
    return networks


def _graphical(lang_el) -> list[Network]:
    rails = [e.get("localId", "") for e in lang_el if e.tag == "leftPowerRail"]
    try:
        return [Network(index=i, title=title, comment=comment, text=_Body(elements, rails).text())
                for i, (title, comment, elements) in enumerate(_split(lang_el), 1)]
    except (Unsupported, ValueError):
        return [Network(index=1, title="", comment="", text=_chart_xml(lang_el))]


def _chart_xml(el) -> str:
    """A drawing as canonical XML: no positions, ids in order of appearance."""
    ids: dict[str, str] = {}
    for part in el.iter():
        for attr in ("localId", "refLocalId"):
            if attr in part.attrib:
                part.set(attr, ids.setdefault(part.get(attr), str(len(ids) + 1)))
    return canonical_xml(el, NOISE | LAYOUT_ATTRS,
                         replace=lambda c: "" if c.tag in LAYOUT else None)


# --- POUs ---

def _language(body_el) -> str:
    """The body's language. CODESYS keeps CFC in vendor data."""
    for lang in body_el:
        if lang.tag not in {"addData", "documentation"}:
            return lang.tag
    return ""


def _body(body_el, path, program) -> tuple[str, list[Network]]:
    if body_el is None:
        return "", []
    language, networks = _language(body_el), []
    for child in body_el:
        if child.tag in TEXT_LANGUAGES:
            networks.append(Network(index=1, title="", comment="", text=_text(child)))
        elif child.tag in {"LD", "FBD"}:
            networks += _graphical(child)
        elif child.tag == "SFC":
            networks.append(Network(index=1, title="", comment="", text=_chart_xml(child)))
        else:
            program.unmodelled.append(Unmodelled(f"{path}/body/{child.tag}", _chart_xml(child)))
    return language, networks


def _interface(iface, path, program) -> tuple[list[Tag], str, dict]:
    """(tags, declaration text, attributes) of an interface element."""
    tags, declaration, attributes = [], "", {}
    for section in iface if iface is not None else []:
        if section.tag in VAR_SECTIONS:
            tags += _section(section, section.tag, f"{path}/interface/{section.tag}", program)
        elif section.tag == "returnType":
            attributes["return type"] = _type_name(section)
        elif section.tag == "documentation":
            attributes["comment"] = _text(section)
        elif section.tag == "addData":
            for data in section:
                if _data_name(data) == "interfaceasplaintext":
                    declaration = _text(data)
                else:
                    program.unmodelled.append(
                        Unmodelled(f"{path}/interface/{_data_name(data)}", _xml(data)))
        else:
            program.unmodelled.append(Unmodelled(f"{path}/interface/{section.tag}", _xml(section)))
    return tags, declaration, attributes


def _unit(el, kind, container, name, program: Program):
    """A POU, or an action, transition or method inside one."""
    unit = el.get("name", "")
    full = f"{container}/{unit}" if container else unit
    path = f"{name}:pou[{full}]"
    tags, declaration, attributes = _interface(el.find("interface"), path, program)
    language, body = "", []
    for sheet in el.findall("body"):  # one body per worksheet; usually just one
        kind_of, networks = _body(sheet, path, program)
        language = language or kind_of
        for network in networks:
            network.title = network.title or sheet.get("WorksheetName", "")
            network.index += len(body) if sheet is not el.find("body") else 0
        body += networks
    for child in el:
        if child.tag in {"interface", "body"}:
            continue
        if child.tag == "documentation":
            attributes["comment"] = _text(child)
        elif child.tag in {"actions", "transitions"}:
            for part in child:
                _unit(part, part.tag.capitalize(), full, name, program)
        elif child.tag == "addData":
            for data in child:
                if _data_name(data) == "method" and len(data) == 1:
                    _unit(data[0], "Method", full, name, program)
                elif _data_name(data) == "interfaceasplaintext":
                    declaration = _text(data)
                else:
                    label = "".join(f"[{c.get('name')}]" for c in data if c.get("name"))
                    program.unmodelled.append(
                        Unmodelled(f"{path}/{_data_name(data)}{label}", _xml(data)))
        else:
            program.unmodelled.append(Unmodelled(f"{path}/{child.tag}", _xml(child)))
    attributes.update({k: v for k, v in el.attrib.items()
                       if k not in NOISE | {"name", "pouType"}})
    program.blocks.append(Block(
        kind=kind, name=unit, language=language, interface=tags, body=body,
        attributes=attributes, container=container, declaration=declaration))


def _global_vars(section, scope, name, program) -> list[Tag]:
    listed = section.get("name")
    scope = "/".join(s for s in (scope, listed) if s)
    return _section(section, scope, f"{name}:globalVars[{scope}]", program)


def _resource(config, resource, name, program: Program):
    ctrl = f"{config.get('name', '')}/{resource.get('name', '')}"
    program.controllers.append(Controller(name=ctrl))
    for child in resource:
        if child.tag == "globalVars":
            program.tags += _global_vars(child, ctrl, name, program)
        else:
            label = child.get("name", "")
            program.unmodelled.append(Unmodelled(
                f"{name}:resource[{ctrl}]/{child.tag}[{label}]", _xml(child)))


def _header(content, name, program):
    # Project name and version are kept; coordinateInfo is editor layout.
    lines = [f"{k}={v}" for k, v in sorted(content.attrib.items()) if k not in NOISE]
    lines += [_xml(c) for c in content if c.tag != "coordinateInfo"]
    program.unmodelled.append(Unmodelled(f"{name}:contentHeader", "\n".join(lines)))


def _project_data(data, name, program):
    """addData directly under the project: CODESYS keeps global lists here,
    sometimes as a second copy of the ones under a resource."""
    if _data_name(data) == "globalvars" and all(c.tag == "globalVars" for c in data):
        for section in data:
            listed = section.get("name", "")
            fresh = _tags(section, listed)
            scopes = {t.scope for t in program.tags if t.scope.endswith(f"/{listed}")}
            copies = [[(t.name, t.data_type, t.initial, t.address, t.comment, t.attributes)
                       for t in program.tags if t.scope == s] for s in scopes]
            if [(t.name, t.data_type, t.initial, t.address, t.comment, t.attributes)
                    for t in fresh] not in copies:
                program.tags += _global_vars(section, "", name, program)
        return
    program.unmodelled.append(Unmodelled(f"{name}:addData[{_data_name(data)}]", _xml(data)))


def read(root, name: str) -> Program:
    _clean(root)
    program = Program(source_format=FORMAT)
    header = root.find("fileHeader")
    if header is not None:
        product = header.get("productName", "")
        version = header.get("productVersion", "")
        program.source_version = (
            version if version.startswith(product) else f"{product} {version}"
        ).strip()
    late = []
    for child in root:
        if child.tag == "fileHeader":
            continue
        if child.tag == "contentHeader":
            _header(child, name, program)
        elif child.tag == "types":
            for group in child:
                for item in group:
                    if item.tag == "pou":
                        kind = item.get("pouType", "")
                        _unit(item, POU_KINDS.get(kind, kind), "", name, program)
                    else:
                        program.unmodelled.append(Unmodelled(
                            f"{name}:{group.tag}[{item.get('name', '')}]", _xml(item)))
        elif child.tag == "instances":
            for config in child.iter("configuration"):
                for item in config:
                    if item.tag == "resource":
                        _resource(config, item, name, program)
                    else:
                        program.unmodelled.append(Unmodelled(
                            f"{name}:configuration[{config.get('name', '')}]/{item.tag}", _xml(item)))
        elif child.tag == "addData":
            late += list(child)
        else:
            program.unmodelled.append(Unmodelled(f"{name}:{child.tag}", _xml(child)))
    for data in late:
        _project_data(data, name, program)
    return program
