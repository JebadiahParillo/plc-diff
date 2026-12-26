"""plcmodel: read PLC exports into a vendor-neutral program model.

Importable on its own; never imports plcdiff (ADR 0002).
"""
import hashlib
from pathlib import Path

from plcmodel.model import (
    Block, Controller, Network, Program, Tag, Unmodelled, canonical,
)
from plcmodel.adapters import ADAPTERS, LoadError, read_xml

__all__ = [
    "Block", "Controller", "LoadError", "Network", "Program", "Tag",
    "Unmodelled", "load", "load_pair",
]

MAX_FILE_BYTES = 200 * 1024 * 1024


def _files(paths):
    """Yield (path, name relative to its root) for every file under paths."""
    for root in map(Path, paths):
        if root.is_file():
            yield root, root.name
        elif root.is_dir():
            for f in sorted(p for p in root.rglob("*") if p.is_file()):
                name = f.relative_to(root)
                if ".git" not in name.parts:
                    yield f, name.as_posix()
        else:
            raise LoadError(f"{root}: no such file or folder")


def _separate(sides):
    """Two exports in one folder can hold the same name (two machines, each
    with a Main). Put the file in front, so neither hides the other. A name
    that is doubled on one side gets the file on both, so they still pair up.

    `sides` is a list of (program, id of each item -> the file it came from).
    """
    for part, attr in (("blocks", "container"), ("types", "container"),
                       ("tags", "scope"), ("controllers", "name")):
        doubled = set()
        for program, files in sides:
            sources: dict = {}
            for item in getattr(program, part):
                sources.setdefault(item.key, set()).add(files[id(item)])
            doubled |= {key for key, names in sources.items() if len(names) > 1}
        for program, files in sides:
            for item in [i for i in getattr(program, part) if i.key in doubled]:
                rest = getattr(item, attr)
                setattr(item, attr, f"{files[id(item)]}/{rest}" if rest else files[id(item)])


def load(paths) -> Program:
    """Read every export under `paths` into one canonical Program.

    Files no adapter recognises are listed in `Program.skipped`.
    """
    side = _read(paths)
    _separate([side])
    return canonical(side[0])


def load_pair(old, new) -> tuple[Program, Program]:
    """Two versions of the same exports, with names that pair up."""
    sides = [_read(old), _read(new)]
    _separate(sides)
    return canonical(sides[0][0]), canonical(sides[1][0])


def _read(paths):
    program = Program()
    formats, versions = set(), set()
    files: dict[int, str] = {}  # id of each item -> the file it came from
    for path, name in _files(paths):
        root = None
        if path.suffix.lower() in {".xml", ".l5x"}:
            if path.stat().st_size > MAX_FILE_BYTES:
                raise LoadError(f"{name}: larger than {MAX_FILE_BYTES} bytes")
            root = read_xml(path, name)
            if root is None:  # a bad merge or a cut-off export: never pass it over
                digest = hashlib.sha256(path.read_bytes()).hexdigest()
                program.unmodelled.append(Unmodelled(
                    name, f"This file is not valid XML, so nothing in it was compared.\nsha256 {digest}"))
                continue
        adapter = next((a for a in ADAPTERS if root is not None and a.accepts(root)), None)
        if adapter is None:
            program.skipped.append(name)
            continue
        try:
            part = adapter.read(root, name)
        except RecursionError as e:
            raise LoadError(f"{name}: nested too deeply to read") from e
        files.update({id(i): name for i in
                      (*part.controllers, *part.blocks, *part.tags, *part.types)})
        formats.add(part.source_format)
        versions.add(part.source_version)
        program.controllers += part.controllers
        program.blocks += part.blocks
        program.tags += part.tags
        program.types += part.types
        program.unmodelled += part.unmodelled
        program.copies += part.copies
    program.source_format = ", ".join(sorted(formats))
    program.source_version = ", ".join(sorted(v for v in versions if v))
    return program, files
