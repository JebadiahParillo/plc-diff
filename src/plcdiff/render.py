"""Change set to Markdown for a PR comment or a terminal."""
from difflib import unified_diff

from plcdiff.diff import Change, ChangeSet

MAX_CHARS = 60_000  # GitHub's comment limit isn't confirmed; stay under 65,536
WARN = {
    "unmodelled": "content plc-diff can't model yet",
    "safety": "safety program",
    "firmware": "controller firmware",
}
TITLES = {"program": "Program", "controller": "Controllers", "block": "Blocks", "tag": "Global tags"}


def _fence(lines):
    return ["```diff", *lines, "```"]


def _text_diff(before: str, after: str):
    out = list(unified_diff(before.splitlines(), after.splitlines(), lineterm="", n=2))
    return _fence(out[2:])  # drop the ---/+++ header


def _describe(item) -> str:
    """One line for an added or removed item."""
    if hasattr(item, "data_type"):
        extra = "".join(f", {k} {v}" for k, v in
                        (("initial", item.initial), ("address", item.address)) if v)
        return f"`{item.data_type}`{extra}"
    if hasattr(item, "language") and hasattr(item, "body"):
        return f"{item.kind}, {item.language or 'no body'}"
    return ""


def _change(c: Change) -> list[str]:
    head = f"- **{c.kind}** `{c.path}`"
    if c.flag:
        head = f"- ⚠ {WARN[c.flag]}: **{c.kind}** `{c.path}`"
    if c.kind == "changed" and c.field in ("network", "text"):
        before = c.before.text if c.field == "network" else c.before
        after = c.after.text if c.field == "network" else c.after
        return [head, *("  " + line for line in _text_diff(before, after))]
    if c.kind == "changed":
        return [f"{head} {c.field}: `{c.before}` → `{c.after}`"]
    item = c.after if c.kind == "added" else c.before
    if hasattr(item, "text"):  # a network or unmodelled text
        return [head, *("  " + line for line in _fence(
            ("+" if c.kind == "added" else "-") + line for line in item.text.splitlines()))]
    desc = _describe(item)
    return [f"{head}" + (f": {desc}" if desc else "")]


def _sources(cs: ChangeSet) -> str:
    fmt = cs.new.source_format or cs.old.source_format or "no exports"
    version = cs.new.source_version or cs.old.source_version
    skipped = len(set(cs.old.skipped) | set(cs.new.skipped))
    return f"Read: {fmt}" + (f" ({version})" if version else "") + f" · {skipped} files skipped as unrecognised"


def render(cs: ChangeSet, max_chars: int = MAX_CHARS) -> str:
    lines = ["## PLC diff", "", _sources(cs), ""]
    ordered = cs.ordered()
    if not ordered:
        lines.append("No PLC program changes.")
        return "\n".join(lines) + "\n"
    lines.append(f"**{len(ordered)} changes**")
    flagged = [c for c in ordered if c.flag]
    if flagged:
        lines += ["", "### Check first", ""]
        for c in flagged:
            lines += _change(c)
    for group, title in TITLES.items():
        items = [c for c in ordered if c.group == group and not c.flag]
        if items:
            lines += ["", f"### {title}", ""]
            for c in items:
                lines += _change(c)
    text = "\n".join(lines) + "\n"
    if len(text) > max_chars:
        note = "\n\n… truncated: see the job log for the full diff.\n"
        text = text[: max_chars - len(note)] + note
    return text
