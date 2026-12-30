"""The rules for Venom 1.0: guarded models, absolute URLs, cache lifetimes and what is left to a person."""

from tests.conftest import fakePyPI, read, write, writeApp
from venom_upgrade.upgrader import Upgrader


def upgraded(app):
    return Upgrader(app, fetch=fakePyPI).run()


def notes(report):
    return [note.message for result in report.results for note in result.notes]


def test_models_without_a_list_get_the_guarded_line_that_keeps_what_they_accepted(app):
    write(app, "app/Models/Post.py", 'from venomorm import Model\n\n\nclass Post(Model):\n    pass\n')
    write(app, "app/Models/Order.py", 'from venomorm import Model as Base, SoftDeletes\n\n\nclass Order(Base, SoftDeletes):\n'
          '    """An order."""\n\n    table = "orders"  # kept\n    primaryKey = "number"\n\n    def items(this):\n        return []\n')
    write(app, "app/Models/Tag.py", 'import venomorm\n\n\nclass Tag(venomorm.Model): ...\n')
    write(app, "app/Models/Note.py", 'from venomorm import Model\n\n\nclass Note(Model):\n    @property\n    def short(this):\n        return 1\n')
    write(app, "app/Models/Safe.py", "from venomorm import Model\n\n\nclass Safe(Model):\n    fillable: list = ['title']\n")

    report = upgraded(app)

    assert report.passed
    line = "guarded = ['id', 'created_at', 'updated_at', 'deleted_at']"
    assert read(app, "app/Models/Post.py").endswith(f"class Post(Model):\n    {line}\n")
    assert read(app, "app/Models/Tag.py").endswith(f"class Tag(venomorm.Model):\n    {line}\n")
    assert f"    {line}\n\n    @property\n    def short" in read(app, "app/Models/Note.py")
    order = read(app, "app/Models/Order.py")
    assert "    guarded = ['number', 'created_at', 'updated_at', 'deleted_at']\n    table = \"orders\"  # kept\n" in order
    assert "guarded" not in read(app, "app/Models/Safe.py")
    assert any("list only what a visitor may set" in note for note in notes(report))


def test_a_base_class_that_declares_covers_its_children_and_one_that_does_not_passes_its_columns_on(app):
    write(app, "app/Models/Base.py", "from venomorm import Model\n\n\nclass Open(Model):\n    guarded = []\n\n\n"
          "class Plain(Model):\n    primaryKey = 'uuid'\n\n\nclass Helper:\n    pass\n")
    write(app, "app/Models/Page.py", "from app.Models.Base import Helper, Open, Plain\n\n\nclass Page(Open):\n    pass\n\n\n"
          "class Memo(Plain):\n    pass\n\n\nclass Other(Helper):\n    pass\n")

    upgraded(app)

    text = read(app, "app/Models/Page.py")
    assert "class Page(Open):\n    pass" in text and "class Other(Helper):\n    pass" in text
    assert "class Memo(Plain):\n    guarded = ['uuid', 'created_at', 'updated_at', 'deleted_at']" in text


def test_urls_used_as_paths_ask_for_the_path(app):
    write(app, "app/links.py", "from venom import config, route, url\n\n\ndef links(request, post):\n"
          "    first = config('app.url') + route('home')\n"
          "    second = f\"{config('app.url')}{route('posts.show', post)}\"\n"
          "    third = request.root() + request.fullUrl()\n"
          "    fourth = request.url() == '/posts'\n"
          "    fifth = first == route('posts.show', {'post': 1})\n"
          "    kept = [url(route('home')), route('home'), f\"{route('home')}?a=1\", request.url()]\n")

    upgraded(app)

    text = read(app, "app/links.py")
    assert "config('app.url') + route('home', absolute=False)" in text
    assert "{route('posts.show', post, absolute=False)}\"" in text
    assert "third = request.fullUrl()\n" in text
    assert "fourth = request.path == '/posts'" in text
    assert "first == route('posts.show', {'post': 1}, absolute=False)" in text
    assert "kept = [url(route('home')), route('home'), f\"{route('home')}?a=1\", request.url()]" in text


def test_cache_items_without_a_time_keep_their_hour(app):
    write(app, "app/caching.py", "from venom import Cache, cache\n\n\ndef keep(basket):\n    Cache.put('a', 1)\n"
          "    Cache.store('redis').add('b', [1, 2])\n    cache().putMany({'c': 3})\n    Cache.put({'d': 4})\n"
          "    Cache.put('e', 5, 60)\n    Cache.put('f', 6, ttl=60)\n    basket.put('g', 7)\n    Cache.forever('h', 8)\n")

    upgraded(app)

    text = read(app, "app/caching.py")
    assert "Cache.put('a', 1, 3600)" in text and ".add('b', [1, 2], 3600)" in text
    assert "putMany({'c': 3}, 3600)" in text and "Cache.put({'d': 4}, 3600)" in text
    for untouched in ("Cache.put('e', 5, 60)", "Cache.put('f', 6, ttl=60)", "basket.put('g', 7)\n", "Cache.forever('h', 8)"):
        assert untouched in text


def test_what_only_a_person_can_judge_is_listed(app):
    write(app, "app/work.py", "from datetime import datetime, timedelta\n\nfrom venom import Cache, Http, Job\n\n\nclass Send(Job):\n"
          "    def handle(this):\n        Cache.put('a', 1, datetime.now() + timedelta(hours=1))\n"
          "        Http.attach('photo', 'storage/photo.jpg')\n        Http.attach('text', 'Hello there. Bye')\n\n\n"
          "rules = {'user': 'required|array', 'user.name': 'required'}\n"
          "plain = {'tags': 'array', 'tags.*': 'string'}\n")

    found = notes(upgraded(app))

    assert sum("datetime.now()" in note for note in found) == 1
    assert sum("Http.attach" in note for note in found) == 1
    assert sum("nested keys" in note for note in found) == 1 and any("APP_ACCEPT_UNSIGNED" in note for note in found)


def test_an_application_already_on_1_0_is_left_alone(tmp_path):
    from venom_upgrade.rules.skeleton import skeletons

    app = writeApp(tmp_path / "shop", release=skeletons()["releases"][-1])
    write(app, "app/Models/Post.py", "from venomorm import Model\n\n\nclass Post(Model):\n    pass\n")

    upgraded(app)

    assert read(app, "app/Models/Post.py").endswith("    pass\n")
