from __future__ import annotations

import ast
from pathlib import Path
import re
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]
PUBLIC_ALLOWLIST = {
    Path(".gitattributes"),
    Path(".gitignore"),
    Path(".github/workflows/ci.yml"),
    Path("ASSET_NOTICE.md"),
    Path("CONTRIBUTING.md"),
    Path("LICENSE"),
    Path("PRIVACY.md"),
    Path("README.md"),
    Path("SECURITY.md"),
    Path("build.ps1"),
    Path("install.ps1"),
    Path("requirements-dev.txt"),
    Path("requirements.txt"),
    Path("scripts/validate_release.py"),
    Path("src/tower_pet.py"),
    Path("assets/robot-pet.png"),
    Path("assets/robot-pet-chibi.png"),
    Path("assets/robot-pet-chibi-front-v2.png"),
    Path("assets/tower-pet.ico"),
    Path("启动故障机器人.cmd"),
}
REQUIRED_FILES = PUBLIC_ALLOWLIST
BINARY_ALLOWLIST = {
    Path("assets/robot-pet.png"),
    Path("assets/robot-pet-chibi.png"),
    Path("assets/robot-pet-chibi-front-v2.png"),
    Path("assets/tower-pet.ico"),
}
LOCAL_ONLY_PREFIXES = {
    ".git",
    ".idea",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".runtime",
    ".venv",
    ".vs",
    ".vscode",
    "__pycache__",
    "build",
    "data",
    "dist",
    "htmlcov",
    "references",
    "secrets",
    "venv",
    "work",
}
LOCAL_ONLY_FILES = {
    Path("assets/robot-pet-chibi-front.png"),
    Path("故障机器人.lnk"),
}
SENSITIVE_PATTERNS = {
    "OpenAI-style secret": re.compile(r"(?<![A-Za-z0-9])sk-(?:proj-|svcacct-)?[A-Za-z0-9_-]{20,}"),
    "GitHub token": re.compile(r"(?<![A-Za-z0-9])(?:github_pat_|gh[oprsu]_)[A-Za-z0-9_]{20,}"),
    "AWS access key": re.compile(r"(?<![A-Z0-9])(?:AKIA|ASIA)[A-Z0-9]{16}(?![A-Z0-9])"),
    "Slack token": re.compile(r"(?<![A-Za-z0-9])xox[baprs]-[A-Za-z0-9-]{20,}"),
    "JWT": re.compile(r"(?<![A-Za-z0-9_-])eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}"),
    "private key": re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----"),
    "credential-bearing URL": re.compile(
        r"(?i)(?:postgres(?:ql)?|mysql|mongodb(?:\+srv)?|redis)://[^\s/:@]+:[^\s/@]+@"
    ),
}
PRIVACY_PATTERNS = {
    "absolute user path": re.compile(r"(?i)[A-Z]:\\Users\\[^\\\s]+"),
    "local project path": re.compile(r"(?i)G:\\ChatGPT-Desktop-Pet"),
    "Unix user path": re.compile(r"/(?:home|Users)/[^/\s]+"),
    "Windows SID": re.compile(r"S-1-5-21-(?:\d+-){3}\d+"),
    "Windows hostname": re.compile(r"(?i)DESKTOP-[A-Z0-9]{6,15}"),
    "persistent safety identifier": re.compile(r"(?i)tower-pet-[0-9a-f]{24}"),
    "email address": re.compile(r"(?i)\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b"),
}


def public_files() -> tuple[list[Path], bool]:
    if (ROOT / ".git").exists():
        result = subprocess.run(
            ["git", "ls-files", "-z"],
            cwd=ROOT,
            check=True,
            capture_output=True,
        )
        return (
            [Path(item.decode("utf-8")) for item in result.stdout.split(b"\0") if item],
            True,
        )

    files: list[Path] = []
    for path in ROOT.rglob("*"):
        if not path.is_file():
            continue
        relative = path.relative_to(ROOT)
        if relative in LOCAL_ONLY_FILES or any(part in LOCAL_ONLY_PREFIXES for part in relative.parts):
            continue
        files.append(relative)
    return files, False


def validate_public_layout(files: list[Path]) -> list[str]:
    errors: list[str] = []
    normalized = set(files)

    for required in sorted(REQUIRED_FILES):
        if required not in normalized:
            errors.append(f"required file is not public/tracked: {required.as_posix()}")

    for relative in sorted(normalized):
        display = relative.as_posix()
        if relative not in PUBLIC_ALLOWLIST:
            errors.append(f"file is not in the public allowlist: {display}")
        elif relative.suffix.lower() in {".png", ".ico"} and relative not in BINARY_ALLOWLIST:
            errors.append(f"binary file is not in the binary allowlist: {display}")

    return errors


def main() -> int:
    errors: list[str] = []
    try:
        files, using_git = public_files()
    except (OSError, subprocess.SubprocessError, UnicodeDecodeError) as exc:
        print(f"ERROR: could not enumerate public files: {type(exc).__name__}", file=sys.stderr)
        return 1
    errors.extend(validate_public_layout(files))

    for relative in files:
        display = relative.as_posix()
        if relative not in PUBLIC_ALLOWLIST:
            continue
        if relative in BINARY_ALLOWLIST:
            continue
        try:
            text = (ROOT / relative).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            errors.append(f"text file is not UTF-8: {display}")
            continue
        for label, pattern in {**SENSITIVE_PATTERNS, **PRIVACY_PATTERNS}.items():
            if pattern.search(text):
                errors.append(f"{label} found in {display}")

    source = ROOT / "src" / "tower_pet.py"
    try:
        ast.parse(source.read_text(encoding="utf-8"), filename=str(source))
    except (OSError, SyntaxError) as exc:
        errors.append(f"source validation failed: {type(exc).__name__}")

    for name in (
        "robot-pet.png",
        "robot-pet-chibi.png",
        "robot-pet-chibi-front-v2.png",
    ):
        path = ROOT / "assets" / name
        if not path.exists() or path.read_bytes()[:8] != b"\x89PNG\r\n\x1a\n":
            errors.append(f"invalid PNG asset: assets/{name}")

    icon = ROOT / "assets" / "tower-pet.ico"
    if not icon.exists() or icon.read_bytes()[:4] != b"\x00\x00\x01\x00":
        errors.append("invalid icon asset: assets/tower-pet.ico")

    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1

    source_kind = "tracked" if using_git else "local public candidate"
    print(f"Public release validation passed ({len(files)} {source_kind} files checked).")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
