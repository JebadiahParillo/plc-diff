import subprocess
import sys

from conftest import GOLDEN, ROOT


def run(*args):
    return subprocess.run(
        [sys.executable, "-m", "plcdiff", *map(str, args)],
        capture_output=True, text=True, cwd=ROOT,
    )


def test_diff_prints_golden_markdown_and_exits_1(plcopen):
    result = run("diff", plcopen / "sample-a", plcopen / "sample-b")
    assert result.stdout == (GOLDEN / "plcopen-a-b.md").read_text()
    assert result.returncode == 1


def test_no_changes_exits_0(plcopen):
    result = run("diff", plcopen / "sample-a", plcopen / "sample-a-noise")
    assert result.returncode == 0
    assert "No PLC program changes" in result.stdout


def test_missing_path_exits_2(tmp_path):
    result = run("diff", tmp_path / "nope", tmp_path / "nope2")
    assert result.returncode == 2
    assert "nope" in result.stderr
