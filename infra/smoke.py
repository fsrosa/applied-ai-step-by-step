"""Infra preflight, status and smoke test (stdlib only). Run via `make infra-preflight|infra-status|infra-smoke`.

Exit codes: 0 ok (skips allowed), 1 a check failed, 2 configuration error (nothing checked or started).
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from dataclasses import asdict
from pathlib import Path

from tools.derivers import HOST_PORTS, CheckResult, Issue, Mode, parse_dotenv, plan_checks, summarize, validate_env
from tools.probes import REPO, LiveProbes, compose_ps, port_in_use, published_ports
from tools.runner import SystemClock, run


def load_env(path: Path) -> dict[str, str] | None:
    return parse_dotenv(path.read_text()) if path.is_file() else None


def port_issues(env_file: Path) -> list[Issue]:
    try:
        ours = published_ports(compose_ps(env_file))
    except (subprocess.CalledProcessError, FileNotFoundError) as err:
        return [Issue("error", "docker", f"docker compose is not usable ({err})", "start Docker Desktop")]
    return [
        Issue(
            "error",
            f"port {p}",
            "is already in use by another program",
            f"stop it, e.g. `lsof -nP -iTCP:{p} -sTCP:LISTEN`",
        )
        for p in HOST_PORTS
        if p not in ours and port_in_use(p)
    ]


def print_lines(lines: list[str]) -> None:
    for line in lines:
        print(line)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--preflight", action="store_true", help="validate .env and host ports only")
    parser.add_argument("--health-only", action="store_true", help="container + health endpoints, no API calls")
    parser.add_argument("--json", action="store_true", help="print results as JSON")
    parser.add_argument("--env-file", type=Path, default=REPO / ".env")
    args = parser.parse_args(argv)

    env = load_env(args.env_file)
    if env is None:
        print(f"ERROR   {args.env_file} not found. Fix: cp .env.example .env")
        return 2
    mode: Mode = "vps" if env.get("INFRA_ENV") == "vps" else "local"
    issues = validate_env(env, mode)
    if args.preflight:
        issues += port_issues(args.env_file)

    summary = summarize([], issues)
    if summary.exit_code == 2 or args.preflight:
        print_lines(summary.lines if summary.exit_code == 2 else [*summary.lines[:-1], f"preflight ok ({mode} mode)"])
        return summary.exit_code

    warnings = [i for i in issues if i.level == "warning"]
    results = [CheckResult("preflight.env", "pass", 0.0, f"{len(warnings)} warning(s)" if warnings else "ok")]
    plan = plan_checks(env, health_only=args.health_only)
    clock = SystemClock()
    report = None if args.json else lambda r: print_lines(summarize([r]).lines[:1])
    if report:
        print_lines(summary.lines[: len(issues)])
        report(results[0])
    results += run(plan, LiveProbes(env, args.env_file, clock), clock, report)

    summary = summarize(results, issues)
    if args.json:
        print(json.dumps({"exit_code": summary.exit_code, "results": [asdict(r) for r in results]}, indent=2))
    else:
        tail = summary.lines[len(issues) + len(results) :]
        print_lines(tail)
    return summary.exit_code


if __name__ == "__main__":
    sys.exit(main())
