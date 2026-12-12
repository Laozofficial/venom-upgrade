"""Editing Python source without reformatting it.

The file is parsed to find exactly where a name, a call or an import sits, and only those
characters are replaced. Comments, spacing, quotes and line breaks stay as the author wrote them.
A file that does not parse is left alone: `valid` is False and every edit does nothing.
"""

from __future__ import annotations

import ast
from typing import Callable, Iterable, Iterator


class PythonSource:
    def __init__(this, path: str, text: str) -> None:
        this.path = path
        this.original = text
        this.text = text
        this._tree: ast.Module | None = None
        this._starts: list[int] = []
        this.valid = True
        this._parse()

    @property
    def changed(this) -> bool:
        return this.text != this.original

    # Parsing and positions --------------------------------------------------------------------------

    def _parse(this) -> None:
        try:
            this._tree = ast.parse(this.text)
        except (SyntaxError, ValueError):
            this._tree = None
            this.valid = False
        this._lines = this.text.split("\n")
        this._starts = [0]
        for line in this._lines[:-1]:
            this._starts.append(this._starts[-1] + len(line) + 1)

    @property
    def tree(this) -> ast.Module:
        return this._tree if this._tree is not None else ast.Module(body=[], type_ignores=[])

    def offset(this, line: int, column: int) -> int:
        """A character position in the text, from the line number and byte column the parser reports."""
        text = this._lines[line - 1]
        return this._starts[line - 1] + len(text.encode("utf-8")[:column].decode("utf-8", errors="ignore"))

    def span(this, node: ast.AST) -> tuple[int, int]:
        return (this.offset(node.lineno, node.col_offset), this.offset(node.end_lineno, node.end_col_offset))

    def textOf(this, node: ast.AST) -> str:
        start, end = this.span(node)
        return this.text[start:end]

    def lineOf(this, node: ast.AST) -> int:
        return getattr(node, "lineno", 0)

    def walk(this, *kinds: type) -> Iterator[ast.AST]:
        for node in ast.walk(this.tree):
            if not kinds or isinstance(node, kinds):
                yield node

    # Editing ----------------------------------------------------------------------------------------

    def apply(this, edits: Iterable[tuple[int, int, str]]) -> int:
        """Replace character ranges, last first so earlier positions stay true. Overlapping edits are dropped."""
        ordered = sorted(set(edits), key=lambda edit: (edit[0], edit[1]))
        kept: list[tuple[int, int, str]] = []
        for edit in ordered:
            if kept and edit[0] < kept[-1][1]:
                continue
            kept.append(edit)
        if not kept:
            return 0
        text = this.text
        for start, end, replacement in reversed(kept):
            text = text[:start] + replacement + text[end:]
        this.text = text
        this._parse()
        return len(kept)

    def replaceNode(this, node: ast.AST, replacement: str) -> int:
        start, end = this.span(node)
        return this.apply([(start, end, replacement)])

    def replaceText(this, old: str, new: str) -> int:
        """A plain text replacement, for what the parser has no node for. Returns how many were replaced."""
        count = this.text.count(old)
        if count:
            this.text = this.text.replace(old, new)
            this._parse()
        return count

    # Imports ----------------------------------------------------------------------------------------

    def importsModule(this, module: str) -> bool:
        for node in this.walk(ast.Import, ast.ImportFrom):
            if isinstance(node, ast.Import):
                if any(alias.name == module or alias.name.startswith(module + ".") for alias in node.names):
                    return True
            elif node.module and node.level == 0 and (node.module == module or node.module.startswith(module + ".")):
                return True
        return False

    def importedNames(this, module: str) -> dict[str, str]:
        """What `from module import a, b as c` brings in: the name used in the file, and the name imported."""
        names: dict[str, str] = {}
        for node in this.walk(ast.ImportFrom):
            if node.level == 0 and node.module == module:
                for alias in node.names:
                    names[alias.asname or alias.name] = alias.name
        return names

    def renameModule(this, old: str, new: str) -> int:
        """`import old`, `import old.x`, `from old import ...`, `from old.x import ...` and `old.name` uses."""
        if not this.valid:
            return 0
        edits: list[tuple[int, int, str]] = []
        usedAsName = False
        for node in this.walk(ast.Import, ast.ImportFrom):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == old or alias.name.startswith(old + "."):
                        start = this.offset(alias.lineno, alias.col_offset)
                        edits.append((start, start + len(old), new))
                        usedAsName = usedAsName or alias.asname is None
            elif node.level == 0 and node.module and (node.module == old or node.module.startswith(old + ".")):
                statement = this.span(node)
                found = this.text.find(node.module, statement[0], statement[1])
                if found >= 0:
                    edits.append((found, found + len(old), new))
        if usedAsName and "." not in old and "." not in new:
            for node in this.walk(ast.Name):
                if node.id == old:
                    start = this.offset(node.lineno, node.col_offset)
                    edits.append((start, start + len(old), new))
        return this.apply(edits)

    def renameImported(this, module: str, old: str, new: str, newModule: str | None = None) -> int:
        """`from module import old` becomes `new`, and so does every use of it in the file.

        A name imported under another name (`import old as x`) keeps its uses; only the import changes."""
        if not this.valid:
            return 0
        edits: list[tuple[int, int, str]] = []
        renameUses = False
        for node in this.walk(ast.ImportFrom):
            if node.level != 0 or node.module != module:
                continue
            for alias in node.names:
                if alias.name == old:
                    start = this.offset(alias.lineno, alias.col_offset)
                    edits.append((start, start + len(old), new))
                    renameUses = renameUses or alias.asname is None
        if not edits:
            return 0
        if renameUses:
            for node in this.walk(ast.Name):
                if node.id == old:
                    start = this.offset(node.lineno, node.col_offset)
                    edits.append((start, start + len(old), new))
        count = this.apply(edits)
        if newModule and newModule != module:
            this._moveImport(module, new, newModule)
        return count

    def _moveImport(this, module: str, name: str, newModule: str) -> None:
        """Take `name` out of `from module import ...` and import it from `newModule` instead."""
        for node in this.walk(ast.ImportFrom):
            if node.level != 0 or node.module != module or not any(alias.name == name for alias in node.names):
                continue
            kept = [alias for alias in node.names if alias.name != name]
            moved = next(alias for alias in node.names if alias.name == name)
            written = name + (f" as {moved.asname}" if moved.asname else "")
            indent = this.text[this._starts[node.lineno - 1]:this.offset(node.lineno, node.col_offset)]
            added = f"from {newModule} import {written}"
            if kept:
                rest = ", ".join(alias.name + (f" as {alias.asname}" if alias.asname else "") for alias in kept)
                replacement = f"from {module} import {rest}\n{indent}{added}"
            else:
                replacement = added
            this.replaceNode(node, replacement)
            return

    def addImport(this, module: str, name: str) -> bool:
        """Make sure `from module import name` is in the file. Joins an existing import of that module."""
        if not this.valid or name in this.importedNames(module):
            return False
        for node in this.walk(ast.ImportFrom):
            if node.level == 0 and node.module == module and node.col_offset == 0 and node.names and node.names[0].name != "*":
                last = node.names[-1]
                end = this.offset(last.end_lineno, last.end_col_offset)
                this.apply([(end, end, f", {name}")])
                return True
        position = 0
        for node in this.tree.body:
            isDocstring = isinstance(node, ast.Expr) and isinstance(getattr(node, "value", None), ast.Constant) \
                and isinstance(node.value.value, str)
            if isinstance(node, (ast.Import, ast.ImportFrom)) or isDocstring:
                position = this._starts[node.end_lineno] if node.end_lineno < len(this._starts) else len(this.text)
            else:
                break
        this.apply([(position, position, f"from {module} import {name}\n")])
        return True

    def removeImported(this, module: str, name: str) -> bool:
        """Drop `name` from `from module import ...` when the file no longer uses it."""
        if not this.valid or any(node.id == name for node in this.walk(ast.Name)):
            return False
        for node in this.walk(ast.ImportFrom):
            if node.level != 0 or node.module != module or not any(alias.name == name and alias.asname is None for alias in node.names):
                continue
            kept = [alias for alias in node.names if alias.name != name]
            if not kept:
                start = this._starts[node.lineno - 1]
                end = this._starts[node.end_lineno] if node.end_lineno < len(this._starts) else len(this.text)
                this.apply([(start, end, "")])
            else:
                rest = ", ".join(alias.name + (f" as {alias.asname}" if alias.asname else "") for alias in kept)
                this.replaceNode(node, f"from {module} import {rest}")
            return True
        return False

    # Calls ------------------------------------------------------------------------------------------

    @staticmethod
    def calledName(call: ast.Call) -> str:
        """`view` for view(...), `Route.get` for Route.get(...), `this.session.put` for the longer chain."""
        parts: list[str] = []
        node: ast.AST = call.func
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if isinstance(node, ast.Name):
            parts.append(node.id)
        elif parts:
            parts.append("")
        return ".".join(reversed(parts))

    def calls(this, name: str | None = None, method: str | None = None) -> list[ast.Call]:
        """Calls of a function by its full name (`Route.get`), or of any method by its last name (`flashNow`)."""
        found = []
        for node in this.walk(ast.Call):
            called = this.calledName(node)
            if name is not None and called != name:
                continue
            if method is not None and not (isinstance(node.func, ast.Attribute) and node.func.attr == method):
                continue
            found.append(node)
        return sorted(found, key=lambda node: (node.lineno, node.col_offset))

    def renameMethod(this, old: str, new: str, on: Iterable[str] | None = None,
                     where: Callable[[ast.Attribute], bool] | None = None) -> int:
        """`something.old` becomes `something.new`. `on` limits it to receivers whose last name is listed:
        on=('session',) changes request.session.old() and session().old(), and leaves cart.old() alone."""
        if not this.valid:
            return 0
        receivers = set(on) if on is not None else None
        edits = []
        for node in this.walk(ast.Attribute):
            if node.attr != old:
                continue
            if receivers is not None and this._receiverName(node.value) not in receivers:
                continue
            if where is not None and not where(node):
                continue
            end = this.offset(node.end_lineno, node.end_col_offset)
            edits.append((end - len(old), end, new))
        return this.apply(edits)

    @staticmethod
    def _receiverName(node: ast.AST) -> str:
        if isinstance(node, ast.Call):
            node = node.func
        if isinstance(node, ast.Attribute):
            return node.attr
        if isinstance(node, ast.Name):
            return node.id
        return ""

    def renameFunction(this, old: str, new: str) -> int:
        """Every plain use of the name `old`, a call or a reference, becomes `new`."""
        if not this.valid:
            return 0
        edits = []
        for node in this.walk(ast.Name):
            if node.id == old:
                start = this.offset(node.lineno, node.col_offset)
                edits.append((start, start + len(old), new))
        return this.apply(edits)

    def renameKeyword(this, function: str, old: str, new: str) -> int:
        """The keyword argument `old=` of calls to `function` (full name, or the last name of a method) becomes `new=`."""
        if not this.valid:
            return 0
        edits = []
        for node in this.walk(ast.Call):
            called = this.calledName(node)
            if called != function and called.rsplit(".", 1)[-1] != function:
                continue
            for keyword in node.keywords:
                if keyword.arg == old:
                    start = this.offset(keyword.lineno, keyword.col_offset)
                    edits.append((start, start + len(old), new))
        return this.apply(edits)

    def renameString(this, old: str, new: str, inCallsOf: Iterable[str] | None = None) -> int:
        """A string literal equal to `old` becomes `new`, everywhere or only as an argument of the calls named."""
        if not this.valid:
            return 0
        functions = set(inCallsOf) if inCallsOf is not None else None
        targets: list[ast.Constant] = []
        if functions is None:
            targets = [node for node in this.walk(ast.Constant) if node.value == old]
        else:
            for call in this.walk(ast.Call):
                called = this.calledName(call)
                if called in functions or called.rsplit(".", 1)[-1] in functions:
                    values = list(call.args) + [keyword.value for keyword in call.keywords]
                    targets += [value for value in values if isinstance(value, ast.Constant) and value.value == old]
        edits = []
        for node in targets:
            start, end = this.span(node)
            written = this.text[start:end]
            if old in written:
                edits.append((start, end, written.replace(old, new)))
        return this.apply(edits)
