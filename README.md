# venom-upgrade

Upgrade a [Venom](https://github.com/Laozofficial/venom) application to a newer release, as one change you can review.

```shell
pip install venom-upgrade
venom upgrade --dry-run     # see what would change
venom upgrade               # change it
```

One run does three things:

- **Packages.** Every Venom package the project asks for, in `pyproject.toml` and in `requirements*.txt`, is raised to the newest release of its line. Extras such as `venom-orm[mysql]` and environment markers are kept, and a package written under an older name gets the name it has today.
- **Code and templates.** For every change a release made, a rule rewrites the code that depended on the old behaviour: renamed imports, renamed methods, templates that must be renamed. Only the characters that must change are changed; your formatting, comments and line endings stay as they are.
- **Framework files.** The files `venom new` wrote (config, bootstrap, the front controller, the ignore files) are kept in step with what a new application gets. A file you never edited is replaced. A file you edited keeps your edits and gains Venom's changes, merged the way git merges two branches. When both sides changed the same lines, the file is left alone and the report says so.

Then it checks the result: every Python file still compiles, `pyproject.toml` is still valid, no merge conflict was left behind. `--test` also runs your test suite.

The upgrade never imports or runs your application. It needs nothing but Python, so it works on a project whose own packages are missing or broken.

## The command

| Option | What it does |
| --- | --- |
| `--dry-run` | Show what would change. Nothing is written. |
| `--to=0.0.19` | Stop at an earlier framework release. |
| `--only=dependencies` | Run only some kinds of rules, or single rules by id. |
| `--skip=standards` | Leave out some kinds of rules, or single rules by id. |
| `--diff` | Print the change to every file. |
| `--test` | Run the application's tests after the upgrade. |
| `--report=upgrade.md` | Write the report as Markdown. |
| `--offline` | Do not ask PyPI for the newest releases. |

The kinds are `dependencies`, `code`, `templates`, `skeleton` and `standards`. `venom-upgrade --list` shows every rule with its id and the release it belongs to.

Outside an application, or when `venom` itself will not start, use the standalone command: `venom-upgrade path/to/app`.

## As a pull request

```shell
GITHUB_TOKEN=... venom-upgrade --repository=acme/shop
```

The repository is cloned, upgraded and pushed to the branch `venom-upgrade/<release>`, and a pull request is opened whose description is the report: what changed and why, the checks that ran, and a checklist of anything left for a person. Running it again updates the same pull request.

From code, as a GitHub App:

```python
from venom_upgrade.github import GitHubApp, openPullRequest

app = GitHubApp(appId, privateKey)          # pip install 'venom-upgrade[github]'
token = app.installationToken(installationId)
result = openPullRequest('acme/shop', token)
print(result.url)
```

## Writing a rule

Every breaking change in Venom ships with a rule here, so the upgrade can carry applications across it.

```python
from venom_upgrade import Rule, rule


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
```

A rule with `since` runs for applications written against an older release of that package. `upgrade.python(path)` gives a `PythonSource` with `renameModule`, `renameImported`, `renameMethod`, `renameFunction`, `renameKeyword`, `renameString`, `addImport`, `removeImported`, `calls` and `replaceNode`. When a use cannot be rewritten with certainty, call `upgrade.note(message, path, line)`: it becomes a checklist item in the report instead of a guess in the code.

After a release of venom-console, record its skeleton: `python tools/build_skeletons.py ../venom-console`.

## License

MIT.
