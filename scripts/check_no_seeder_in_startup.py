#!/usr/bin/env python3
"""Fail if the destructive seeder can run on start-up (guards task P0-01).

`backend/app/seed.py` calls `Base.metadata.drop_all()`. It used to be in render.yaml's
`startCommand`, which meant every restart could destroy the database — and on a free
tier that sleeps, "every restart" is several times a day.

This parses the YAML rather than grepping it, because the legitimate case looks almost
identical to the dangerous one: a compose service that runs the seeder is fine when it
sits behind a `profiles:` key, since a profiled service only runs when asked for by
name. A grep cannot tell those apart.

    python scripts/check_no_seeder_in_startup.py

Exits non-zero with an explanation. Wired into pre-commit and CI.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover
    print("PyYAML is needed: pip install pyyaml", file=sys.stderr)
    raise SystemExit(2) from None

ROOT = Path(__file__).resolve().parent.parent
SEEDER = "app.seed"
# Keys that cause something to run when a service starts.
STARTUP_KEYS = ("startCommand", "command", "entrypoint", "preDeployCommand", "buildCommand")


def _text(value) -> str:
    """Commands appear as a string or as a list of argv parts."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return " ".join(str(v) for v in value)
    return ""


# Startup commands may hand off to a shell script -- the backend runs `sh db/deploy.sh`
# -- and a script is opaque to a YAML parse. Without following them this guard would
# report OK while `deploy.sh` dropped every table on every deploy, which is the exact
# failure P0-01 exists to prevent. Paths resolve against backend/ first, because that is
# the working directory inside the image (/app), then against the repo root.
_SCRIPT = re.compile(r"[\w./-]+\.sh")
_SEARCH_BASES = (ROOT / "backend", ROOT)


def _scripts_in(command: str) -> list[Path]:
    out = []
    for token in _SCRIPT.findall(command):
        for base in _SEARCH_BASES:
            candidate = base / token
            if candidate.is_file():
                out.append(candidate)
                break
    return out


def _runs_seeder(command: str, _seen: frozenset[Path] = frozenset()) -> bool:
    """True if this command runs the seeder, directly or via a script it calls."""
    if SEEDER in command:
        return True
    for script in _scripts_in(command):
        if script in _seen:  # a script that sources itself must not loop forever
            continue
        try:
            body = script.read_text(encoding="utf-8")
        except OSError:
            continue
        if _runs_seeder(body, _seen | {script}):
            return True
    return False


def check_render(path: Path) -> list[str]:
    """Render has no notion of an opt-in service, so any mention is a failure."""
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    problems = []
    for service in data.get("services") or []:
        name = service.get("name", "?")
        for key in STARTUP_KEYS:
            if _runs_seeder(_text(service.get(key))):
                problems.append(
                    f"{path.name}: service {name!r} runs the seeder in {key}. "
                    f"It drops every table, so a restart would destroy the database."
                )
    return problems


def check_compose(path: Path) -> list[str]:
    """Compose services may run the seeder only when gated behind `profiles:`."""
    if not path.exists():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    problems = []
    for name, service in (data.get("services") or {}).items():
        if not isinstance(service, dict):
            continue
        runs_seeder = any(_runs_seeder(_text(service.get(key))) for key in STARTUP_KEYS)
        if runs_seeder and not service.get("profiles"):
            problems.append(
                f"{path.name}: service {name!r} runs the seeder with no `profiles:` key, "
                f"so `docker compose up` would wipe the database. Put it behind a profile."
            )
    return problems


def main() -> int:
    problems: list[str] = []
    problems += check_render(ROOT / "render.yaml")
    for compose in sorted(ROOT.glob("docker-compose*.yml")):
        problems += check_compose(compose)

    if problems:
        print("Refusing: the seeder is reachable on start-up.\n", file=sys.stderr)
        for p in problems:
            print(f"  - {p}", file=sys.stderr)
        print(
            "\nSee task P0-01. To load demo data deliberately:\n"
            "  docker compose --profile seed run --rm seed",
            file=sys.stderr,
        )
        return 1

    print("OK: no start-up path runs the seeder.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
