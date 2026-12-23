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

    @property
    def key(self):
        return (self.scope, self.name)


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

    @property
    def key(self):
        return (self.container, self.name)


@dataclass
class Controller:
    name: str
    model: str | None = None
    firmware: str | None = None
    safety_signature: str | None = None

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


def canonical(program: Program) -> Program:
    """Sort every keyed list so that two exports of one program are equal."""
    for block in program.blocks + program.types:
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
