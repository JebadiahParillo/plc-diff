"""The vendor-neutral program model (docs/architecture.md, "Data").

Pure data. Every item has a key that stays the same across exports of the
same program; `canonical()` sorts children by key so equal programs compare
equal.
"""
from dataclasses import asdict, dataclass, field


@dataclass
class Tag:
    scope: str
    name: str
    data_type: str
    initial: str | None = None
    address: str | None = None
    comment: str | None = None
    attributes: dict[str, str] = field(default_factory=dict)
    # (type name, path in it) when this is part of the expanded copy of a
    # UDT or FB that an export writes into everything using that type.
    from_type: tuple[str, str] | None = None
    # What it held when the export was made (Rockwell). Not a start value: a
    # running controller changes it without anyone editing the program.
    value: str | None = None
    safety: bool = False

    @property
    def key(self):
        return (self.scope, self.name)

    @property
    def full_name(self):
        return f"{self.scope}.{self.name}" if self.scope else self.name


@dataclass
class Network:
    index: int
    title: str
    comment: str
    text: str


@dataclass
class Block:
    kind: str
    name: str
    language: str
    number: int | None = None
    interface: list[Tag] = field(default_factory=list)
    body: list[Network] = field(default_factory=list)
    attributes: dict[str, str] = field(default_factory=dict)
    safety: bool = False
    container: str = ""
    # Member names as declared, set only where the order means something
    # (memory layout in Siemens and Rockwell); `interface` itself is sorted.
    member_order: list[str] = field(default_factory=list)
    # The interface as source text, where the export carries it (CODESYS).
    # Holds everything `interface` does plus comments and pragmas.
    declaration: str = ""

    @property
    def key(self):
        return (self.container, self.name)


@dataclass
class Controller:
    name: str
    model: str | None = None
    firmware: str | None = None
    safety_signature: str | None = None
    attributes: dict[str, str] = field(default_factory=dict)

    @property
    def key(self):
        return self.name


@dataclass
class Unmodelled:
    path: str
    text: str

    @property
    def key(self):
        return self.path


@dataclass
class Program:
    source_format: str = ""
    source_version: str = ""
    controllers: list[Controller] = field(default_factory=list)
    blocks: list[Block] = field(default_factory=list)
    tags: list[Tag] = field(default_factory=list)
    types: list[Block] = field(default_factory=list)
    unmodelled: list[Unmodelled] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    # Containers holding copies of types and blocks that came along with an
    # export of something using them (Rockwell); not the originals.
    copies: list[str] = field(default_factory=list)


def _number_repeats(items, attr):
    """Give the second item with the same key a "#2", and so on: a key must
    find every item, or a change in one of them would go unseen."""
    seen: dict = {}
    for item in items:
        key = item.key
        seen[key] = seen.get(key, 0) + 1
        if seen[key] > 1:
            setattr(item, attr, f"{getattr(item, attr)}#{seen[key]}")


def canonical(program: Program) -> Program:
    """Sort every keyed list so that two exports of one program are equal."""
    for items, attr in ((program.controllers, "name"), (program.blocks, "name"),
                        (program.types, "name"), (program.tags, "name"),
                        (program.unmodelled, "path")):
        _number_repeats(items, attr)
    for block in program.blocks + program.types:
        _number_repeats(block.interface, "name")
        block.interface.sort(key=lambda t: t.key)
    program.controllers.sort(key=lambda c: c.key)
    program.blocks.sort(key=lambda b: b.key)
    program.types.sort(key=lambda b: b.key)
    program.tags.sort(key=lambda t: t.key)
    program.unmodelled.sort(key=lambda u: u.key)
    program.skipped.sort()
    return program


def to_dict(program: Program) -> dict:
    """Plain data for JSON snapshots."""
    return asdict(program)
