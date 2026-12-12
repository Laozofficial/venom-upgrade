"""Record what `venom new` wrote in every release of venom-console.

    python tools/build_skeletons.py ../venom-console

Each release's `venom_console/commands/new.py` is read from its git tag and asked to write a new
application for every database. The result, venom_upgrade/skeletons.json, lets an upgrade tell a
file the developer never touched from one they edited, and gives it the starting point to merge
the newer skeleton into an edited file. Run this again after every venom-console release.
"""

from __future__ import annotations

import hashlib
import json
import subprocess
import sys
import tempfile
import types
from pathlib import Path

APP_NAME = "VenomUpgradeApp"
OUTPUT = Path(__file__).resolve().parent.parent / "venom_upgrade" / "skeletons.json"
# Written fresh for every app (a new key, the developer's own values): never compared
LEFT_OUT = {".env"}


def git(repository: Path, *arguments: str) -> str:
    return subprocess.run(["git", "-C", str(repository), *arguments], capture_output=True, check=True).stdout.decode("utf-8")


def releases(repository: Path) -> list[str]:
    tags = [tag for tag in git(repository, "tag").split() if tag.startswith("v")]
    return sorted(tags, key=lambda tag: tuple(int(part) for part in tag[1:].split(".")))


def skeletonOf(repository: Path, tag: str) -> dict[str, dict[str, str]] | None:
    """What that release writes, as {database: {path: text}}, or None when its code cannot be run today."""
    try:
        source = git(repository, "show", f"{tag}:venom_console/commands/new.py")
    except subprocess.CalledProcessError:
        print(f"  {tag}: skipped (that release had no venom_console/commands/new.py)")
        return None
    module = types.ModuleType(f"skeleton_{tag.replace('.', '_')}")
    try:
        exec(compile(source, f"new.py@{tag}", "exec"), module.__dict__)  # noqa: S102  (our own released code)
    except Exception as error:  # noqa: BLE001
        print(f"  {tag}: skipped ({type(error).__name__}: {error})")
        return None
    databases = list(getattr(module, "DATABASES", {"sqlite": None}))
    written: dict[str, dict[str, str]] = {}
    for database in databases:
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / APP_NAME
            target.mkdir()
            try:
                module._writeSkeleton(target, APP_NAME, database)
            except TypeError:
                module._writeSkeleton(target, APP_NAME)
            files = {}
            for found in sorted(target.rglob("*")):
                relative = found.relative_to(target).as_posix()
                if found.is_file() and relative not in LEFT_OUT:
                    files[relative] = found.read_bytes().decode("utf-8").replace("\r\n", "\n")
            written[database] = files
    return written


def main() -> int:
    repository = Path(sys.argv[1] if len(sys.argv) > 1 else "../venom-console").resolve()
    contents: dict[str, str] = {}
    files: dict[str, dict[str, dict[str, str]]] = {}
    recorded: list[str] = []
    for tag in releases(repository):
        skeleton = skeletonOf(repository, tag)
        if skeleton is None:
            continue
        version = tag[1:]
        recorded.append(version)
        for database, written in skeleton.items():
            for path, text in written.items():
                digest = hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]
                contents[digest] = text
                files.setdefault(path, {}).setdefault(version, {})[database] = digest
        print(f"  {tag}: {len(skeleton[next(iter(skeleton))])} files, {len(skeleton)} databases")
    # A file that is the same for every database is stored once, under "*"
    for versions in files.values():
        for version, byDatabase in versions.items():
            if len(set(byDatabase.values())) == 1:
                versions[version] = {"*": next(iter(byDatabase.values()))}
    data = {"app_name": APP_NAME, "releases": recorded, "files": files, "contents": contents}
    OUTPUT.write_text(json.dumps(data, indent=1, sort_keys=True, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(f"{len(recorded)} releases, {len(files)} files, {len(contents)} distinct contents -> {OUTPUT}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
