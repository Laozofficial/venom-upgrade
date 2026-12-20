import json
from pathlib import Path

import pytest

from venom_upgrade.rules.skeleton import skeletons

# What PyPI is said to hold in these tests: no test talks to the network
RELEASES = {"venom-framework": "0.0.23", "venom-orm": "0.0.12", "venom-fang": "0.0.6", "venom-console": "0.0.7",
            "venom-auth": "0.0.5", "venom-validator": "0.0.3", "venom-ai": "0.0.5"}


def fakePyPI(url):
    name = url.rstrip("/").split("/")[-2]
    return json.dumps({"info": {"version": RELEASES[name]}})


def writeApp(root: Path, release: str = "0.0.2", database: str = "sqlite", name: str = "Shop") -> Path:
    """An application exactly as `venom new` wrote it in that release of venom-console."""
    data = skeletons()
    for path, versions in data["files"].items():
        byDatabase = versions.get(release)
        if byDatabase is None:
            continue
        digest = byDatabase.get("*") or byDatabase[database]
        text = data["contents"][digest].replace(data["app_name"].lower(), name.lower()).replace(data["app_name"], name)
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode("utf-8"))
    return root


@pytest.fixture
def app(tmp_path):
    return writeApp(tmp_path / "shop")


@pytest.fixture
def newApp(tmp_path):
    return writeApp(tmp_path / "shop", release=skeletons()["releases"][-1])


def read(root: Path, path: str) -> str:
    return (root / path).read_bytes().decode("utf-8")


def write(root: Path, path: str, text: str) -> None:
    target = root / path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(text.encode("utf-8"))
