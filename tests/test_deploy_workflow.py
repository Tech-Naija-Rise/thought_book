"""Deployment workflow and failure-path coverage for deploy.py."""

import importlib
import os
import subprocess
import sys
from pathlib import Path

import pytest

from release import deploy


def _mock_available_prerequisites(monkeypatch, tmp_path):
    assets = [tmp_path / name for name in ("logo.ico", "logo.png", "banner_h.bmp", "banner_v.bmp")]
    for asset in assets:
        asset.write_bytes(b"asset")
    monkeypatch.setattr(deploy, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(deploy, "APP_ICON", assets[0])
    monkeypatch.setattr(deploy, "APP_PHOTO", assets[1])
    monkeypatch.setattr(deploy.importlib.util, "find_spec", lambda _name: object())
    monkeypatch.setattr(deploy.shutil, "which", lambda _name: "makensis")


def test_prerequisites_require_pyinstaller(monkeypatch, tmp_path):
    _mock_available_prerequisites(monkeypatch, tmp_path)
    monkeypatch.setattr(deploy.sys, "platform", "win32")
    monkeypatch.setattr(deploy.importlib.util, "find_spec", lambda _name: None)

    with pytest.raises(RuntimeError, match="PyInstaller is missing"):
        deploy.check_prerequisites()


def test_prerequisites_require_each_installer_asset(monkeypatch, tmp_path):
    _mock_available_prerequisites(monkeypatch, tmp_path)
    monkeypatch.setattr(deploy.sys, "platform", "win32")
    (tmp_path / "banner_v.bmp").unlink()

    with pytest.raises(RuntimeError, match="Required build asset not found"):
        deploy.check_prerequisites()


def test_build_exe_rejects_missing_entry_point(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "PROJECT_ROOT", tmp_path)

    with pytest.raises(FileNotFoundError, match="Application entry point not found"):
        deploy.build_exe(tmp_path / "missing main.py")


def test_build_exe_rejects_successful_pyinstaller_without_executable(tmp_path, monkeypatch):
    entry_point = tmp_path / "main.py"
    entry_point.write_text("", encoding="utf-8")
    monkeypatch.setattr(deploy, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(deploy, "DIST_DIR", tmp_path / "dist")
    monkeypatch.setattr(deploy, "BUILD_DIR", tmp_path / "build")
    monkeypatch.setattr(deploy.subprocess, "run", lambda *args, **kwargs: None)

    with pytest.raises(RuntimeError, match="did not produce the expected executable"):
        deploy.build_exe(entry_point)


def test_build_exe_propagates_pyinstaller_failure(tmp_path, monkeypatch):
    entry_point = tmp_path / "main.py"
    entry_point.write_text("", encoding="utf-8")
    monkeypatch.setattr(deploy, "PROJECT_ROOT", tmp_path)
    monkeypatch.setattr(deploy, "DIST_DIR", tmp_path / "dist")
    monkeypatch.setattr(deploy, "BUILD_DIR", tmp_path / "build")

    def fail_run(_command, **_kwargs):
        raise subprocess.CalledProcessError(1, "PyInstaller")

    monkeypatch.setattr(deploy.subprocess, "run", fail_run)

    with pytest.raises(subprocess.CalledProcessError):
        deploy.build_exe(entry_point)


def test_compile_installer_runs_makensis_from_project_root(tmp_path, monkeypatch):
    monkeypatch.setattr(deploy, "PROJECT_ROOT", tmp_path)
    nsi_path = tmp_path / "build" / "BMTB.nsi"
    calls = []
    monkeypatch.setattr(
        deploy.subprocess,
        "run",
        lambda command, cwd, check: calls.append((command, cwd, check)),
    )

    deploy.compile_installer(nsi_path)

    assert calls == [(["makensis", "/V2", str(nsi_path.resolve())], tmp_path, True)]


def test_generated_installer_is_per_user_and_keeps_app_data_on_uninstall(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(deploy, "BUILD_DIR", tmp_path / "build")

    nsi_path, _installer_name = deploy.write_nsi("2.4.0")
    content = nsi_path.read_text(encoding="utf-8")

    assert 'InstallDir "$LOCALAPPDATA\\BM\\BMTB"' in content
    assert 'InstallDirRegKey HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Thought Book" "InstallLocation"' in content
    assert "RequestExecutionLevel user" in content
    assert 'AllowSkipFiles off' in content
    assert 'RMDir /r "$INSTDIR\\_internal"' in content
    assert 'Delete "$INSTDIR\\Thought Book.exe"' in content
    assert 'RMDir "$INSTDIR"' in content
    assert 'RMDir /r "$INSTDIR"' not in content
    assert 'RMDir /r "$APPDATA' not in content
    assert 'DeleteRegKey HKCU "Software\\Microsoft\\Windows\\CurrentVersion\\Uninstall\\Thought Book"' in content


def test_runtime_constants_import_generated_build_version(tmp_path, monkeypatch):
    package_dir = tmp_path / "runtime_scripts"
    package_dir.mkdir()
    (package_dir / "__init__.py").write_text("", encoding="utf-8")
    source_constants = Path(deploy.__file__).resolve().parents[1] / "scripts" / "constants.py"
    (package_dir / "constants.py").write_text(
        source_constants.read_text(encoding="utf-8"), encoding="utf-8"
    )
    (package_dir / "build_info.py").write_text(
        "APP_VERSION = '2.4.0b1'\n", encoding="utf-8"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setenv("APPDATA", str(tmp_path / "appdata"))

    constants = importlib.import_module("runtime_scripts.constants")
    try:
        assert constants.APP_VERSION == "2.4.0b1"
    finally:
        constants.handler.close()


def test_frozen_resource_paths_do_not_depend_on_current_directory(monkeypatch, tmp_path):
    from scripts import constants

    bundle_root = tmp_path / "bundle" / "_internal"
    monkeypatch.setattr(constants.sys, "frozen", True, raising=False)
    monkeypatch.setattr(constants.sys, "_MEIPASS", str(bundle_root), raising=False)

    assert constants.resource_path("imgs/logo.png") == (
        bundle_root / "data" / "imgs" / "logo.png"
    )


def test_main_completes_full_build_and_removes_temporary_version_module(
    tmp_path, monkeypatch, capsys
):
    project_root = tmp_path / "project"
    scripts_dir = project_root / "scripts"
    scripts_dir.mkdir(parents=True)
    dist_dir = project_root / "dist"
    build_dir = project_root / "build"
    monkeypatch.setattr(deploy, "PROJECT_ROOT", project_root)
    monkeypatch.setattr(deploy, "DIST_DIR", dist_dir)
    monkeypatch.setattr(deploy, "BUILD_DIR", build_dir)
    monkeypatch.setattr(deploy, "check_prerequisites", lambda: None)
    observed = []

    def fake_build_exe():
        build_info = scripts_dir / "build_info.py"
        observed.append(build_info.read_text(encoding="utf-8"))
        executable = dist_dir / deploy.APP_FULLNAME / f"{deploy.APP_FULLNAME}.exe"
        executable.parent.mkdir(parents=True)
        executable.write_bytes(b"exe")
        return executable

    monkeypatch.setattr(deploy, "build_exe", fake_build_exe)
    written = []
    real_write_nsi = deploy.write_nsi

    def track_write_nsi(version):
        result = real_write_nsi(version)
        written.append(result)
        return result

    monkeypatch.setattr(deploy, "write_nsi", track_write_nsi)

    def fake_compile(nsi_path):
        assert nsi_path == written[0][0]
        (dist_dir / written[0][1]).write_bytes(b"installer")

    monkeypatch.setattr(deploy, "compile_installer", fake_compile)

    assert deploy.main(["--version", "2.4.0b1"]) == 0

    build_info = scripts_dir / "build_info.py"
    assert observed == ["APP_VERSION = '2.4.0b1'\n"]
    assert not build_info.exists()
    assert (dist_dir / written[0][1]).read_bytes() == b"installer"
    assert "Installer built successfully" in capsys.readouterr().out


def test_main_rejects_invalid_version_before_checking_prerequisites(monkeypatch, capsys):
    checked = []
    monkeypatch.setattr(deploy, "check_prerequisites", lambda: checked.append(True))

    assert deploy.main(["--version", "not a version"]) == 1

    assert checked == []
    assert "Invalid --version value" in capsys.readouterr().err


def test_main_cleans_build_version_module_when_executable_build_fails(
    tmp_path, monkeypatch, capsys
):
    project_root = tmp_path / "project"
    (project_root / "scripts").mkdir(parents=True)
    monkeypatch.setattr(deploy, "PROJECT_ROOT", project_root)
    monkeypatch.setattr(deploy, "check_prerequisites", lambda: None)
    monkeypatch.setattr(
        deploy,
        "build_exe",
        lambda: (_ for _ in ()).throw(RuntimeError("simulated build failure")),
    )

    assert deploy.main(["--version", "2.4.0b1"]) == 1

    assert not (project_root / "scripts" / "build_info.py").exists()
    assert "simulated build failure" in capsys.readouterr().err


def test_main_reports_missing_installer_artifact(tmp_path, monkeypatch, capsys):
    project_root = tmp_path / "project"
    scripts_dir = project_root / "scripts"
    scripts_dir.mkdir(parents=True)
    monkeypatch.setattr(deploy, "PROJECT_ROOT", project_root)
    monkeypatch.setattr(deploy, "DIST_DIR", project_root / "dist")
    monkeypatch.setattr(deploy, "BUILD_DIR", project_root / "build")
    monkeypatch.setattr(deploy, "check_prerequisites", lambda: None)
    monkeypatch.setattr(deploy, "build_exe", lambda: project_root / "app.exe")
    monkeypatch.setattr(
        deploy,
        "compile_installer",
        lambda _nsi_path: None,
    )

    assert deploy.main(["--version", "2.4.0b1"]) == 1

    assert not (scripts_dir / "build_info.py").exists()
    assert "NSIS did not produce the expected installer" in capsys.readouterr().err


def test_open_output_folder_uses_platform_folder_handler(monkeypatch, tmp_path):
    opened = []
    monkeypatch.setattr(os, "startfile", lambda path: opened.append(path), raising=False)

    deploy.open_output_folder(tmp_path)

    assert opened == [tmp_path]


def test_open_output_folder_reports_missing_directory(monkeypatch, tmp_path, capsys):
    def missing(_path):
        raise FileNotFoundError

    monkeypatch.setattr(os, "startfile", missing, raising=False)

    deploy.open_output_folder(tmp_path / "missing")

    assert "Error: Folder not found" in capsys.readouterr().out
