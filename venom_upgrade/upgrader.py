"""Run an upgrade: choose the rules that apply, run them, and check what they left behind."""

from __future__ import annotations

import shutil
import tempfile
import tomllib
from pathlib import Path
from typing import Iterable

from venom_upgrade.project import SKIPPED_FOLDERS, Project
from venom_upgrade.report import Check, Report, RuleResult
from venom_upgrade.rules import KINDS, Rule, Upgrade, allRules
from venom_upgrade.versions import KNOWN_RELEASES, Fetcher, Version, latestReleases


class NotAVenomApp(Exception):
    pass


class Upgrader:
    """Upgrader('path/to/app').run() upgrades the application in place and returns the report.

    `to` is the framework release to upgrade to (the newest by default). `only` and `skip` name
    kinds of rules (dependencies, code, templates, skeleton, standards) or single rule ids.
    Nothing in the application is imported or run: files are read, edited as text and compiled
    to check they still parse.
    """

    def __init__(this, root: str | Path, to: str | None = None, online: bool = True, only: Iterable[str] | None = None,
                 skip: Iterable[str] | None = None, fetch: Fetcher | None = None, rules: list[type[Rule]] | None = None) -> None:
        this.root = Path(root).resolve()
        this.to = Version.parse(to) if to else None
        this.online = online
        this.only = set(only or [])
        this.skip = set(skip or [])
        this.fetch = fetch
        this.rules = rules

    # Planning ---------------------------------------------------------------------------------------

    def targets(this) -> dict[str, Version]:
        releases = latestReleases(this.online, this.fetch)
        if this.to is not None:
            releases["venom-framework"] = this.to
        return releases

    def selected(this) -> list[type[Rule]]:
        chosen = []
        for candidate in (this.rules if this.rules is not None else allRules()):
            names = {candidate.kind, candidate.id}
            if this.only and not names & this.only:
                continue
            if names & this.skip:
                continue
            chosen.append(candidate)
        return chosen

    @staticmethod
    def kinds() -> tuple[str, ...]:
        return KINDS

    # Running ----------------------------------------------------------------------------------------

    def run(this, dryRun: bool = False) -> Report:
        if not this.root.is_dir():
            raise NotAVenomApp(f"{this.root} is not a folder.")
        if dryRun:
            with tempfile.TemporaryDirectory() as folder:
                copy = Path(folder) / this.root.name
                shutil.copytree(this.root, copy, ignore=shutil.ignore_patterns(*SKIPPED_FOLDERS))
                report = this._run(Project(copy))
            report.dryRun = True
            return report
        return this._run(Project(this.root))

    def _run(this, project: Project) -> Report:
        if not project.isVenomApp:
            raise NotAVenomApp(f"{this.root} is not a Venom application: it has no app/ and routes/ folders.")
        targets = this.targets()
        written = {package: (requirement.floor if not requirement.isDirectReference else None)
                   for package, requirement in project.venomRequirements().items()}
        started = written.get("venom-framework")
        report = Report(project.name, str(started) if started else None, str(targets["venom-framework"]))
        brokenBefore = set(_filesThatDoNotCompile(project))
        upgrade = Upgrade(project, targets, {package: written.get(package) for package in KNOWN_RELEASES})
        for chosen in this.selected():
            instance = chosen()
            if not instance.applies(upgrade):
                continue
            result = RuleResult(instance.id, instance.title, instance.kind, instance.since, instance.breaking,
                                instance.explanation, instance.docs)
            upgrade.result = result
            try:
                instance.apply(upgrade)
            except Exception as error:  # noqa: BLE001  (one rule that fails must not stop the others)
                upgrade.note(f"This step could not finish ({type(error).__name__}: {error}). Nothing it had not already "
                             "written was changed. Please report it: https://github.com/Laozofficial/venom-upgrade/issues")
            report.results.append(result)
        report.checks = this._checks(project, brokenBefore, report)
        return report

    @staticmethod
    def _checks(project: Project, brokenBefore: set[str], report: Report) -> list[Check]:
        newlyBroken = [path for path in _filesThatDoNotCompile(project) if path not in brokenBefore]
        checks = [Check("Every Python file still compiles", not newlyBroken, ", ".join(newlyBroken))]
        if project.exists("pyproject.toml"):
            try:
                tomllib.loads(project.read("pyproject.toml"))
                checks.append(Check("pyproject.toml is valid", True))
            except tomllib.TOMLDecodeError as error:
                checks.append(Check("pyproject.toml is valid", False, str(error)))
        leftovers = [path for path in project.files(".orig", ".rej")]
        conflicts = [path for path in report.changedFiles if project.exists(path) and _hasConflictMarkers(project, path)]
        checks.append(Check("No merge conflict was left in a file", not conflicts and not leftovers, ", ".join(conflicts + leftovers)))
        return checks


def _filesThatDoNotCompile(project: Project) -> list[str]:
    """Python files with a syntax error. The code is compiled, never run."""
    broken = []
    for path in project.pythonFiles():
        try:
            compile(project.read(path), path, "exec", dont_inherit=True)
        except (SyntaxError, ValueError, UnicodeDecodeError):
            broken.append(path)
    return broken


def _hasConflictMarkers(project: Project, path: str) -> bool:
    try:
        text = project.read(path)
    except UnicodeDecodeError:
        return False
    return any(line.startswith(("<<<<<<< ", ">>>>>>> ")) for line in text.splitlines())
