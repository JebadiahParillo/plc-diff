"""ADR 0002: plcmodel never imports plcdiff."""
import subprocess
import sys


def test_plcmodel_loads_without_plcdiff():
    code = (
        "import sys, plcmodel, plcmodel.adapters.plcopen\n"
        "bad = [m for m in sys.modules if m == 'plcdiff' or m.startswith('plcdiff.')]\n"
        "assert not bad, bad\n"
    )
    subprocess.run([sys.executable, "-c", code], check=True)
