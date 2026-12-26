"""Graphical logic (LAD, FBD) as canonical text.

Every format draws logic as parts joined by wires, numbered with ids that
mean nothing. An adapter turns its own XML into `Node`s; `to_text` turns
those into statements that never mention an id:

    #Motor := (#Start OR #Motor) AND NOT #Stop
    #T1:TON(IN := #Motor, PT := T#5s)

Rules that keep it honest: every pin, option and unconnected part is
printed, and anything that doesn't fit raises `Unsupported` so that the
adapter falls back to canonical XML instead of guessing.
"""
import re
from dataclasses import dataclass, field


class Unsupported(Exception):
    """This drawing has a shape the text form can't show faithfully."""


@dataclass
class Src:
    """One end of a wire: the output `pin` of node `node`."""
    node: str
    pin: str = ""


@dataclass
class Node:
    """A part. `kind` is one of:

    rail     the power rail (always true)
    operand  a variable or constant; `text` is how it's written
    contact  passes `in` on when `text` is true
    gate     `text` is AND, OR or XOR over all input pins
    not      inverts `in`
    compare  passes `pre` on when `in1 <text> in2`
    assign   writes `in` to `text` with operator `op`, passes `in` on
    label    a jump target, written where it stands in the order of the nodes
    call     a box without memory: `text` is its name, its result the value
    box      anything else; `text` is its name (instance or instruction)
    """
    id: str
    kind: str
    text: str = ""
    op: str = ":="
    title: str = ""  # box: the instruction, when `text` is an instance
    pins: dict[str, list[Src]] = field(default_factory=dict)
    mods: dict[str, list[str]] = field(default_factory=dict)  # input pin -> NOT, P, N
    outs: list[tuple[str, str]] = field(default_factory=list)  # box: (pin, target)
    extra: list[str] = field(default_factory=list)  # options, printed in {}
    code: str = ""  # box: source text held inside it
    stateful: bool = False  # contact with memory (edge): never written twice


TRUE = "TRUE"
PURE = {"contact", "gate", "not", "compare", "call"}
# Outputs of a call that need no name: its result.
RESULT = {"", "Out", "Dest"}


def natural(s: str):
    """Sort key that puts IN2 before IN10."""
    return [(0, int(p), "") if p.isdigit() else (1, 0, p) for p in re.split(r"(\d+)", s) if p]


def _pin_order(pin: str):
    return (pin.lower() != "en", natural(pin))


def _wrap(text, level, inside=()):
    """Bracket `text` unless it binds at least as tightly as `inside`."""
    return text if level == "atom" or level in inside else f"({text})"


def _join(op, parts):
    """Join (text, level) pairs with AND/OR/XOR, bracketing mixed operators."""
    if len(parts) == 1:
        return parts[0]
    # XOR isn't merged with a nested XOR: brackets show the drawing's grouping.
    inside = (op, "NOT") if op != "XOR" else ("NOT",)
    return f" {op} ".join(_wrap(t, lv, inside) for t, lv in parts), op


class _Writer:
    def __init__(self, nodes: list[Node], branches: dict[str, list[str]]):
        self.nodes = {n.id: n for n in nodes}
        if len(self.nodes) != len(nodes):
            raise Unsupported("two parts share an id")
        self.order = nodes
        self.branches = branches
        self.lines: list[str] = []
        self.done: set[str] = set()
        self.active: set[str] = set()  # being written now: catches loops
        self.names: dict[str, str] = {}  # shared wires: node id -> w1, w2...
        self.labels: dict[str, str] = {}
        self.label_count: dict[str, int] = {}
        self.uses: dict[str, int] = {n.id: 0 for n in nodes}
        self.consumers: dict[str, list[str]] = {n.id: [] for n in nodes}
        for n in nodes:
            for pin in sorted(n.pins, key=_pin_order):
                for src in n.pins[pin]:
                    if src.node not in self.nodes:
                        raise Unsupported(f"wire from unknown part {src.node}")
                    self.consumers[src.node].append(n.id)
                    for real in self.resolve(src):
                        self.uses[real.node] += 1

        for nid, order in branches.items():
            if nid in self.consumers:
                self.consumers[nid].sort(key=lambda c: order.index(c) if c in order else len(order))

    def resolve(self, src: Src, seen=()) -> list[Src]:
        """A coil passes its input on, so what follows it reads that input."""
        node = self.nodes[src.node]
        if node.kind != "assign":
            return [src]
        if node.id in seen:
            raise Unsupported("a coil feeds itself")
        return [r for s in node.pins.get("in", []) for r in self.resolve(s, (*seen, node.id))]

    # --- expressions: (text, level); level is atom, AND, OR, XOR or NOT ---

    def pin(self, node: Node, name: str):
        srcs = [r for s in node.pins.get(name, []) for r in self.resolve(s)]
        if not srcs:
            return ("?", "atom")
        text, level = _join("OR", [self.value(s) for s in srcs])
        for mod in node.mods.get(name, []):
            if mod == "NOT":
                text, level = f"NOT {_wrap(text, level)}", "NOT"
            else:
                text, level = f"{mod}({text})", "atom"
        return text, level

    def value(self, src: Src):
        node = self.nodes[src.node]
        if node.kind == "rail":
            return TRUE, "atom"
        if node.kind == "operand":
            self.done.add(node.id)
            return node.text, "atom"
        if node.kind == "box":
            self.emit(node)
            return f"{self.label(node)}.{src.pin}" if src.pin else self.label(node), "atom"
        if self.uses[node.id] > 1 and not self.trivial(node):
            if node.id not in self.names:
                text, _ = self.pure(node)
                name = self.names[node.id] = f"w{len(self.names) + 1}"
                self.lines.append(f"{name} := {text}")
            text, level = self.names[node.id], "atom"
        else:
            text, level = self.pure(node)
        if node.kind == "call" and src.pin not in RESULT:
            text = f"{text}.{src.pin}"
        return text, level

    def trivial(self, node: Node) -> bool:
        """A plain contact on the rail reads better repeated than named."""
        return node.kind == "contact" and not node.stateful and all(
            self.nodes[s.node].kind == "rail" for s in node.pins.get("in", []))

    def pure(self, node: Node):
        if node.id in self.active:
            raise Unsupported("logic loops back on itself")
        self.active.add(node.id)
        try:
            return self.pure_text(node)
        finally:
            self.active.remove(node.id)
            self.done.add(node.id)

    def pure_text(self, node: Node):
        if node.kind == "contact":
            level = "NOT" if node.text.startswith("NOT ") else "atom"
            return self.series([self.pin(node, "in")], (node.text, level))
        if node.kind == "not":
            text, level = self.pin(node, "in")
            return f"NOT {_wrap(text, level)}", "NOT"
        if node.kind == "compare":
            a, b = self.pin(node, "in1"), self.pin(node, "in2")
            extra = f" {{{', '.join(node.extra)}}}" if node.extra else ""
            text = f"({_wrap(*a)} {node.text} {_wrap(*b)}{extra})"
            pre = [self.pin(node, "pre")] if "pre" in node.pins else []
            return self.series(pre, (text, "atom"))
        if node.kind == "call":
            args = [f"{p} := {self.pin(node, p)[0]}" for p in sorted(node.pins, key=_pin_order)]
            extra = f"{{{', '.join(node.extra)}}}" if node.extra else ""
            return f"{node.text}{extra}({', '.join(args)})", "atom"
        pins = sorted(node.pins, key=_pin_order)
        return _join(node.text, [self.pin(node, p) for p in pins])

    @staticmethod
    def series(before, last):
        parts = [(t, lv) for t, lv in (*before, last) if t != TRUE]
        if not parts:
            return last
        return _join("AND", parts)

    # --- statements ---

    def label(self, node: Node) -> str:
        """The box's name; a second box with the same name gets #2."""
        if node.id not in self.labels:
            n = self.label_count[node.text] = self.label_count.get(node.text, 0) + 1
            self.labels[node.id] = node.text if n == 1 else f"{node.text}#{n}"
        return self.labels[node.id]

    def emit(self, node: Node):
        if node.id in self.done:
            return
        if node.kind in PURE:
            text, _ = self.pure(node)
            self.lines.append(f"(not connected) := {text}")
            return
        self.done.add(node.id)
        if node.kind == "operand":
            self.lines.append(f"(not connected) {node.text}")
        elif node.kind == "label":
            self.lines.append(node.text)
        elif node.kind == "assign":
            extra = f" {{{', '.join(node.extra)}}}" if node.extra else ""
            self.lines.append(f"{node.text} {node.op} {self.pin(node, 'in')[0]}{extra}")
        elif node.kind == "box":
            args = []
            for pin in sorted(node.pins, key=_pin_order):
                text, _ = self.pin(node, pin)
                if pin.lower() == "en" and text == TRUE:
                    continue
                args.append(f"{pin} := {text}")
            args += [f"{p} => {t}" for p, t in sorted(node.outs, key=lambda o: (natural(o[0]), o[1]))]
            name = self.label(node) if self.uses[node.id] else node.text
            head = name + (f":{node.title}" if node.title else "")
            if node.extra:
                head += f"{{{', '.join(node.extra)}}}"
            if len(args) > 3:  # one argument a line, so a diff shows just the one
                self.lines += [f"{head}(", *(f"    {a}," for a in args[:-1]), f"    {args[-1]})"]
            else:
                self.lines.append(f"{head}({', '.join(args)})")
            self.lines += [f"    | {line}" for line in node.code.splitlines()]

    def write(self) -> str:
        # Follow the power rail first (drawing order, whatever the ids are),
        # then whatever isn't reached from it, in the order it was given.
        visit, seen = [], set()
        roots = [n.id for n in self.order if n.kind == "rail"]
        if self.branches:  # the wires give the order; start from the values read
            loose = [n for n in self.order if n.kind != "rail" and not any(n.pins.values())]
            roots += [n.id for n in sorted(loose, key=lambda n: (n.kind != "operand", n.text, n.title))]
        stack = roots[::-1]
        while stack:
            nid = stack.pop()
            if nid not in seen:
                seen.add(nid)
                visit.append(nid)
                stack += reversed(self.consumers[nid])
        if any(n.kind == "label" for n in self.order):
            # What a jump skips depends on where the label stands.
            visit = [n.id for n in self.order]
        visit += [n.id for n in self.order if n.id not in {*seen, *visit}]
        pending = []
        for nid in visit:
            node = self.nodes[nid]
            if node.kind in ("assign", "box", "label"):
                self.emit(node)
            elif node.kind in PURE or node.kind == "operand":
                pending.append(node)
        for node in pending:
            if node.kind == "operand" and self.uses[node.id]:
                continue
            if not self.uses[node.id]:
                self.emit(node)
        lost = [n.id for n in self.order if n.id not in self.done and n.kind != "rail"]
        if lost:
            raise Unsupported(f"parts not written: {lost}")
        return "\n".join(self.lines)


def to_text(nodes: list[Node], branches: dict[str, list[str]] | None = None) -> str:
    """Canonical text for one network. Raises Unsupported if it can't.

    Branches run in the order of `nodes`, or, for the parts that `branches`
    names, in the order of its list (part id -> ids of the parts it feeds).
    """
    try:
        return _Writer(nodes, branches or {}).write()
    except RecursionError as e:
        raise Unsupported("nested too deeply") from e
