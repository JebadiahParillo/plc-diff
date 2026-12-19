"""PLCopen XML (IEC 61131-10 / TC6 v2.01) adapter.

Walking-skeleton coverage: POUs with ST bodies, their interfaces, and
global variables of each configuration/resource. Everything else (data
types, graphical bodies, tasks, vendor addData) is kept as Unmodelled
canonical text, so its changes still show.
"""
from plcmodel.adapters.xmltext import canonical_xml, local
from plcmodel.model import Block, Controller, Network, Program, Tag, Unmodelled

NS = "http://www.plcopen.org/xml/tc6_0201"
FORMAT = "PLCopen XML"

# Attributes that change on every export and carry no program meaning.
# (contentHeader/coordinateInfo, the editor's zoom, is skipped as well.)
NOISE = {"creationDateTime", "modificationDateTime"}

POU_KINDS = {"program": "PRG", "functionBlock": "FB", "function": "FC"}
VAR_SECTIONS = {
    "inputVars", "outputVars", "inOutVars", "localVars", "tempVars",
    "externalVars", "globalVars", "accessVars",
}


def accepts(root) -> bool:
    return root.tag == f"{{{NS}}}project"


def _q(name):
    return f"{{{NS}}}{name}"


def _text(el) -> str:
    """Text inside an element, including xhtml wrappers, tidied."""
    if el is None:
        return ""
    if len(el) == 1 and not (el.text or "").strip():
        el = el[0]  # the xhtml wrapper; its own indentation isn't code
    raw = "".join(el.itertext())
    lines = [line.rstrip() for line in raw.replace("\r\n", "\n").split("\n")]
    return "\n".join(lines).strip("\n")


def _type_name(type_el) -> str:
    if type_el is None or len(type_el) == 0:
        return ""
    t = type_el[0]
    if local(t.tag) == "derived":
        return t.get("name", "")
    if len(t) == 0 and not t.attrib:
        return local(t.tag)
    return canonical_xml(t, NOISE).replace("\n", " ")


def _initial(var) -> str | None:
    init = var.find(_q("initialValue"))
    if init is None:
        return None
    simple = init.find(_q("simpleValue"))
    if simple is not None and len(init) == 1:
        return simple.get("value")
    return canonical_xml(init, NOISE)


def _tags(section, scope) -> list[Tag]:
    tags = []
    for var in section.findall(_q("variable")):
        attrs = {k: v for k, v in section.attrib.items()}
        tags.append(Tag(
            scope=scope,
            name=var.get("name", ""),
            data_type=_type_name(var.find(_q("type"))),
            initial=_initial(var),
            address=var.get("address"),
            comment=_text(var.find(_q("documentation"))) or None,
            attributes=attrs,
        ))
    return tags


def _pou(pou, name, program: Program):
    pou_name = pou.get("name", "")
    path = f"{name}:pou[{pou_name}]"
    interface = []
    iface = pou.find(_q("interface"))
    if iface is not None:
        for section in iface:
            kind = local(section.tag)
            if kind in VAR_SECTIONS:
                interface += _tags(section, kind)
            else:
                program.unmodelled.append(Unmodelled(
                    f"{path}/interface/{kind}", canonical_xml(section, NOISE)))
    body, language = [], ""
    body_el = pou.find(_q("body"))
    if body_el is not None and len(body_el) > 0:
        lang_el = body_el[0]
        language = local(lang_el.tag)
        if language == "ST":
            body.append(Network(index=1, title="", comment="", text=_text(lang_el)))
        else:
            # Graphical bodies get a wire list in a later scope; until then
            # they are diffed as text, never dropped.
            program.unmodelled.append(Unmodelled(
                f"{path}/body", canonical_xml(body_el, NOISE)))
    for child in pou:
        if local(child.tag) not in {"interface", "body", "documentation"}:
            program.unmodelled.append(Unmodelled(
                f"{path}/{local(child.tag)}", canonical_xml(child, NOISE)))
    program.blocks.append(Block(
        kind=POU_KINDS.get(pou.get("pouType", ""), pou.get("pouType", "")),
        name=pou_name,
        language=language,
        interface=interface,
        body=body,
        attributes={"comment": _text(pou.find(_q("documentation")))}
        if pou.find(_q("documentation")) is not None else {},
    ))


def _resource(config, resource, name, program: Program):
    ctrl = f"{config.get('name', '')}/{resource.get('name', '')}"
    program.controllers.append(Controller(name=ctrl))
    for child in resource:
        kind = local(child.tag)
        if kind == "globalVars":
            program.tags += _tags(child, ctrl)
        else:
            label = child.get("name", "")
            program.unmodelled.append(Unmodelled(
                f"{name}:resource[{ctrl}]/{kind}[{label}]",
                canonical_xml(child, NOISE)))


def read(root, name: str) -> Program:
    program = Program(source_format=FORMAT)
    header = root.find(_q("fileHeader"))
    if header is not None:
        product = header.get("productName", "")
        version = header.get("productVersion", "")
        program.source_version = (
            version if version.startswith(product) else f"{product} {version}"
        ).strip()
    for child in root:
        kind = local(child.tag)
        if kind in {"fileHeader", "contentHeader"}:
            continue
        if kind == "types":
            for group in child:
                gkind = local(group.tag)
                if gkind == "pous":
                    for pou in group.findall(_q("pou")):
                        _pou(pou, name, program)
                else:
                    for item in group:
                        program.unmodelled.append(Unmodelled(
                            f"{name}:{gkind}[{item.get('name', '')}]",
                            canonical_xml(item, NOISE)))
        elif kind == "instances":
            for config in child.iter(_q("configuration")):
                for resource in config.findall(_q("resource")):
                    _resource(config, resource, name, program)
                for other in config:
                    if local(other.tag) != "resource":
                        program.unmodelled.append(Unmodelled(
                            f"{name}:configuration[{config.get('name', '')}]/{local(other.tag)}",
                            canonical_xml(other, NOISE)))
        else:
            program.unmodelled.append(Unmodelled(f"{name}:{kind}", canonical_xml(child, NOISE)))
    content = root.find(_q("contentHeader"))
    if content is not None:
        # Project name and version are kept; coordinateInfo is editor layout.
        kept = {k: v for k, v in content.attrib.items() if k not in NOISE}
        program.unmodelled.append(Unmodelled(
            f"{name}:contentHeader",
            "\n".join(f"{k}={v}" for k, v in sorted(kept.items()))))
    return program
