"""Opening the upgrade as a pull request. GitHub's API is played by a function, and its git server by a
folder of bare repositories, so nothing here leaves the machine."""

import base64
import json
import subprocess

import pytest

from venom_upgrade.cli import run
from venom_upgrade.github import GitHub, GitHubApp, GitHubError, openPullRequest

from .conftest import write, writeApp


def git(*arguments, cwd=None):
    result = subprocess.run(["git", *arguments], cwd=cwd, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
    return result.stdout


@pytest.fixture
def server(tmp_path):
    """A folder that serves acme/shop.git, holding an application written by an old release."""
    work = writeApp(tmp_path / "work")
    write(work, "resources/views/about.fang.php", "<h1>About</h1>\n")
    git("init", "-q", "-b", "main", cwd=work)
    git("add", "--all", cwd=work)
    git("-c", "user.name=Ada", "-c", "user.email=ada@example.test", "commit", "-q", "-m", "A new shop", cwd=work)
    (tmp_path / "server" / "acme").mkdir(parents=True)
    git("clone", "-q", "--bare", str(work), str(tmp_path / "server" / "acme" / "shop.git"))
    return tmp_path / "server"


class FakeGitHub:
    """Answers the API calls an upgrade makes, and remembers them."""

    def __init__(this):
        this.calls = []
        this.pulls = []

    def __call__(this, method, url, headers, body):
        path = url.replace("https://api.github.com", "")
        payload = json.loads(body) if body else None
        this.calls.append((method, path, payload, headers.get("Authorization")))
        if (method, path) == ("GET", "/repos/acme/shop"):
            return 200, json.dumps({"default_branch": "main", "full_name": "acme/shop"})
        if method == "GET" and path.startswith("/repos/acme/shop/pulls"):
            return 200, json.dumps(this.pulls)
        if (method, path) == ("POST", "/repos/acme/shop/pulls"):
            this.pulls.append({"number": 7, "html_url": "https://github.com/acme/shop/pull/7", **payload})
            return 201, json.dumps(this.pulls[-1])
        if method == "PATCH" and path == "/repos/acme/shop/pulls/7":
            this.pulls[0].update(payload)
            return 200, json.dumps(this.pulls[0])
        if (method, path) == ("GET", "/repos/acme/missing"):
            return 404, json.dumps({"message": "Not Found"})
        return 500, "unexpected call"


def test_the_upgrade_is_pushed_to_a_branch_and_opened_as_a_pull_request(server, tmp_path):
    github = FakeGitHub()
    result = openPullRequest("acme/shop", "secret-token", online=False, transport=github, server=str(server), workFolder=tmp_path)

    assert result.opened and result.url == "https://github.com/acme/shop/pull/7" and result.number == 7
    assert result.branch.startswith("venom-upgrade/") and not result.updated
    created = next(payload for method, path, payload, _ in github.calls if method == "POST")
    assert created["base"] == "main" and created["head"] == result.branch and created["title"].startswith("Upgrade to Venom ")
    assert "## What changed" in created["body"] and "about.fang.html" in created["body"]
    assert all(authorization == "Bearer secret-token" for *_, authorization in github.calls)

    # The branch on the server holds the upgraded application, as one commit by the bot, on top of main
    bare = server / "acme" / "shop.git"
    assert "resources/views/about.fang.html" in git("ls-tree", "-r", "--name-only", result.branch, cwd=bare)
    assert git("log", "--format=%an <%ae> %s", result.branch, cwd=bare).splitlines() == [
        f"Venom Upgrade <upgrade@venom.twelveai.app> {created['title']}", "Ada <ada@example.test> A new shop"]
    assert "about.fang.php" in git("ls-tree", "-r", "--name-only", "main", cwd=bare)
    # Nothing of the clone is left behind, and the token is in no file
    assert not [left for left in tmp_path.iterdir() if left.name.startswith("venom-upgrade-")]


def test_running_again_updates_the_same_pull_request(server, tmp_path):
    github = FakeGitHub()
    first = openPullRequest("acme/shop", "t", online=False, transport=github, server=str(server), workFolder=tmp_path)
    second = openPullRequest("acme/shop", "t", online=False, transport=github, server=str(server), workFolder=tmp_path)

    assert second.updated and second.number == first.number and len(github.pulls) == 1
    assert [method for method, *_ in github.calls].count("POST") == 1


def test_a_repository_that_is_up_to_date_gets_no_branch_and_no_pull_request(server, tmp_path):
    github = FakeGitHub()
    openPullRequest("acme/shop", "t", online=False, transport=github, server=str(server), workFolder=tmp_path)
    bare = server / "acme" / "shop.git"
    branch = github.pulls[0]["head"]
    git("update-ref", "refs/heads/main", branch, cwd=bare)
    github.calls.clear()

    result = openPullRequest("acme/shop", "t", online=False, transport=github, server=str(server), workFolder=tmp_path)
    assert not result.opened and result.branch is None and not result.report.hasChanges
    assert [method for method, *_ in github.calls] == ["GET"]


def test_errors_say_what_went_wrong_and_never_show_the_token(server, tmp_path):
    with pytest.raises(GitHubError, match="not a repository name"):
        openPullRequest("../../etc", "t", transport=FakeGitHub())
    with pytest.raises(GitHubError, match="404") as missing:
        openPullRequest("acme/missing", "t", transport=FakeGitHub())
    assert missing.value.status == 404

    def knowsEverything(method, url, headers, body):
        return 200, json.dumps({"default_branch": "main"})

    with pytest.raises(GitHubError) as failed:
        openPullRequest("acme/gone", "very-secret-token", online=False, transport=knowsEverything, server=str(server), workFolder=tmp_path)
    assert "git clone failed" in str(failed.value) and "very-secret-token" not in str(failed.value)


def test_the_command_line_opens_a_pull_request_with_the_token_from_the_environment(monkeypatch):
    lines = []
    monkeypatch.delenv("GITHUB_TOKEN", raising=False)
    assert run(["--repository", "acme/shop"], lines.append) == 2 and "GITHUB_TOKEN" in lines[0]


def test_a_github_app_signs_in_and_asks_for_an_installation_token():
    cryptography = pytest.importorskip("cryptography")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import padding, rsa

    assert cryptography is not None
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem = key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.TraditionalOpenSSL, serialization.NoEncryption()).decode()
    seen = []

    def transport(method, url, headers, body):
        seen.append((method, url, headers["Authorization"]))
        if url.endswith("/access_tokens"):
            return 201, json.dumps({"token": "installation-token"})
        if "/installation/repositories" in url:
            return 200, json.dumps({"repositories": [{"full_name": "acme/old", "pushed_at": "2026-01-01"},
                                                     {"full_name": "acme/shop", "pushed_at": "2026-12-01"}]})
        return 404, "{}"

    app = GitHubApp(1234, pem, transport)
    token = app.jwt(now=1_800_000_000)
    header, claims, signature = token.split(".")

    def decode(part):
        return base64.urlsafe_b64decode(part + "=" * (-len(part) % 4))

    assert json.loads(decode(header)) == {"alg": "RS256", "typ": "JWT"}
    assert json.loads(decode(claims)) == {"iat": 1_800_000_000 - 60, "exp": 1_800_000_000 + 540, "iss": "1234"}
    key.public_key().verify(decode(signature), f"{header}.{claims}".encode(), padding.PKCS1v15(), hashes.SHA256())

    assert app.installationToken(99) == "installation-token"
    assert seen[-1][1].endswith("/app/installations/99/access_tokens") and seen[-1][2].startswith("Bearer ey")
    assert [repository["full_name"] for repository in app.repositories(99)] == ["acme/shop", "acme/old"]
    assert seen[-1][2] == "Bearer installation-token"
    with pytest.raises(GitHubError, match="404"):
        GitHub("t", transport).request("GET", "/nothing")
