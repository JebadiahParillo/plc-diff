"""Canonical text for XML the model can't place yet (Unmodelled)."""


def local(tag: str) -> str:
    """Element name without its namespace."""
    return tag.rsplit("}", 1)[-1]


def canonical_xml(el, noise=frozenset(), indent=0, replace=None) -> str:
    """Pretty-print an element: no namespaces, attributes sorted, noise
    attributes removed, whitespace-only text dropped. Child order is kept,
    because in unmodelled content it may mean something. `replace(el)` may
    return text to print in place of an element ("" leaves it out)."""
    pad = "  " * indent
    swapped = replace(el) if replace else None
    if swapped is not None:
        return "\n".join(pad + line for line in swapped.splitlines())
    attrs = "".join(
        f' {local(k)}="{v}"' for k, v in sorted(el.attrib.items(), key=lambda kv: local(kv[0]))
        if local(k) not in noise
    )
    name = local(el.tag)
    text = (el.text or "").strip()
    children = [canonical_xml(c, noise, indent + 1, replace) for c in el]
    if not any(children) and not text:
        return f"{pad}<{name}{attrs}/>"
    if not any(children):
        return f"{pad}<{name}{attrs}>{text}</{name}>"
    lines = [f"{pad}<{name}{attrs}>"]
    if text:
        lines.append(f"{pad}  {text}")
    for c, child_el in zip(children, el):
        if c:
            lines.append(c)
        if (child_el.tail or "").strip():
            lines.append(f"{pad}  {child_el.tail.strip()}")
    lines.append(f"{pad}</{name}>")
    return "\n".join(lines)
