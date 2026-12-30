"""Changes to the application's Python code that a release made necessary."""

from __future__ import annotations

import ast

from venom_upgrade.rules import Rule, Upgrade, rule
from venom_upgrade.versions import RENAMED_MODULES, Version


@rule
class RenamedModules(Rule):
    id = "code.renamed-modules"
    title = "Imports use the packages' present names"
    kind = "code"
    since = "0.0.1"
    breaking = True
    explanation = ("Before its first release the framework and its packages had other names. Code that still imports "
                   "`piravel` or `snakeorm` now imports `venom` and `venomorm`.")

    def applies(this, upgrade: Upgrade) -> bool:
        # Old names can survive in an app whatever version it asks for today, and the check is cheap
        return True

    def apply(this, upgrade: Upgrade) -> None:
        for path in upgrade.project.pythonFiles():
            text = upgrade.project.read(path)
            if not any(old in text for old in RENAMED_MODULES):
                continue
            source = upgrade.python(path)
            if not source.valid:
                upgrade.note("This file does not parse as Python, so its imports were not checked.", path)
                continue
            renamed = [f"{old} is now {new}" for old, new in RENAMED_MODULES.items() if source.renameModule(old, new)]
            if renamed:
                upgrade.save(source, "; ".join(renamed))


# Every call Venom 0.0.23 and venom-orm 0.0.12 let you await under its own name. Before them, each
# had a second name ending in Async (`findAsync`, `putAsync`, `validateAsync`).
AWAITABLE_NAMES = frozenset((
    "acquire add affectingStatement all allDirectories allFiles allows any append attach attempt attemptWhen "
    "attempts authenticate authorize availableIn average avg beginTransaction block broadcast bulk can canAny "
    "cancel cannot cant challenge challengedUser check checksum chunk chunkById chunkByIdDesc clear commit "
    "confirmTwoFactorAuthentication copy count create createMany cursor cursorPaginate decrement "
    "decrementEach decrementQuietly delete deleteDirectory deleteOne deleteQuietly denies destroy detach "
    "directories directoryExists directoryMissing disableTwoFactorAuthentication disconnect dispatch "
    "dispatchIf dispatchNow dispatchSync dispatchToQueue dispatchUnless doesntExist each eachById eagerLoad "
    "eagerLoadRelations eagerResults enableTwoFactorAuthentication event exists explain fails fileExists "
    "fileMissing files find findBatch findMany findOr findOrFail first firstOr firstOrCreate firstOrFail "
    "firstOrNew firstWhere flush forceCreate forceDelete forceDeleteQuietly forceRelease forever forget fresh "
    "fromRequest gc generateNewRecoveryCodes get getResults getString getVisibility guest has head hit html "
    "hydrate id implode increment incrementEach incrementQuietly insert insertGetId insertOrIgnore "
    "insertOrIgnoreUsing insertUsing inspect invalidate json lastModified later laterOn laterRaw lazy "
    "lazyById lazyByIdDesc load loadAggregate loadAvg loadCount loadExists loadMax loadMin loadMissing "
    "loadMorph loadSum login loginUsingId logout logoutCurrentDevice logoutOtherDevices make makeDirectory "
    "many max migrate mimeType min missing move needsRehash none notify notifyNow once onceUsingId options "
    "orderedChunkById paginate passes patch perform plain pluck pool post prepend pull push pushOn pushRaw "
    "put putFile putFileAs putMany queue raw read readStream refresh regenerate release remaining remember "
    "rememberForever required reset resetAttempts resolveRouteBinding restore restoreQuietly retriesLeft "
    "rollBack save saveMany saveQuietly scalar sear select selectFromWriteConnection selectOne send "
    "sendMailable sendMessage sendNow sendResetLink sendToNotifiable set setVisibility simplePaginate size "
    "sole soleValue start statement store storeAs storePublicly storePubliclyAs sum sync syncWithPivotValues "
    "syncWithoutDetaching taggedKey temporaryUrl toggle tooManyAttempts touch touchOwners touchQuietly "
    "transaction transactionLevel truncate unprepared until update updateExistingPivot updateFrom "
    "updateOrCreate updateOrInsert updateQuietly upsert useRecoveryCode user validate validateWithBag "
    "validated value verifyTwoFactorCode withoutEvents withoutTouching withoutTouchingOn write writeStream "
).split())

# The functions that had an Async twin, and the modules they were imported from
ASYNC_FUNCTIONS = {"dispatchAsync": "dispatch", "dispatchSyncAsync": "dispatchSync", "broadcastAsync": "broadcast",
                   "eventAsync": "event"}
FUNCTION_MODULES = ("venom", "venom.queue", "venom.broadcasting", "venom.events")
RUN_ASYNC_MODULE = "venom.support.asynchronous"


def _oldName(name: str) -> str | None:
    """`findAsync` gives `find`; a name that never had an Async twin gives None."""
    if name.endswith("Async") and name[:-5] in AWAITABLE_NAMES:
        return name[:-5]
    return None


@rule
class OneNamePerCall(Rule):
    id = "code.async-names"
    title = "Async calls use their plain names: `await User.find(1)`"
    kind = "code"
    since = "0.0.23"
    breaking = True
    explanation = ("Venom 0.0.23 and venom-orm 0.0.12 give every call one name, as AdonisJS does: in async code you "
                   "await the call you already know (`await User.find(1)`), everywhere else it runs sync. The names "
                   "ending in Async are gone, so `await User.findAsync(1)` becomes `await User.find(1)`.")
    docs = "https://venom.twelveai.app/docs/1.x/async#awaiting-calls"

    def applies(this, upgrade: Upgrade) -> bool:
        for package, since in (("venom-framework", "0.0.23"), ("venom-orm", "0.0.12")):
            target = upgrade.targets.get(package)
            if target is not None and target < Version.parse(since):
                continue
            written = upgrade.writtenAgainst(package)
            if written is None or written < Version.parse(since):
                return True
        return False

    def apply(this, upgrade: Upgrade) -> None:
        files = [path for path in upgrade.project.pythonFiles() if "Async" in upgrade.project.read(path)]
        sources = {path: upgrade.python(path) for path in files}
        ownNames = this._definedByTheApp(upgrade, sources)
        renamedSomewhere = False
        for path, source in sources.items():
            if not source.valid:
                upgrade.note("This file does not parse as Python, so its async calls were not checked.", path)
                continue
            renamed = this._rename(upgrade, path, source, ownNames)
            if renamed:
                renamedSomewhere = True
                upgrade.save(source, "Async names: " + ", ".join(f"{old}() is {new}()" for old, new in sorted(renamed)))
        if renamedSomewhere:
            upgrade.note("Run `venom check:async` to find any call in async code that is still missing its `await`.")

    def _definedByTheApp(this, upgrade: Upgrade, sources: dict) -> set[str]:
        """Methods such as `async def getAsync` on a store of the app's own. Calls to them are the app's
        business, so they keep their names, and a person decides what each should become."""
        own: set[str] = set()
        for path, source in sources.items():
            for node in source.walk(ast.FunctionDef, ast.AsyncFunctionDef):
                plain = _oldName(node.name)
                if plain is None:
                    continue
                own.add(node.name)
                upgrade.note(f"`{node.name}` is defined by this application. Venom 0.0.23 no longer calls methods "
                             f"named like this: on a store, transport, channel or queue connection of your own, "
                             f"rename it to `_{node.name}` or write `{plain}` itself as `async def`.",
                             path, node.lineno)
        return own

    def _rename(this, upgrade: Upgrade, path: str, source, ownNames: set[str]) -> set[tuple[str, str]]:
        renamed: set[tuple[str, str]] = set()

        # The functions first: `from venom import dispatchAsync` and its uses
        for module in FUNCTION_MODULES:
            imported = source.importedNames(module)
            for old, new in ASYNC_FUNCTIONS.items():
                if old not in imported.values():
                    continue
                if new in imported.values():
                    source.renameFunction(old, new)
                    source.removeImported(module, old)
                else:
                    source.renameImported(module, old, new)
                renamed.add((old, new))

        # Then the methods, wrapping what runAsync and asyncio.run were given: `runAsync(Order.countAsync())`
        # ran a coroutine, and `runAsync(lambda: Order.count())` runs the same call in async code
        renamedFunctions = {new for old, new in renamed}
        edits: list[tuple[int, int, str]] = []
        needsRunAsync = False
        for node in source.walk(ast.Call):
            target = node.args[0] if node.args else None
            if not isinstance(target, ast.Call):
                continue
            if isinstance(target.func, ast.Attribute):
                if _oldName(target.func.attr) is None or target.func.attr in ownNames:
                    continue
            elif not (isinstance(target.func, ast.Name) and target.func.id in renamedFunctions):
                continue
            calledName = source.textOf(node.func)
            if calledName.endswith("runAsync"):
                start = source.offset(target.lineno, target.col_offset)
                edits.append((start, start, "lambda: "))
            elif calledName == "asyncio.run":
                funcStart, funcEnd = source.span(node.func)
                start = source.offset(target.lineno, target.col_offset)
                edits.append((funcStart, funcEnd, "runAsync"))
                edits.append((start, start, "lambda: "))
                needsRunAsync = True
            elif calledName in ("asyncio.create_task", "create_task") or calledName.endswith(".create_task"):
                upgrade.note("create_task() needs a coroutine. Wrap the awaited call in an `async def` and pass "
                             "that instead.", path, node.lineno)
        for node in source.walk(ast.Attribute):
            plain = _oldName(node.attr)
            if plain is None or node.attr in ownNames:
                continue
            end = source.offset(node.end_lineno, node.end_col_offset)
            edits.append((end - len(node.attr), end, plain))
            renamed.add((node.attr, plain))
        source.apply(edits)
        if needsRunAsync:
            source.addImport(RUN_ASYNC_MODULE, "runAsync")
        return renamed


GUIDE = "https://venom.twelveai.app/docs/1.x/upgrade"
MODEL_MODULES = ("venomorm", "venomorm.model", "venom")


class _ModelClass:
    """A class statement of the application, and what it says about mass assignment."""

    def __init__(this, path: str, node: ast.ClassDef, imported: dict[str, str]) -> None:
        this.path = path
        this.node = node
        this.values: dict[str, ast.expr] = {}
        for statement in node.body:
            if isinstance(statement, ast.Assign):
                for target in statement.targets:
                    if isinstance(target, ast.Name):
                        this.values[target.id] = statement.value
            elif isinstance(statement, ast.AnnAssign) and isinstance(statement.target, ast.Name) and statement.value:
                this.values[statement.target.id] = statement.value
        this.bases: list[str] = []
        this.isDirectModel = False
        for base in node.bases:
            if isinstance(base, ast.Name):
                this.bases.append(base.id)
                this.isDirectModel = this.isDirectModel or imported.get(base.id) == "Model"
            elif isinstance(base, ast.Attribute):
                this.bases.append(base.attr)
                this.isDirectModel = this.isDirectModel or (
                    base.attr == "Model" and isinstance(base.value, ast.Name) and base.value.id == "venomorm")

    @property
    def declares(this) -> bool:
        return "fillable" in this.values or "guarded" in this.values

    def text(this, name: str) -> str | None:
        value = this.values.get(name)
        return value.value if isinstance(value, ast.Constant) and isinstance(value.value, str) else None


@rule
class GuardedModels(Rule):
    id = "code.guarded-models"
    title = "Models say which attributes may be mass assigned"
    kind = "code"
    package = "venom-orm"
    since = "1.0.0"
    breaking = True
    explanation = ("From venom-orm 1.0 a model that sets neither `fillable` nor `guarded` refuses `create()`, `update()` and "
                   "`fill()`, as in Laravel. Those models get the `guarded` list that keeps what they accepted before: every "
                   "column except the key and the timestamps.")
    docs = GUIDE + "#changes-that-affect-most-applications"

    def apply(this, upgrade: Upgrade) -> None:
        sources: dict = {}
        models: list[_ModelClass] = []
        for path in upgrade.project.pythonFiles():
            if "class " not in upgrade.project.read(path):
                continue
            source = upgrade.python(path)
            if not source.valid:
                continue
            imported = {used: name for module in MODEL_MODULES for used, name in source.importedNames(module).items()}
            sources[path] = source
            models += [_ModelClass(path, node, imported) for node in source.walk(ast.ClassDef)]
        byName: dict[str, list[_ModelClass]] = {}
        for model in models:
            byName.setdefault(model.node.name, []).append(model)

        needsLine = [model for model in models if this._isModel(model, byName) and not this._declared(model, byName)]
        for path in dict.fromkeys(model.path for model in needsLine):
            source = sources[path]
            here = [model for model in needsLine if model.path == path]
            edits = []
            for model in here:
                edit = this._edit(source, model, this._guarded(model, byName))
                if edit is None:
                    upgrade.note(f"`{model.node.name}` declares neither `fillable` nor `guarded`, so it now refuses "
                                 "mass assignment. Add one of them.", path, model.node.lineno)
                else:
                    edits.append(edit)
            if source.apply(edits):
                names = ", ".join(model.node.name for model in here)
                upgrade.save(source, f"guarded added to {names}")
        if needsLine:
            upgrade.note("The `guarded` lines keep what each model accepted before, which is every column but the key and the "
                         "timestamps. Where a request reaches `create()` or `update()`, replace them with "
                         "`fillable = [...]` and list only what a visitor may set.")

    def _isModel(this, model: _ModelClass, byName: dict, seen: frozenset = frozenset()) -> bool:
        if model.isDirectModel:
            return True
        return any(this._isModel(parent, byName, seen | {model.node.name})
                   for name in model.bases if name not in seen and name != model.node.name for parent in byName.get(name, []))

    def _declared(this, model: _ModelClass, byName: dict, seen: frozenset = frozenset()) -> bool:
        if model.declares:
            return True
        return any(this._declared(parent, byName, seen | {model.node.name})
                   for name in model.bases if name not in seen and name != model.node.name for parent in byName.get(name, []))

    def _guarded(this, model: _ModelClass, byName: dict) -> str:
        columns = [this._inherited(model, name, byName) or usual for name, usual in
                   (("primaryKey", "id"), ("CREATED_AT", "created_at"), ("UPDATED_AT", "updated_at"), ("DELETED_AT", "deleted_at"))]
        return "guarded = [" + ", ".join(repr(column) for column in columns) + "]"

    def _inherited(this, model: _ModelClass, name: str, byName: dict, seen: frozenset = frozenset()) -> str | None:
        if model.text(name):
            return model.text(name)
        for base in model.bases:
            if base in seen or base == model.node.name:
                continue
            for parent in byName.get(base, []):
                found = this._inherited(parent, name, byName, seen | {model.node.name})
                if found:
                    return found
        return None

    @staticmethod
    def _edit(source, model: _ModelClass, line: str) -> tuple[int, int, str] | None:
        """Where the line goes: in place of a lone `pass` or `...`, else in front of the first statement that is no docstring."""
        body = model.node.body
        first = body[0]
        oneLine = first.lineno == model.node.lineno
        isDocstring = isinstance(first, ast.Expr) and isinstance(first.value, ast.Constant) and isinstance(first.value.value, str)
        rest = body[1:] if isDocstring else body

        def isEmpty(statement) -> bool:
            return isinstance(statement, ast.Pass) or (
                isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant) and statement.value.value is Ellipsis)

        if len(body) == 1 and isEmpty(first):
            start, end = source.span(first)
            indent = " " * (model.node.col_offset + 4)
            if oneLine:
                while source.text[start - 1] in " \t":
                    start -= 1
                return (start, end, "\n" + indent + line)
            return (start, end, line)
        if oneLine:
            return None
        if not rest:
            end = source.span(first)[1]
            return (end, end, "\n\n" + " " * first.col_offset + line)
        following = rest[0]
        lineNumber = min([following.lineno, *(decorator.lineno for decorator in getattr(following, "decorator_list", []))])
        start = source.offset(lineNumber, following.col_offset)
        indent = " " * following.col_offset
        isAssignment = isinstance(following, (ast.Assign, ast.AnnAssign))
        return (start, start, line + ("\n" if isAssignment else "\n\n") + indent)


@rule
class AbsoluteUrls(Rule):
    id = "code.absolute-urls"
    title = "route(), request.url() and request.fullUrl() return absolute URLs"
    kind = "code"
    since = "1.0.0"
    breaking = True
    explanation = ("From Venom 1.0 these return `https://example.com/posts`, as in Laravel, where they returned `/posts`. Code that "
                   "put a host in front of them, or compared them to a path, asks for the path now.")
    docs = GUIDE + "#changes-that-affect-most-applications"

    def apply(this, upgrade: Upgrade) -> None:
        for path in upgrade.project.pythonFiles():
            text = upgrade.project.read(path)
            if "route(" not in text and "url()" not in text and "fullUrl()" not in text:
                continue
            source = upgrade.python(path)
            if not source.valid:
                continue
            edits: list[tuple[int, int, str]] = []
            reasons: set[str] = set()
            for node in source.walk(ast.BinOp, ast.JoinedStr, ast.Compare):
                if isinstance(node, ast.BinOp):
                    this._joined(source, node, edits, reasons)
                elif isinstance(node, ast.JoinedStr):
                    for part in node.values[1:]:
                        if isinstance(part, ast.FormattedValue):
                            this._routeAsPath(source, part.value, edits, reasons)
                else:
                    this._compared(source, node, edits, reasons)
            if source.apply(edits):
                upgrade.save(source, "; ".join(sorted(reasons)))

    def _joined(this, source, node: ast.BinOp, edits: list, reasons: set) -> None:
        if not isinstance(node.op, ast.Add):
            return
        left, right = node.left, node.right
        if this._isRequestCall(right, "url", "fullUrl") and this._isRequestCall(left, "root", "schemeAndHttpHost"):
            edits.append((*source.span(node), source.textOf(right)))
            reasons.add("request.fullUrl() has the scheme and host")
        else:
            this._routeAsPath(source, right, edits, reasons)

    def _compared(this, source, node: ast.Compare, edits: list, reasons: set) -> None:
        sides = [node.left, *node.comparators]
        comparesPath = any(isinstance(side, ast.Constant) and isinstance(side.value, str) and side.value.startswith("/") for side in sides)
        for side in sides:
            if comparesPath and this._isRequestCall(side, "url") and source.textOf(side.func.value) == "request":
                edits.append((*source.span(side), "request.path"))
                reasons.add("request.url() compared to a path is request.path")
            this._routeAsPath(source, side, edits, reasons)

    @staticmethod
    def _isRequestCall(node: ast.AST, *methods: str) -> bool:
        return isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in methods \
            and not node.args and not node.keywords

    @staticmethod
    def _routeAsPath(source, node: ast.AST, edits: list, reasons: set) -> None:
        if not (isinstance(node, ast.Call) and source.calledName(node) == "route" and node.args and len(node.args) <= 2):
            return
        if any(keyword.arg in ("absolute", None) for keyword in node.keywords):
            return
        last = max(source.span(argument)[1] for argument in [*node.args, *(keyword.value for keyword in node.keywords)])
        edits.append((last, last, ", absolute=False"))
        reasons.add("route() used as a path asks for it with absolute=False")


@rule
class CacheLifetimes(Rule):
    id = "code.cache-lifetimes"
    title = "Cache.put() without a time keeps the item forever"
    kind = "code"
    since = "1.0.0"
    breaking = True
    explanation = ("Venom 0.x kept an item stored without a time for one hour. Venom 1.0 keeps it until it is removed, as Laravel "
                   "does. Calls that gave no time get the hour they had.")
    docs = GUIDE + "#changes-that-affect-most-applications"

    # The arguments each call takes in front of the time
    BEFORE_TIME = {"put": 2, "add": 2, "putMany": 1}

    def apply(this, upgrade: Upgrade) -> None:
        for path in upgrade.project.pythonFiles():
            text = upgrade.project.read(path)
            if "Cache" not in text and "cache(" not in text:
                continue
            source = upgrade.python(path)
            if not source.valid:
                continue
            edits = []
            for call in source.walk(ast.Call):
                if not isinstance(call.func, ast.Attribute) or call.func.attr not in this.BEFORE_TIME or call.keywords:
                    continue
                if not this._isCache(call.func.value) or any(isinstance(argument, ast.Starred) for argument in call.args):
                    continue
                takesDict = bool(call.args) and isinstance(call.args[0], ast.Dict)
                if len(call.args) == (1 if takesDict else this.BEFORE_TIME[call.func.attr]):
                    end = source.span(call.args[-1])[1]
                    edits.append((end, end, ", 3600"))
            count = source.apply(edits)
            if count:
                upgrade.save(source, f"{count} item{'s' if count != 1 else ''} kept for an hour, as before")

    @staticmethod
    def _isCache(node: ast.AST) -> bool:
        """`Cache`, `cache()`, and either followed by calls that choose a store or tags."""
        while isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute) and node.func.attr in ("store", "driver", "tags"):
            node = node.func.value
        if isinstance(node, ast.Call):
            return isinstance(node.func, ast.Name) and node.func.id == "cache" and not node.args
        return isinstance(node, ast.Name) and node.id == "Cache"


@rule
class ReviewForOne(Rule):
    id = "code.review-1-0"
    title = "Changes in 1.0 that only you can judge"
    kind = "code"
    since = "1.0.0"
    breaking = True
    explanation = "These calls mean something else in Venom 1.0. Whether that matters here depends on your application."
    docs = GUIDE + "#upgrading-to-1-0"

    TIMED = {"put", "add", "putMany", "remember", "delay", "later", "release", "createToken", "temporarySignedRoute",
             "temporaryUrl", "until"}

    def apply(this, upgrade: Upgrade) -> None:
        nestedRules: list[tuple[str, int]] = []
        hasJobs = False
        for path in upgrade.project.pythonFiles():
            source = upgrade.python(path)
            if not source.valid:
                continue
            for node in source.walk(ast.Call, ast.Dict, ast.ClassDef):
                if isinstance(node, ast.ClassDef):
                    hasJobs = hasJobs or any(isinstance(base, ast.Name) and base.id == "Job" for base in node.bases)
                elif isinstance(node, ast.Dict):
                    keys = {key.value for key in node.keys if isinstance(key, ast.Constant) and isinstance(key.value, str)}
                    if any(key.split(".", 1)[0] in keys and key.split(".", 1)[1] != "*" for key in keys if "." in key):
                        nestedRules.append((path, node.lineno))
                elif isinstance(node.func, ast.Attribute) and node.func.attr in this.TIMED:
                    arguments = [*node.args, *(keyword.value for keyword in node.keywords)]
                    if any(this._isLocalNow(source, found) for argument in arguments for found in ast.walk(argument)):
                        upgrade.note("`datetime.now()` is the server's time, and a date without a timezone is read in the app's "
                                     "timezone now. Use `now()` from venom.", path, node.lineno)
                elif source.calledName(node) == "Http.attach" and len(node.args) > 1 \
                        and isinstance(node.args[1], ast.Constant) and isinstance(node.args[1].value, str) \
                        and "." in node.args[1].value and " " not in node.args[1].value:
                    upgrade.note("`Http.attach` sends this text as the file's contents. To send the file at this path, pass "
                                 "`Path(...)` from pathlib.", path, node.lineno)
        for path, line in nestedRules:
            upgrade.note("If these are validation rules: `validated()` leaves out nested keys no rule names now. Make sure every "
                         "key you use has a rule.", path, line)
        if hasJobs:
            upgrade.note("Jobs are signed now. Let the workers finish what is queued before you deploy, or set "
                         "`APP_ACCEPT_UNSIGNED=true` in `.env` until the old jobs have run.")

    @staticmethod
    def _isLocalNow(source, node: ast.AST) -> bool:
        return isinstance(node, ast.Call) and not node.args and not node.keywords \
            and source.calledName(node) in ("datetime.now", "datetime.datetime.now", "dt.datetime.now")
