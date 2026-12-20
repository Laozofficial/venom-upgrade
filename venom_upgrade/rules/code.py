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
    docs = "https://venom.twelveai.app/docs/0.x/async#awaiting-calls"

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
