"""Canonical text for XML the model can't place yet (Unmodelled)."""


def local(tag: str) -> str:
    """Element name without its namespace."""
    return tag.rsplit("}", 1)[-1]


def canonical_xml(el, noise=frozenset(), indent=0) -> str:
    """Pretty-print an element: no namespaces, attributes sorted, noise
    attributes removed, whitespace-only text dropped. Child order is kept,
    because in unmodelled content it may mean something."""
    pad = "  " * indent
    attrs = "".join(
        f' {local(k)}="{v}"' for k, v in sorted(el.attrib.items(), key=lambda kv: local(kv[0]))
        if local(k) not in noise
    )
    name = local(el.tag)
    text = (el.text or "").strip()
    children = [canonical_xml(c, noise, indent + 1) for c in el]
    if not children and not text:
        return f"{pad}<{name}{attrs}/>"
    if not children:
        return f"{pad}<{name}{attrs}>{text}</{name}>"
    lines = [f"{pad}<{name}{attrs}>"]
    if text:
        lines.append(f"{pad}  {text}")
    for c, child_el in zip(children, el):
        lines.append(c)
        if (child_el.tail or "").strip():
            lines.append(f"{pad}  {child_el.tail.strip()}")
    lines.append(f"{pad}</{name}>")
    return "\n".join(lines)
