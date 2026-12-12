"""The files `venom new` wrote: config, bootstrap, the front controller, the ignore files.

Every release's skeleton is recorded in skeletons.json (tools/build_skeletons.py writes it), so for
each of these files an upgrade can tell which of three things is true:

- the developer never touched it: it is replaced with the file a new application gets today;
- the developer edited it, and Venom changed it too: the two sets of changes are merged, the way
  git merges two branches, with the release the app started from as the common ancestor;
- the merge has a conflict: the file is left alone, and the pull request says what to compare.

Only files that belong to the framework's side of the application are kept current this way.
Starter content the developer is expected to rewrite (routes, the welcome view, the User model,
the example tests) is never touched.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import tempfile
from functools import lru_cache
from pathlib import Path

from venom_upgrade.project import Project
from venom_upgrade.rules import Rule, Upgrade, rule
from venom_upgrade.versions import Version

# The framework's side of an application: kept in step with what `venom new` writes
MANAGED = ("config/", "bootstrap/", "public/index.py", "passenger_wsgi.py", ".gitignore", ".env.example", "package.json", "vite.config.js",
           "storage/", "database/.gitignore")
NEVER = ("pyproject.toml", "bootstrap/cache/")


@lru_cache(maxsize=1)
def skeletons() -> dict:
    return json.loads((Path(__file__).resolve().parent.parent / "skeletons.json").read_text(encoding="utf-8"))


def isManaged(path: str) -> bool:
    if any(path == never or path.startswith(never) for never in NEVER) and not path.endswith(".gitignore"):
        return False
    return any(path == managed or (managed.endswith("/") and path.startswith(managed)) for managed in MANAGED)


class Skeleton:
    """The recorded skeletons, written out for one application: its name in place of the placeholder."""

    def __init__(this, project: Project) -> None:
        this.project = project
        this.data = skeletons()
        this.releases: list[str] = sorted(this.data["releases"], key=lambda release: Version.parse(release).parts)
        this.latest = this.releases[-1]
        this.name = project.name
        this.package = str(project.pyproject().get("project", {}).get("name") or this.name.lower().replace("_", "-"))
        this._rendered: dict[str, str] = {}
        this.database, this.base = this._startingPoint()

    def _render(this, digest: str) -> str:
        """A recorded file with this application's name where the recording has a placeholder."""
        if digest not in this._rendered:
            placeholder = this.data["app_name"]
            text = this.data["contents"][digest]
            this._rendered[digest] = text.replace(placeholder.lower().replace("_", "-"), this.package).replace(placeholder, this.name)
        return this._rendered[digest]

    def databases(this) -> list[str]:
        found: list[str] = []
        for versions in this.data["files"].values():
            for byDatabase in versions.values():
                found += [database for database in byDatabase if database != "*" and database not in found]
        return found or ["sqlite"]

    def text(this, path: str, release: str, database: str | None = None) -> str | None:
        """What that release wrote at that path, or None when it wrote no such file."""
        byDatabase = this.data["files"].get(path, {}).get(release)
        if byDatabase is None:
            return None
        digest = byDatabase.get("*") or byDatabase.get(database or this.database) or next(iter(byDatabase.values()))
        return this._render(digest)

    def everWritten(this, path: str) -> set[str]:
        """Every text any release wrote at that path, for any database."""
        return {this._render(digest)
                for byDatabase in this.data["files"].get(path, {}).values() for digest in byDatabase.values()}

    def paths(this, release: str) -> list[str]:
        return sorted(path for path, versions in this.data["files"].items() if release in versions)

    def _startingPoint(this) -> tuple[str, str]:
        """The database and the release this application was most likely created with: the pair whose
        skeleton the application's files still match best. Ties go to the oldest release."""
        best = (-1, "sqlite", this.releases[0])
        for database in this.databases():
            for release in this.releases:
                matches = 0
                for path, versions in this.data["files"].items():
                    byDatabase = versions.get(release)
                    if byDatabase is None or not this.project.exists(path):
                        continue
                    digest = byDatabase.get("*") or byDatabase.get(database)
                    if digest is None:
                        continue
                    try:
                        if this.project.read(path) == this._render(digest):
                            matches += 1
                    except UnicodeDecodeError:
                        continue
                if matches > best[0]:
                    best = (matches, database, release)
        return best[1], best[2]


def mergeThreeWay(mine: str, ancestor: str, theirs: str) -> str | None:
    """Both sets of changes since the common ancestor, or None when they touch the same lines (or git is missing)."""
    if shutil.which("git") is None:
        return None
    with tempfile.TemporaryDirectory() as folder:
        names = {"mine": mine, "ancestor": ancestor, "theirs": theirs}
        for name, text in names.items():
            (Path(folder) / name).write_bytes(text.encode("utf-8"))
        result = subprocess.run(["git", "merge-file", "-p", "mine", "ancestor", "theirs"], cwd=folder, capture_output=True)  # noqa: S603, S607
    if result.returncode != 0:
        return None
    return result.stdout.decode("utf-8").replace("\r\n", "\n")


_ENV_KEY = re.compile(r"^([A-Z][A-Z0-9_]*)=")


def mergeEnvExample(mine: str, ancestor: str | None, theirs: str) -> tuple[str, list[str]]:
    """Add the keys Venom introduced since the app was created. Nothing the developer wrote is changed."""
    have = {found.group(1) for line in mine.splitlines() if (found := _ENV_KEY.match(line.lstrip("# ")))}
    had = {found.group(1) for line in (ancestor or "").splitlines() if (found := _ENV_KEY.match(line))}
    added = [line for line in theirs.splitlines()
             if (found := _ENV_KEY.match(line)) and found.group(1) not in have and found.group(1) not in had]
    if not added:
        return mine, []
    text = mine if mine.endswith("\n") else mine + "\n"
    return text + "\n" + "\n".join(added) + "\n", [line.split("=", 1)[0] for line in added]


@rule
class KeepSkeletonCurrent(Rule):
    id = "skeleton.framework-files"
    title = "Framework files match what a new application gets"
    kind = "skeleton"
    explanation = ("These files were written by `venom new` and belong to the framework's side of the application. A file you never "
                   "edited is replaced with today's version. A file you did edit keeps your changes, and Venom's changes since your "
                   "application was created are merged into it.")
    docs = "https://venom.twelveai.app/docs/0.x/upgrade"

    def apply(this, upgrade: Upgrade) -> None:
        project = upgrade.project
        skeleton = Skeleton(project)
        latest, base = skeleton.latest, skeleton.base
        for path in skeleton.paths(latest):
            if not isManaged(path):
                continue
            target = skeleton.text(path, latest)
            ancestor = skeleton.text(path, base)
            if target is None:
                continue
            if not project.exists(path):
                if ancestor is None:
                    upgrade.write(path, target, f"new in the skeleton since venom-console {base}")
                continue
            try:
                mine = project.read(path)
            except UnicodeDecodeError:
                continue
            if mine == target:
                continue
            if path == ".env.example":
                merged, keys = mergeEnvExample(mine, ancestor, target)
                if keys:
                    upgrade.write(path, merged, f"added {', '.join(keys)}")
                continue
            if mine in skeleton.everWritten(path):
                upgrade.write(path, target, "not edited since it was created: replaced with today's version")
                continue
            if ancestor is None or ancestor == target:
                continue
            merged = mergeThreeWay(mine, ancestor, target)
            if merged is None:
                upgrade.note("Venom changed this file since your application was created, and you changed the same lines. "
                             "It was left as it is: compare it with the same file in a new application (`venom new scratch`) "
                             "and bring over what you need.", path)
            elif merged != mine:
                upgrade.write(path, merged, "your changes kept, Venom's changes since the application was created merged in")
