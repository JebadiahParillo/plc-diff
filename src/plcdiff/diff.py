"""Compare two Program models into a change set (ADR 0003: never XML)."""
from dataclasses import dataclass, field
from difflib import SequenceMatcher

from plcmodel import Program

TAG_FIELDS = ("data_type", "initial", "address", "comment", "attributes")
BLOCK_FIELDS = ("kind", "number", "language", "safety", "attributes")
CONTROLLER_FIELDS = ("model", "firmware", "safety_signature")


@dataclass
class Change:
    kind: str  # added | removed | changed
    group: str  # program | controller | block | tag | unmodelled
    path: str
    field: str | None = None
    before: object = None
    after: object = None
    flag: str | None = None  # safety | firmware | unmodelled: list first


@dataclass
class ChangeSet:
    old: Program
    new: Program
    changes: list[Change] = field(default_factory=list)

    def ordered(self) -> list[Change]:
        """Flagged changes first, otherwise in the order found."""
        return sorted(self.changes, key=lambda c: c.flag is None)


def _by_key(items):
    return {i.key: i for i in items}


def _keyed(changes, group, old, new, path_of, compare, flag=None):
    """Added, removed, and compare() on items present on both sides."""
    a, b = _by_key(old), _by_key(new)
    for key in sorted(a.keys() | b.keys(), key=str):
        if key not in b:
            changes.append(Change("removed", group, path_of(a[key]), before=a[key], flag=flag))
        elif key not in a:
            changes.append(Change("added", group, path_of(b[key]), after=b[key], flag=flag))
        else:
            compare(a[key], b[key])


def _fields(changes, group, path, a, b, names, flag=None):
    for name in names:
        before, after = getattr(a, name), getattr(b, name)
        if before != after:
            f = flag(name) if callable(flag) else flag
            changes.append(Change("changed", group, path, name, before, after, f))


def _tag_path(t, prefix=""):
    return f"{prefix}{t.scope}.{t.name}"


def _networks(changes, path, old, new, flag):
    """Align networks by content so one insert isn't N changes."""
    sig = lambda n: (n.title, n.comment, n.text)  # noqa: E731
    matcher = SequenceMatcher(a=[sig(n) for n in old], b=[sig(n) for n in new], autojunk=False)
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            continue
        a, b = old[i1:i2], new[j1:j2]
        paired = min(len(a), len(b)) if op == "replace" else 0
        for x, y in zip(a[:paired], b[:paired]):
            changes.append(Change("changed", "block", f"{path}/network {y.index}",
                                  "network", x, y, flag))
        for x in a[paired:]:
            changes.append(Change("removed", "block", f"{path}/network {x.index}", before=x, flag=flag))
        for y in b[paired:]:
            changes.append(Change("added", "block", f"{path}/network {y.index}", after=y, flag=flag))


def diff(old: Program, new: Program) -> ChangeSet:
    changes: list[Change] = []

    if old.source_version and new.source_version and old.source_version != new.source_version:
        changes.append(Change("changed", "program", "exported by", "source_version",
                              old.source_version, new.source_version))

    _keyed(changes, "unmodelled", old.unmodelled, new.unmodelled, lambda u: u.path,
           lambda a, b: a.text != b.text and changes.append(
               Change("changed", "unmodelled", a.path, "text", a.text, b.text, "unmodelled")),
           flag="unmodelled")

    _keyed(changes, "controller", old.controllers, new.controllers, lambda c: c.name,
           lambda a, b: _fields(changes, "controller", a.name, a, b, CONTROLLER_FIELDS,
                                flag=lambda n: "firmware" if n == "firmware" else
                                "safety" if n == "safety_signature" else None))

    def block_path(b):
        return f"{b.container}/{b.name}" if b.container else b.name

    def compare_block(a, b):
        path = block_path(b)
        flag = "safety" if a.safety or b.safety else None
        _fields(changes, "block", path, a, b, BLOCK_FIELDS, flag)
        _keyed(changes, "block", a.interface, b.interface, lambda t: _tag_path(t, path + "/"),
               lambda x, y: _fields(changes, "block", _tag_path(y, path + "/"), x, y, TAG_FIELDS, flag),
               flag=flag)
        _networks(changes, path, a.body, b.body, flag)

    for old_blocks, new_blocks in ((old.types, new.types), (old.blocks, new.blocks)):
        _keyed(changes, "block", old_blocks, new_blocks, block_path, compare_block)

    _keyed(changes, "tag", old.tags, new.tags, _tag_path,
           lambda a, b: _fields(changes, "tag", _tag_path(b), a, b, TAG_FIELDS))

    return ChangeSet(old, new, changes)
