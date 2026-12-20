"""Versions, release lines, and the newest release of every Venom package.

The newest releases are read from PyPI when it can be reached. The table below is what this copy
of venom-upgrade knew when it was published, and is used when there is no connection.
"""

from __future__ import annotations

import json
import re
import urllib.request
from dataclasses import dataclass
from typing import Callable

# The packages a Venom app may depend on, with the newest release this copy knows of
KNOWN_RELEASES = {
    "venom-framework": "0.0.23",
    "venom-orm": "0.0.12",
    "venom-fang": "0.0.6",
    "venom-console": "0.0.7",
    "venom-auth": "0.0.5",
    "venom-validator": "0.0.3",
    "venom-ai": "0.0.5",
}

# Names a package was published or installed under before, and the name it has now
RENAMED_PACKAGES = {
    "venom": "venom-framework",
    "venomorm": "venom-orm",
    "piravel": "venom-framework",
    "piravel-framework": "venom-framework",
    "piravel-orm": "venom-orm",
    "piravelorm": "venom-orm",
    "piravel-console": "venom-console",
    "piravel-blade": "venom-fang",
    "piravel-fang": "venom-fang",
    "piravel-auth": "venom-auth",
    "piravel-validation": "venom-validator",
    "piravel-validator": "venom-validator",
    "snakeorm": "venom-orm",
}

# The same for the names code imports
RENAMED_MODULES = {
    "piravel": "venom",
    "piravel_console": "venom_console",
    "piravel_auth": "venom_auth",
    "piravel_validation": "venom_validator",
    "piravel_blade": "fang",
    "snakeorm": "venomorm",
}


@dataclass(frozen=True, order=True)
class Version:
    """A release number such as 0.0.19, comparable with < and >."""

    parts: tuple[int, ...]

    @classmethod
    def parse(cls, text: str) -> "Version":
        numbers = re.findall(r"\d+", str(text).split("+")[0])
        if not numbers:
            raise ValueError(f"[{text}] is not a version number.")
        parts = [int(number) for number in numbers[:3]]
        return cls(tuple(parts + [0] * (3 - len(parts))))

    @classmethod
    def tryParse(cls, text: str | None) -> "Version | None":
        try:
            return cls.parse(text or "")
        except ValueError:
            return None

    def __str__(this) -> str:
        return ".".join(str(part) for part in this.parts)

    @property
    def line(this) -> str:
        """The release line: 0.x before 1.0 (same second number), then 1.x, 2.x and so on."""
        major, minor = this.parts[0], this.parts[1]
        return f"{major}.x" if major > 0 or minor == 0 else f"0.{minor}.x"

    def nextLine(this) -> str:
        """The first version that is no longer in this release line, the `<` side of a constraint."""
        major, minor = this.parts[0], this.parts[1]
        return str(major + 1) if major > 0 else f"0.{minor + 1}"

    def constraint(this) -> str:
        return f">={this},<{this.nextLine()}"


def canonicalName(name: str) -> str:
    """A distribution name as PyPI compares it: lower case, runs of - _ . as one dash."""
    return re.sub(r"[-_.]+", "-", name.strip().lower())


def currentName(name: str) -> str:
    """The name a package has today, for one written under an older name."""
    canonical = canonicalName(name)
    return RENAMED_PACKAGES.get(canonical, canonical)


def isVenomPackage(name: str) -> bool:
    return currentName(name) in KNOWN_RELEASES


Fetcher = Callable[[str], str]


def _fetch(url: str) -> str:
    request = urllib.request.Request(url, headers={"Accept": "application/json", "User-Agent": "venom-upgrade"})
    with urllib.request.urlopen(request, timeout=10) as response:  # noqa: S310  (a fixed https address)
        return response.read().decode("utf-8")


def latestReleases(online: bool = True, fetch: Fetcher | None = None) -> dict[str, Version]:
    """The newest release of every Venom package. A package PyPI cannot be asked about keeps the known one."""
    releases = {name: Version.parse(version) for name, version in KNOWN_RELEASES.items()}
    if not online:
        return releases
    read = fetch or _fetch
    for name in releases:
        try:
            published = json.loads(read(f"https://pypi.org/pypi/{name}/json"))["info"]["version"]
            found = Version.tryParse(published)
        except Exception:  # noqa: BLE001  (no connection, or PyPI is down: the known release stands)
            continue
        if found is not None and found > releases[name]:
            releases[name] = found
    return releases
