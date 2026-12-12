"""`venom upgrade`, run inside a Venom console. Skipped where the framework is not installed."""

import io

import pytest

from .conftest import read, write

pytest.importorskip("venom")
pytest.importorskip("venom_console")

from venom_console import Application as ConsoleApplication  # noqa: E402
from venom_console.output import Output  # noqa: E402

from venom_upgrade.commands import UpgradeCommand  # noqa: E402


@pytest.fixture
def console(app, monkeypatch):
    monkeypatch.chdir(app)
    stdout = io.StringIO()
    runner = ConsoleApplication("Test", "0", Output(stdout, io.StringIO(), color=False))
    runner._discovered = True
    runner.add(UpgradeCommand)
    return runner, stdout


def test_a_dry_run_reports_and_changes_nothing(app, console):
    runner, stdout = console
    before = read(app, "pyproject.toml")
    assert runner.run(["upgrade", "--offline", "--dry-run"]) == 0
    assert "dry run: nothing was changed" in stdout.getvalue() and "changed  pyproject.toml" in stdout.getvalue()
    assert read(app, "pyproject.toml") == before


def test_the_upgrade_runs_with_its_options_and_writes_the_report(app, console):
    runner, stdout = console
    write(app, "routes/web.py", "from venom import Route, view\n\nRoute.get('/', lambda: view('welcome'))\n")
    assert runner.run(["upgrade", "--offline", "--to=0.0.12", "--skip=standards", "--report=upgrade.md"]) == 0
    assert '"venom-framework>=0.0.12,<0.1"' in read(app, "pyproject.toml")
    assert "lambda: view('welcome')" in read(app, "routes/web.py")
    assert read(app, "upgrade.md").startswith("This pull request upgrades **Shop**")
    assert "ok      Every Python file still compiles" in stdout.getvalue()


def test_a_folder_that_is_not_a_venom_application_is_refused(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    runner = ConsoleApplication("Test", "0", Output(io.StringIO(), io.StringIO(), color=False))
    runner._discovered = True
    runner.add(UpgradeCommand)
    assert runner.run(["upgrade", "--offline"]) == 2
