#!/usr/bin/env python3
"""Check relative links and #anchors in the repository's markdown docs.

Default targets: docs/*.md, README.md and ROADMAP.md.  Anchors are resolved the
way GitHub renders heading ids (lowercase, punctuation dropped, spaces to
hyphens, repeated headings get -1, -2 ...).

    python tools/check_docs_links.py            # all default targets
    python tools/check_docs_links.py --docs     # docs/*.md only
    python tools/check_docs_links.py FILE ...   # explicit files

Exit code 0 when every link resolves, 1 when something is broken.
"""

from __future__ import annotations

import argparse
import re
import sys
import unicodedata
from pathlib import Path
from urllib.parse import unquote

ROOT = Path(__file__).resolve().parent.parent

FENCE = re.compile(r"^\s*(```|~~~)")
HEADING = re.compile(r"^(#{1,6})\s+(.*?)\s*$")
# [text](target) and ![alt](target), tolerating one level of nested brackets.
LINK = re.compile(r"!?\[(?:[^\[\]]|\[[^\]]*\])*\]\(\s*<?([^()\s<>]*)>?(?:\s+\"[^\"]*\")?\s*\)")
AUTOLINK = re.compile(r"<((?:https?|mailto):[^>\s]+)>")
CODE_SPAN = re.compile(r"`[^`\n]*`")


def github_slug(text: str) -> str:
    """Heading text -> GitHub heading id."""
    text = re.sub(r"<[^>]+>", "", text)          # inline html
    text = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", text)  # image -> alt
    text = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", text)   # link -> text
    out = []
    for ch in text.strip().lower():
        if ch == " ":
            out.append("-")
        elif ch in "-_" or ch.isalnum():
            out.append(ch)
        elif unicodedata.category(ch).startswith("M"):  # combining marks
            out.append(ch)
    return "".join(out)


def headings(path: Path) -> set[str]:
    """Every anchor GitHub would generate for the file's headings."""
    anchors: set[str] = set()
    seen: dict[str, int] = {}
    in_fence = False
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except UnicodeDecodeError:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    for line in lines:
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        m = HEADING.match(line)
        if not m:
            continue
        slug = github_slug(m.group(2).rstrip("#").strip())
        if not slug:
            continue
        if slug in seen:
            seen[slug] += 1
            anchors.add(f"{slug}-{seen[slug]}")
        else:
            seen[slug] = 0
            anchors.add(slug)
    return anchors


def links_in(path: Path):
    """Yield (line number, raw target) for every link in the file."""
    in_fence = False
    for number, line in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if FENCE.match(line):
            in_fence = not in_fence
            continue
        if in_fence:
            continue
        stripped = CODE_SPAN.sub("", line)
        for match in LINK.finditer(stripped):
            target = match.group(1).strip()
            if target:
                yield number, target
        for match in AUTOLINK.finditer(stripped):
            yield number, match.group(1)


def is_external(target: str) -> bool:
    return bool(re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*:", target)) or target.startswith("//")


def case_exact_problem(resolved: Path) -> str | None:
    """GitHub's paths are case-sensitive; Windows' are not. Report a mismatch."""
    try:
        parts = resolved.relative_to(ROOT).parts
    except ValueError:
        return None  # outside the repository: leave it to exists()
    current = ROOT
    for part in parts:
        try:
            entries = {entry.name for entry in current.iterdir()}
        except OSError:
            return None
        if part not in entries:
            close = sorted(name for name in entries if name.lower() == part.lower())
            if close:
                return f"case differs from the real name '{close[0]}'"
            return None  # missing: exists() already reported it
        current = current / part
    return None


def submodule_paths() -> list[str]:
    settings = ROOT / ".gitmodules"
    if not settings.exists():
        return []
    return re.findall(r"^\s*path\s*=\s*(\S+)\s*$", settings.read_text(encoding="utf-8"), re.M)


def committed_files() -> set[str]:
    import subprocess

    try:
        listing = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files"], capture_output=True, text=True, check=True
        ).stdout
    except (OSError, subprocess.CalledProcessError):
        return set()
    return {line.replace("\\", "/").lower() for line in listing.splitlines()}


def uncommitted_problem(resolved: Path, tracked: set[str], submodules: list[str]) -> str | None:
    """A link to a file GitHub cannot serve, such as an ignored build output."""
    if not tracked:
        return None
    try:
        rel = resolved.relative_to(ROOT).as_posix()
    except ValueError:
        return None
    for submodule in submodules:
        if rel == submodule or rel.startswith(submodule + "/"):
            return None  # comes from the submodule's own repository
    if rel.lower() not in tracked:
        return "file exists locally but is not committed, so the link is dead on GitHub"
    return None


def check_file(path: Path, cache: dict[Path, set[str]], tracked: set[str], submodules: list[str]) -> list[str]:
    problems: list[str] = []
    rel = path.relative_to(ROOT).as_posix()
    for number, target in links_in(path):
        if is_external(target):
            continue
        target = unquote(target)
        if target.startswith("#"):
            file_part, anchor = "", target[1:]
        else:
            file_part, _, anchor = target.partition("#")
            file_part = file_part.split("?", 1)[0]
        if file_part:
            resolved = (path.parent / file_part).resolve()
            if not resolved.exists():
                problems.append(f"{rel}:{number}: missing file -> {target}")
                continue
            case_problem = case_exact_problem(resolved)
            if case_problem:
                problems.append(f"{rel}:{number}: {case_problem} -> {target}")
                continue
            if resolved.is_file():
                uncommitted = uncommitted_problem(resolved, tracked, submodules)
                if uncommitted:
                    problems.append(f"{rel}:{number}: {uncommitted} -> {target}")
                    continue
            if not anchor:
                continue
            if resolved.suffix.lower() not in {".md", ".markdown"}:
                continue  # anchors only make sense in markdown targets
        else:
            resolved = path
        if not anchor:
            continue
        if resolved not in cache:
            cache[resolved] = headings(resolved)
        if anchor.lower() not in {a.lower() for a in cache[resolved]}:
            problems.append(f"{rel}:{number}: missing anchor -> {target}")
    return problems


def main(argv: list[str]) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("files", nargs="*", help="markdown files to check")
    parser.add_argument("--docs", action="store_true", help="check docs/*.md only")
    args = parser.parse_args(argv)

    if args.files:
        targets = [Path(f).resolve() for f in args.files]
    elif args.docs:
        targets = sorted((ROOT / "docs").glob("*.md"))
    else:
        targets = sorted((ROOT / "docs").glob("*.md"))
        for name in ("README.md", "ROADMAP.md"):
            candidate = ROOT / name
            if candidate.exists():
                targets.append(candidate)

    cache: dict[Path, set[str]] = {}
    tracked = committed_files()
    submodules = submodule_paths()
    total_links = 0
    problems: list[str] = []
    for path in targets:
        if not path.exists():
            problems.append(f"{path}: no such file")
            continue
        total_links += sum(1 for _ in links_in(path))
        problems.extend(check_file(path, cache, tracked, submodules))

    print(f"checked {len(targets)} files, {total_links} links")
    for problem in problems:
        print(problem)
    print(f"{len(problems)} broken")
    return 0 if not problems else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
