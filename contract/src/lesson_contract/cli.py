"""`lesson-contract` command line: schema | check | fmt."""

from __future__ import annotations

import argparse
import datetime as dt
import sys
from collections.abc import Sequence
from pathlib import Path

from lesson_contract import fs
from lesson_contract.check import run_check
from lesson_contract.fmt import run_fmt
from lesson_contract.issues import errors
from lesson_contract.schema_gen import build_schemas


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="lesson-contract", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)

    schema = sub.add_parser("schema", help="write the JSON Schemas generated from the models")
    schema.add_argument("--out", type=Path, required=True)

    check = sub.add_parser("check", help="validate lessons, catalog and schema freshness")
    check.add_argument("--lessons", type=Path, required=True)
    check.add_argument("--schema", type=Path, required=True)
    check.add_argument("--today", type=dt.date.fromisoformat, default=None, help="YYYY-MM-DD")

    fmt = sub.add_parser("fmt", help="rewrite valid lesson/catalog files into canonical form")
    fmt.add_argument("directory", type=Path)

    args = parser.parse_args(argv)
    if args.command == "schema":
        for name, text in build_schemas().items():
            fs.write_text(args.out / name, text)
            print(f"wrote {args.out / name}")
        return 0
    if args.command == "check":
        found = run_check(args.lessons, args.schema, args.today or dt.date.today())
        for issue in found:
            print(issue.render(), file=sys.stderr)
        failed = len(errors(found))
        if failed:
            print(f"{failed} error(s), {len(found) - failed} warning(s)", file=sys.stderr)
            return 1
        suffix = f" ({len(found)} warning(s))" if found else ""
        print(f"lesson contract: all checks passed{suffix}")
        return 0

    result = run_fmt(args.directory, dt.date.today())
    for path in result.rewritten:
        print(f"formatted {path}")
    for issue in result.issues:
        print(issue.render(), file=sys.stderr)
    return 1 if result.issues else 0


if __name__ == "__main__":
    raise SystemExit(main())
