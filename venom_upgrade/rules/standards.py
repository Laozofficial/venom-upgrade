"""Standards: code that works as it is, written the way Venom's own generators and documentation now write it.

These never change what the application does. Skip them all with `--skip=standards`.
"""

from __future__ import annotations

import ast

from venom_upgrade.rules import Rule, Upgrade, rule


@rule
class RouteView(Rule):
    id = "standards.route-view"
    title = "Routes that only show a view use Route.view()"
    kind = "standards"
    explanation = ("A route written as `Route.get('/about', lambda: view('about'))` does nothing but show a view. "
                   "`Route.view('/about', 'about')` says the same in one call, as Laravel's `Route::view` does, and it is what "
                   "Venom's generators write.")
    docs = "https://venom.twelveai.app/docs/0.x/routing#view-routes"

    def apply(this, upgrade: Upgrade) -> None:
        for path in upgrade.project.pythonFiles():
            if not path.startswith("routes/"):
                continue
            text = upgrade.project.read(path)
            if "lambda" not in text or "view(" not in text:
                continue
            source = upgrade.python(path)
            if not source.valid:
                continue
            edits = []
            for call in source.calls("Route.get"):
                replacement = this._asRouteView(source, call)
                if replacement is not None:
                    edits.append((*source.span(call), replacement))
            if not edits:
                continue
            count = source.apply(edits)
            source.removeImported("venom", "view")
            upgrade.save(source, f"{count} route{'s' if count != 1 else ''} now use Route.view()")

    @staticmethod
    def _asRouteView(source, call: ast.Call) -> str | None:
        """`Route.view(uri, view, data)` for a `Route.get(uri, lambda: view(name, data))`, else None."""
        if len(call.args) != 2 or call.keywords:
            return None
        uri, action = call.args
        if not isinstance(action, ast.Lambda):
            return None
        arguments = action.args
        if arguments.args or arguments.posonlyargs or arguments.kwonlyargs or arguments.vararg or arguments.kwarg:
            return None
        body = action.body
        if not isinstance(body, ast.Call) or source.calledName(body) != "view" or body.keywords or not 1 <= len(body.args) <= 2:
            return None
        if not isinstance(body.args[0], ast.Constant) or not isinstance(body.args[0].value, str):
            return None
        written = ", ".join(source.textOf(argument) for argument in body.args)
        return f"Route.view({source.textOf(uri)}, {written})"
