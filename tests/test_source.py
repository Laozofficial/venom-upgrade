"""Editing Python source: only the characters that must change are changed."""

from venom_upgrade import PythonSource, Version
from venom_upgrade.versions import currentName, latestReleases

from .conftest import fakePyPI


def test_a_module_is_renamed_in_every_kind_of_import_and_where_it_is_used():
    source = PythonSource("app.py", (
        "import piravel\n"
        "import piravel.routing as routing\n"
        "from piravel import Route, view  # the basics\n"
        "from piravel.http import Request\n"
        "from elsewhere import piravel_helper\n"
        "\n"
        "app = piravel.Application()\n"
        "note = 'piravel is mentioned in a string'\n"
    ))
    assert source.renameModule("piravel", "venom") == 5
    assert source.text == (
        "import venom\n"
        "import venom.routing as routing\n"
        "from venom import Route, view  # the basics\n"
        "from venom.http import Request\n"
        "from elsewhere import piravel_helper\n"
        "\n"
        "app = venom.Application()\n"
        "note = 'piravel is mentioned in a string'\n"
    )
    assert source.changed and source.valid


def test_an_imported_name_is_renamed_with_its_uses_and_can_move_to_another_module():
    source = PythonSource("app.py", "from venom import Route, flash\n\n\ndef save():\n    flash('Saved')\n    return flash\n")
    source.renameImported("venom", "flash", "notify", newModule="venom.session")
    assert source.text == "from venom import Route\nfrom venom.session import notify\n\n\ndef save():\n    notify('Saved')\n    return notify\n"

    aliased = PythonSource("app.py", "from venom import flash as say\n\nsay('hi')\n")
    aliased.renameImported("venom", "flash", "notify")
    assert aliased.text == "from venom import notify as say\n\nsay('hi')\n"


def test_a_method_is_renamed_only_on_the_receivers_named():
    source = PythonSource("app.py", (
        "request.session.flashNow('status', 'Saved')\n"
        "session().flashNow('status', 'Saved')\n"
        "cart.flashNow()\n"
        "handler = request.session.flashNow\n"
    ))
    assert source.renameMethod("flashNow", "now", on=("session",)) == 3
    assert source.text == (
        "request.session.now('status', 'Saved')\n"
        "session().now('status', 'Saved')\n"
        "cart.flashNow()\n"
        "handler = request.session.now\n"
    )


def test_keywords_and_string_arguments_are_renamed_inside_the_calls_named():
    source = PythonSource("app.py", (
        "Route.get('/posts', index, middleWare=['auth'])\n"
        "other(middleWare=1)\n"
        "config('app.timezone')\n"
        "label = 'app.timezone'\n"
    ))
    assert source.renameKeyword("Route.get", "middleWare", "middleware") == 1
    assert source.renameString("app.timezone", "app.zone", inCallsOf=("config",)) == 1
    assert source.text == (
        "Route.get('/posts', index, middleware=['auth'])\n"
        "other(middleWare=1)\n"
        "config('app.zone')\n"
        "label = 'app.timezone'\n"
    )


def test_imports_are_added_once_and_removed_only_when_unused():
    source = PythonSource("app.py", '"""Routes."""\nfrom venom import Route\n\nRoute.get("/", home)\n')
    assert source.addImport("venom", "view") and not source.addImport("venom", "view")
    assert source.text.splitlines()[1] == "from venom import Route, view"
    assert source.addImport("venom.http", "Request")
    assert "from venom.http import Request\n" in source.text and source.text.startswith('"""Routes."""\n')
    assert source.removeImported("venom", "view") and not source.removeImported("venom", "Route")
    assert "from venom import Route\n" in source.text


def test_positions_are_right_after_characters_that_take_more_than_one_byte():
    source = PythonSource("app.py", "title = 'Café ☕'; request.session.flashNow('é')\n")
    source.renameMethod("flashNow", "now")
    assert source.text == "title = 'Café ☕'; request.session.now('é')\n"


def test_a_file_that_does_not_parse_is_left_alone():
    source = PythonSource("broken.py", "def broken(:\n    import piravel\n")
    assert not source.valid
    assert source.renameModule("piravel", "venom") == 0 and source.renameMethod("a", "b") == 0
    assert not source.changed


def test_versions_compare_and_know_their_release_line():
    assert Version.parse("0.0.19") > Version.parse("0.0.9") and Version.parse("v1.2.0") == Version.parse("1.2")
    assert Version.parse("0.0.19").constraint() == ">=0.0.19,<0.1"
    assert Version.parse("0.1.4").constraint() == ">=0.1.4,<0.2"
    assert Version.parse("1.4.2").constraint() == ">=1.4.2,<2"
    assert Version.tryParse("soon") is None
    assert currentName("VenomORM") == "venom-orm" and currentName("piravel_blade") == "venom-fang"


def test_the_newest_releases_come_from_pypi_and_fall_back_to_the_known_ones():
    assert str(latestReleases(fetch=fakePyPI)["venom-framework"]) == "0.0.25"

    def newer(url):
        return '{"info": {"version": "0.0.42"}}'

    def down(url):
        raise OSError("no network")

    assert str(latestReleases(fetch=newer)["venom-orm"]) == "0.0.42"
    assert latestReleases(fetch=down) == latestReleases(online=False)
