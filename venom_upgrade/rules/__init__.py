"""Upgrade rules: one small class for each thing an upgrade does.

A rule belongs to the release that made it necessary (`since`) and runs for every application that
was written against an older release. A rule with no `since` runs on every upgrade: the dependency
update and the standards are like that.

Writing a rule::

    from venom_upgrade.rules import Rule, rule

    @rule
    class RenameFlashNow(Rule):
        id = 'framework.flash-now'
        title = 'session.flashNow() is now session.now()'
        package = 'venom-framework'
        since = '0.1.0'
        breaking = True
        explanation = 'Venom 0.1.0 renamed flashNow() to now(), as Laravel names it.'

        def apply(this, upgrade):
            for path in upgrade.project.pythonFiles():
                source = upgrade.python(path)
                source.renameMethod('flashNow', 'now', on=('session',))
                upgrade.save(source, 'flashNow() renamed to now()')
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Any

from venom_upgrade.project import Project
from venom_upgrade.report import Change, Note, RuleResult
from venom_upgrade.versions import Version

if TYPE_CHECKING:
    from venom_upgrade.source import PythonSource

KINDS = ("dependencies", "code", "templates", "skeleton", "standards")


class Rule:
    id: str = ""
    title: str = ""
    kind: str = "code"
    # The package and the release whose change this rule answers. None: every upgrade.
    package: str = "venom-framework"
    since: str | None = None
    breaking: bool = False
    explanation: str = ""
    docs: str | None = None

    def applies(this, upgrade: "Upgrade") -> bool:
        """Whether the application was written against a release older than this rule's."""
        if this.since is None:
            return True
        written = upgrade.writtenAgainst(this.package)
        target = upgrade.targets.get(this.package)
        if target is not None and target < Version.parse(this.since):
            return False
        return written is None or written < Version.parse(this.since)

    def apply(this, upgrade: "Upgrade") -> None:
        raise NotImplementedError


_RULES: list[type[Rule]] = []


def rule(cls: type[Rule]) -> type[Rule]:
    """Register a rule. Rules run in the order they were registered, oldest release first within a kind."""
    if not cls.id:
        raise ValueError(f"{cls.__name__} needs an id.")
    if cls.kind not in KINDS:
        raise ValueError(f"{cls.__name__}.kind must be one of {', '.join(KINDS)}.")
    if any(existing.id == cls.id for existing in _RULES):
        raise ValueError(f"A rule with the id [{cls.id}] is already registered.")
    _RULES.append(cls)
    return cls


def allRules() -> list[type[Rule]]:
    from venom_upgrade.rules import code, dependencies, skeleton, standards, templates  # noqa: F401  (registers them)

    def order(cls: type[Rule]) -> tuple:
        return (KINDS.index(cls.kind), Version.parse(cls.since).parts if cls.since else (0,), _RULES.index(cls))

    return sorted(_RULES, key=order)


@dataclass
class Upgrade:
    """What a rule works with: the project, the releases being upgraded to, and a place to record changes."""

    project: Project
    targets: dict[str, Version]
    written: dict[str, Version | None] = field(default_factory=dict)
    options: dict[str, Any] = field(default_factory=dict)
    result: RuleResult | None = None

    def writtenAgainst(this, package: str) -> Version | None:
        """The release of a package the application was written against, from its dependencies."""
        return this.written.get(package)

    # Recording --------------------------------------------------------------------------------------

    def _record(this, change: Change) -> None:
        assert this.result is not None
        change.rule = this.result.id
        this.result.changes.append(change)

    def write(this, path: str, text: str, summary: str) -> bool:
        """Write a file. Records a change when the text is new; returns whether anything changed."""
        existed = this.project.exists(path)
        before = this.project.read(path) if existed else None
        if before == text:
            return False
        this.project.write(path, text)
        this._record(Change("", path, "changed" if existed else "created", summary, before, text))
        return True

    def save(this, source: "PythonSource", summary: str) -> bool:
        """Write a Python file a rule has edited, when the edits changed it."""
        return this.write(source.path, source.text, summary) if source.changed else False

    def rename(this, path: str, renamed: str, summary: str) -> None:
        this.project.rename(path, renamed)
        this._record(Change("", path, "renamed", summary, renamedTo=renamed))

    def remove(this, path: str, summary: str) -> None:
        before = this.project.read(path)
        this.project.delete(path)
        this._record(Change("", path, "removed", summary, before, None))

    def note(this, message: str, path: str | None = None, line: int | None = None) -> None:
        """Leave something for a person: what was found, and what to do about it."""
        assert this.result is not None
        this.result.notes.append(Note(this.result.id, message, path, line))

    # Reading ----------------------------------------------------------------------------------------

    def python(this, path: str) -> "PythonSource":
        from venom_upgrade.source import PythonSource

        return PythonSource(path, this.project.read(path))
