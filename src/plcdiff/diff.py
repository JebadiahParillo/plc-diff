"""Compare two Program models into a change set (ADR 0003: never XML)."""
import re
from collections import Counter
from dataclasses import dataclass, field, replace
from difflib import SequenceMatcher, ndiff

from plcmodel import Block, Program, Tag

TAG_FIELDS = ("data_type", "initial", "address", "comment", "attributes", "value")
BLOCK_FIELDS = ("kind", "number", "language", "safety", "attributes")
CONTROLLER_FIELDS = ("model", "firmware", "safety_signature", "attributes")
# Controller attributes with one of these in the name are about safety.
SAFETY_WORDS = ("signature", "safety")
# The tag field that an online controller changes by itself.
VALUE = "value"


@dataclass
class Change:
    kind: str  # added | removed | changed | moved
    group: str  # program | controller | block | tag | unmodelled
    path: str
    field: str | None = None
    before: object = None
    after: object = None
    flag: str | None = None  # safety | firmware | unmodelled: list first
    # Copies of this change in blocks that use the type it was made in.
    repeats: int = 0

    @property
    def running(self) -> bool:
        """Only what a tag held at export time differs, not the program."""
        return self.field == VALUE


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
    """Added, removed, and compare() on items present on both sides.
    `flag` is a flag, or a function from an item to one."""
    a, b = _by_key(old), _by_key(new)
    flag_of = flag if callable(flag) else lambda _: flag
    for key in sorted(a.keys() | b.keys(), key=str):
        if key not in b:
            changes.append(Change("removed", group, path_of(a[key]), before=a[key], flag=flag_of(a[key])))
        elif key not in a:
            changes.append(Change("added", group, path_of(b[key]), after=b[key], flag=flag_of(b[key])))
        else:
            compare(a[key], b[key])


def _fields(changes, group, path, a, b, names, flag=None):
    """One change per field, and per entry of a field that is a dict."""
    flag_of = flag if callable(flag) else lambda _: flag
    for name in names:
        before, after = getattr(a, name), getattr(b, name)
        if before == after:
            continue
        if isinstance(before, dict):
            for key in sorted(before.keys() | after.keys()):
                if before.get(key) != after.get(key):
                    changes.append(Change("changed", group, path, key,
                                          before.get(key), after.get(key), flag_of(key)))
        else:
            changes.append(Change("changed", group, path, name, before, after, flag_of(name)))


def _tag_fields(changes, group, path, a, b, flag):
    _fields(changes, group, path, a, b, TAG_FIELDS, lambda name: None if name == VALUE else flag)


def _tag_flag(t):
    return "safety" if t.safety else None


def _tag_path(t, prefix=""):
    return f"{prefix}{t.full_name}"


# --- networks ---

def _sig(n):
    return (n.title, n.comment, n.text)


def _likeness(a, b) -> float:
    """0 to 1: how much of two networks' wording is shared."""
    x, y = (Counter(f"{n.title}\n{n.text}".split()) for n in (a, b))
    total = sum(x.values()) + sum(y.values())
    if not total:
        return 1.0
    same_title = 0.5 if a.title and a.title == b.title else 0.0
    return min(1.0, 2 * sum((x & y).values()) / total + same_title)


def _pair(old, new) -> list[tuple[int, int]]:
    """Which old network became which new one, in order, by likeness, so an
    insert next to an edit isn't read as edits all the way down."""
    if len(old) == len(new) == 1:
        return [(0, 0)]
    if len(old) * len(new) > 40_000:  # a rewritten block: pair by position
        return list(zip(range(len(old)), range(len(new))))
    best = [[0.0] * (len(new) + 1) for _ in range(len(old) + 1)]
    like = [[_likeness(a, b) for b in new] for a in old]
    for i in range(len(old) - 1, -1, -1):
        for j in range(len(new) - 1, -1, -1):
            take = best[i + 1][j + 1] + like[i][j] if like[i][j] >= 0.3 else 0.0
            best[i][j] = max(take, best[i + 1][j], best[i][j + 1])
    pairs, i, j = [], 0, 0
    while i < len(old) and j < len(new):
        if like[i][j] >= 0.3 and best[i][j] == best[i + 1][j + 1] + like[i][j]:
            pairs.append((i, j))
            i, j = i + 1, j + 1
        elif best[i][j] == best[i + 1][j]:
            i += 1
        else:
            j += 1
    return pairs


def _networks(changes, path, old, new, flag):
    """Align networks by content so one insert isn't N changes."""
    matcher = SequenceMatcher(a=[_sig(n) for n in old], b=[_sig(n) for n in new], autojunk=False)
    removed, added = [], []
    found: list[tuple[int, Change]] = []  # (network number, change), listed in that order
    for op, i1, i2, j1, j2 in matcher.get_opcodes():
        if op == "equal":
            continue
        a, b = old[i1:i2], new[j1:j2]
        pairs = _pair(a, b) if op == "replace" else []
        for i, j in pairs:
            found.append((b[j].index, Change("changed", "block", f"{path}/network {b[j].index}",
                                             "network", a[i], b[j], flag)))
        removed += [n for i, n in enumerate(a) if i not in {p[0] for p in pairs}]
        added += [n for j, n in enumerate(b) if j not in {p[1] for p in pairs}]
    for x in removed:
        same = next((y for y in added if _sig(y) == _sig(x) and (x.text or x.title)), None)
        if same:  # order is execution order, so a move is a change
            added.remove(same)
            found.append((same.index, Change("moved", "block", f"{path}/network {same.index}",
                                             "position", x.index, same.index, flag)))
        else:
            found.append((x.index, Change("removed", "block", f"{path}/network {x.index}",
                                          before=x, flag=flag)))
    for y in added:
        found.append((y.index, Change("added", "block", f"{path}/network {y.index}",
                                      after=y, flag=flag)))
    changes += [change for _, change in sorted(found, key=lambda f: f[0])]


# --- blocks ---

def _block_path(b):
    return f"{b.container}/{b.name}" if b.container else b.name


def _block_flag(b):
    return "safety" if b.safety else None


def _member_order(changes, path, a, b, flag):
    """Order of the members both sides declare themselves (memory layout)."""
    inherited = {t.full_name for t in a.interface + b.interface if t.from_type}
    common = (set(a.member_order) & set(b.member_order)) - inherited
    before = [m for m in a.member_order if m in common]
    after = [m for m in b.member_order if m in common]
    if before != after:
        changes.append(Change("changed", "block", path, "member order",
                              "\n".join(before), "\n".join(after), flag))


def _compare_block(changes, a, b):
    path = _block_path(b)
    flag = _block_flag(a) or _block_flag(b)
    _fields(changes, "block", path, a, b, BLOCK_FIELDS, flag)
    members: list[Change] = []
    _keyed(members, "block", a.interface, b.interface, lambda t: _tag_path(t, path + "/"),
           lambda x, y: _tag_fields(members, "block", _tag_path(y, path + "/"), x, y,
                                    flag or _tag_flag(x) or _tag_flag(y)),
           flag=lambda t: flag or _tag_flag(t))
    if a.declaration and b.declaration and a.declaration != b.declaration:
        # The source text shows member changes too, and comments besides.
        changes.append(Change("changed", "block", path, "declaration",
                              a.declaration, b.declaration, flag))
        edited = "\n".join(line for line in ndiff(a.declaration.splitlines(), b.declaration.splitlines())
                           if line[:1] in "+-")
        words = set(re.findall(r"\w+", edited))
        members = [c for c in members if c.path.rsplit(".", 1)[-1] not in words]
    changes += members
    _member_order(changes, path, a, b, flag)
    _networks(changes, path, a.body, b.body, flag)


def _content(b):
    return (b.kind, b.language, tuple(_sig(n) for n in b.body),
            tuple((t.key, t.data_type, t.initial) for t in b.interface))


def _match_moved(changes, old, new):
    """Pair blocks that moved folder or were renamed. Returns `old` with the
    paired blocks under their new key, so they compare as one block."""
    a, b = _by_key(old), _by_key(new)
    gone = [x for x in old if x.key not in b]
    came = [y for y in new if y.key not in a]
    pairs = {}
    for identity, name in ((lambda x: (x.kind, x.name), "folder"), (_content, "name")):
        count_a, count_b = Counter(map(identity, gone)), Counter(map(identity, came))
        for x in list(gone):
            key = identity(x)
            if count_a[key] != 1 or count_b[key] != 1 or (name == "name" and not x.body):
                continue
            y = next(y for y in came if identity(y) == key)
            pairs[id(x)] = y
            gone.remove(x)
            came.remove(y)
            flag = _block_flag(x) or _block_flag(y)
            before, after = (x.container, y.container) if name == "folder" else (x.name, y.name)
            changes.append(Change("changed", "block", _block_path(y), name, before, after, flag))
    return [replace(x, name=pairs[id(x)].name, container=pairs[id(x)].container)
            if id(x) in pairs else x for x in old]


def _what(change) -> tuple:
    """What happened, without where: equal for an edit and its copies."""
    if change.kind == "changed":
        return change.kind, change.field, str(change.before), str(change.after)
    return change.kind, (change.after or change.before).data_type


def _own_detail(change, origin) -> bool:
    """An added or removed copy that says more than the type does, such as
    its own start value. TIA leaves these out of a plain copy."""
    if change.kind == "changed":
        return False
    copy, first = change.after or change.before, origin.after or origin.before
    return (any(getattr(copy, f) not in (None, getattr(first, f)) for f in ("initial", "comment"))
            or any(first.attributes.get(k) != v for k, v in copy.attributes.items()))


def _interface_changes(old, new):
    """Every interface change as (block, tag, change), ignoring declarations."""
    a, b = _by_key(old), _by_key(new)
    for key in a.keys() & b.keys():
        found: list[Change] = []
        path = _block_path(b[key]) + "/"
        _keyed(found, "block", a[key].interface, b[key].interface, lambda t: _tag_path(t, path),
               lambda x, y: _fields(found, "block", _tag_path(y, path), x, y, TAG_FIELDS))
        tags = {_tag_path(t, path): t for t in a[key].interface + b[key].interface}
        for change in found:
            yield b[key], tags[change.path], change


def _fold_copies(changes, old, new):
    """A UDT or FB edit shows up again in every block that uses the type.
    Keep the edit itself and count the copies that match it exactly."""
    origins, copies = {}, {}
    for block, tag, change in _interface_changes(old, new):
        if tag.from_type is None:
            origins[(block.name, tag.name, *_what(change))] = change
        else:
            copies[(change.path, change.kind, change.field)] = (*tag.from_type, *_what(change))
    kept, shown = [], {(c.path, c.field): c for c in changes if c.group == "block"}
    for change in changes:
        origin = origins.get(copies.get((change.path, change.kind, change.field)))
        first = shown.get((origin.path, origin.field)) if origin else None
        if change.group == "block" and first and not _own_detail(change, origin):
            first.repeats += 1
        else:
            kept.append(change)
    return kept


def _fold_dependencies(changes, copies):
    """An export of one Rockwell component carries every type and AOI it uses.
    Fold a change in such a copy into the same change elsewhere."""
    def original(path):
        return next((path[len(c) + 1:] for c in copies if path.startswith(f"{c}/")), None)

    def content(item):
        if isinstance(item, Block):
            return replace(item, container="")
        return replace(item, scope="") if isinstance(item, Tag) else item

    def key(change, path):
        return path, change.kind, change.field, repr(content(change.before)), repr(content(change.after))

    if not copies:
        return changes
    first = {key(c, c.path): c for c in changes if original(c.path) is None}
    kept = []
    for change in changes:
        path = original(change.path)
        if path is None:
            kept.append(change)
        elif first.setdefault(key(change, path), change) is change:
            kept.append(change)
        else:
            first[key(change, path)].repeats += 1
    return kept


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
                                "safety" if any(w in n.lower() for w in SAFETY_WORDS) else None))

    moved_types = _match_moved(changes, old.types, new.types)
    moved_blocks = _match_moved(changes, old.blocks, new.blocks)
    for before, after in ((moved_types, new.types), (moved_blocks, new.blocks)):
        _keyed(changes, "block", before, after, _block_path,
               lambda a, b: _compare_block(changes, a, b), flag=_block_flag)
    changes = _fold_copies(changes, moved_types + moved_blocks, new.types + new.blocks)

    _keyed(changes, "tag", old.tags, new.tags, _tag_path,
           lambda a, b: _tag_fields(changes, "tag", _tag_path(b), a, b, _tag_flag(a) or _tag_flag(b)),
           flag=_tag_flag)

    return ChangeSet(old, new, _fold_dependencies(changes, {*old.copies, *new.copies}))
