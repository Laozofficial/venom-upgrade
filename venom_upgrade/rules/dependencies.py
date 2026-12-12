"""The versions the application asks for, in pyproject.toml and in requirements files."""

from __future__ import annotations

import re

from venom_upgrade.project import Requirement
from venom_upgrade.rules import Rule, Upgrade, rule
from venom_upgrade.versions import canonicalName

# Settings whose value is a name or words, never a requirement
_NOT_A_REQUIREMENT = re.compile(r"\s*(name|description|readme|keywords|authors|license|version)\s*=")
# A requirements line and the comment after it, with the spaces between them
_WITH_COMMENT = re.compile(r"^(?P<body>.*?)(?P<comment>\s+#.*)$")
_QUOTED = re.compile(r"""(?P<quote>["'])(?P<text>(?:(?!(?P=quote)).)*)(?P=quote)""")


def upgraded(requirement: Requirement, upgrade: Upgrade) -> str | None:
    """The requirement as it should be written now, or None when it already is.

    The package gets the name it has today and a range that starts at the release being upgraded
    to and ends where the release line does. Extras (`[mysql]`) and markers (`; python_version...`)
    are kept. A requirement that installs from an address is not a version range, and is left alone."""
    if not requirement.isVenom or requirement.isDirectReference:
        return None
    target = upgrade.targets.get(requirement.package)
    if target is None:
        return None
    floor = requirement.floor
    renamed = canonicalName(requirement.name) != requirement.package
    if floor is not None and floor >= target and not renamed:
        return None
    written = f"{requirement.package}{requirement.extras}{target.constraint()}"
    if requirement.marker:
        written += f"; {requirement.marker}"
    return written if written != requirement.text.strip() else None


@rule
class UpdateDependencies(Rule):
    id = "dependencies.venom-packages"
    title = "Venom packages are updated to the newest release"
    kind = "dependencies"
    explanation = ("Each Venom package the project asks for now starts at the release this upgrade was made for, "
                   "and stays inside its release line. A package written under an older name gets the name it is published under today.")
    docs = "https://venom.twelveai.app/docs/0.x/upgrade#upgrading-the-packages"

    def apply(this, upgrade: Upgrade) -> None:
        for name in upgrade.project.dependencyFiles():
            text = upgrade.project.read(name)
            changed = this._requirementsFile(text, upgrade) if name.endswith(".txt") else this._pyproject(text, upgrade)
            if changed is None:
                continue
            updated, summaries = changed
            upgrade.write(name, updated, "; ".join(summaries))
        for package, requirement in upgrade.project.venomRequirements().items():
            if requirement.isDirectReference:
                upgrade.note(f"`{requirement.text}` installs {package} from an address, not from a version range, so it was left as it is. "
                             f"To follow releases, write `{package}{requirement.extras}{upgrade.targets[package].constraint()}`.",
                             "pyproject.toml")

    def _pyproject(this, text: str, upgrade: Upgrade) -> tuple[str, list[str]] | None:
        """Every quoted string in the file that is a Venom requirement is rewritten where it stands."""
        summaries: list[str] = []

        def rewrite(found: re.Match) -> str:
            lineStart = text.rfind(chr(10), 0, found.start()) + 1
            if _NOT_A_REQUIREMENT.match(text[lineStart:found.start()]):
                return found.group(0)
            requirement = Requirement.parse(found.group("text"))
            if requirement is None or not requirement.isVenom or not this._looksLikeRequirement(requirement):
                return found.group(0)
            written = upgraded(requirement, upgrade)
            if written is None:
                return found.group(0)
            summaries.append(f"{requirement.text} is now {written}")
            return f"{found.group('quote')}{written}{found.group('quote')}"

        updated = _QUOTED.sub(rewrite, text)
        return (updated, summaries) if summaries else None

    @staticmethod
    def _looksLikeRequirement(requirement: Requirement) -> bool:
        """A quoted `venom` alone could be anything (a project name, a keyword). A requirement has a version range or extras."""
        return bool(requirement.rest or requirement.extras) or canonicalName(requirement.name) != "venom"

    def _requirementsFile(this, text: str, upgrade: Upgrade) -> tuple[str, list[str]] | None:
        summaries: list[str] = []
        lines = text.split("\n")
        for index, line in enumerate(lines):
            stripped = line.strip()
            if not stripped or stripped.startswith(("#", "-")):
                continue
            found = _WITH_COMMENT.match(line)
            body, comment = (found.group("body"), found.group("comment")) if found else (line, "")
            requirement = Requirement.parse(body.strip())
            if requirement is None or not requirement.isVenom:
                continue
            written = upgraded(requirement, upgrade)
            if written is None:
                continue
            summaries.append(f"{requirement.text} is now {written}")
            lines[index] = written + comment
        return ("\n".join(lines), summaries) if summaries else None
