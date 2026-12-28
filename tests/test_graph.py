"""Ladder and FBD drawings to text, whatever format they came from."""
import pytest

from plcmodel.adapters.graph import Node, Src, Unsupported, to_text


def rung(*nodes):
    return to_text([Node("rail", "rail"), *nodes])


def contact(nid, text, *sources, **kw):
    return Node(nid, "contact", text, pins={"in": [Src(s) for s in sources]}, **kw)


def coil(nid, text, *sources, **kw):
    return Node(nid, "assign", text, pins={"in": [Src(s) for s in sources]}, **kw)


def test_parallel_and_series_contacts():
    text = rung(contact("1", "Start", "rail"), contact("2", "Run", "rail"),
                contact("3", "NOT Stop", "1", "2"), coil("4", "Run", "3"))
    assert text == "Run := (Start OR Run) AND NOT Stop"


def test_a_branch_shared_by_two_coils_is_named_once():
    text = rung(contact("1", "A", "rail"), contact("2", "B", "1"),
                coil("4", "X", "2"), contact("3", "C", "2"), coil("5", "Y", "3"))
    assert text == "w1 := A AND B\nX := w1\nY := w1 AND C"


def test_branch_order_can_come_from_the_wires():
    nodes = [Node("rail", "rail"), coil("2", "Y", "rail"), coil("1", "X", "rail")]
    assert to_text(nodes, {"rail": ["1", "2"]}) == "X := TRUE\nY := TRUE"


def test_edge_contacts_are_never_written_twice():
    text = rung(contact("1", "P(A)", "rail", stateful=True), coil("2", "X", "1"), coil("3", "Y", "1"))
    assert text.count("P(A)") == 1


def test_a_coil_passes_its_input_on():
    text = rung(contact("1", "A", "rail"), coil("2", "X", "1"), contact("3", "B", "2"), coil("4", "Y", "3"))
    assert text == "X := A\nY := A AND B"


def test_many_shared_branches_stay_short():
    # Each step reads the one before twice; written out in full this doubles
    # forty times over.
    nodes, last = [], "rail"
    for i in range(40):
        nodes += [contact(f"a{i}", f"A{i}", last), contact(f"b{i}", f"B{i}", last),
                  Node(f"o{i}", "gate", "OR", pins={"in1": [Src(f"a{i}")], "in2": [Src(f"b{i}")]})]
        last = f"o{i}"
    assert len(rung(*nodes, coil("z", "Z", last))) < 5000


def test_two_boxes_of_one_kind_are_told_apart():
    def box(nid, src):
        return Node(nid, "box", "Move", pins={"en": [Src(src, "eno" if src != "rail" else "")]})
    text = rung(box("1", "rail"), box("2", "1"), box("3", "2"))
    assert text == "Move()\nMove#2(en := Move.eno)\nMove(en := Move#2.eno)"


def test_unconnected_parts_are_still_written():
    text = rung(contact("1", "A", "rail"), Node("2", "operand", "Spare"))
    assert text == "(not connected) := A\n(not connected) Spare"


@pytest.mark.parametrize("nodes", [
    [contact("1", "A", "2"), contact("2", "B", "1")],  # a loop
    [contact("1", "A", "9")],  # a wire from nowhere
    [contact("1", "A", "rail"), contact("1", "B", "rail")],  # one id twice
])
def test_drawings_that_make_no_sense_are_refused(nodes):
    with pytest.raises(Unsupported):
        rung(*nodes)


def test_without_a_rail_the_wires_give_the_order_not_the_parts():
    def text(parts, branch):
        nodes = [Node("a", "operand", "#a"), Node("b", "operand", "#b"),
                 Node("g", "gate", "AND", pins={"in1": [Src("a")], "in2": [Src("b")]}),
                 *(Node(p, "box", p, pins={"en": [Src("g", "out")]}) for p in parts)]
        return to_text(nodes, {"g": branch, "a": ["g"], "b": ["g"]})
    assert text(["m1", "m2"], ["m1", "m2"]) == text(["m2", "m1"], ["m1", "m2"])
    assert text(["m1", "m2"], ["m1", "m2"]) != text(["m1", "m2"], ["m2", "m1"])
