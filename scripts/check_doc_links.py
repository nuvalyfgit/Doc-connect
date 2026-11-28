#!/usr/bin/env python3
"""Fail if a Markdown link points at a file that is not there.

Docs that link to each other rot silently: a moved file leaves a link that looks fine
in a diff and 404s for whoever follows it. This is cheap enough to run on every commit.

    python scripts/check_doc_links.py

Checks relative links, including the `#anchor` part: a link to a real file but a
heading that has since been renamed is just as broken, and harder to spot. External
URLs and mailto: are left alone.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "node_modules", ".next", "__pycache__", ".venv"}
LINK = re.compile(r"\[(?!\!)[^\]]*\]\(([^)\s]+)(?:\s+\"[^\"]*\")?\)")


def is_external(target: str) -> bool:
    return target.startswith(("http://", "https://", "mailto:", "//", "tel:"))


HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*$", re.M)
# Inline markdown and anything that is not a word character, space or hyphen.
_STRIP = re.compile(r"`|\*\*|\*|~~|\[|\]\([^)]*\)")
_PUNCT = re.compile(r"[^\w\- ]", re.UNICODE)


def anchors_of(path: Path) -> set[str]:
    """GitHub's slugs: lower-cased, punctuation dropped, spaces to hyphens."""
    found: set[str] = set()
    for heading in HEADING.findall(path.read_text(encoding="utf-8")):
        text = _STRIP.sub("", heading)
        slug = _PUNCT.sub("", text).strip().lower().replace(" ", "-")
        while "--" in slug:
            slug = slug.replace("--", "-")
        if slug:
            found.add(slug)
    return found


def main() -> int:
    broken: list[str] = []
    checked = 0

    for md in sorted(ROOT.rglob("*.md")):
        if any(part in SKIP_DIRS for part in md.parts):
            continue
        for target in LINK.findall(md.read_text(encoding="utf-8")):
            if is_external(target):
                continue
            path_part, _, anchor = target.partition("#")
            checked += 1

            # A bare "#anchor" points within the same file.
            resolved = (md.parent / path_part).resolve() if path_part else md
            if not resolved.exists():
                broken.append(f"{md.relative_to(ROOT)} -> {target}  (no such file)")
                continue

            if anchor and resolved.suffix == ".md":
                if anchor.lower() not in anchors_of(resolved):
                    broken.append(
                        f"{md.relative_to(ROOT)} -> {target}  (no heading '#{anchor}')"
                    )

    if broken:
        print(f"{len(broken)} broken link(s) of {checked} checked:\n", file=sys.stderr)
        for item in broken:
            print(f"  {item}", file=sys.stderr)
        return 1

    print(f"OK: {checked} relative link(s) resolve, anchors included.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
