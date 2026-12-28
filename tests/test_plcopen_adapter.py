import json
import shutil

import plcmodel
from plcdiff import diff, render
from plcmodel.model import to_dict
from conftest import GOLDEN


def test_sample_matches_snapshot(plcopen):
    program = plcmodel.load([plcopen / "sample-a"])
    expected = json.loads((GOLDEN / "plcopen-sample-a.model.json").read_text())
    assert to_dict(program) == expected


def test_reexport_noise_loads_to_an_equal_model(plcopen):
    # Same program re-exported: new timestamps, POUs, variables and
    # attributes in another order.
    a = plcmodel.load([plcopen / "sample-a"])
    noise = plcmodel.load([plcopen / "sample-a-noise"])
    assert a == noise


def test_files_that_are_not_exports_are_skipped(tmp_path, plcopen):
    (tmp_path / "notes.txt").write_text("not a PLC export")
    (tmp_path / "other.xml").write_text("<html/>")
    program = plcmodel.load([tmp_path])
    assert program.blocks == []
    assert program.skipped == ["notes.txt", "other.xml"]


def test_entity_expansion_is_refused(tmp_path):
    bomb = (
        '<?xml version="1.0"?><!DOCTYPE x [<!ENTITY a "aaaa">]>'
        '<project xmlns="http://www.plcopen.org/xml/tc6_0201">&a;</project>'
    )
    (tmp_path / "bomb.xml").write_text(bomb)
    try:
        plcmodel.load([tmp_path])
    except plcmodel.LoadError as e:
        assert "bomb.xml" in str(e)
    else:
        raise AssertionError("entity expansion was not refused")


# --- CODESYS: tc6_0200, vendor data, ladder, methods, global lists ---

def codesys(plcopen, name):
    return plcmodel.load([plcopen / f"codesys-{name}"])


def test_codesys_units_and_languages(plcopen):
    program = codesys(plcopen, "a")
    assert [(b.container, b.kind, b.name, b.language) for b in program.blocks] == [
        ("", "FB", "FB_Pump", "LD"),
        ("FB_Pump", "Action", "ACT_Reset", "ST"),
        ("FB_Pump", "Method", "IsReady", "ST")]
    assert program.blocks[2].attributes["return type"] == "BOOL"
    assert [(t.scope, t.name) for t in program.tags] == [("GVL_IO", "rMax"), ("GVL_IO", "xLevelLow")]
    speeds = next(t for t in program.blocks[0].interface if t.name == "aSpeeds")
    assert speeds.data_type == "ARRAY[1..3] OF REAL"


def test_codesys_ladder_reads_as_logic(plcopen):
    first, second = codesys(plcopen, "a").blocks[0].body
    assert (first.title, first.comment) == ("Pump on", "Seal-in")
    assert first.text == "xPump := (xStart OR xPump) AND NOT xStop"
    assert second.text == "tonRun:TON(IN := xPump, PT := T#5S, ET => tElapsed)\nxProven := tonRun.Q"


def test_codesys_reexport_has_no_changes(plcopen):
    # Other localIds, object GUIDs and dates.
    assert codesys(plcopen, "a") == codesys(plcopen, "a-noise")


def test_codesys_pair_renders_to_golden_markdown(plcopen):
    changes = diff(codesys(plcopen, "a"), codesys(plcopen, "b"))
    assert render(changes) == (GOLDEN / "codesys-a-b.md").read_text()


def test_fbd_gates_blocks_and_jumps(tmp_path):
    def variable(kind, nid, text, source=""):
        wire = f'<connectionPointIn><connection refLocalId="{source}"/></connectionPointIn>' if source else ""
        return f'<{kind} localId="{nid}"><position x="0" y="{nid}"/>{wire}<expression>{text}</expression></{kind}>'
    body = (variable("inVariable", 1, "a") + variable("inVariable", 2, "b")
            + '<block localId="3" typeName="AND"><position x="0" y="3"/><inputVariables>'
              '<variable formalParameter="IN1"><connectionPointIn><connection refLocalId="1"/></connectionPointIn></variable>'
              '<variable formalParameter="IN2" negated="true"><connectionPointIn><connection refLocalId="2"/></connectionPointIn></variable>'
              '</inputVariables><inOutVariables/><outputVariables><variable formalParameter="OUT"/></outputVariables></block>'
            + variable("outVariable", 4, "c", 3)
            + '<jump localId="5" label="END"><position x="0" y="5"/><connectionPointIn><connection refLocalId="3"/></connectionPointIn></jump>'
              '<label localId="6" label="END"><position x="0" y="6"/></label>')
    (tmp_path / "x.xml").write_text(
        '<project xmlns="http://www.plcopen.org/xml/tc6_0201"><types><pous><pou name="P" pouType="program">'
        f'<body><FBD>{body}</FBD></body></pou></pous></types></project>')
    text = plcmodel.load([tmp_path]).blocks[0].body[0].text
    assert text == "w1 := a AND NOT b\nc := w1\nJUMP END(in := w1)\nEND:"


def test_sfc_charts_are_kept_without_positions(tmp_path):
    chart = ('<project xmlns="http://www.plcopen.org/xml/tc6_0201"><types><pous><pou name="P" pouType="program">'
             '<body><SFC><step localId="{id}" name="Fill" initialStep="true"><position x="{x}" y="0"/></step>'
             '</SFC></body></pou></pous></types></project>')
    (tmp_path / "a.xml").write_text(chart.format(id=3, x=10))
    (tmp_path / "b.xml").write_text(chart.format(id=8, x=99))
    a, b = (plcmodel.load([tmp_path / f]).blocks[0] for f in ("a.xml", "b.xml"))
    assert a.body == b.body and 'name="Fill"' in a.body[0].text


# --- loading folders ---

def test_two_projects_with_the_same_names_are_both_kept(tmp_path, plcopen):
    for machine in ("line1", "line2"):
        (tmp_path / machine).mkdir()
        (tmp_path / machine / "project.xml").write_text((plcopen / "sample-a" / "project.xml").read_text())
    program = plcmodel.load([tmp_path])
    assert len({b.key for b in program.blocks}) == 4
    assert {b.container for b in program.blocks} == {"line1/project.xml", "line2/project.xml"}


def test_a_broken_export_is_reported_not_skipped(tmp_path):
    (tmp_path / "project.xml").write_text("<project><<<<<<< HEAD")
    program = plcmodel.load([tmp_path])
    assert program.skipped == []
    assert "not valid XML" in program.unmodelled[0].text


def fbd(tmp_path, body, name="x"):
    folder = tmp_path / name
    folder.mkdir()
    (folder / "x.xml").write_text(
        '<project xmlns="http://www.plcopen.org/xml/tc6_0201"><types><pous><pou name="P" pouType="program">'
        f'{body}</pou></pous></types></project>')
    return plcmodel.load([folder]).blocks[0].body


def test_moving_a_jump_target_past_logic_is_a_change(tmp_path):
    def network(label_y):
        (net,) = fbd(tmp_path, (
            '<body><FBD><inVariable localId="1"><position x="0" y="0"/><expression>a</expression></inVariable>'
            '<jump localId="2" label="END"><position x="9" y="5"/><connectionPointIn><connection refLocalId="1"/>'
            '</connectionPointIn></jump><outVariable localId="3"><position x="9" y="10"/><connectionPointIn>'
            '<connection refLocalId="1"/></connectionPointIn><expression>c</expression></outVariable>'
            f'<label localId="4" label="END"><position x="0" y="{label_y}"/></label></FBD></body>'), str(label_y))
        return net.text
    assert network(20) == "JUMP END(in := a)\nc := a\nEND:"
    assert network(7) == "JUMP END(in := a)\nEND:\nc := a"


def test_every_worksheet_of_a_pou_is_read(tmp_path):
    body = fbd(tmp_path, '<body WorksheetName="One"><ST>a := 1;</ST></body><body><ST>b := 1;</ST></body>')
    assert [(n.index, n.title, n.text) for n in body] == [(1, "One", "a := 1;"), (2, "", "b := 1;")]


def test_a_second_machine_does_not_hide_an_edit_in_the_first(tmp_path, plcopen):
    sides = tmp_path / "old", tmp_path / "new"
    for side, sample in zip(sides, ("sample-a", "sample-b")):
        shutil.copytree(plcopen / sample, side / "line1")
    shutil.copytree(plcopen / "sample-a", sides[1] / "line2")
    changes = diff(*plcmodel.load_pair([sides[0]], [sides[1]])).changes
    assert any(c.kind == "changed" and c.path.startswith("line1/project.xml/Conveyor/") for c in changes)
    assert not any(c.kind == "removed" and c.path.startswith("Conveyor") for c in changes)


def test_big_or_oddly_encoded_files_next_to_an_export_do_not_stop_it(tmp_path, monkeypatch):
    monkeypatch.setattr(plcmodel, "MAX_FILE_BYTES", 100)
    (tmp_path / "Line.zap20").write_bytes(b"x" * 101)
    (tmp_path / "x.xml").write_bytes(b'<?xml version="1.0" encoding="gb2312"?><a/>')
    program = plcmodel.load([tmp_path])
    assert program.skipped == ["Line.zap20"] and [u.path for u in program.unmodelled] == ["x.xml"]
