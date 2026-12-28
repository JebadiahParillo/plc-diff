"""TIA Portal Openness XML: the hand-written V20 project in fixtures/tia, and
one real pair of exports (V16, MIT licence) in fixtures/public."""
import re

from xml.etree import ElementTree

import pytest

import plcmodel
from plcdiff import diff, render
from plcmodel.adapters.tia import _source_text
from conftest import FIXTURES, GOLDEN

TIA = FIXTURES / "tia"


@pytest.fixture
def a():
    return plcmodel.load([TIA / "sample-a"])


def block(program, name):
    return next(b for b in program.blocks + program.types if b.name == name)


def test_reads_blocks_types_and_tags(a):
    assert a.source_version == "TIA Portal V20"
    assert a.unmodelled == [] and a.skipped == []
    assert {(b.kind, b.name, b.number, b.language) for b in a.blocks} == {
        ("OB", "Main", 1, "LAD"), ("FB", "FB_Conveyor", 10, "LAD"), ("FC", "FC_Average", 20, "SCL"),
        ("DB", "DB_Line", 1, "DB"), ("FB", "Main_Safety_RTG1", 100, "F_LAD")}
    assert [t.name for t in a.types] == ["UDT_Drive"]
    start = next(t for t in a.tags if t.name == "PB_Start")
    assert (start.scope, start.data_type, start.address, start.comment) == (
        "PLC_1/PLC tags/IO", "Bool", "%I0.0", "Start button")
    assert next(t for t in a.tags if t.name == "BELT_COUNT").initial == "1"


def test_ladder_reads_as_logic(a):
    first, timer, lamps = block(a, "FB_Conveyor").body
    assert first.title == "Seal-in"
    assert first.text == "#Running := (#Start OR #Running) AND NOT #Stop"
    assert timer.text == ("#RunTimer:TON{V1.0, Time}(IN := #Running, PT := T#5s)\n"
                          "#UpToSpeed := #RunTimer.Q")
    assert lamps.text == "#Lamp_Run := #Running\n#Lamp_Speed := #Running AND #UpToSpeed"


def test_calls_show_every_argument(a):
    main = block(a, "Main")
    assert '"Conveyor_DB":"FB_Conveyor"(' in main.body[0].text
    assert 'Drive := "DB_Line".Belt1' in main.body[0].text
    assert "Input Guard : Bool" in main.attributes['call interface of "FB_Conveyor"']


def test_scl_reads_as_typed(a):
    assert block(a, "FC_Average").body[0].text == (
        "//Average of the last two readings\n"
        "#Result := (#A + #B) / 2;\n"
        "IF #Result > 100 THEN\n    #Result := 100;\nEND_IF;")


def test_safety_blocks_are_marked(a):
    assert [b.name for b in a.blocks if b.safety] == ["Main_Safety_RTG1"]


def test_a_re_export_has_no_changes(a):
    # New IDs, UIds and dates; parts, wires and tags in another order.
    noise = plcmodel.load([TIA / "sample-a-noise"])
    assert noise == a


def test_sample_pair_renders_to_golden_markdown(a):
    b = plcmodel.load([TIA / "sample-b"])
    assert render(diff(a, b)) == (GOLDEN / "tia-a-b.md").read_text()


def test_a_type_edit_is_listed_once(a):
    b = plcmodel.load([TIA / "sample-b"])
    found = [c for c in diff(a, b).changes if c.path.endswith("Reverse")]
    assert [(c.path, c.repeats) for c in found] == [("PLC_1/PLC data types/UDT_Drive/Reverse", 2)]


def test_an_own_start_value_in_a_copy_is_not_folded_away(a):
    b = plcmodel.load([TIA / "sample-b"])
    copy = next(t for t in block(b, "DB_Line").interface if t.name == "Belt1.Reverse")
    copy.initial = "true"  # the type itself starts it at false
    paths = [c.path for c in diff(a, b).changes if c.path.endswith("Reverse")]
    assert paths == ["PLC_1/PLC data types/UDT_Drive/Reverse",
                     "PLC_1/Program blocks/DB_Line/Static.Belt1.Reverse"]


@pytest.mark.parametrize("file, pattern, new", [
    ("FB_Conveyor.xml", r'<Negated Name="operand" />', ""),
    ("FB_Conveyor.xml", r'Name="Contact"', 'Name="NContact"'),
    ("FB_Conveyor.xml", r"T#5s", "T#6s"),
    ("FB_Conveyor.xml", r'Version="1.0">\s*<Instance', 'Version="1.1"><Instance'),
    ("FB_Conveyor.xml", r"Up to speed", "At speed"),
    ("Tools/FC_Average.xml", r'Text="\+"', 'Text="-"'),
    ("Tools/FC_Average.xml", r"Average of the last", "Mean of the last"),
    ("Main.xml", r"ProgramCycle", "Startup"),
    ("Main.xml", r"Guard_OK", "Guard_2"),
])
def test_one_edit_is_one_change(tmp_path, file, pattern, new):
    original = TIA / "sample-a/PLC_1/Program blocks" / file
    source, count = re.subn(pattern, new, original.read_text(), count=1)
    assert count == 1
    (tmp_path / original.name).write_text(source)
    changes = diff(plcmodel.load([original]), plcmodel.load([tmp_path / original.name])).changes
    assert len(changes) == 1, changes


def test_member_order_in_a_type_is_a_change(tmp_path):
    source = (TIA / "sample-a/PLC_1/PLC data types/UDT_Drive.xml").read_text()
    speed, ramp = re.findall(r"<Member .*?</Member>", source)
    (tmp_path / "UDT_Drive.xml").write_text(source.replace(speed + ramp, ramp + speed))
    changes = diff(plcmodel.load([TIA / "sample-a/PLC_1/PLC data types/UDT_Drive.xml"]),
                   plcmodel.load([tmp_path / "UDT_Drive.xml"])).changes
    assert [(c.field, c.before, c.after) for c in changes] == [("member order", "Speed\nRamp", "Ramp\nSpeed")]


def test_an_unknown_drawing_falls_back_to_xml(tmp_path):
    source = (TIA / "sample-a/PLC_1/Program blocks/FB_Conveyor.xml").read_text()
    for name in ("A", "B"):
        (tmp_path / name).mkdir()
        (tmp_path / name / "x.xml").write_text(
            source.replace("<Parts>", f'<Parts><Mystery UId="9999" Name="{name}" />', 1))
    changes = diff(plcmodel.load([tmp_path / "A"]), plcmodel.load([tmp_path / "B"])).changes
    assert len(changes) == 1 and "Mystery" in changes[0].after.text


def test_stl_reads_one_statement_a_line(tmp_path):
    def access(name):
        return f'<Access Scope="LocalVariable" UId="1"><Symbol><Component Name="{name}" /></Symbol></Access>'
    stl = ('<StatementList xmlns="http://www.siemens.com/automation/Openness/SW/NetworkSource/StatementList/v4">'
           f'<StlStatement UId="21"><StlToken Text="A" UId="22" />{access("Enable")}</StlStatement>'
           f'<StlStatement UId="23"><StlToken Text="Assign" UId="24" />{access("Running")}</StlStatement>'
           '</StatementList>')
    source = (TIA / "sample-a/PLC_1/Program blocks/Tools/FC_Average.xml").read_text()
    (tmp_path / "x.xml").write_text(re.sub(r"<StructuredText.*</StructuredText>", stl, source, flags=re.S))
    assert plcmodel.load([tmp_path]).blocks[0].body[0].text == "A #Enable\n= #Running"


def test_real_export_pair():
    """PracticalSeries PAL, two commits of one block as TIA V16 exported it."""
    pal = FIXTURES / "public" / "practicalseries-pal"
    changes = diff(plcmodel.load([pal / "old"]), plcmodel.load([pal / "new"])).changes
    assert [(c.path, c.field) for c in changes] == [
        ("FC18001_StdSubScaleAI", "HeaderVersion"),
        ("FC18001_StdSubScaleAI/network 1", "network"),
        ("FC18001_StdSubScaleAI/network 3", "network")]


def test_scl_shows_versions_addresses_and_local_constants():
    def scl(inside, uid):
        return _source_text(ElementTree.fromstring(f"<StructuredText>{inside.replace('*', uid)}</StructuredText>"), {})
    ton = '<Access Scope="Call" UId="*"><Instruction Name="TON" Version="{}" UId="*"/></Access>'
    assert scl(ton.format("1.0"), "21") != scl(ton.format("1.1"), "21")
    named = '<Access Scope="{}" UId="*"><Constant Name="MAX" UId="*"/></Access>'
    assert scl(named.format("GlobalConstant"), "21") == '"MAX"'
    assert scl(named.format("LocalConstant"), "21") == '#"MAX"'
    for inside in ('<Access Scope="Address" UId="*"><Address Area="Memory" BitOffset="8" UId="*"/></Access>',
                   '<Mystery UId="*"/>'):
        assert scl(inside, "21") == scl(inside, "77")
