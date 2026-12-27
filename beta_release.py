"""Prepare and verify a local Windows beta build without publishing it.

Run from a clean, up-to-date main checkout after the beta changes have been merged.
This script never creates Git refs, publishes releases, pushes commits, or edits
stable update metadata.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

from packaging.version import InvalidVersion, Version

from scripts.constants import APP_NAME, APP_SHORT_NAME


PROJECT_ROOT = Path(__file__).resolve().parent
DIST_DIR = PROJECT_ROOT / "dist"


def parse_beta_version(value: str) -> str:
    """Return a canonical PEP 440 prerelease version."""
    try:
        parsed = Version(value)
    except InvalidVersion as error:
        raise ValueError(f"Invalid version: {value!r}") from error

    canonical = str(parsed)
    if not parsed.is_prerelease:
        raise ValueError("The beta release version must be a prerelease.")
    if canonical != value:
        raise ValueError(
            f"Use the canonical PEP 440 version {canonical!r}, not {value!r}."
        )
    return canonical


def run_checked(command: list[str], *, cwd: Path, capture_output: bool = False):
    """Run one command and stop immediately when it fails."""
    return subprocess.run(
        command,
        cwd=cwd,
        check=True,
        text=True,
        capture_output=capture_output,
    )


def verify_git_state(root: Path) -> str:
    """Require a clean main checkout that exactly matches origin/main."""
    branch = run_checked(
        ["git", "branch", "--show-current"], cwd=root, capture_output=True
    ).stdout.strip()
    if branch != "main":
        raise RuntimeError(f"Run beta preparation from main, not {branch!r}.")

    status = run_checked(
        ["git", "status", "--porcelain"], cwd=root, capture_output=True
    ).stdout
    if status.strip():
        raise RuntimeError("The working tree is not clean.")

    head = run_checked(
        ["git", "rev-parse", "HEAD"], cwd=root, capture_output=True
    ).stdout.strip()
    origin_main = run_checked(
        ["git", "rev-parse", "origin/main"], cwd=root, capture_output=True
    ).stdout.strip()
    if head != origin_main:
        raise RuntimeError("Local main does not match origin/main. Update it first.")
    return head


def sha256_file(path: Path) -> str:
    """Return the SHA-256 digest of a file without loading it all into memory."""
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def artifact_paths(version: str, dist_dir: Path = DIST_DIR) -> dict[str, Path]:
    """Return the exact executable and installer paths for a version."""
    return {
        "executable": dist_dir / APP_NAME / f"{APP_NAME}.exe",
        "installer": dist_dir / f"{APP_SHORT_NAME}_Installer_{version}.exe",
    }


def write_release_metadata(
    version: str,
    commit: str,
    artifacts: dict[str, Path],
    dist_dir: Path = DIST_DIR,
):
    """Write reproducibility details and checksums beside the build outputs."""
    details = {
        "app": APP_NAME,
        "version": version,
        "source_commit": commit,
        "built_at_utc": datetime.now(timezone.utc).isoformat(),
        "artifacts": {
            name: {
                "file": path.name,
                "path": str(path.relative_to(dist_dir)),
                "size_bytes": path.stat().st_size,
                "sha256": sha256_file(path),
            }
            for name, path in artifacts.items()
        },
    }

    manifest_path = dist_dir / f"beta-release-{version}.json"
    manifest_path.write_text(
        json.dumps(details, indent=2) + "\n", encoding="utf-8"
    )

    checksum_path = dist_dir / f"BMTB_Installer_{version}.exe.sha256"
    installer_hash = details["artifacts"]["installer"]["sha256"]
    checksum_path.write_text(
        f"{installer_hash}  BMTB_Installer_{version}.exe\n",
        encoding="utf-8",
    )

    report_path = dist_dir / f"beta-release-{version}.txt"
    report_lines = [
        f"Thought Book beta build: {version}",
        f"Source commit: {commit}",
        f"Built at (UTC): {details['built_at_utc']}",
        "",
    ]
    for name, artifact in details["artifacts"].items():
        report_lines.extend(
            [
                f"{name}: {artifact['file']}",
                f"  Size: {artifact['size_bytes']} bytes",
                f"  SHA-256: {artifact['sha256']}",
            ]
        )
    report_lines.extend(
        [
            "",
            "Not published. No tag or GitHub release was created.",
            "Complete the manual installation smoke test before inviting testers.",
        ]
    )
    report_path.write_text("\n".join(report_lines) + "\n", encoding="utf-8")
    return manifest_path, checksum_path, report_path


def prepare_beta(version: str, root: Path = PROJECT_ROOT) -> dict[str, Path]:
    """Run preflight, tests, packaging, and artifact verification."""
    if sys.platform != "win32":
        raise RuntimeError("Beta installers must be prepared on Windows.")
    if sys.version_info < (3, 12):
        raise RuntimeError("Python 3.12 or newer is required.")

    version = parse_beta_version(version)
    commit = verify_git_state(root)

    run_checked(
        [
            sys.executable,
            "-m",
            "compileall",
            "-q",
            "main.py",
            "note_app.py",
            "scripts",
            "tests",
            "deploy.py",
            "beta_release.py",
        ],
        cwd=root,
    )
    run_checked([sys.executable, "-m", "pytest", "-q"], cwd=root)
    run_checked(
        [sys.executable, "deploy.py", "--version", version],
        cwd=root,
    )

    artifacts = artifact_paths(version, root / "dist")
    missing = [str(path) for path in artifacts.values() if not path.is_file()]
    if missing:
        raise RuntimeError(
            "The build did not produce all expected artifacts: " + ", ".join(missing)
        )

    return write_release_metadata(version, commit, artifacts, root / "dist")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Run checks and build a local Thought Book beta installer."
    )
    parser.add_argument(
        "--version",
        required=True,
        help="Canonical PEP 440 prerelease version, e.g. 2.0.2b1.",
    )
    args = parser.parse_args(argv)

    try:
        outputs = prepare_beta(args.version)
    except (OSError, RuntimeError, ValueError, subprocess.CalledProcessError) as error:
        print(f"Beta release preparation failed: {error}", file=sys.stderr)
        return 1

    print("Beta build completed. Nothing has been published.")
    for path in outputs.values():
        print(f"Created: {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
