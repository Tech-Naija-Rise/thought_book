import sys

import pytest

from release import deploy


def test_build_exe_runs_from_project_root_with_current_interpreter(tmp_path, monkeypatch):
    project_root = tmp_path / "project with spaces"
    project_root.mkdir()
    entry_point = project_root / "main.py"
    entry_point.write_text("", encoding="utf-8")
    dist_dir = project_root / "dist"
    build_dir = project_root / "build"
    monkeypatch.setattr(deploy, "PROJECT_ROOT", project_root)
    monkeypatch.setattr(deploy, "DIST_DIR", dist_dir)
    monkeypatch.setattr(deploy, "BUILD_DIR", build_dir)

    calls = []

    def fake_run(command, cwd, check):
        calls.append((command, cwd, check))
        executable = dist_dir / deploy.APP_FULLNAME / f"{deploy.APP_FULLNAME}.exe"
        executable.parent.mkdir(parents=True)
        executable.write_bytes(b"test executable")

    monkeypatch.setattr(deploy.subprocess, "run", fake_run)

    executable = deploy.build_exe(entry_point)

    command, cwd, check = calls[0]
    assert command[:3] == [sys.executable, "-m", "PyInstaller"]
    assert command[command.index("--contents-directory") + 1] == "_internal"
    assert cwd == project_root
    assert check is True
    assert executable.is_file()


def test_write_nsi_uses_project_build_directory_and_version(tmp_path, monkeypatch):
    build_dir = tmp_path / "build"
    dist_dir = tmp_path / "dist"
    monkeypatch.setattr(deploy, "BUILD_DIR", build_dir)
    monkeypatch.setattr(deploy, "DIST_DIR", dist_dir)

    nsi_path, installer_name = deploy.write_nsi("2.3.4")

    content = nsi_path.read_text(encoding="utf-8")
    assert nsi_path.parent == build_dir
    assert installer_name == "BMTB_Installer_2.3.4.exe"
    assert f'OutFile "{dist_dir / installer_name}"' in content
    assert f'File /r "{dist_dir / deploy.APP_FULLNAME / "_internal"}"' in content


def test_prerequisites_reject_non_windows_hosts(monkeypatch):
    monkeypatch.setattr(deploy.sys, "platform", "linux")

    with pytest.raises(RuntimeError, match="only be built on Windows"):
        deploy.check_prerequisites()


def test_main_reports_missing_nsis_before_building(monkeypatch, capsys):
    monkeypatch.setattr(deploy.sys, "platform", "win32")
    monkeypatch.setattr(deploy.importlib.util, "find_spec", lambda _: object())
    monkeypatch.setattr(deploy.shutil, "which", lambda _: None)

    assert deploy.main([]) == 1
    assert "NSIS was not found on PATH" in capsys.readouterr().err



def test_write_build_version_creates_temporary_runtime_version_module(tmp_path, monkeypatch):
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir()
    monkeypatch.setattr(deploy, "PROJECT_ROOT", tmp_path)

    build_info = deploy.write_build_version("2.0.2b1")

    assert build_info == scripts_dir / "build_info.py"
    assert build_info.read_text(encoding="utf-8") == "APP_VERSION = '2.0.2b1'\n"
    build_info.unlink()
    assert not build_info.exists()


def test_write_build_version_refuses_to_overwrite_existing_file(tmp_path, monkeypatch):
    scripts_dir = tmp_path / "scripts"
    scripts_dir.mkdir()
    build_info = scripts_dir / "build_info.py"
    build_info.write_text("APP_VERSION = 'local'\n", encoding="utf-8")
    monkeypatch.setattr(deploy, "PROJECT_ROOT", tmp_path)

    with pytest.raises(RuntimeError, match="Refusing to overwrite"):
        deploy.write_build_version("2.0.2b1")

    assert build_info.read_text(encoding="utf-8") == "APP_VERSION = 'local'\n"
