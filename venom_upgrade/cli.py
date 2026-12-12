"""The command line: `venom-upgrade`, and the words `venom upgrade` prints.

    venom-upgrade                    upgrade the application in this folder
    venom-upgrade path/to/app        or the one in another folder
    venom-upgrade --dry-run          show what would change, change nothing
    venom-upgrade --to=0.0.19        stop at an earlier framework release
    venom-upgrade --skip=standards   leave out a kind of rule, or one rule by its id
    venom-upgrade --json             the report as JSON, for other tools
    venom-upgrade --repository=acme/shop
                                     upgrade a GitHub repository and open the pull request
                                     (the token is read from GITHUB_TOKEN)
"""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path
from typing import Callable

from venom_upgrade.report import Check, Report
from venom_upgrade.upgrader import NotAVenomApp, Upgrader

Printer = Callable[[str], None]


def parser() -> argparse.ArgumentParser:
    options = argparse.ArgumentParser(prog="venom-upgrade", description="Upgrade a Venom application to a newer release.")
    options.add_argument("path", nargs="?", default=".", help="the application's folder (this folder by default)")
    options.add_argument("--to", help="the framework release to upgrade to (the newest by default)")
    options.add_argument("--dry-run", action="store_true", help="show what would change without changing anything")
    options.add_argument("--only", default="", help="run only these kinds of rules or rule ids, separated by commas")
    options.add_argument("--skip", default="", help="leave out these kinds of rules or rule ids, separated by commas")
    options.add_argument("--offline", action="store_true", help="do not ask PyPI for the newest releases")
    options.add_argument("--diff", action="store_true", help="print the change to every file")
    options.add_argument("--test", action="store_true", help="run the application's tests after the upgrade")
    options.add_argument("--report", help="write the report, as Markdown, to this file")
    options.add_argument("--json", action="store_true", help="print the report as JSON")
    options.add_argument("--list", action="store_true", help="list the rules and exit")
    options.add_argument("--repository", help="a GitHub repository (owner/name) to upgrade with a pull request; needs GITHUB_TOKEN")
    options.add_argument("--base", help="with --repository: the branch to upgrade (the default branch by default)")
    return options


def _names(value: str) -> list[str]:
    return [name.strip() for name in value.split(",") if name.strip()]


def listRules(write: Printer) -> None:
    from venom_upgrade.rules import allRules

    for found in allRules():
        release = f"{found.package} {found.since}" if found.since else "every upgrade"
        write(f"{found.id:<34} {found.kind:<13} {release:<24} {found.title}")


def printReport(report: Report, write: Printer, diffs: bool = False) -> None:
    start = f"{report.fromVersion} -> " if report.fromVersion else ""
    write(f"{report.project}: {start}Venom {report.toVersion}" + ("  (dry run: nothing was changed)" if report.dryRun else ""))
    write("")
    for result in report.results:
        if not result.changes and not result.notes:
            continue
        write(f"{result.title}" + (" [breaking change]" if result.breaking else ""))
        for change in result.changes:
            target = f"{change.path} -> {change.renamedTo}" if change.renamedTo else change.path
            write(f"  {change.action:<8} {target}")
            write(f"           {change.summary}")
            if diffs and change.action != "renamed":
                for line in change.diff().splitlines():
                    write(f"    {line}")
        for note in result.notes:
            write(f"  REVIEW   {note.location or '(project)'}")
            write(f"           {note.message}")
        write("")
    for check in report.checks:
        write(f"{'ok    ' if check.passed else 'FAILED'}  {check.name}" + (f": {check.detail}" if check.detail else ""))
    write("")
    write(report.summaryLine())
    if report.hasChanges and not report.dryRun:
        write("Next: install the new versions (pip install -e .), run your tests, and commit.")


def runTests(root: Path) -> Check:
    """The application's own test suite, run the way `venom test` runs it."""
    try:
        result = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider"], cwd=root, capture_output=True,  # noqa: S603
                                text=True, timeout=1800)
    except (OSError, subprocess.TimeoutExpired) as error:
        return Check("The application's tests pass", False, str(error))
    lastLine = (result.stdout.strip().splitlines() or [""])[-1]
    return Check("The application's tests pass", result.returncode in (0, 5), lastLine)


def run(arguments: list[str] | None = None, write: Printer = print) -> int:
    options = parser().parse_args(arguments)
    if options.list:
        listRules(write)
        return 0
    if options.repository:
        return pullRequest(options, write)
    upgrader = Upgrader(options.path, to=options.to, online=not options.offline, only=_names(options.only), skip=_names(options.skip))
    try:
        report = upgrader.run(dryRun=options.dry_run)
    except (NotAVenomApp, ValueError) as error:
        write(str(error))
        return 2
    if options.test and not options.dry_run:
        report.checks.append(runTests(Path(options.path).resolve()))
    if options.report:
        Path(options.report).write_text(report.toMarkdown(), encoding="utf-8")
    if options.json:
        write(json.dumps(report.toDict(), indent=2))
    else:
        printReport(report, write, diffs=options.diff)
    return 0 if report.passed else 1


def pullRequest(options: argparse.Namespace, write: Printer) -> int:
    import os

    from venom_upgrade.github import GitHubError, openPullRequest

    token = os.environ.get("GITHUB_TOKEN", "")
    if not token:
        write("Set GITHUB_TOKEN to a token that may write to the repository and open pull requests.")
        return 2
    try:
        result = openPullRequest(options.repository, token, to=options.to, base=options.base, online=not options.offline,
                                 skip=_names(options.skip), only=_names(options.only))
    except (GitHubError, NotAVenomApp, ValueError) as error:
        write(str(error))
        return 2
    if options.json:
        write(json.dumps(result.toDict(), indent=2))
    else:
        printReport(result.report, write, diffs=options.diff)
        write(f"Pull request {'updated' if result.updated else 'opened'}: {result.url}" if result.opened
              else "No pull request was needed.")
    return 0 if result.report.passed else 1


def main() -> None:
    raise SystemExit(run())
