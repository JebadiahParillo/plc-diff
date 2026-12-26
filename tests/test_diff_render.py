import plcmodel
from plcdiff import diff, render
from plcmodel.model import Block, Network, Program, Tag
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


# --- the differ and renderer on models built by hand ---

def program(*networks, **block):
    body = [Network(i, title, "", text) for i, (title, text) in enumerate(networks, 1)]
    return Program(blocks=[Block(kind="FB", name="B", language="LAD", body=body, **block)])


def kinds(a, b):
    return [(c.kind, c.path) for c in diff(a, b).changes]


def test_an_edit_next_to_an_insert_stays_an_edit():
    a = program(("Run", "Run := Start AND Guard"), ("Stop", "Stop := EStop"))
    b = program(("Lamp", "Lamp := Fault"), ("Run", "Run := Start AND Guard AND Ready"), ("Stop", "Stop := EStop"))
    assert kinds(a, b) == [("added", "B/network 1"), ("changed", "B/network 2")]


def test_a_moved_network_is_one_change():
    a = program(("", "A := 1"), ("", "B := 2"), ("", "C := 3"))
    b = program(("", "B := 2"), ("", "C := 3"), ("", "A := 1"))
    assert kinds(a, b) == [("moved", "B/network 3")]
    assert "from 1 to 3" in render(diff(a, b))


def test_a_new_title_shows_in_the_comment():
    text = render(diff(program(("Old", "A := 1")), program(("New", "A := 1"))))
    assert "-Title: Old" in text and "+Title: New" in text


def test_a_moved_or_renamed_block_is_compared_not_replaced():
    a, b = program(("", "A := 1")), program(("", "A := 1"))
    b.blocks[0].container = "Tools"
    assert [(c.field, c.after) for c in diff(a, b).changes] == [("folder", "Tools")]
    b.blocks[0].container, b.blocks[0].name = "", "C"
    assert [(c.field, c.after) for c in diff(a, b).changes] == [("name", "C")]


def test_added_and_removed_safety_blocks_are_checked_first():
    changes = diff(Program(), program(("", "A := 1"), safety=True)).changes
    assert changes[0].flag == "safety"


def test_a_new_block_shows_its_contents():
    text = render(diff(Program(), program(("Run", "Run := Start"))))
    assert "+Run := Start" in text


def test_a_long_diff_drops_detail_before_changes():
    a = program(*[(f"N{i}", f"X{i} := A") for i in range(200)])
    b = program(*[(f"N{i}", f"X{i} := B") for i in range(200)])
    text = render(diff(a, b), max_chars=12_000)
    assert len(text) <= 12_000
    assert all(f"B/network {i}`" in text for i in range(1, 201))
    assert "job log" in text


def test_backticks_in_code_do_not_break_the_fence():
    text = render(diff(program(("", "A := 1")), program(("", "// ```\nA := 2"))))
    assert "````diff" in text


def test_a_declaration_edit_does_not_hide_other_members():
    def block(comment, kind):
        p = program(declaration=f"x : BOOL; // {comment}")
        p.blocks[0].interface = [Tag("local", "x", "BOOL"), Tag("local", "y", kind)]
        return p
    changes = diff(block("a", "INT"), block("b", "REAL")).changes
    assert [(c.path, c.field) for c in changes] == [("B", "declaration"), ("B/local.y", "data_type")]


def test_program_text_cannot_become_markdown():
    tag = Tag("", "S", "STRING", initial="'<details> @team ``x``'")
    text = render(diff(Program(), Program(source_version="<b>1</b>", tags=[tag])))
    assert "``` '<details> @team ``x``' ```" in text
    assert "(`<b>1</b>`)" in text


def test_a_copy_with_its_own_array_values_is_not_folded_away():
    def member(scope, name, origin=None, **attributes):
        return Tag(scope, name, "Array[0..3] of Int", from_type=origin, attributes=attributes)
    old = Program(types=[Block("UDT", "U", "", interface=[])], blocks=[Block("DB", "D", "DB", interface=[])])
    new = Program(types=[Block("UDT", "U", "", interface=[member("", "Limits")])],
                  blocks=[Block("DB", "D", "DB", interface=[
                      member("Static", "Belt.Limits", ("U", "Limits"), elements="[0] = 100\n[1] = 5")])])
    assert "[0] = 100" in render(diff(old, new))
