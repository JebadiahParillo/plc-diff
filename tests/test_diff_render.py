import plcmodel
from plcdiff import diff, render
from conftest import GOLDEN


def test_noise_gives_no_changes(plcopen):
    a = plcmodel.load([plcopen / "sample-a"])
    noise = plcmodel.load([plcopen / "sample-a-noise"])
    assert diff(a, noise).changes == []


def test_sample_pair_renders_to_golden_markdown(plcopen):
    a = plcmodel.load([plcopen / "sample-a"])
    b = plcmodel.load([plcopen / "sample-b"])
    changes = diff(a, b)
    assert len(changes.changes) == 5
    assert render(changes) == (GOLDEN / "plcopen-a-b.md").read_text()


def test_unmodelled_changes_are_listed_first(plcopen):
    a = plcmodel.load([plcopen / "sample-a"])
    b = plcmodel.load([plcopen / "sample-b"])
    first = diff(a, b).ordered()[0]
    assert first.flag == "unmodelled"


def test_long_output_is_capped(plcopen):
    a = plcmodel.load([plcopen / "sample-a"])
    b = plcmodel.load([plcopen / "sample-b"])
    text = render(diff(a, b), max_chars=300)
    assert len(text) <= 300
    assert "truncated" in text
