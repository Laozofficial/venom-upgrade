"""Upgrading an application: packages, code, templates, framework files and standards."""

import json

import pytest

from venom_upgrade import NotAVenomApp, Rule, Upgrader
from venom_upgrade.cli import run
from venom_upgrade.project import Project
from venom_upgrade.rules.skeleton import Skeleton, skeletons

from .conftest import fakePyPI, read, write, writeApp


def upgrade(app, **options):
    return Upgrader(app, fetch=fakePyPI, **options).run()


def changesOf(report, ruleId):
    return {change.path: change for result in report.results if result.id == ruleId for change in result.changes}


# Packages -------------------------------------------------------------------------------------------

def test_venom_packages_are_raised_to_the_newest_release_and_everything_else_is_kept(app):
    write(app, "pyproject.toml", (
        '[project]\n'
        'name = "venom-orm"\n'
        'keywords = ["venom"]\n'
        'dependencies = [\n'
        '    "venom-framework>=0.0.4,<0.1",   # the framework\n'
        "    'venom-orm[mysql]>=0.0.2,<0.1',\n"
        '    "venom-fang>=0.0.6,<0.1",\n'
        '    "venomorm>=0.0.1",\n'
        '    "venom-ai[anthropic]>=0.0.1,<0.1; python_version >= \'3.12\'",\n'
        '    "requests>=2",\n'
        ']\n'
    ))
    report = upgrade(app)

    assert read(app, "pyproject.toml") == (
        '[project]\n'
        'name = "venom-orm"\n'
        'keywords = ["venom"]\n'
        'dependencies = [\n'
        '    "venom-framework>=0.0.26,<0.1",   # the framework\n'
        "    'venom-orm[mysql]>=0.0.13,<0.1',\n"
        '    "venom-fang>=0.0.6,<0.1",\n'
        '    "venom-orm>=0.0.13,<0.1",\n'
        '    "venom-ai[anthropic]>=0.0.5,<0.1; python_version >= \'3.12\'",\n'
        '    "requests>=2",\n'
        ']\n'
    )
    assert report.fromVersion == "0.0.4" and report.toVersion == "0.0.26"


def test_requirements_files_are_updated_and_an_install_from_an_address_is_left_with_a_note(app):
    write(app, "requirements.txt", "# pinned by hand\nvenom-framework>=0.0.3,<0.1  # web\n-r other.txt\nflask\n")
    write(app, "pyproject.toml", '[project]\nname = "shop"\ndependencies = ["venom-orm @ git+https://github.com/Laozofficial/venom-orm.git@0.x"]\n')
    report = upgrade(app)

    assert read(app, "requirements.txt") == "# pinned by hand\nvenom-framework>=0.0.26,<0.1  # web\n-r other.txt\nflask\n"
    assert "git+https://github.com/Laozofficial/venom-orm.git@0.x" in read(app, "pyproject.toml")
    assert any("installs venom-orm from an address" in note.message for note in report.notes)


def test_to_stops_at_an_earlier_framework_release(app):
    upgrade(app, to="0.0.12")
    assert '"venom-framework>=0.0.12,<0.1"' in read(app, "pyproject.toml")


# Code and templates ---------------------------------------------------------------------------------

def test_templates_named_fang_php_are_renamed(app):
    write(app, "resources/views/posts/index.fang.php", "<h1>Posts</h1>\n")
    write(app, "resources/views/both.fang.php", "old\n")
    write(app, "resources/views/both.fang.html", "new\n")
    report = upgrade(app)

    assert read(app, "resources/views/posts/index.fang.html") == "<h1>Posts</h1>\n"
    assert not (app / "resources/views/posts/index.fang.php").exists()
    assert (app / "resources/views/both.fang.php").exists() and read(app, "resources/views/both.fang.html") == "new\n"
    renamed = changesOf(report, "templates.fang-html")
    assert renamed["resources/views/posts/index.fang.php"].renamedTo == "resources/views/posts/index.fang.html"
    assert any(note.path == "resources/views/both.fang.php" for note in report.notes)


def test_imports_of_the_old_package_names_are_rewritten(app):
    write(app, "app/Http/Controllers/PostController.py", "from piravel import Controller, view\nfrom snakeorm import Model\n\n\nclass PostController(Controller):\n    pass\n")
    upgrade(app)
    assert read(app, "app/Http/Controllers/PostController.py").startswith("from venom import Controller, view\nfrom venomorm import Model\n")


def test_routes_that_only_show_a_view_become_route_view(app):
    write(app, "routes/web.py", (
        "from venom import Route, view\n"
        "\n"
        "Route.get('/', lambda: view('welcome')).name('home')\n"
        "Route.get('/about', lambda: view('about', {'team': 3}))\n"
        "Route.get('/posts/{post}', lambda post: view('posts.show', {'post': post}))\n"
        "Route.get('/terms', lambda: view(page))\n"
    ))
    upgrade(app)
    assert read(app, "routes/web.py") == (
        "from venom import Route, view\n"
        "\n"
        "Route.view('/', 'welcome').name('home')\n"
        "Route.view('/about', 'about', {'team': 3})\n"
        "Route.get('/posts/{post}', lambda post: view('posts.show', {'post': post}))\n"
        "Route.get('/terms', lambda: view(page))\n"
    )

    write(app, "routes/web.py", "from venom import Route, view\n\nRoute.get('/', lambda: view('welcome'))\n")
    upgrade(app)
    assert read(app, "routes/web.py") == "from venom import Route\n\nRoute.view('/', 'welcome')\n"


def test_async_calls_lose_their_async_names_and_keep_their_await(app):
    write(app, "app/Http/Controllers/PostController.py", (
        "import asyncio\n"
        "from venom import Cache, Controller, dispatchAsync, public\n"
        "from app.Models.Post import Post\n"
        "\n"
        "\n"
        "class PostController(Controller):\n"
        "    @public\n"
        "    async def index(this, request):\n"
        "        data = await request.validateAsync({'title': 'required'})\n"
        "        posts = await Post.where('published', True).paginateAsync(15)  # newest first\n"
        "        await Cache.putAsync('seen', True, 60)\n"
        "        await dispatchAsync(Notify(posts))\n"
        "        return await asyncio.gather(Post.countAsync(), Cache.getAsync('seen'))\n"
    ))
    write(app, "app/Console/Commands/CountPosts.py", (
        "import asyncio\n"
        "from venom.support.asynchronous import runAsync\n"
        "\n"
        "total = runAsync(Post.query().countAsync())\n"
        "again = asyncio.run(Post.query().countAsync())\n"
    ))
    report = upgrade(app)

    assert read(app, "app/Http/Controllers/PostController.py") == (
        "import asyncio\n"
        "from venom import Cache, Controller, dispatch, public\n"
        "from app.Models.Post import Post\n"
        "\n"
        "\n"
        "class PostController(Controller):\n"
        "    @public\n"
        "    async def index(this, request):\n"
        "        data = await request.validate({'title': 'required'})\n"
        "        posts = await Post.where('published', True).paginate(15)  # newest first\n"
        "        await Cache.put('seen', True, 60)\n"
        "        await dispatch(Notify(posts))\n"
        "        return await asyncio.gather(Post.count(), Cache.get('seen'))\n"
    )
    assert read(app, "app/Console/Commands/CountPosts.py") == (
        "import asyncio\n"
        "from venom.support.asynchronous import runAsync\n"
        "\n"
        "total = runAsync(lambda: Post.query().count())\n"
        "again = runAsync(lambda: Post.query().count())\n"
    )
    notes = [note.message for result in report.results for note in result.notes if result.id == "code.async-names"]
    assert any("venom check:async" in note for note in notes)


def test_async_names_the_app_defines_itself_are_left_with_a_note(app):
    write(app, "app/Cache/RedisClusterStore.py", (
        "from venom import dispatch, dispatchAsync, runAsync\n"
        "\n"
        "\n"
        "class RedisClusterStore:\n"
        "    async def getAsync(this, key):\n"
        "        return await this.client.get(key)\n"
        "\n"
        "    async def warm(this):\n"
        "        await this.getAsync('a')\n"
        "        await this.client.putAsync('b', 1)\n"
        "        await dispatchAsync(Warmed())\n"
        "        dispatch(Other())\n"
        "\n"
        "    def middleware(this):\n"
        "        return this.handleAsync, runAsync\n"
    ))
    report = upgrade(app)

    assert read(app, "app/Cache/RedisClusterStore.py") == (
        "from venom import dispatch, runAsync\n"
        "\n"
        "\n"
        "class RedisClusterStore:\n"
        "    async def getAsync(this, key):\n"
        "        return await this.client.get(key)\n"
        "\n"
        "    async def warm(this):\n"
        "        await this.getAsync('a')\n"
        "        await this.client.put('b', 1)\n"
        "        await dispatch(Warmed())\n"
        "        dispatch(Other())\n"
        "\n"
        "    def middleware(this):\n"
        "        return this.handleAsync, runAsync\n"
    )
    notes = [note for result in report.results for note in result.notes if result.id == "code.async-names"]
    assert any(note.path == "app/Cache/RedisClusterStore.py" and note.line == 5 and "_getAsync" in note.message
               for note in notes)


def test_an_app_already_on_venom_0_0_23_keeps_names_that_merely_end_in_async(app):
    write(app, "pyproject.toml", '[project]\nname = "shop"\ndependencies = ["venom-framework>=0.0.23,<0.1", "venom-orm>=0.0.12,<0.1"]\n')
    write(app, "app/helpers.py", "value = thing.getAsync()\n")
    upgrade(app)
    assert read(app, "app/helpers.py") == "value = thing.getAsync()\n"


# Framework files ------------------------------------------------------------------------------------

def test_a_framework_file_nobody_edited_is_replaced_and_new_ones_are_added(app):
    latest = Skeleton(Project(writeApp(app.parent / "fresh", release=skeletons()["releases"][-1])))
    report = upgrade(app)

    changed = changesOf(report, "skeleton.framework-files")
    assert read(app, ".gitignore") == latest.text(".gitignore", latest.latest)
    assert changed[".gitignore"].action == "changed" and "not edited" in changed[".gitignore"].summary
    assert changed["package.json"].action == "created" and (app / "vite.config.js").exists()


def test_an_edited_framework_file_keeps_its_edits_and_gains_venoms_changes(app):
    mine = read(app, ".gitignore").replace(".venv/\n", ".venv/\n.idea/\n", 1)
    write(app, ".gitignore", mine)
    report = upgrade(app)

    merged = read(app, ".gitignore")
    assert ".idea/\n" in merged and "node_modules/\n" in merged and "<<<<<<<" not in merged
    assert "merged in" in changesOf(report, "skeleton.framework-files")[".gitignore"].summary


def test_an_edit_on_the_lines_venom_changed_is_left_alone_with_a_note(app):
    mine = read(app, ".gitignore") + "my-own-folder/\n"
    write(app, ".gitignore", mine)
    report = upgrade(app)

    assert read(app, ".gitignore") == mine
    assert any(note.path == ".gitignore" and "you changed the same lines" in note.message for note in report.notes)
    assert report.passed


def test_what_the_developer_wrote_or_deleted_is_never_brought_back(app):
    write(app, "routes/web.py", "from venom import Route\n\nRoute.get('/', home)\n")
    write(app, "app/Models/User.py", "# my own user model\n")
    write(app, "config/logging.py", read(app, "config/logging.py").replace("'debug'", "'warning'"))
    (app / "config/mail.py").unlink()
    (app / "resources/views/welcome.fang.html").unlink()
    upgrade(app)

    assert read(app, "routes/web.py") == "from venom import Route\n\nRoute.get('/', home)\n"
    assert read(app, "app/Models/User.py") == "# my own user model\n"
    assert "'warning'" in read(app, "config/logging.py")
    assert not (app / "config/mail.py").exists() and not (app / "resources/views/welcome.fang.html").exists()


def test_env_example_gains_the_keys_venom_added_and_keeps_every_line(tmp_path):
    app = writeApp(tmp_path / "shop", database="mysql")
    mine = read(app, ".env.example").replace("APP_NAME=Shop", "APP_NAME=Shop\nSTRIPE_KEY=").replace("DB_HOST=127.0.0.1", "DB_HOST=db.internal")
    write(app, ".env.example", mine)
    latest = Skeleton(Project(writeApp(tmp_path / "fresh", release=skeletons()["releases"][-1], database="mysql")))
    newKeys = {line.split("=")[0] for line in latest.text(".env.example", latest.latest, "mysql").splitlines() if "=" in line} \
        - {line.split("=")[0] for line in mine.splitlines() if "=" in line}
    upgrade(app)

    after = read(app, ".env.example")
    assert after.startswith(mine) and "STRIPE_KEY=" in after and "DB_HOST=db.internal" in after
    assert all(f"{key}=" in after for key in newKeys)


def test_an_app_made_today_has_nothing_to_upgrade_but_its_packages(newApp):
    report = upgrade(newApp)
    assert set(report.changedFiles) <= {"pyproject.toml"}
    assert not upgrade(newApp).hasChanges


# The run as a whole ---------------------------------------------------------------------------------

def test_line_endings_are_kept(app):
    for path in ("pyproject.toml", "routes/web.py", ".gitignore"):
        write(app, path, read(app, path).replace("\n", "\r\n"))
    write(app, "routes/web.py", "from venom import Route, view\r\n\r\nRoute.get('/', lambda: view('welcome'))\r\n")
    upgrade(app)

    assert read(app, "routes/web.py") == "from venom import Route\r\n\r\nRoute.view('/', 'welcome')\r\n"
    for path in ("pyproject.toml", ".gitignore"):
        assert "\r\n" in read(app, path) and "\n" not in read(app, path).replace("\r\n", "")


def test_a_dry_run_reports_everything_and_changes_nothing(app):
    write(app, "resources/views/about.fang.php", "<h1>About</h1>\n")
    before = {path.relative_to(app).as_posix(): path.read_bytes() for path in app.rglob("*") if path.is_file()}
    report = Upgrader(app, fetch=fakePyPI).run(dryRun=True)

    assert report.dryRun and "pyproject.toml" in report.changedFiles and "resources/views/about.fang.html" in report.changedFiles
    assert {path.relative_to(app).as_posix(): path.read_bytes() for path in app.rglob("*") if path.is_file()} == before


def test_running_it_twice_changes_nothing_the_second_time(app):
    write(app, "routes/web.py", "from venom import Route, view\n\nRoute.get('/', lambda: view('welcome'))\n")
    assert upgrade(app).hasChanges
    second = upgrade(app)
    assert not second.hasChanges and second.passed and "already up to date" in second.summaryLine()


def test_kinds_of_rules_and_single_rules_can_be_chosen_or_left_out(app):
    write(app, "routes/web.py", "from venom import Route, view\n\nRoute.get('/', lambda: view('welcome'))\n")
    onlyPackages = Upgrader(app, fetch=fakePyPI, only=["dependencies"]).run(dryRun=True)
    assert onlyPackages.changedFiles == ["pyproject.toml"]
    withoutStandards = Upgrader(app, fetch=fakePyPI, skip=["standards", "skeleton.framework-files"]).run(dryRun=True)
    assert withoutStandards.changedFiles == ["pyproject.toml"]


def test_a_rule_runs_for_apps_older_than_its_release_and_a_failing_rule_stops_nothing(app):
    class RenameFlash(Rule):
        id = "test.flash"
        title = "flashNow() is now now()"
        since = "0.0.10"
        breaking = True

        def apply(this, upgrade):
            source = upgrade.python("routes/web.py")
            source.renameMethod("flashNow", "now", on=("session",))
            upgrade.save(source, "renamed")

    class Explodes(Rule):
        id = "test.explodes"
        title = "A rule with a bug"

        def apply(this, upgrade):
            raise RuntimeError("boom")

    web = "from venom import Route\n\nRoute.get('/', lambda request: request.session.flashNow('a', 'b'))\n"
    write(app, "routes/web.py", web)
    report = Upgrader(app, fetch=fakePyPI, rules=[Explodes, RenameFlash]).run()
    assert "request.session.now('a', 'b')" in read(app, "routes/web.py")
    assert any("could not finish (RuntimeError: boom)" in note.message for note in report.notes)

    # An app already written against a newer release is not touched by the older rule
    write(app, "routes/web.py", web)
    write(app, "pyproject.toml", '[project]\nname = "shop"\ndependencies = ["venom-framework>=0.0.15,<0.1"]\n')
    Upgrader(app, fetch=fakePyPI, rules=[RenameFlash]).run()
    assert read(app, "routes/web.py") == web


def test_a_change_that_breaks_a_file_fails_the_check_and_an_already_broken_file_does_not(app):
    class Breaks(Rule):
        id = "test.breaks"
        title = "A rule that writes bad code"

        def apply(this, upgrade):
            upgrade.write("routes/api.py", "def broken(:\n", "broke it")

    write(app, "app/old.py", "this file never compiled (\n")
    assert Upgrader(app, fetch=fakePyPI, rules=[]).run().passed
    report = Upgrader(app, fetch=fakePyPI, rules=[Breaks]).run()
    assert not report.passed and "routes/api.py" in report.checks[0].detail and "app/old.py" not in report.checks[0].detail


def test_only_a_venom_application_is_upgraded_and_links_out_of_it_are_not_followed(tmp_path, app):
    with pytest.raises(NotAVenomApp):
        Upgrader(tmp_path / "nothing-here", fetch=fakePyPI).run()
    (tmp_path / "empty").mkdir()
    with pytest.raises(NotAVenomApp):
        Upgrader(tmp_path / "empty", fetch=fakePyPI).run()

    project = Project(app)
    with pytest.raises(ValueError):
        project.read("../outside.txt")
    assert not project.exists("../shop/pyproject.toml/../../outside.txt")


# The report and the command line --------------------------------------------------------------------

def test_the_report_reads_as_a_pull_request(app):
    write(app, "resources/views/about.fang.php", "<h1>About</h1>\n")
    write(app, ".gitignore", read(app, ".gitignore") + "my-own-folder/\n")
    report = upgrade(app)
    words = report.toMarkdown()

    assert report.title() == "Upgrade to Venom 0.0.26"
    assert "upgrades **Shop** from 0.0.1 to **Venom 0.0.26**" in words
    assert "## Review by hand" in words and "- [ ] `.gitignore`:" in words
    assert "### Templates are named .fang.html (Venom 0.0.3) **breaking change**" in words
    assert "`resources/views/about.fang.php` to `resources/views/about.fang.html`" in words
    assert "- Every Python file still compiles: passed" in words and "## Before you merge" in words
    assert "—" not in words
    data = report.toDict()
    assert data["to"] == "0.0.26" and data["passed"] and "pyproject.toml" in data["files"]
    assert "+" in report.changes[0].diff() and "-" in report.changes[0].diff()


def test_the_command_line(app, capsys):
    lines = []
    assert run([str(app), "--offline", "--dry-run", "--diff"], lines.append) == 0
    text = "\n".join(lines)
    assert "dry run: nothing was changed" in text and "changed  pyproject.toml" in text and "ok      Every Python file still compiles" in text
    assert '+dependencies = ["venom-framework>=' in text

    lines.clear()
    assert run([str(app), "--offline", "--json", "--report", str(app.parent / "report.md")], lines.append) == 0
    assert json.loads("\n".join(lines))["project"] == "Shop"
    assert (app.parent / "report.md").read_text(encoding="utf-8").startswith("This pull request upgrades **Shop**")

    lines.clear()
    assert run(["--list"], lines.append) == 0 and any(line.startswith("templates.fang-html") for line in lines)
    assert run([str(app.parent / "missing"), "--offline"], lines.append) == 2


def test_an_untouched_session_config_gets_the_secure_cookie_default_of_venom_0_0_26(tmp_path):
    # venom-console 0.0.8 stopped writing `'secure': env('SESSION_SECURE_COOKIE', False)`, which kept
    # session cookies insecure on HTTPS; the skeleton merge brings the new lines to older apps
    app = writeApp(tmp_path / "shop", release="0.0.7")
    assert "env('SESSION_SECURE_COOKIE', False)" in read(app, "config/session.py")

    upgrade(app)

    upgraded = read(app, "config/session.py")
    assert "'secure': env('SESSION_SECURE_COOKIE')," in upgraded and "SESSION_SECURE_COOKIE', False" not in upgraded
    assert "'trusted_proxies': env('TRUSTED_PROXIES')" in read(app, "config/app.py")


def test_an_edited_session_config_keeps_its_edits_and_gains_the_new_default(tmp_path):
    app = writeApp(tmp_path / "shop", release="0.0.7")
    write(app, "config/session.py", read(app, "config/session.py").replace("'lottery': [2, 100],", "'lottery': [5, 100],"))

    upgrade(app)

    upgraded = read(app, "config/session.py")
    assert "'lottery': [5, 100]," in upgraded and "'secure': env('SESSION_SECURE_COOKIE')," in upgraded
