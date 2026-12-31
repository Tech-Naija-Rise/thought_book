"""Create a draft GitHub release from an exact, verified source commit.

This script deliberately does not publish the draft. Review the release on GitHub
and publish it manually after testing the installer.
"""

import argparse
import hashlib
import re
import subprocess
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
REPOSITORY = "Tech-Naija-Rise/thought_book"


def run(command, *, capture=False):
    return subprocess.run(
        command,
        cwd=PROJECT_ROOT,
        check=True,
        text=True,
        stdout=subprocess.PIPE if capture else None,
    )


def sha256_file(path):
    digest = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def publish_release(version, commit, tag):
    if not re.fullmatch(r"[0-9a-fA-F]{40}", commit):
        raise ValueError("--commit must be a full 40-character Git commit SHA.")
    if not re.fullmatch(r"v[0-9A-Za-z][0-9A-Za-z.+-]*", tag):
        raise ValueError("--tag must be a valid simple release tag.")
    if any(char in version for char in ("/", "\\", "\0")) or version in (".", ".."):
        raise ValueError("--version cannot contain path characters.")

    installer = PROJECT_ROOT / "dist" / f"BMTB_Installer_{version}.exe"
    if not installer.is_file() or installer.stat().st_size == 0:
        raise FileNotFoundError(f"Installer is missing or empty: {installer}")

    head = run(["git", "rev-parse", "HEAD"], capture=True).stdout.strip()
    if head.lower() != commit.lower():
        raise RuntimeError(
            f"Checked-out commit {head} does not match requested commit {commit}."
        )

    status = run(["git", "status", "--porcelain"], capture=True).stdout
    if status.strip():
        raise RuntimeError("Working tree is not clean. Commit or safely set aside changes first.")

    existing_tag = run(["git", "tag", "--list", tag], capture=True).stdout.strip()
    if existing_tag:
        raise RuntimeError(f"Tag already exists locally: {tag}")

    remote_tags = subprocess.run(
        ["git", "ls-remote", "--tags", "origin", f"refs/tags/{tag}"],
        cwd=PROJECT_ROOT,
        check=True,
        text=True,
        stdout=subprocess.PIPE,
    )
    if remote_tags.stdout.strip():
        raise RuntimeError(f"Tag already exists on origin: {tag}")

    run(["gh", "auth", "status"])
    checksum = sha256_file(installer)
    checksum_path = installer.with_name(installer.name + ".sha256")
    checksum_path.write_text(f"{checksum}  {installer.name}\n", encoding="ascii")

    # Create and push an annotated tag that points at the exact requested commit.
    run(["git", "tag", "-a", tag, commit, "-m", f"Thought Book {version} build snapshot"])
    run(["git", "push", "origin", tag])

    # Keep the release as a draft; publishing requires a separate manual approval.
    run([
        "gh", "release", "create", tag,
        str(installer),
        str(checksum_path),
        "--repo", REPOSITORY,
        "--draft",
        "--verify-tag",
        "--title", f"Thought Book {version}",
        "--notes", f"Build snapshot commit: {commit}",
    ])
    print(f"Draft release created: {tag}")
    print(f"Installer: {installer}")
    print(f"SHA-256: {checksum}")
    print("Review and publish the draft manually on GitHub.")


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Tag an exact Thought Book commit and upload its installer as a draft GitHub release."
    )
    parser.add_argument("--version", required=True, help="Installer version, e.g. 2.0.1")
    parser.add_argument("--commit", required=True, help="Full 40-character source commit SHA")
    parser.add_argument("--tag", required=True, help="New release tag, e.g. v2.0.1-build.1")
    args = parser.parse_args(argv)

    try:
        publish_release(args.version, args.commit, args.tag)
        return 0
    except (OSError, ValueError, RuntimeError, subprocess.CalledProcessError) as error:
        print(f"Release preparation failed: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
