"""What an upgrade did: the changes it made, the things left for a person, and the checks it ran."""

from __future__ import annotations

import difflib
from dataclasses import dataclass, field
from typing import Any


@dataclass
class Change:
    """One file the upgrade created, changed, renamed or removed."""

    rule: str
    path: str
    action: str  # created | changed | renamed | removed
    summary: str
    before: str | None = None
    after: str | None = None
    renamedTo: str | None = None

    def diff(this, context: int = 3) -> str:
        if this.action == "renamed":
            return f"renamed {this.path} -> {this.renamedTo}"
        before = (this.before or "").splitlines(keepends=True)
        after = (this.after or "").splitlines(keepends=True)
        lines = difflib.unified_diff(before, after, f"a/{this.path}", f"b/{this.path}", n=context)
        return "".join(line if line.endswith("\n") else line + "\n" for line in lines)


@dataclass
class Note:
    """Something the upgrade could not safely do alone, with what to do about it."""

    rule: str
    message: str
    path: str | None = None
    line: int | None = None

    @property
    def location(this) -> str:
        if this.path is None:
            return ""
        return f"{this.path}:{this.line}" if this.line else this.path


@dataclass
class Check:
    name: str
    passed: bool
    detail: str = ""


@dataclass
class RuleResult:
    id: str
    title: str
    kind: str
    since: str | None
    breaking: bool
    explanation: str
    docs: str | None
    changes: list[Change] = field(default_factory=list)
    notes: list[Note] = field(default_factory=list)


@dataclass
class Report:
    project: str
    fromVersion: str | None
    toVersion: str
    results: list[RuleResult] = field(default_factory=list)
    checks: list[Check] = field(default_factory=list)
    dryRun: bool = False

    @property
    def changes(this) -> list[Change]:
        return [change for result in this.results for change in result.changes]

    @property
    def notes(this) -> list[Note]:
        return [note for result in this.results for note in result.notes]

    @property
    def changedFiles(this) -> list[str]:
        paths: list[str] = []
        for change in this.changes:
            for path in (change.path, change.renamedTo):
                if path and path not in paths:
                    paths.append(path)
        return paths

    @property
    def hasChanges(this) -> bool:
        return bool(this.changes)

    @property
    def passed(this) -> bool:
        return all(check.passed for check in this.checks)

    def toDict(this) -> dict[str, Any]:
        return {
            "project": this.project,
            "from": this.fromVersion,
            "to": this.toVersion,
            "dry_run": this.dryRun,
            "passed": this.passed,
            "files": this.changedFiles,
            "rules": [
                {
                    "id": result.id, "title": result.title, "kind": result.kind, "since": result.since, "breaking": result.breaking,
                    "changes": [{"path": change.path, "action": change.action, "summary": change.summary, "renamed_to": change.renamedTo}
                                for change in result.changes],
                    "notes": [{"path": note.path, "line": note.line, "message": note.message} for note in result.notes],
                }
                for result in this.results if result.changes or result.notes
            ],
            "checks": [{"name": check.name, "passed": check.passed, "detail": check.detail} for check in this.checks],
        }

    # Words ------------------------------------------------------------------------------------------

    def title(this) -> str:
        return f"Upgrade to Venom {this.toVersion}"

    def summaryLine(this) -> str:
        files = len(this.changedFiles)
        if not files and not this.notes:
            return f"{this.project} is already up to date with Venom {this.toVersion}."
        words = f"{files} file{'s' if files != 1 else ''} changed"
        if this.notes:
            words += f", {len(this.notes)} thing{'s' if len(this.notes) != 1 else ''} to review by hand"
        return words + "."

    def toMarkdown(this, diffs: bool = False) -> str:
        """The body of the pull request: what changed and why, what to check, and what is left."""
        start = f"from {this.fromVersion} " if this.fromVersion else ""
        lines = [f"This pull request upgrades **{this.project}** {start}to **Venom {this.toVersion}**.", "", this.summaryLine(), ""]

        if this.notes:
            lines += ["## Review by hand", "",
                      "These could not be changed safely by a tool. Each one says what to do.", ""]
            for note in this.notes:
                where = f"`{note.location}`: " if note.location else ""
                lines.append(f"- [ ] {where}{note.message}")
            lines.append("")

        applied = [result for result in this.results if result.changes]
        if applied:
            lines += ["## What changed", ""]
            for result in applied:
                release = f" (Venom {result.since})" if result.since else ""
                flag = " **breaking change**" if result.breaking else ""
                lines += [f"### {result.title}{release}{flag}", "", result.explanation, ""]
                if result.docs:
                    lines += [f"Documentation: {result.docs}", ""]
                for change in result.changes:
                    target = f"`{change.path}` to `{change.renamedTo}`" if change.renamedTo else f"`{change.path}`"
                    lines.append(f"- {target}: {change.summary}")
                lines.append("")
                if diffs:
                    for change in result.changes:
                        text = change.diff()
                        if text and change.action != "renamed":
                            lines += ["```diff", text.rstrip("\n"), "```", ""]

        if this.checks:
            lines += ["## Checks", ""]
            for check in this.checks:
                mark = "passed" if check.passed else "FAILED"
                detail = f": {check.detail}" if check.detail else ""
                lines.append(f"- {check.name}: {mark}{detail}")
            lines.append("")

        lines += ["## Before you merge", "",
                  "1. Install the new versions: `pip install -e .` (or `pip install -r requirements.txt`).",
                  "2. Run your tests: `venom test`.",
                  "3. Run `venom migrate` if the upgrade added a migration.", "",
                  "Made by [venom-upgrade](https://venom.twelveai.app/docs/0.x/upgrade). "
                  "Run it yourself at any time with `venom upgrade`."]
        return "\n".join(lines).rstrip() + "\n"
