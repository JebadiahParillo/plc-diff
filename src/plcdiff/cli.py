"""plc-diff command line: `diff` for people, `ci` for pipelines."""
import argparse
import sys

import plcmodel
from plcdiff.diff import diff
from plcdiff.render import render


def _diff(args) -> int:
    old = plcmodel.load([args.old])
    new = plcmodel.load([args.new])
    changes = diff(old, new)
    sys.stdout.write(render(changes))
    return 1 if changes.changes else 0


def _ci(args) -> int:
    from plcdiff.ci import run_from_env

    return run_from_env(args.base, args.head, args.paths, dry_run=args.dry_run)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="plc-diff", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    d = sub.add_parser("diff", help="compare two exports (files or folders)")
    d.add_argument("old")
    d.add_argument("new")
    d.set_defaults(run=_diff)
    c = sub.add_parser("ci", help="comment the diff of changed exports on this PR")
    c.add_argument("--base", help="base commit (default: from the CI job)")
    c.add_argument("--head", help="head commit (default: from the CI job)")
    c.add_argument("--paths", nargs="*", default=["."], help="folders holding exports")
    c.add_argument("--dry-run", action="store_true", help="print only, post nothing")
    c.set_defaults(run=_ci)
    args = parser.parse_args(argv)
    # Program text holds any character; a Windows console or a bare container may not.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="backslashreplace")
    try:
        return args.run(args)
    except plcmodel.LoadError as e:
        print(f"plc-diff: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
