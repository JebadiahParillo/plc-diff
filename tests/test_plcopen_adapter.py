import json

import plcmodel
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
