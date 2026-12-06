"""Make the public source tree: the files listed below, checked for personal data.

    python tools/export_public.py OUT_DIR          # copy, then check
    python tools/export_public.py OUT_DIR --check  # only check an existing tree

Only listed files are published: the tools, the launcher, the editor scripts, the tests and
the docs. Never the workspace (game-derived data, the player's edits), research notes,
videos, downloads or build output. The check fails when a file holds an e-mail address that
is not a GitHub no-reply one, a user's home folder path or a secret-looking token.

OUT_DIR is the public repository's working copy: everything in it except its .git folder is
replaced, so the next public commit is ``git add -A`` there. A new OUT_DIR starts with
``git init`` (one commit, no private history).
"""

from __future__ import annotations

import argparse
import fnmatch
import re
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INCLUDE = (
    "README.md",
    "LICENSE",
    "pyproject.toml",
    "uv.lock",
    ".gitignore",
    "AP Mod Launcher.bat",
    "docs/*.md",
    "src/ap_modding/*.py",
    "src/ap_modding/data/*.json",
    "launcher/App.cs",
    "launcher/Overlay.cs",
    "launcher/MainWindow.xaml",
    "launcher/app.manifest",
    "launcher/build.ps1",
    "launcher/LICENSE",
    "blender/*.py",
    "tools/build_release.py",
    "tools/export_public.py",
    "tools/update_install.py",
    "tools/publish_release.py",
    "tools/build_translation_db.py",
    "tools/merge_translation.py",
    "tools/release/*.txt",
    "tools/release/*.bat",
    "translation/README.md",
    "translation/english.jsonl",
    "translation/manifest.json",
    "translation/lore/*",
    "tests/*.py",
    "dll/build.zig",
    "dll/build.zig.zon",
    "dll/config.zon",
    "dll/LICENSE",
    "dll/NOTICE",
    "dll/README.md",
    "dll/src/*.zig",
    "dll/assets/fonts/*",
    "dll/vendor/**/*",
)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}")
EMAIL_ALLOWED = ("@users.noreply.github.com", "noreply@anthropic.com")
SECRET = re.compile(r"sk-ant-[A-Za-z0-9_-]{20,}|AKIA[0-9A-Z]{16}|gh[opsu]_[A-Za-z0-9]{30,}")
HOME = re.compile(r"[A-Za-z]:[\\/]+Users[\\/]+[^\\/\s\"']+|/home/[a-z][a-z0-9_-]+/")
HOME_ALLOWED = ("Users\\...", "Users\\<you>", "Users/<you>")


def listed() -> list[Path]:
    files = set()
    for pattern in INCLUDE:
        files.update(p for p in ROOT.glob(pattern) if p.is_file())
    return sorted(files)


def check(tree: Path) -> list[str]:
    """Problems found in *tree* (file: what)."""
    problems = []
    for path in sorted(p for p in tree.rglob("*") if p.is_file() and ".git" not in p.parts):
        rel = path.relative_to(tree).as_posix()
        try:
            text = path.read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue  # binary: nothing listed is binary
        for match in EMAIL.finditer(text):
            if not match.group(0).lower().endswith(EMAIL_ALLOWED):
                problems.append(f"{rel}: e-mail address {match.group(0)}")
        for match in HOME.finditer(text):
            if not any(a in match.group(0) for a in HOME_ALLOWED):
                problems.append(f"{rel}: home folder path {match.group(0)}")
        if SECRET.search(text):
            problems.append(f"{rel}: secret-looking token")
    return problems


def export(out: Path) -> int:
    out.mkdir(parents=True, exist_ok=True)
    for child in out.iterdir():  # a fresh copy; the public history (.git) stays
        if child.name == ".git":
            continue
        shutil.rmtree(child) if child.is_dir() else child.unlink()
    for path in listed():
        rel = path.relative_to(ROOT)
        if any(fnmatch.fnmatch(part, "__pycache__") for part in rel.parts):
            continue
        target = out / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, target)
    return len(listed())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("out", type=Path)
    parser.add_argument("--check", action="store_true", help="only check an existing tree")
    args = parser.parse_args()
    if not args.check:
        print(f"copied {export(args.out)} files to {args.out}")
    problems = check(args.out)
    for problem in problems:
        print("PROBLEM", problem)
    print("clean" if not problems else f"{len(problems)} problem(s)")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main())
