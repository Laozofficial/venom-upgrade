"""`venom upgrade`: the same upgrade, as a command of the application's own console."""

from __future__ import annotations

from pathlib import Path

from venom.console import Command

from venom_upgrade import cli
from venom_upgrade.upgrader import NotAVenomApp, Upgrader


class UpgradeCommand(Command):
    signature = ("upgrade {--to= : The framework release to upgrade to (the newest by default)} "
                 "{--dry-run : Show what would change without changing anything} "
                 "{--only= : Run only these kinds of rules or rule ids, separated by commas} "
                 "{--skip= : Leave out these kinds of rules or rule ids, separated by commas} "
                 "{--offline : Do not ask PyPI for the newest releases} "
                 "{--diff : Print the change to every file} "
                 "{--test : Run the application's tests after the upgrade} "
                 "{--report= : Write the report, as Markdown, to this file}")
    description = "Upgrade this application to a newer Venom release: packages, code and framework files"

    def handle(this) -> int:
        dryRun = bool(this.option("dry-run"))
        upgrader = Upgrader(Path.cwd(), to=this.option("to") or None, online=not this.option("offline"),
                            only=cli._names(str(this.option("only") or "")), skip=cli._names(str(this.option("skip") or "")))
        try:
            report = upgrader.run(dryRun=dryRun)
        except (NotAVenomApp, ValueError) as error:
            this.error(str(error))
            return 2
        if this.option("test") and not dryRun:
            report.checks.append(cli.runTests(Path.cwd()))
        if this.option("report"):
            Path(str(this.option("report"))).write_text(report.toMarkdown(), encoding="utf-8")
        cli.printReport(report, this.line, diffs=bool(this.option("diff")))
        return 0 if report.passed else 1
