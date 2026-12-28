"""The report tia-export (agent/) writes beside the files it exported: each
PLC's order number and firmware, which Openness XML doesn't carry, and what
TIA would not export, so a hole in the export is never silent."""
import posixpath

from plcmodel.adapters.tia import FORMAT
from plcmodel.adapters.xmltext import canonical_xml
from plcmodel.model import Controller, Program, Unmodelled


def accepts(root) -> bool:
    return root.tag == "TiaExport"


def read(root, name: str) -> Program:
    program = Program(source_format=FORMAT)
    for item in root:
        if item.tag == "Plc":
            program.controllers.append(Controller(
                item.get("name", ""), model=item.get("orderNumber"), firmware=item.get("firmware")))
        elif item.tag == "NotExported":
            prints = [f"{p.get('id')}: {p.get('value')}" for p in item]
            program.unmodelled.append(Unmodelled(
                posixpath.join(posixpath.dirname(name), item.get("path", "")), "\n".join(
                [f"This {item.get('kind')} could not be exported in full: {item.get('reason')}.", *prints])))
        elif item.tag != "File":  # what the agent wrote, for its own use
            program.unmodelled.append(Unmodelled(f"{name}:{item.tag}", canonical_xml(item)))
    return program
