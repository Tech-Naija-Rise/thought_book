"""Guard the no-network-on-startup privacy rule against regressions."""

import ast
from pathlib import Path


PROJECT_ROOT = Path(__file__).resolve().parents[1]


def _method_calls(source: str, class_name: str, method_name: str) -> set[str]:
    tree = ast.parse(source)
    for node in tree.body:
        if isinstance(node, ast.ClassDef) and node.name == class_name:
            for member in node.body:
                if isinstance(member, ast.FunctionDef) and member.name == method_name:
                    return {
                        child.attr
                        for child in ast.walk(member)
                        if isinstance(child, ast.Attribute)
                    }
    raise AssertionError(f"{class_name}.{method_name} was not found")


def test_application_startup_does_not_start_external_network_checks():
    source = (PROJECT_ROOT / "note_app.py").read_text(encoding="utf-8")
    calls = _method_calls(source, "NoteApp", "__init__")

    assert "server_ping_and_price_get" not in calls
    assert "background_update_check" not in calls


def test_manual_update_check_remains_available():
    source = (PROJECT_ROOT / "note_app.py").read_text(encoding="utf-8")
    calls = _method_calls(source, "NoteApp", "obvi_update_check")

    assert "_check" in calls
