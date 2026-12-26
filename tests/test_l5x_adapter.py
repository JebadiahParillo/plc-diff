"""Rockwell L5X: the hand-written GuardLogix project in fixtures/l5x, and one
real pair of exports (Studio 5000 v37, MIT licence) in fixtures/public."""
import pytest

import plcmodel
from plcdiff import diff, render
from plcmodel.adapters.l5x import rung_text
from conftest import FIXTURES, GOLDEN

L5X = FIXTURES / "l5x"
HEAD = '<RSLogix5000Content SchemaRevision="1.0" SoftwareRevision="35.01" '


@pytest.fixture
def a():
    return plcmodel.load([L5X / "sample-a"])


@pytest.fixture
def load(tmp_path):
    """Load a small project from the inside of its Controller element."""
    def load(inside, name="p", target='TargetName="P" TargetType="Controller"'):
        folder = tmp_path / name
        folder.mkdir(exist_ok=True)
        (folder / "p.L5X").write_text(
            f'{HEAD}{target}><Controller Name="P" ProcessorType="1756-L83E" MajorRev="35" MinorRev="11">'
            f"{inside}</Controller></RSLogix5000Content>")
        return plcmodel.load([folder])
    return load


def routine(content, kind="RLL"):
    return (f'<Programs><Program Name="M"><Routines><Routine Name="R" Type="{kind}">{content}'
            "</Routine></Routines></Program></Programs>")


def block(program, name):
    return next(b for b in program.blocks + program.types if b.name == name)


def test_reads_the_controller(a):
    (ctrl,) = a.controllers
    assert (ctrl.name, ctrl.model, ctrl.firmware) == ("Conveyor_Cell", "1756-L83ES", "35.11")
    assert ctrl.safety_signature == "1A2B3C4D - 12/04/2026, 03:20:11.482 PM"
    assert ctrl.attributes["SafetyTagMap"] == "Conv_Run=S_Conv_Run\nReset_PB=S_Reset"
    assert "c2VjcmV0LWE=" not in repr(a)  # the encrypted safety password
    assert [u.path for u in a.unmodelled] == ["Conveyor_Cell.L5X:Trends/Trend[Speed]"]


def test_reads_blocks_and_marks_safety(a):
    assert {(b.kind, b.container, b.name) for b in a.blocks if b.safety} == {
        ("Program", "", "SafetyProgram"), ("Routine", "SafetyProgram", "SafetyMain"),
        ("Task", "Tasks", "SafetyTask")}
    assert {(b.name, b.language) for b in a.blocks if b.container == "MainProgram"} == {
        ("Main", "RLL"), ("Scale", "ST"), ("Filter", "FBD"), ("Sequence", "SFC")}
    assert [t.name for t in a.tags if t.safety] == ["S_EStop_OK"]


def test_types_hide_the_bytes_that_bools_are_packed_in(a):
    belt = block(a, "UDT_Belt")
    assert belt.member_order == ["Jammed", "Speed", "Trips"]
    assert {t.name: t.data_type for t in belt.interface} == {
        "Jammed": "BOOL", "Speed": "REAL", "Trips": "DINT[4]"}


def test_constants_are_program_and_other_values_are_not(a):
    tags = {t.name: t for t in a.tags}
    assert (tags["Max_Speed"].initial, tags["Max_Speed"].value) == ("1.5", None)
    assert tags["Belt1"].initial is None
    assert tags["Belt1"].value == "Jammed = 0\nSpeed = 1.2\nTrips[0..3] = 0"
    assert tags["Jam_Eye"].address == "Local:1:I.Data.0"


def test_rungs_are_split_at_branches():
    assert rung_text("XIC(a)[XIC(b) ,[XIC(c) ,XIO(d) ]XIC(e) ]OTE(f);") == (
        "XIC(a)\n[ XIC(b)\n,\n  [ XIC(c)\n  , XIO(d)\n  ]\n  XIC(e)\n]\nOTE(f);")
    # Brackets and commas inside an instruction are its own.
    assert rung_text("CPT(x,(a[1]+b)*2)OTE(y[2].3);") == "CPT(x,(a[1]+b)*2) OTE(y[2].3);"
    assert rung_text("CONCAT(a,'it$'s ) [',b)NOP();") == "CONCAT(a,'it$'s ) [',b) NOP();"
    for broken in ("XIC(a", "[XIC(a)OTE(b);", "XIC(a)]OTE(b);", "XIC(a),OTE(b);"):
        assert rung_text(broken) == broken


def test_function_blocks_and_charts_read_as_logic(a):
    assert block(a, "Filter").body[0].text == (
        "LPF_01:LPF(In := Belt1.Speed, Initialize := BNOT__F(In := Conv_Run))\n"
        "Speed_Filtered := LPF_01.Out")
    assert block(a, "Sequence").body[0].text == (
        "Step Idle {InitialStep=true}\n"
        "Step Running\n"
        "  Action Action_000 {Qualifier=NonStored}\n"
        "    | Conv_Start := 1;\n"
        "Transition Go\n  Condition\n    | Belt1.Speed < 0.1\n"
        "Link Go -> Running\nLink Idle -> Go")


def test_feedback_and_shared_functions(load):
    program = load(routine(
        '<FBDContent><Sheet Number="1"><IRef ID="0" Operand="a"/><Function Type="ADD__F" ID="1"/>'
        '<ORef ID="2" Operand="x"/><ORef ID="3" Operand="y"/>'
        '<Block Type="LPF" ID="4" Operand="L1"/>'
        '<Wire FromID="0" ToID="1" ToParam="SourceA"/><Wire FromID="4" FromParam="Out" ToID="1" ToParam="SourceB"/>'
        '<Wire FromID="1" FromParam="Dest" ToID="2"/><Wire FromID="1" FromParam="Dest" ToID="3"/>'
        '<FeedbackWire FromID="1" FromParam="Dest" ToID="4" ToParam="In"/></Sheet></FBDContent>', "FBD"))
    text = block(program, "R").body[0].text
    assert "FEEDBACK(" in text and "x := w1" in text and "y := w1" in text


def test_a_sheet_it_cannot_read_is_kept_as_xml(load):
    program = load(routine('<FBDContent><Sheet Number="1"><Mystery ID="0" X="4" Depth="2"/></Sheet></FBDContent>', "FBD"))
    assert '<Mystery Depth="2" ID="0"/>' in block(program, "R").body[0].text


def test_same_program_exported_again_is_equal():
    changes = diff(plcmodel.load([L5X / "sample-a"]), plcmodel.load([L5X / "sample-a-noise"]))
    assert changes.changes == []


def test_golden_markdown():
    changes = diff(plcmodel.load([L5X / "sample-a"]), plcmodel.load([L5X / "sample-b"]))
    assert render(changes) == (GOLDEN / "l5x-a-b.md").read_text(encoding="utf-8")


def test_real_export_pair_shows_exactly_the_edit():
    usb = FIXTURES / "public" / "logixlibraries-usb"
    changes = diff(plcmodel.load([usb / "old"]), plcmodel.load([usb / "new"])).changes
    where = "Add-On Instructions/LxUSBObject/"
    assert [(c.kind, c.path, c.field) for c in changes] == [
        ("added", where + "Input.Cfg_MsgInterval", None),
        ("changed", where + "Local.PG", "ExternalAccess"),
        ("removed", where + "Local.i", None),
        ("changed", where + "Logic/network 1", "network")]


def test_only_running_values_changed(load):
    def tag(acc):
        return load(f'<Tags><Tag Name="T" DataType="DINT"><Data Format="L5K">{acc}</Data></Tag></Tags>', str(acc))
    text = render(diff(tag(1), tag(2)))
    assert "No PLC program changes, only tag values." in text
    assert "`T` value: `1` → `2`" in text


def test_a_message_is_configuration_not_a_running_value(load):
    program = load('<Tags><Tag Name="Msg" DataType="MESSAGE"><Data Format="L5K">[1,2]</Data>'
                   '<Data Format="Message"><MessageParameters MessageType="CIP Data Table Read"/></Data></Tag></Tags>')
    (tag,) = program.tags
    assert tag.value is None and "CIP Data Table Read" in tag.attributes["configuration"]


def test_forces_are_shown(load):
    program = load('<Tags><Tag Name="T" DataType="DINT"><Data Format="Decorated">'
                   '<DataValue DataType="DINT" Value="3" ForceValue="7"/></Data></Tag></Tags>')
    assert program.tags[0].attributes["forced"] == "7"
    program = load('<Modules><Module Name="DI"><Communications><InputTag><Data Format="Decorated"><Structure>'
                   '<DataValueMember Name="In0" Value="0" ForceValue="1"/><DataValueMember Name="In1" Value="1"/>'
                   "</Structure></Data></InputTag></Communications></Module></Modules>", "io")
    text = block(program, "DI").body[0].text
    assert "<Forced>In0 = 1</Forced>" in text and "In1" not in text


def test_pending_online_edits_are_labelled(load):
    program = load(routine(
        '<STContent OnlineEditType="Original"><Line Number="0">a := 1;</Line></STContent>'
        '<STContent OnlineEditType="PendingEdits"><Line Number="0">a := 2;</Line></STContent>', "ST"))
    assert [(n.title, n.text) for n in block(program, "R").body] == [
        ("", "a := 1;"), ("online edit: PendingEdits", "a := 2;")]
    program = load(routine('<RLLContent><Rung Number="0" Type="IR"><Text>NOP();</Text></Rung></RLLContent>'))
    assert block(program, "R").body[0].title == "online edit, rung type IR"


def test_protected_aoi_changes_with_its_edit_date_not_its_encryption(load):
    def aoi(date, code):
        return load(f'<AddOnInstructionDefinitions><EncodedData EncodedType="AddOnInstructionDefinition" Name="X" '
                    f'EditedDate="{date}">{code}<Parameters/></EncodedData></AddOnInstructionDefinitions>', date + code)
    assert diff(aoi("1", "abc"), aoi("1", "xyz")).changes == []
    (change,) = diff(aoi("1", "abc"), aoi("2", "xyz")).changes
    assert change.path == "Add-On Instructions/X/network 1"


def component(target, size):
    """An export of one AOI, with a copy of the type it uses."""
    return (f'<DataTypes Use="Context"><DataType Name="U"><Members><Member Name="m" DataType="{size}"/></Members>'
            f'</DataType></DataTypes><AddOnInstructionDefinitions Use="Context"><AddOnInstructionDefinition '
            f'Use="Target" Name="{target}"/></AddOnInstructionDefinitions>')


def test_copies_of_a_type_in_component_exports_fold_into_one_change(tmp_path):
    def project(size):
        folder = tmp_path / size
        folder.mkdir()
        for name in ("A", "B", "C"):
            (folder / f"{name}.L5X").write_text(
                f'{HEAD}TargetName="{name}" TargetType="AddOnInstructionDefinition"><Controller Use="Context" '
                f'Name="P">{component(name, size)}</Controller></RSLogix5000Content>')
        return plcmodel.load([folder])
    old, new = project("INT"), project("DINT")
    assert old.controllers == []
    assert {b.container for b in old.blocks} == {"Add-On Instructions"}
    (change,) = diff(old, new).changes
    assert (change.path, change.before, change.after, change.repeats) == ("copies in A/U/m", "INT", "DINT", 2)


def test_added_items_show_their_settings(load):
    old = load("", "none")
    new = load('<Tasks><Task Name="Fast" Type="PERIODIC" Rate="10" Priority="1" Watchdog="500"/></Tasks>'
               '<Tags><Tag Name="Msg" DataType="MESSAGE"><Description>Read the scale</Description>'
               '<Data Format="Message"><MessageParameters ConnectionPath="Scale"/></Data></Tag>'
               '<Tag Name="T" DataType="DINT"><Data Format="Decorated"><DataValue Value="3" ForceValue="7"/>'
               '</Data></Tag></Tags>', "some")
    text = render(diff(old, new))
    for shown in ("Rate: 10", "Watchdog: 500", 'ConnectionPath="Scale"', "Read the scale", "forced=7"):
        assert shown in text


def test_force_data_without_a_readable_copy_is_shown(load):
    def forced(force):
        return load(f'<Tags><Tag Name="T" DataType="DINT"><ForceData Format="L5K">{force}</ForceData>'
                    '<Data Format="Decorated"><DataValue Value="3"/></Data></Tag></Tags>', force).tags[0].attributes
    assert forced("[0,0]") == {} and forced("[0,7]") == {"forced": "[0,7]"}


def test_module_configuration_comments_are_kept(load):
    program = load('<Modules><Module Name="AI"><Communications><ConfigTag><Comments><Comment Operand=".CH0">Tank 1'
                   '</Comment></Comments><Data Format="L5K">[1]</Data></ConfigTag></Communications></Module></Modules>')
    text = block(program, "AI").body[0].text
    assert "Tank 1" in text and "value: [1]" in text
