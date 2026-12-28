# Changelog

All notable changes to venom-upgrade are written here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the versions follow the scheme in the
[release notes](https://venom.twelveai.app/docs/1.x/releases#versioning-scheme).

## [Unreleased]

## [1.0.0] - 2026-12-28

The first stable release. Everything documented keeps working in every 1.x release; the
[API stability page](https://venom.twelveai.app/docs/1.x/stability) says exactly what that covers.

### Added

- Rules for Venom 1.0: models without `fillable` or `guarded` get the `guarded` list that keeps what they accepted,
  `route()` and `request.url()` ask for a path where the code used one, and cache items stored without a time keep their
  hour. What only a person can judge is listed for review.

### Changed

- Knows Venom 1.0.0 and records its skeleton.

## [0.0.4] - 2026-12-22

### Changed

- Knows Venom 0.0.26, the security release: venom-framework 0.0.26, venom-orm 0.0.13, venom-auth 0.0.6,
  venom-validator 0.0.4 and venom-console 0.0.8.
- Records the venom-console 0.0.8 skeleton, so an upgrade brings `'secure': env('SESSION_SECURE_COOKIE')`
  to `config/session.py` (Secure session cookies on HTTPS) and `'trusted_proxies'` to `config/app.py`,
  merged into files you edited.

## [0.0.3] - 2026-12-21

### Changed

- Knows Venom 0.0.25.

## [0.0.2] - 2026-12-21

### Changed

- Knows Venom 0.0.24.

## [0.0.1] - 2026-12-21

The first release on PyPI.

### Added

- `venom upgrade` and the standalone `venom-upgrade` command: upgrade a Venom application to a newer release in one run, with `--dry-run`, `--to`, `--only`, `--skip`, `--diff`, `--test`, `--report`, `--offline`, `--json` and `--list`.
- Packages: every Venom package in `pyproject.toml` and `requirements*.txt` is raised to the newest release of its line. Extras and environment markers are kept; older package names are replaced with today's.
- Rules for the changes releases have made so far: templates named `.fang.php` are renamed to `.fang.html`, and imports of the names used before the first release (`piravel`, `snakeorm`) are rewritten.
- Framework files: the files `venom new` wrote are kept in step with today's skeleton. An unedited file is replaced, an edited file is merged three ways with the skeleton the application started from, and a conflict is left alone and reported. New keys are added to `.env.example`.
- Standards: routes that only show a view are written with `Route.view()`.
- Checks after every run: every Python file still compiles, `pyproject.toml` is valid, no merge conflict is left in a file.
- `venom_upgrade.github`: `openPullRequest()` clones a GitHub repository, upgrades it, pushes the branch `venom-upgrade/<release>` and opens or updates the pull request, with the report as its description. `GitHubApp` signs in as a GitHub App and gets installation tokens. `venom-upgrade --repository=owner/name` does the same from the command line with `GITHUB_TOKEN`.
- Venom 0.0.23 async: code written for 0.0.21 and 0.0.22 is moved to one name per method (`await User.findAsync(1)` becomes `await User.find(1)`, `dispatchAsync` becomes `dispatch`, `runAsync(Order.countAsync())` becomes `runAsync(lambda: Order.count())`). An `...Async` method the application defines itself is reported, not renamed.
- Knows every release up to Venom 0.0.23, venom-orm 0.0.12, venom-fang 0.0.6, venom-console 0.0.7 (and its `venom new` skeleton), venom-auth 0.0.5, venom-validator 0.0.3 and venom-ai 0.0.5.
- `Rule`, `rule` and `PythonSource` for writing a rule for a breaking change.
