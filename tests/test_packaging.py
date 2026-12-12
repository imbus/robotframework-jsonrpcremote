"""The package metadata: the declared distributions, the shared version and the pins between the packages."""

import ast
import re
import sys
import tomllib
from pathlib import Path
from typing import Any

import pytest

ROOT = Path(__file__).parent.parent

# The pyproject.toml of each of the four packages, which share one version.
PYPROJECTS = (
    "pyproject.toml",
    "packages/jsonrpcpeer/pyproject.toml",
    "packages/protocol/pyproject.toml",
    "packages/server/pyproject.toml",
)

# The distribution that provides each top-level module that the packages import from outside the
# standard library.
DISTRIBUTIONS = {
    "jsonrpcpeer": "jsonrpcpeer",
    "robot": "robotframework",
    "robot_jsonrpcremote_protocol": "robotframework-jsonrpcremote-protocol",
    "typing_extensions": "typing-extensions",
}


# The standard library, with the module that only type checkers know, from typeshed's stubs of it.
_STANDARD = sys.stdlib_module_names | {"_typeshed"}


def _normalize(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def _imported_modules(package: Path) -> set[str]:
    modules: set[str] = set()
    for source in package.rglob("*.py"):
        for node in ast.walk(ast.parse(source.read_text(encoding="utf-8"))):
            if isinstance(node, ast.Import):
                modules |= {alias.name.split(".")[0] for alias in node.names}
            elif isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
                modules.add(node.module.split(".")[0])
    return {module for module in modules if module not in _STANDARD and module != package.name}


def _distribution(dependency: str) -> str:
    return _normalize(re.split(r"[\s;<>=!~\[]", dependency, maxsplit=1)[0])


def _declared_distributions(pyproject: Path) -> set[str]:
    dependencies = tomllib.loads(pyproject.read_text(encoding="utf-8"))["project"].get("dependencies", [])
    return {_distribution(dependency) for dependency in dependencies}


def _load(pyproject: str) -> dict[str, Any]:
    return tomllib.loads((ROOT / pyproject).read_text(encoding="utf-8"))


def _own_dependencies() -> dict[str, list[str]]:
    """The dependencies of each package on one of the four packages, its extras included, as written."""
    projects = {pyproject: _load(pyproject)["project"] for pyproject in PYPROJECTS}
    names = {_normalize(project["name"]) for project in projects.values()}
    return {
        pyproject: [
            dependency
            for dependency in [
                *project.get("dependencies", []),
                *(extra for extras in project.get("optional-dependencies", {}).values() for extra in extras),
            ]
            if _distribution(dependency) in names
        ]
        for pyproject, project in projects.items()
    }


@pytest.mark.parametrize(
    ("package", "pyproject"),
    [
        ("src/JsonRpcRemote", "pyproject.toml"),
        ("packages/server/src/robot_jsonrpcremote_server", "packages/server/pyproject.toml"),
        ("packages/protocol/src/robot_jsonrpcremote_protocol", "packages/protocol/pyproject.toml"),
        ("packages/jsonrpcpeer/src/jsonrpcpeer", "packages/jsonrpcpeer/pyproject.toml"),
    ],
)
def test_a_package_declares_every_distribution_it_imports(package: str, pyproject: str) -> None:
    imported = _imported_modules(ROOT / package)
    declared = _declared_distributions(ROOT / pyproject)
    assert {_normalize(DISTRIBUTIONS.get(module, module)) for module in imported} <= declared


def test_the_packages_share_one_version_and_pin_each_other_to_it() -> None:
    versions = {pyproject: _load(pyproject)["project"]["version"] for pyproject in PYPROJECTS}
    assert len(set(versions.values())) == 1, versions
    version = versions["pyproject.toml"]

    own_dependencies = _own_dependencies()
    # The client and the server depend on the peer and the protocol, the protocol on the peer, and the client's extra
    # `server` on the server.
    assert sum(len(dependencies) for dependencies in own_dependencies.values()) == 6
    not_pinned = [
        f"{pyproject}: {dependency}"
        for pyproject, dependencies in own_dependencies.items()
        for dependency in dependencies
        if dependency != f"{_distribution(dependency)}=={version}"
    ]
    assert not_pinned == []


def test_every_pin_is_updated_by_cz_bump() -> None:
    # As commitizen reads them: "<path>:<regex>", and the regex selects the lines in which `cz bump` replaces the
    # version, searched in each line.
    regexes: dict[str, list[re.Pattern[str]]] = {}
    for entry in _load("pyproject.toml")["tool"]["commitizen"]["version_files"]:
        path, _, regex = entry.partition(":")
        if regex:
            regexes.setdefault(path, []).append(re.compile(regex))

    missed = []
    for pyproject, dependencies in _own_dependencies().items():
        lines = (ROOT / pyproject).read_text(encoding="utf-8").splitlines(keepends=True)
        for dependency in dependencies:
            pin_lines = [line for line in lines if f'"{dependency}"' in line]
            if not pin_lines or not all(
                any(regex.search(line) for regex in regexes.get(pyproject, [])) for line in pin_lines
            ):
                missed.append(f"{pyproject}: {dependency}")
    assert missed == []
