"""tia-export end to end: the real exe against a stand-in for TIA Openness,
its output read by plc-diff. Needs the .NET SDK; off Windows also mono.

The stand-in proves tia-export's own logic, not TIA's behaviour.
"""
import os
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

import plcmodel

ROOT = Path(__file__).resolve().parents[2]
AGENT = ROOT / "agent"
SAMPLES = ROOT / "tests" / "fixtures" / "tia"
CPU = "OrderNumber:6ES7 515-2FM02-0AB0/V3.1"


@pytest.fixture(scope="session")
def built():
    for project in ("tia-export", "fake-openness"):
        subprocess.run(["dotnet", "build", "-c", "Release", "-v", "q", "--nologo", str(AGENT / project)], check=True)
    return (AGENT / "tia-export/bin/Release/net48/tia-export.exe",
            AGENT / "fake-openness/bin/Release/net48/Siemens.Engineering.dll")


@pytest.fixture
def run(built, tmp_path):
    exe, fake = built
    temp = tmp_path / "temp"
    temp.mkdir()

    def go(*args, env=None):
        mono = [] if sys.platform == "win32" else ["mono"]
        done = subprocess.run(
            [*mono, str(exe), *map(str, args), "--openness", str(fake)], capture_output=True, encoding="utf-8",
            env={**os.environ, "TMP": str(temp), "TEMP": str(temp), "TMPDIR": str(temp), **(env or {})})
        assert list(temp.iterdir()) == [], "the temporary copy was left behind"
        return done
    return go


def make_project(folder, sample="sample-a", objects="", version=20, extra="", attributes=""):
    """A project folder the stand-in can open, holding one of the TIA samples."""
    shutil.copytree(SAMPLES / sample, folder / "src")
    (folder / "System").mkdir()
    project = folder / f"Line.ap{version}"
    project.write_text(
        f'<Project {attributes}><Device name="Station"><Item name="Rack">'
        f'<Item name="PLC_1" type="{CPU}" plc="PLC_1">{objects}</Item></Item></Device>{extra}</Project>',
        encoding="utf-8")
    return project


def archive(project, name=None):
    """The same project as a .zap."""
    zap = project.parent.parent / f"{name or project.parent.name}.zap{project.suffix[3:]}"
    with zipfile.ZipFile(zap, "w") as z:
        z.writestr("Line/System/", "")
        for f in project.parent.rglob("*"):
            if f.is_file():
                z.write(f, Path("Line", f.relative_to(project.parent)))
    return zap


def tree(folder):
    return {p.relative_to(folder).as_posix(): p.read_bytes() for p in Path(folder).rglob("*") if p.is_file()}


def report(folder):
    return ElementTree.parse(folder / "tia-export.xml").getroot()


def plc_diff(old, new):
    return subprocess.run([sys.executable, "-m", "plcdiff", "diff", str(old), str(new)],
                          capture_output=True, encoding="utf-8", cwd=ROOT / "src")


def test_archive_gives_the_same_program_as_a_hand_export(run, tmp_path):
    zap = archive(make_project(tmp_path / "v1"))
    before = zap.read_bytes()
    done = run(zap, tmp_path / "out")
    assert done.returncode == 0, done.stderr
    assert "7 files from 1 PLC(s)" in done.stdout
    assert zap.read_bytes() == before
    ours, by_hand = plcmodel.load([tmp_path / "out"]), plcmodel.load([SAMPLES / "sample-a"])
    assert ours.blocks == by_hand.blocks and ours.types == by_hand.types and ours.tags == by_hand.tags
    assert ours.skipped == [] and ours.unmodelled == []
    cpu, = ours.controllers
    assert (cpu.name, cpu.model, cpu.firmware) == ("PLC_1", "6ES7 515-2FM02-0AB0", "V3.1")


def test_two_archives_diff_like_the_golden_file(run, tmp_path):
    for side in "ab":
        assert run(archive(make_project(tmp_path / side, f"sample-{side}")), tmp_path / f"out-{side}").returncode == 0
    done = plc_diff(tmp_path / "out-a", tmp_path / "out-b")
    assert done.returncode == 1
    assert done.stdout == (ROOT / "tests/golden/tia-a-b.md").read_text(encoding="utf-8")


def test_project_folder_is_copied_not_opened(run, tmp_path):
    project = make_project(tmp_path / "Line")
    before = tree(project.parent)
    done = run(project, tmp_path / "out")
    assert done.returncode == 0, done.stderr
    assert tree(project.parent) == before


def test_lone_project_file_is_refused(run, tmp_path):
    project = make_project(tmp_path / "Line")
    shutil.rmtree(project.parent / "System")
    done = run(project, tmp_path / "out")
    assert done.returncode == 2 and "only a pointer" in done.stderr


def test_exporting_again_changes_no_file(run, tmp_path):
    zap = archive(make_project(tmp_path / "v1"))
    run(zap, tmp_path / "out")
    first = {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in (tmp_path / "out/PLC_1").rglob("*.xml")}
    report_before = (tmp_path / "out/tia-export.xml").read_bytes()
    assert run(zap, tmp_path / "out").returncode == 0
    assert {p: (p.stat().st_mtime_ns, p.read_bytes()) for p in first} == first
    assert (tmp_path / "out/tia-export.xml").read_bytes() == report_before


def test_next_version_replaces_the_last_and_nothing_else(run, tmp_path):
    first = make_project(tmp_path / "v1")
    second = make_project(tmp_path / "v2")
    (second.parent / "src/PLC_1/Program blocks/Tools/FC_Average.xml").unlink()
    out = tmp_path / "out"
    run(archive(first), out)
    (out / "README.md").write_text("mine")
    (out / "PLC_1/notes.txt").write_text("mine")
    (out / "PLC_1/mine.xml").write_text("<a/>")
    (out / "other").mkdir()
    (out / "other/mine.xml").write_text("<a/>")
    assert run(archive(second), out).returncode == 0
    assert not (out / "PLC_1/Program blocks/Tools").exists()
    assert (out / "PLC_1/Program blocks/Main.xml").exists()
    assert (out / "README.md").exists() and (out / "PLC_1/notes.txt").exists()
    assert (out / "PLC_1/mine.xml").exists() and (out / "other/mine.xml").exists()


def test_a_folder_with_other_files_is_refused(run, tmp_path):
    out = tmp_path / "out"
    out.mkdir()
    (out / "thesis.docx").write_text("x")
    done = run(archive(make_project(tmp_path / "v1")), out)
    assert done.returncode == 2 and "holds other files" in done.stderr
    assert [p.name for p in out.iterdir()] == ["thesis.docx"]


@pytest.mark.parametrize("objects, reason", [
    ('<Object name="FB_Conveyor" protected="refused" fingerprint="{0}"/>', "know-how protected"),
    ('<Object name="FB_Conveyor" protected="interface" fingerprint="{0}"/>', "know-how protected, so its logic may be"),
    ('<Object name="FB_Conveyor" consistent="false" modified="2026-01-0{0}T10:00:00"/>', "not compiled"),
    ('<Object name="FB_Conveyor" refused="true" fingerprint="{0}"/>', "TIA refused the export"),
])
def test_what_tia_will_not_export_is_reported_and_its_changes_show(run, tmp_path, objects, reason):
    for side in "12":
        done = run(archive(make_project(tmp_path / f"v{side}", objects=objects.format(side))), tmp_path / f"out{side}")
        assert done.returncode == 1, done.stderr
        problem, = report(tmp_path / f"out{side}").iter("NotExported")
        assert problem.get("path") == "PLC_1/Program blocks/FB_Conveyor"
        assert problem.get("reason").startswith(reason)
    diff = plc_diff(tmp_path / "out1", tmp_path / "out2")
    assert diff.returncode == 1
    assert "PLC_1/Program blocks/FB_Conveyor" in diff.stdout and reason in diff.stdout


def test_compile_exports_the_rest(run, tmp_path):
    zap = archive(make_project(tmp_path / "v1", objects='<Object name="FB_Conveyor" consistent="false"/>'))
    assert "--compile" in run(zap, tmp_path / "out").stdout
    assert run(zap, tmp_path / "out", "--compile").returncode == 0
    assert (tmp_path / "out/PLC_1/Program blocks/FB_Conveyor.xml").exists()


def test_every_kind_of_place_a_program_can_be(run, tmp_path):
    project = make_project(tmp_path / "v1", extra=(
        '<Group name="Hall 1"><Group name="Cell"><Device name="S2"><Item name="PLC_2" plc="PLC_2"/></Device></Group></Group>'
        '<Ungrouped><Device name="S3"><Item name="PLC_3" plc="PLC_3"/></Device></Ungrouped>'
        '<Device name="Panel"><Item name="HMI_1" hmi="HMI_1"/></Device>'))
    source = project.parent / "src"
    block = source / "PLC_1/Program blocks/Tools/FC_Average.xml"
    for place in ("PLC_1/Software units/Unit_1/Program blocks", "PLC_1/Software units/Safety/Program blocks",
                  "PLC_1/Technology objects/Axes", "PLC_2/Program blocks",
                  "PLC_3/Program blocks"):
        (source / place).mkdir(parents=True)
        shutil.copy(block, source / place / "X.xml")
    done = run(archive(project), tmp_path / "out")
    assert done.returncode == 0, done.stderr
    assert "HMI_1: not a PLC" in done.stderr
    files = tree(tmp_path / "out")
    for place in ("PLC_1/Software units/Unit_1/Program blocks", "PLC_1/Software units/Safety/Program blocks",
                  "PLC_1/Technology objects/Axes", "PLC_2/Program blocks",
                  "PLC_3/Program blocks"):
        assert f"{place}/X.xml" in files


def test_names_windows_cannot_store(run, tmp_path):
    project = make_project(tmp_path / "v1")
    blocks = project.parent / "src/PLC_1/Program blocks"
    (blocks / "Tools/FC_Average.xml").rename(blocks / "Tools/Speed m%2Fs.xml")
    (blocks / "Tools").rename(blocks / "In%2FOut")
    done = run(archive(project), tmp_path / "out")
    assert done.returncode == 0, done.stderr
    names = [n for n in tree(tmp_path / "out") if "Speed" in n]
    assert len(names) == 1 and names[0].startswith("PLC_1/Program blocks/In_Out~") and "/Speed m_s~" in names[0]


def test_older_project_is_upgraded_as_a_copy(run, tmp_path):
    project = make_project(tmp_path / "v1", version=18)
    before = tree(project.parent)
    for source in (project, archive(project)):
        done = run(source, tmp_path / "out", "--tia-version", "20")
        assert done.returncode == 0, done.stderr
        assert "Upgrading a temporary copy from V18" in done.stderr
    assert tree(project.parent) == before


@pytest.mark.parametrize("objects, attributes, env, message", [
    ('<Object name="FB_Conveyor" crash="true"/>', "", {}, "TIA Portal has stopped."),
    ('<Object name="FB_Conveyor" broken="true"/>', "", {}, "not enough space"),
    ("", 'login="true"', {}, "--show-tia"),
    ("", "", {"FAKE_TIA": "no-access"}, "Siemens TIA Openness"),
])
def test_a_failed_run_leaves_the_last_export_alone(run, tmp_path, objects, attributes, env, message):
    out = tmp_path / "out"
    run(archive(make_project(tmp_path / "v1")), out)
    before = tree(out)
    done = run(archive(make_project(tmp_path / "v2", "sample-b", objects=objects, attributes=attributes)), out, env=env)
    assert done.returncode == 2 and message in done.stderr
    assert tree(out) == before


def test_wrong_arguments(run, tmp_path):
    (tmp_path / "a.txt").write_text("")
    assert "not a TIA project" in run(tmp_path / "a.txt", tmp_path / "out").stderr
    assert "no such file" in run(tmp_path / "gone.zap20", tmp_path / "out").stderr
    assert "output folder" in run(tmp_path / "gone.zap20").stderr
    assert "unknown option" in run("--fast", tmp_path / "a.zap20", tmp_path / "out").stderr


def test_a_file_of_someone_else_is_not_overwritten(run, tmp_path):
    first, second = make_project(tmp_path / "v1"), make_project(tmp_path / "v2")
    out = tmp_path / "out"
    run(archive(first), out)
    shutil.copy(SAMPLES / "sample-a/PLC_1/Program blocks/Main.xml", second.parent / "src/PLC_1/Program blocks/New.xml")
    (out / "PLC_1/Program blocks/New.xml").write_text("mine")
    before = tree(out)
    done = run(archive(second), out)
    assert done.returncode == 2 and "New.xml" in done.stderr
    assert tree(out) == before


def test_a_change_in_a_refused_tag_table_shows(run, tmp_path):
    for side in "12":
        odd = f'<Object name="IO" refused="true" modified="2026-01-0{side}T10:00:00"/>'
        assert run(archive(make_project(tmp_path / f"v{side}", objects=odd)), tmp_path / f"out{side}").returncode == 1
    assert "PLC_1/PLC tags/IO" in plc_diff(tmp_path / "out1", tmp_path / "out2").stdout


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows limits a path to 260 characters")
def test_path_too_long(run, tmp_path):
    first, second = make_project(tmp_path / "v1"), make_project(tmp_path / "v2")
    blocks = second.parent / "src/PLC_1/Program blocks"
    long = "B" * 40 + ".xml"
    shutil.copy(blocks / "Main.xml", blocks / long)
    out = tmp_path / ("o" * (265 - len(str(tmp_path / "x" / "PLC_1/Program blocks" / long)) + 1))
    assert run(archive(first), out).returncode == 0
    before = tree(out)
    done = run(archive(second), out)
    assert done.returncode == 2 and "too long" in done.stderr
    assert tree(out) == before


@pytest.mark.skipif(sys.platform != "win32", reason="only Windows has drives")
def test_project_at_the_root_of_a_drive(run, tmp_path):
    project = make_project(tmp_path / "Line")
    subprocess.run(["subst", "S:", str(project.parent)], check=True)
    try:
        done = run("S:\\Line.ap20", tmp_path / "out")
    finally:
        subprocess.run(["subst", "S:", "/D"], check=True)
    assert done.returncode == 0, done.stderr
