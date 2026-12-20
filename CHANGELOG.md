# Changelog

All notable changes to venom-upgrade are written here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the versions follow the scheme in the
[release notes](https://venom.twelveai.app/docs/0.x/releases#versioning-scheme).

## [Unreleased]

### Changed

- Knows Venom 0.0.21, venom-orm 0.0.11 and venom-ai 0.0.5.
- Knows Venom 0.0.20, venom-orm 0.0.10 and venom-console 0.0.7, and the `venom new` skeleton of console 0.0.7, which adds SQL Server.

## [0.0.1] - 2026-12-12

### Added

- `venom upgrade` and the standalone `venom-upgrade` command: upgrade a Venom application to a newer release in one run, with `--dry-run`, `--to`, `--only`, `--skip`, `--diff`, `--test`, `--report`, `--offline`, `--json` and `--list`.
- Packages: every Venom package in `pyproject.toml` and `requirements*.txt` is raised to the newest release of its line. Extras and environment markers are kept; older package names are replaced with today's.
- Rules for the changes releases have made so far: templates named `.fang.php` are renamed to `.fang.html`, and imports of the names used before the first release (`piravel`, `snakeorm`) are rewritten.
- Framework files: the files `venom new` wrote are kept in step with today's skeleton. An unedited file is replaced, an edited file is merged three ways with the skeleton the application started from, and a conflict is left alone and reported. New keys are added to `.env.example`.
- Standards: routes that only show a view are written with `Route.view()`.
- Checks after every run: every Python file still compiles, `pyproject.toml` is valid, no merge conflict is left in a file.
- `venom_upgrade.github`: `openPullRequest()` clones a GitHub repository, upgrades it, pushes the branch `venom-upgrade/<release>` and opens or updates the pull request, with the report as its description. `GitHubApp` signs in as a GitHub App and gets installation tokens. `venom-upgrade --repository=owner/name` does the same from the command line with `GITHUB_TOKEN`.
- `Rule`, `rule` and `PythonSource` for writing a rule for a breaking change.
