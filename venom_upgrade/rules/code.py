"""Changes to the application's Python code that a release made necessary."""

from __future__ import annotations

from venom_upgrade.rules import Rule, Upgrade, rule
from venom_upgrade.versions import RENAMED_MODULES


@rule
class RenamedModules(Rule):
    id = "code.renamed-modules"
    title = "Imports use the packages' present names"
    kind = "code"
    since = "0.0.1"
    breaking = True
    explanation = ("Before its first release the framework and its packages had other names. Code that still imports "
                   "`piravel` or `snakeorm` now imports `venom` and `venomorm`.")

    def applies(this, upgrade: Upgrade) -> bool:
        # Old names can survive in an app whatever version it asks for today, and the check is cheap
        return True

    def apply(this, upgrade: Upgrade) -> None:
        for path in upgrade.project.pythonFiles():
            text = upgrade.project.read(path)
            if not any(old in text for old in RENAMED_MODULES):
                continue
            source = upgrade.python(path)
            if not source.valid:
                upgrade.note("This file does not parse as Python, so its imports were not checked.", path)
                continue
            renamed = [f"{old} is now {new}" for old, new in RENAMED_MODULES.items() if source.renameModule(old, new)]
            if renamed:
                upgrade.save(source, "; ".join(renamed))
