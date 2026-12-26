"""Change set to Markdown for a PR comment or a terminal."""
import re
from difflib import unified_diff

from plcdiff.diff import Change, ChangeSet

MAX_CHARS = 60_000  # GitHub's comment limit isn't confirmed; stay under 65,536
WARN = {
    "unmodelled": "content plc-diff can't model yet",
    "safety": "safety program",
    "firmware": "controller firmware",
}
TITLES = {"program": "Program", "controller": "Controllers", "block": "Blocks", "tag": "Global tags"}
# What a new tag or block gets by itself. Left out of the description of an
# added or removed one; a change to or from it is still a change.
USUAL = {
    ("TagType", "Base"), ("Constant", "false"), ("ExternalAccess", "Read/Write"), ("OpcUaAccess", "None"),
    ("Radix", "Decimal"), ("Radix", "Float"), ("Required", "false"), ("Accessibility", "Public"),
    ("Remanence", "NonRetain"), ("Disabled", "false"), ("TestEdits", "false"), ("UseAsFolder", "false"),
}
# How much of each change to print. A long diff steps down until it fits.
FULL, NO_NEW_BODIES, HEADLINES = range(3)


def _fence(lines):
    longest = max((len(m) for line in lines for m in re.findall(r"`{3,}", line)), default=2)
    ticks = "`" * (longest + 1)
    return [f"{ticks}diff", *lines, ticks]


def _code(value) -> str:
    """Inline code that survives backticks and line breaks in the value."""
    text = " ".join(str(value).splitlines())
    longest = max(map(len, re.findall("`+", text)), default=0)
    if longest:
        ticks = "`" * (longest + 1)
        return f"{ticks} {text} {ticks}"
    return f"`{text}`"


def _plain(value) -> str:
    """A name from the export: bare if nothing in it can be Markdown."""
    return str(value) if re.fullmatch(r"[\w .,:()/#\[\]-]*", str(value)) else _code(value)


def _text_diff(before: str, after: str):
    out = list(unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=2))
    return _fence(out[2:])  # drop the ---/+++ header


def _network_text(n, title=True, comment=True) -> str:
    lines = [f"Title: {n.title}"] if title and n.title else []
    lines += [f"// {line}" for line in n.comment.splitlines()] if comment else []
    return "\n".join([*lines, *([n.text] if n.text else [])])


def _settings(attributes) -> dict[str, str]:
    return {k: v for k, v in sorted(attributes.items()) if v and (k, v) not in USUAL}


def _member(t) -> str:
    """A tag as a declaration, with everything that isn't the usual."""
    settings = _settings(t.attributes)
    short = ", ".join(f"{k}={v}" for k, v in settings.items() if "\n" not in v)
    text = (f"{t.full_name} : {t.data_type}" + (f" := {t.initial}" if t.initial else "")
            + (f" AT {t.address}" if t.address else "") + (f" {{{short}}}" if short else "")
            + (f"  // {' / '.join(t.comment.splitlines())}" if t.comment else ""))
    for k, v in settings.items():
        if "\n" in v:
            text += f"\n    {k}:\n" + "\n".join(f"      {line}" for line in v.splitlines())
    return text


def _own(t) -> bool:
    """Declared here, or a type's member that this block sets differently."""
    return not t.from_type or bool(t.initial or t.comment or t.attributes.get("elements"))


def _describe(item) -> str:
    """One line for an added or removed item."""
    if hasattr(item, "data_type"):
        extra = "".join(f", {k} {_code(v)}" for k, v in
                        (("initial", item.initial), ("address", item.address), ("value", item.value))
                        if v and "\n" not in v)
        return f"{_code(item.data_type)}{extra}"
    if hasattr(item, "language") and hasattr(item, "body"):
        size = f", {len(item.body)} networks" if len(item.body) > 1 else ""
        number = f" {item.number}" if item.number is not None else ""
        language = f", {_plain(item.language)}" if item.language else ""
        return f"{_plain(item.kind)}{number}{language}{size}"
    if hasattr(item, "firmware"):
        return ", ".join(f"{k} {v}" for k, v in (("model", item.model), ("firmware", item.firmware)) if v)
    return ""


def _whole(item) -> str:
    """Everything in an added or removed item, as text."""
    if hasattr(item, "comment") and hasattr(item, "text"):
        return _network_text(item)
    if hasattr(item, "text"):
        return item.text
    if hasattr(item, "body"):
        members = [f"{k}: {v}" for k, v in _settings(item.attributes).items()]
        members += item.declaration.splitlines() or [_member(t) for t in item.interface if _own(t)]
        networks = [f"--- network {n.index}\n{_network_text(n)}" for n in item.body]
        return "\n".join([*members, *networks])
    if hasattr(item, "data_type"):  # what doesn't fit on its own line
        more = _settings(item.attributes) or item.comment or any(
            "\n" in (v or "") for v in (item.initial, item.value))
        held = f"\nheld {item.value}" if item.value and "\n" in item.value else ""
        return _member(item) + held if more else ""
    if hasattr(item, "firmware"):
        return "\n".join(f"{k}: {v}" for k, v in _settings(
            {**item.attributes, "safety signature": item.safety_signature}).items())
    return ""


def _change(c: Change, detail=FULL) -> list[str]:
    head = f"- **{c.kind}** {_code(c.path)}"
    if c.flag:
        head = f"- ⚠ {WARN[c.flag]}: **{c.kind}** {_code(c.path)}"
    if c.repeats:
        head += f" (and the same in {c.repeats} place{'s' if c.repeats > 1 else ''} that use it)"
    if c.kind == "moved":
        return [f"{head} from {c.before} to {c.after}"]
    if c.kind == "changed":
        before, after = c.before, c.after
        if c.field == "network":
            title, comment = c.before.title != c.after.title, c.before.comment != c.after.comment
            before, after = (_network_text(n, title, comment) for n in (c.before, c.after))
        elif c.field != "text" and not any("\n" in str(v) for v in (before, after)):
            shown = ["(none)" if v is None else _code(v) for v in (before, after)]
            return [f"{head} {_plain(c.field)}: {shown[0]} → {shown[1]}"]
        else:
            head += "" if c.field == "text" else f" {_plain(c.field)}"
        if detail >= HEADLINES:
            return [head]
        return [head, *("  " + line for line in _text_diff(before or "", after or ""))]
    item = c.after if c.kind == "added" else c.before
    desc = _describe(item)
    lines = [head + (f": {desc}" if desc else "")]
    text = _whole(item)
    if text and detail == FULL or (hasattr(item, "text") and detail < HEADLINES):
        sign = "+" if c.kind == "added" else "-"
        body = ["  " + line for line in _fence([sign + line for line in text.splitlines()])]
        if hasattr(item, "body"):
            body = ["  <details><summary>Contents</summary>", "", *body, "", "  </details>"]
        lines += body
    return lines


def _sources(cs: ChangeSet) -> str:
    fmt = cs.new.source_format or cs.old.source_format or "no exports"
    version = cs.new.source_version or cs.old.source_version
    skipped = sorted(set(cs.old.skipped) | set(cs.new.skipped))
    names = f": {', '.join(map(_code, skipped))}" if 0 < len(skipped) <= 5 else ""
    return (f"Read: {fmt}" + (f" ({_plain(version)})" if version else "")
            + f" · {len(skipped)} files skipped as unrecognised{names}")


def _count(n: int, noun: str) -> str:
    return f"{n} {noun}{'' if n == 1 else 's'}"


def _render(cs: ChangeSet, detail) -> str:
    lines = ["## PLC diff", "", _sources(cs), ""]
    ordered = cs.ordered()
    if not ordered:
        lines.append("No PLC program changes.")
        return "\n".join(lines) + "\n"
    program = sum(not c.running for c in ordered)
    lines.append(f"**{_count(program, 'change')}**" if program else
                 "No PLC program changes, only tag values.")
    if detail != FULL:
        lines += ["", "Too long to show in full here: "
                  + ("contents of added and removed blocks are" if detail == NO_NEW_BODIES else
                     "the changed lines are") + " left out. The job log has the full diff."]
    flagged = [c for c in ordered if c.flag]
    if flagged:
        lines += ["", "### Check first", ""]
        for c in flagged:
            lines += _change(c, detail)
    for group, title in TITLES.items():
        items = [c for c in ordered if c.group == group and not c.flag and not c.running]
        if items:
            lines += ["", f"### {title}", ""]
            for c in items:
                lines += _change(c, detail)
    values = [c for c in ordered if c.running]
    if values:
        lines += ["", "### Tag values", "",
                  "What these tags held when the export was made. A running controller changes "
                  "them by itself, so check only the setpoints.", "",
                  f"<details><summary>{_count(len(values), 'value')}</summary>", ""]
        for c in values:
            lines += _change(c, detail)
        lines += ["", "</details>"]
    return "\n".join(lines) + "\n"


def render(cs: ChangeSet, max_chars: int | None = None) -> str:
    """Markdown for the whole change set, or the most detail that fits."""
    for detail in (FULL, NO_NEW_BODIES, HEADLINES):
        text = _render(cs, detail)
        if max_chars is None or len(text) <= max_chars:
            return text
    note = "\n\n… truncated: see the job log for the full diff.\n"
    cut = text[: max_chars - len(note)]
    return cut[: cut.rfind("\n") if "\n" in cut else None] + note
