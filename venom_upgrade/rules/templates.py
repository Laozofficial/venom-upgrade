"""Changes to the application's Fang templates that a release made necessary."""

from __future__ import annotations

from venom_upgrade.rules import Rule, Upgrade, rule


@rule
class FangHtmlTemplates(Rule):
    id = "templates.fang-html"
    title = "Templates are named .fang.html"
    kind = "templates"
    package = "venom-fang"
    since = "0.0.3"
    breaking = True
    explanation = ("venom-fang 0.0.3 stopped finding templates named `.fang.php`. Each one is renamed to `.fang.html`; "
                   "nothing inside the template changes, and `view('posts.index')` finds it as before.")
    docs = "https://venom.twelveai.app/docs/0.x/fang"

    def applies(this, upgrade: Upgrade) -> bool:
        # A template left behind with the old name is never found, whatever version the app asks for
        return True

    def apply(this, upgrade: Upgrade) -> None:
        for path in list(upgrade.project.files(".fang.php")):
            renamed = path[: -len(".fang.php")] + ".fang.html"
            if upgrade.project.exists(renamed):
                upgrade.note(f"`{renamed}` already exists, so this file was not renamed. Venom no longer reads `.fang.php` files: "
                             "keep the one you want and delete the other.", path)
                continue
            upgrade.rename(path, renamed, "renamed, so Fang finds it")
