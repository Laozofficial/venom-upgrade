"""The application being upgraded: its folder, its files and what it depends on.

Nothing here imports or runs the application. Files are read and written as text, and a file keeps
the line endings it had.
"""

from __future__ import annotations

import re
import tomllib
from dataclasses import dataclass, field
from pathlib import Path
from typing import Iterator

from venom_upgrade.versions import Version, canonicalName, currentName, isVenomPackage

# Folders that are never part of the application's own code
SKIPPED_FOLDERS = {".git", ".venv", "venv", "env", "node_modules", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache",
                   "storage", "vendor", "dist", "build", ".tox", ".idea", ".vscode"}

_REQUIREMENT = re.compile(r"^\s*(?P<name>[A-Za-z0-9][A-Za-z0-9._-]*)\s*(?P<extras>\[[^\]]*\])?\s*(?P<rest>.*)$", re.S)


@dataclass
class Requirement:
    """One dependency as written, such as `venom-orm[mysql]>=0.0.7,<0.1`."""

    text: str
    name: str
    extras: str = ""
    rest: str = ""

    @classmethod
    def parse(cls, text: str) -> "Requirement | None":
        found = _REQUIREMENT.match(text)
        if found is None:
            return None
        return cls(text, found.group("name"), found.group("extras") or "", found.group("rest").strip())

    @property
    def package(this) -> str:
        """The package's name today, whatever name the requirement uses."""
        return currentName(this.name)

    @property
    def isVenom(this) -> bool:
        return isVenomPackage(this.name)

    @property
    def isDirectReference(this) -> bool:
        """Installed from an address (`name @ git+https://...`), not from a version range."""
        return this.rest.startswith("@")

    @property
    def marker(this) -> str:
        """The environment marker after `;`, kept as it was written."""
        return this.rest.split(";", 1)[1].strip() if ";" in this.rest else ""

    @property
    def floor(this) -> Version | None:
        """The lowest version the range allows, when it states one."""
        found = re.search(r"(?:>=|==|~=)\s*([0-9][0-9A-Za-z.]*)", this.rest.split(";", 1)[0])
        return Version.tryParse(found.group(1)) if found else None


@dataclass
class Project:
    root: Path
    _cache: dict[str, str] = field(default_factory=dict, repr=False)
    _endings: dict[str, str] = field(default_factory=dict, repr=False)

    def __post_init__(this) -> None:
        this.root = Path(this.root).resolve()

    # Files ------------------------------------------------------------------------------------------

    def path(this, relative: str) -> Path:
        """Where a file of the project is. A path that leaves the project's folder, by `..` or through a link,
        is refused: the project may be somebody else's repository, and it must not reach the machine it is on."""
        target = this.root / relative
        resolved = target.resolve()
        if resolved != this.root and this.root not in resolved.parents:
            raise ValueError(f"[{relative}] is outside the project.")
        return target

    def exists(this, relative: str) -> bool:
        try:
            target = this.path(relative)
        except ValueError:
            return False
        return target.is_file() and not target.is_symlink()

    def read(this, relative: str) -> str:
        """The file's text with \\n line endings. The endings it really has are remembered for write()."""
        if relative not in this._cache:
            raw = this.path(relative).read_bytes().decode("utf-8")
            this._endings[relative] = "\r\n" if "\r\n" in raw else "\n"
            this._cache[relative] = raw.replace("\r\n", "\n")
        return this._cache[relative]

    def write(this, relative: str, text: str) -> None:
        target = this.path(relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        ending = this._endings.get(relative) or this._usualEnding()
        target.write_bytes(text.replace("\r\n", "\n").replace("\n", ending).encode("utf-8"))
        this._cache[relative] = text.replace("\r\n", "\n")
        this._endings[relative] = ending

    def rename(this, relative: str, renamed: str) -> None:
        target = this.path(renamed)
        target.parent.mkdir(parents=True, exist_ok=True)
        this.path(relative).rename(target)
        if relative in this._cache:
            this._cache[renamed] = this._cache.pop(relative)
            this._endings[renamed] = this._endings.pop(relative)

    def delete(this, relative: str) -> None:
        this.path(relative).unlink(missing_ok=True)
        this._cache.pop(relative, None)
        this._endings.pop(relative, None)

    def _usualEnding(this) -> str:
        """The line ending the project's own files use, taken from pyproject.toml."""
        if "pyproject.toml" not in this._endings and this.exists("pyproject.toml"):
            this.read("pyproject.toml")
        return this._endings.get("pyproject.toml", "\n")

    def files(this, *suffixes: str) -> Iterator[str]:
        """Every file of the application with one of the suffixes, as a path relative to the root."""
        for found in sorted(this.root.rglob("*")):
            if found.is_symlink() or not found.is_file():
                continue
            relative = found.relative_to(this.root)
            if any(part in SKIPPED_FOLDERS for part in relative.parts[:-1]):
                continue
            if not suffixes or found.name.endswith(suffixes):
                yield relative.as_posix()

    def pythonFiles(this) -> Iterator[str]:
        return this.files(".py")

    # What the application is ------------------------------------------------------------------------

    @property
    def isVenomApp(this) -> bool:
        return (this.root / "routes").is_dir() and (this.root / "app").is_dir()

    def pyproject(this) -> dict:
        if not this.exists("pyproject.toml"):
            return {}
        try:
            return tomllib.loads(this.read("pyproject.toml"))
        except tomllib.TOMLDecodeError:
            return {}

    @property
    def name(this) -> str:
        """The application's name: APP_NAME of .env.example, else the project name, else the folder."""
        if this.exists(".env.example"):
            found = re.search(r"^APP_NAME=(.+)$", this.read(".env.example"), re.M)
            if found:
                return found.group(1).strip().strip("\"'")
        return str(this.pyproject().get("project", {}).get("name") or this.root.name)

    def dependencyFiles(this) -> list[str]:
        names = ["pyproject.toml"] if this.exists("pyproject.toml") else []
        names += [name for name in this.files(".txt") if "/" not in name and name.lower().startswith("requirements")]
        return names

    def requirements(this) -> list[Requirement]:
        """Every dependency the project declares, in pyproject.toml and in requirements files."""
        found: list[Requirement] = []
        project = this.pyproject().get("project", {})
        declared = list(project.get("dependencies") or [])
        for group in (project.get("optional-dependencies") or {}).values():
            declared += list(group or [])
        for name in this.dependencyFiles():
            if name.endswith(".txt"):
                declared += [line.split(" #")[0].strip() for line in this.read(name).splitlines()
                             if line.strip() and not line.lstrip().startswith(("#", "-"))]
        for text in declared:
            requirement = Requirement.parse(str(text))
            if requirement is not None:
                found.append(requirement)
        return found

    def venomRequirements(this) -> dict[str, Requirement]:
        """The Venom packages the project asks for, by today's package name."""
        return {requirement.package: requirement for requirement in this.requirements() if requirement.isVenom}

    def declaredVersion(this, package: str = "venom-framework") -> Version | None:
        """The lowest version of a package the project allows: what it was written against."""
        requirement = this.venomRequirements().get(canonicalName(package))
        return requirement.floor if requirement is not None else None
