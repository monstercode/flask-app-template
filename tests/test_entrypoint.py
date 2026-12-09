"""Qué proceso lanza entrypoint.py según APP_PROCESS, y la regla de dependencias entre paquetes."""
import ast
import sys
from pathlib import Path

import pytest

import entrypoint


def test_web_runs_gunicorn_with_the_flask_app():
    argv = entrypoint.build_argv("web", ["--log-level", "debug"])

    assert argv[:3] == [sys.executable, "-m", "gunicorn"]
    assert "web.server:flask_app" in argv
    assert argv[-2:] == ["--log-level", "debug"]


def test_job_runs_as_module(tmp_path, monkeypatch):
    (tmp_path / "cleanup.py").write_text("")
    (tmp_path / "_helpers.py").write_text("")
    monkeypatch.setattr(entrypoint, "JOBS_DIR", tmp_path)

    assert entrypoint.available_processes() == ["web", "jobs.cleanup"]
    assert entrypoint.build_argv("jobs.cleanup", ["--dry-run"]) == [
        sys.executable, "-m", "jobs.cleanup", "--dry-run",
    ]


@pytest.mark.parametrize("process", ["", "cleanup", "jobs._helpers", "commands.create_user", "jobs.cleanup; rm -rf /", "os"])
def test_unknown_processes_are_rejected(process, tmp_path, monkeypatch):
    (tmp_path / "cleanup.py").write_text("")
    (tmp_path / "_helpers.py").write_text("")
    monkeypatch.setattr(entrypoint, "JOBS_DIR", tmp_path)

    with pytest.raises(SystemExit, match="no es válido"):
        entrypoint.build_argv(process, [])


def imported_modules(path):
    tree = ast.parse(path.read_text(), filename=str(path))
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


@pytest.mark.parametrize(
    "package, forbidden",
    [
        ("core", ("web", "jobs", "commands")),
        ("jobs", ("web", "commands")),
        ("commands", ("web", "jobs")),
        ("migrations", ("web", "jobs", "commands")),
    ],
)
def test_dependency_rule(package, forbidden):
    """core es la lógica de negocio: no sabe de Flask, jobs ni commands."""
    violations = [
        f"{path.relative_to(entrypoint.ROOT_DIR)}: {module}"
        for path in Path(entrypoint.ROOT_DIR, package).rglob("*.py")
        for module in imported_modules(path)
        if module.split(".")[0] in forbidden or (package == "core" and module.split(".")[0] == "flask")
    ]
    assert violations == []
