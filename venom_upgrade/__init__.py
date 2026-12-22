"""venom-upgrade: move a Venom application to a newer release.

    from venom_upgrade import Upgrader

    report = Upgrader('path/to/app').run()
    print(report.toMarkdown())

The upgrade updates the packages the application asks for, rewrites code and templates for every
change a release made, and keeps the files `venom new` wrote in step with today's skeleton. It
never imports or runs the application.
"""

from venom_upgrade.project import Project, Requirement
from venom_upgrade.report import Change, Check, Note, Report
from venom_upgrade.rules import Rule, Upgrade, allRules, rule
from venom_upgrade.source import PythonSource
from venom_upgrade.upgrader import NotAVenomApp, Upgrader
from venom_upgrade.versions import Version, latestReleases

__version__ = "0.0.4"

__all__ = ["Change", "Check", "NotAVenomApp", "Note", "Project", "PythonSource", "Report", "Requirement", "Rule", "Upgrade",
           "Upgrader", "Version", "allRules", "latestReleases", "rule"]
