"""Open the upgrade as a pull request on GitHub.

    from venom_upgrade.github import GitHubApp, openPullRequest

    app = GitHubApp(appId, privateKey)
    token = app.installationToken(installationId)
    result = openPullRequest('acme/shop', token)
    print(result.url)

The repository is cloned into a temporary folder, upgraded there, and pushed to a branch of its
own; the pull request's description is the upgrade report. The repository's code is never run:
it is somebody else's code, on our machine. It is read and edited as text, nothing more.

Tokens are handed to git in a request header for the one command that needs them. They are never
written into the clone's configuration or its remote address.
"""

from __future__ import annotations

import base64
import json
import os
import re
import shutil
import stat
import subprocess
import tempfile
import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from venom_upgrade.report import Report
from venom_upgrade.upgrader import Upgrader

API = "https://api.github.com"
BOT_NAME = "Venom Upgrade"
BOT_EMAIL = "upgrade@venom.twelveai.app"

# (method, url, headers, body) -> (status, text). Tests pass their own; the default speaks HTTPS.
Transport = Callable[[str, str, dict[str, str], bytes | None], tuple[int, str]]

_REPOSITORY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+$")


class GitHubError(Exception):
    def __init__(this, message: str, status: int = 0) -> None:
        super().__init__(message)
        this.status = status


def _send(method: str, url: str, headers: dict[str, str], body: bytes | None) -> tuple[int, str]:
    request = urllib.request.Request(url, data=body, method=method, headers=headers)  # noqa: S310  (always api.github.com)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310
            return response.status, response.read().decode("utf-8")
    except urllib.error.HTTPError as error:
        return error.code, error.read().decode("utf-8", errors="replace")


class GitHub:
    """The few calls an upgrade needs, made with a token: an installation's, or a person's."""

    def __init__(this, token: str, transport: Transport | None = None, api: str = API) -> None:
        this.token = token
        this.transport = transport or _send
        this.api = api.rstrip("/")

    def request(this, method: str, path: str, payload: dict[str, Any] | None = None) -> Any:
        headers = {"Accept": "application/vnd.github+json", "Authorization": f"Bearer {this.token}",
                   "X-GitHub-Api-Version": "2022-11-28", "User-Agent": "venom-upgrade"}
        body = None
        if payload is not None:
            body = json.dumps(payload).encode("utf-8")
            headers["Content-Type"] = "application/json"
        status, text = this.transport(method, f"{this.api}{path}", headers, body)
        if status >= 400:
            try:
                message = json.loads(text).get("message") or text
            except (ValueError, AttributeError):
                message = text
            raise GitHubError(f"GitHub answered {status} to {method} {path}: {message}", status)
        return json.loads(text) if text.strip() else None

    def repository(this, name: str) -> dict[str, Any]:
        return this.request("GET", f"/repos/{name}")

    def openPullRequests(this, name: str, head: str) -> list[dict[str, Any]]:
        owner = name.split("/", 1)[0]
        return this.request("GET", f"/repos/{name}/pulls?state=open&head={owner}:{head}") or []

    def createPullRequest(this, name: str, title: str, body: str, head: str, base: str) -> dict[str, Any]:
        return this.request("POST", f"/repos/{name}/pulls", {"title": title, "body": body, "head": head, "base": base})

    def updatePullRequest(this, name: str, number: int, title: str, body: str) -> dict[str, Any]:
        return this.request("PATCH", f"/repos/{name}/pulls/{number}", {"title": title, "body": body})


class GitHubApp:
    """A GitHub App: it signs in as itself, then asks for a short-lived token for one installation."""

    def __init__(this, appId: str | int, privateKey: str, transport: Transport | None = None, api: str = API) -> None:
        this.appId = str(appId)
        this.privateKey = privateKey
        this.transport = transport or _send
        this.api = api.rstrip("/")

    def jwt(this, now: float | None = None) -> str:
        """The app's own token, signed with its private key, good for nine minutes."""
        try:
            from cryptography.hazmat.primitives import hashes, serialization
            from cryptography.hazmat.primitives.asymmetric import padding
        except ImportError as error:  # pragma: no cover
            raise GitHubError("Signing in as a GitHub App needs the cryptography package: pip install 'venom-upgrade[github]'") from error

        issued = int(now if now is not None else time.time())
        header = _base64Url(json.dumps({"alg": "RS256", "typ": "JWT"}, separators=(",", ":")).encode())
        claims = _base64Url(json.dumps({"iat": issued - 60, "exp": issued + 540, "iss": this.appId}, separators=(",", ":")).encode())
        key = serialization.load_pem_private_key(this.privateKey.encode("utf-8"), password=None)
        signature = key.sign(f"{header}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())
        return f"{header}.{claims}.{_base64Url(signature)}"

    def _asApp(this) -> GitHub:
        return GitHub(this.jwt(), this.transport, this.api)

    def installationToken(this, installationId: str | int) -> str:
        return this._asApp().request("POST", f"/app/installations/{installationId}/access_tokens")["token"]

    def installation(this, installationId: str | int) -> dict[str, Any]:
        return this._asApp().request("GET", f"/app/installations/{installationId}")

    def repositories(this, installationId: str | int) -> list[dict[str, Any]]:
        """The repositories the installation was given, newest push first."""
        client = GitHub(this.installationToken(installationId), this.transport, this.api)
        found: list[dict[str, Any]] = []
        page = 1
        while page <= 10:
            answer = client.request("GET", f"/installation/repositories?per_page=100&page={page}") or {}
            batch = answer.get("repositories") or []
            found += batch
            if len(batch) < 100:
                break
            page += 1
        return sorted(found, key=lambda repository: repository.get("pushed_at") or "", reverse=True)


def _base64Url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


# git -----------------------------------------------------------------------------------------------

Runner = Callable[..., "subprocess.CompletedProcess[str]"]


def _git(arguments: list[str], cwd: Path | None = None, token: str | None = None, run: Runner | None = None) -> str:
    """Run git quietly, with no prompts, no hooks, and the token (when one is needed) in a header."""
    command = ["git", "-c", f"core.hooksPath={os.devnull}", "-c", "core.symlinks=false", "-c", "credential.helper="]
    if token:
        basic = base64.b64encode(f"x-access-token:{token}".encode()).decode("ascii")
        command += ["-c", f"http.extraheader=Authorization: Basic {basic}"]
    command += arguments
    environment = {**os.environ, "GIT_TERMINAL_PROMPT": "0", "GIT_ASKPASS": "echo"}
    result = (run or subprocess.run)(command, cwd=str(cwd) if cwd else None, capture_output=True, text=True, env=environment, timeout=300)
    if result.returncode != 0:
        words = (result.stderr or result.stdout or "").strip()
        if token:
            words = words.replace(token, "(token)")
        raise GitHubError(f"git {arguments[0]} failed: {words[-600:]}")
    return result.stdout


@dataclass
class PullRequestResult:
    repository: str
    report: Report
    branch: str | None = None
    url: str | None = None
    number: int | None = None
    updated: bool = False

    @property
    def opened(this) -> bool:
        return this.url is not None

    def toDict(this) -> dict[str, Any]:
        return {"repository": this.repository, "branch": this.branch, "url": this.url, "number": this.number,
                "updated": this.updated, "report": this.report.toDict()}


def openPullRequest(repository: str, token: str, to: str | None = None, base: str | None = None, online: bool = True,
                    skip: list[str] | None = None, only: list[str] | None = None, transport: Transport | None = None,
                    run: Runner | None = None, workFolder: str | Path | None = None, server: str = "https://github.com",
                    api: str = API) -> PullRequestResult:
    """Clone `owner/name`, upgrade it, push the branch `venom-upgrade/<release>` and open the pull request.

    A repository that is already up to date gets no branch and no pull request: `result.opened` is False.
    Running it again for the same release updates the branch and the open pull request, it does not open a second."""
    if not _REPOSITORY.match(repository):
        raise GitHubError(f"[{repository}] is not a repository name. Write it as owner/name.")
    client = GitHub(token, transport, api)
    details = client.repository(repository)
    base = base or details.get("default_branch") or "main"

    folder = Path(tempfile.mkdtemp(prefix="venom-upgrade-", dir=str(workFolder) if workFolder else None))
    try:
        clone = folder / "repository"
        _git(["clone", "--quiet", "--depth", "1", "--branch", base, f"{server.rstrip('/')}/{repository}.git", str(clone)], token=token, run=run)
        report = Upgrader(clone, to=to, online=online, skip=skip, only=only).run()
        result = PullRequestResult(repository, report)
        if not report.hasChanges:
            return result

        branch = f"venom-upgrade/{report.toVersion}"
        _git(["checkout", "--quiet", "-B", branch], cwd=clone, run=run)
        _git(["add", "--all"], cwd=clone, run=run)
        _git(["-c", f"user.name={BOT_NAME}", "-c", f"user.email={BOT_EMAIL}", "commit", "--quiet", "--no-verify", "-m", report.title()],
             cwd=clone, run=run)
        _git(["push", "--quiet", "--force", "origin", f"HEAD:refs/heads/{branch}"], cwd=clone, token=token, run=run)

        result.branch = branch
        body = report.toMarkdown()
        existing = client.openPullRequests(repository, branch)
        if existing:
            pull = client.updatePullRequest(repository, existing[0]["number"], report.title(), body)
            result.updated = True
        else:
            pull = client.createPullRequest(repository, report.title(), body, branch, base)
        result.url, result.number = pull.get("html_url"), pull.get("number")
        return result
    finally:
        removeFolder(folder)


def removeFolder(folder: Path) -> None:
    """Delete a clone completely. git marks its object files read-only, which Windows refuses to delete as they are."""
    def makeWritableAndRetry(remove: Callable[..., Any], path: str, _error: Any) -> None:
        try:
            os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            remove(path)
        except OSError:
            pass

    shutil.rmtree(folder, onerror=makeWritableAndRetry)
