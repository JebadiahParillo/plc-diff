"""tia-export.xml, the report the Windows export agent writes beside its files."""
import plcmodel
from plcdiff import diff, render

REPORT = """<TiaExport version="1">
  <Plc name="PLC_1" folder="PLC_1" orderNumber="6ES7 515-2FM02-0AB0" firmware="{firmware}" />
  <File path="PLC_1/Program blocks/Main.xml" />
  <NotExported path="PLC_1/Program blocks/FB_Hidden" kind="FB" reason="know-how protected">
    <Fingerprint id="Code" value="{code}" />
  </NotExported>
</TiaExport>"""


def load(tmp_path, side, firmware="V3.0", code="1", report=REPORT):
    folder = tmp_path / side
    folder.mkdir()
    (folder / "tia-export.xml").write_text(report.format(firmware=firmware, code=code), encoding="utf-8")
    return plcmodel.load([folder])


def test_gives_the_controller_and_what_is_missing(tmp_path):
    program = load(tmp_path, "a")
    cpu, = program.controllers
    assert (cpu.name, cpu.model, cpu.firmware) == ("PLC_1", "6ES7 515-2FM02-0AB0", "V3.0")
    missing, = program.unmodelled
    assert missing.path == "PLC_1/Program blocks/FB_Hidden"
    assert "know-how protected" in missing.text and "Code: 1" in missing.text
    assert program.skipped == []


def test_a_change_in_a_hidden_block_shows(tmp_path):
    text = render(diff(load(tmp_path, "a"), load(tmp_path, "b", code="2")))
    assert "PLC_1/Program blocks/FB_Hidden" in text and "Code: 2" in text


def test_firmware_change_is_flagged(tmp_path):
    text = render(diff(load(tmp_path, "a"), load(tmp_path, "b", firmware="V3.1")))
    assert "V3.0" in text and "V3.1" in text and "firmware" in text


def test_nothing_in_a_newer_report_is_dropped(tmp_path):
    program = load(tmp_path, "a", report='<TiaExport version="2"><Drive name="G120" /></TiaExport>')
    assert [u.path for u in program.unmodelled] == ["tia-export.xml:Drive"]


def test_the_same_block_in_two_machines_stays_apart(tmp_path):
    for machine in ("line1", "line2"):
        load(tmp_path, machine)
    assert [u.path for u in plcmodel.load([tmp_path]).unmodelled] == [
        "line1/PLC_1/Program blocks/FB_Hidden", "line2/PLC_1/Program blocks/FB_Hidden"]
