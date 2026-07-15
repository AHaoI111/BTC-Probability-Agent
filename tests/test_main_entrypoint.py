import sys

import main as project_main


def test_main_defaults_to_web(monkeypatch):
    called = []
    monkeypatch.setattr(sys, "argv", ["main.py"])
    monkeypatch.setattr(project_main.cli, "main", lambda: called.append(list(sys.argv)))

    project_main.run()

    assert called == [["main.py", "web"]]


def test_main_preserves_explicit_subcommand(monkeypatch):
    called = []
    monkeypatch.setattr(sys, "argv", ["main.py", "settle"])
    monkeypatch.setattr(project_main.cli, "main", lambda: called.append(list(sys.argv)))

    project_main.run()

    assert called == [["main.py", "settle"]]
