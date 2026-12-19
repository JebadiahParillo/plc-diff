"""plcmodel: read PLC exports into a vendor-neutral program model.

Importable on its own; never imports plcdiff (ADR 0002).
"""
from pathlib import Path

from plcmodel.model import (
    Block, Controller, Network, Program, Tag, Unmodelled, canonical,
)
from plcmodel.adapters import ADAPTERS, LoadError, read_xml

__all__ = [
    "Block", "Controller", "LoadError", "Network", "Program", "Tag",
    "Unmodelled", "load",
]

MAX_FILE_BYTES = 200 * 1024 * 1024


def _files(paths):
    """Yield (path, name relative to its root) for every file under paths."""
    for root in map(Path, paths):
        if root.is_file():
            yield root, root.name
        elif root.is_dir():
            for f in sorted(p for p in root.rglob("*") if p.is_file()):
                yield f, f.relative_to(root).as_posix()
        else:
            raise LoadError(f"{root}: no such file or folder")


def load(paths) -> Program:
    """Read every export under `paths` into one canonical Program.

    Files no adapter recognises are listed in `Program.skipped`.
    """
    program = Program()
    formats, versions = set(), set()
    for path, name in _files(paths):
        if path.stat().st_size > MAX_FILE_BYTES:
            raise LoadError(f"{name}: larger than {MAX_FILE_BYTES} bytes")
        root = read_xml(path, name) if path.suffix.lower() in {".xml", ".l5x"} else None
        adapter = next((a for a in ADAPTERS if root is not None and a.accepts(root)), None)
        if adapter is None:
            program.skipped.append(name)
            continue
        part = adapter.read(root, name)
        formats.add(part.source_format)
        versions.add(part.source_version)
        program.controllers += part.controllers
        program.blocks += part.blocks
        program.tags += part.tags
        program.types += part.types
        program.unmodelled += part.unmodelled
    program.source_format = ", ".join(sorted(formats))
    program.source_version = ", ".join(sorted(v for v in versions if v))
    return canonical(program)
