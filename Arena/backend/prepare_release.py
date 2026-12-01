"""Assemble an Arena release from the two community GitHub branch tips."""

import argparse
from io import BytesIO
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import tarfile
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parent


def git(repository, *args):
    return subprocess.check_output(["git", "-C", str(repository), *args], timeout=60)


def published_commit(repository, branch):
    ref = f"refs/heads/{branch}"
    published = git(repository, "ls-remote", "--exit-code", "--refs", "origin", ref).decode().splitlines()
    matches = [line.split("\t", 1)[0] for line in published if line.endswith(f"\t{ref}")]
    if len(matches) != 1 or not re.fullmatch(r"[0-9a-f]{40}", matches[0]):
        raise ValueError(f"Expected one published commit for {ref} in {repository}")

    commit = matches[0]
    try:
        git(repository, "cat-file", "-t", commit)
    except subprocess.CalledProcessError:
        git(repository, "fetch", "--no-tags", "--no-write-fetch-head", "origin", commit)
    return commit


def export_tree(repository, tree, destination):
    archive = git(repository, "archive", "--format=tar", tree)
    with tarfile.open(fileobj=BytesIO(archive)) as source:
        for member in source:
            relative = PurePosixPath(member.name)
            if relative.is_absolute() or ".." in relative.parts:
                raise ValueError(f"Invalid archive path: {member.name}")
            if member.isdir():
                continue
            if not member.isfile():
                raise ValueError(f"Release entries must be regular files: {member.name}")

            path = destination.joinpath(*relative.parts)
            path.parent.mkdir(parents=True, exist_ok=True)
            with source.extractfile(member) as contents, path.open("xb") as output:
                shutil.copyfileobj(contents, output)
            path.chmod(member.mode & 0o755)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="A new release directory")
    parser.add_argument("--frontend", type=Path, default=ROOT.parent / "PhyslibArena")
    parser.add_argument("--frontend-branch", default="codex/port-physlib-arena")
    parser.add_argument("--backend-branch", default="codex/arena-goals-backend")
    args = parser.parse_args()
    output = args.output.absolute()
    if output.exists() or output.is_symlink():
        parser.error(f"Output already exists: {output}")
    if not output.parent.is_dir():
        parser.error(f"Output parent does not exist: {output.parent}")

    try:
        frontend = published_commit(args.frontend, args.frontend_branch)
        backend = published_commit(ROOT, args.backend_branch)
        with TemporaryDirectory(prefix=".arena-release-", dir=output.parent) as scratch:
            release = Path(scratch) / "release"
            release.mkdir()
            export_tree(ROOT, backend, release)
            (release / "public").mkdir()
            export_tree(args.frontend, f"{frontend}:public", release / "public")
            if not (release / "server.py").is_file() or not (release / "public" / "index.html").is_file():
                raise ValueError("The release is missing server.py or public/index.html")
            (release / ".frontend-revision").write_text(frontend + "\n", encoding="ascii")
            (release / ".backend-revision").write_text(backend + "\n", encoding="ascii")
            release.rename(output)
    except (OSError, ValueError, tarfile.TarError, subprocess.SubprocessError) as error:
        parser.exit(1, f"Could not prepare Arena release: {error}\n")

    print(f"Frontend {frontend}\nBackend  {backend}\nRelease  {output}")


if __name__ == "__main__":
    main()
