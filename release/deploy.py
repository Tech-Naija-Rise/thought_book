# Windows executable and installer build workflow.
import argparse
import importlib.util
import shutil
from pathlib import Path
import subprocess
import sys
from packaging.version import InvalidVersion, Version

PROJECT_ROOT = Path(__file__).resolve().parents[1]
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from scripts.constants import APP_NAME, APP_SHORT_NAME, APP_VERSION
DIST_DIR = PROJECT_ROOT / "dist"
BUILD_DIR = PROJECT_ROOT / "build"
APP_ICON = PROJECT_ROOT / "imgs" / "logo.ico"
APP_PHOTO = PROJECT_ROOT / "imgs" / "logo.png"
APP_FULLNAME = APP_NAME

# NSIS installer template

NSIS_INSTALLER_TEMPLATE = r"""

!include "MUI2.nsh"
!include "nsDialogs.nsh"

Name "{APP_FULLNAME}"
OutFile "{APP_INSTALLER_OUTPUT}"
InstallDir "$LOCALAPPDATA\BM\{APP_SHORT_NAME}"
InstallDirRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}" "InstallLocation"
RequestExecutionLevel user  ; 🚫 No admin rights, per-user only

;--------------------------------
; Modern UI Settings
!define MUI_ABORTWARNING
!define MUI_ICON "{APP_ICON}"
!define MUI_UNICON "{APP_ICON}"
!define MUI_HEADERIMAGE
!define MUI_HEADERIMAGE_BITMAP "{APP_BANNER_H}"
!define MUI_WELCOMEFINISHPAGE_BITMAP "{APP_BANNER_V}"
!define MUI_UNFINISHPAGE_BITMAP "{APP_BANNER_V}"
!define MUI_WELCOMEPAGE_TEXT "Close Thought Book before installing or updating so Windows can replace its files."
BrandingText "TNR Software"

; Finish Page Launch Configuration (Updated to use a function for reliability)
!define MUI_FINISHPAGE_RUN "Launch {APP_NAME}"
!define MUI_FINISHPAGE_RUN_FUNCTION LaunchApp
Function LaunchApp
    Exec '"$INSTDIR\\{APP_FULLNAME}.exe"'
FunctionEnd

;--------------------------------
; Pages
!insertmacro MUI_PAGE_WELCOME
!insertmacro MUI_PAGE_DIRECTORY
!insertmacro MUI_PAGE_INSTFILES
!insertmacro MUI_PAGE_FINISH


!insertmacro MUI_UNPAGE_CONFIRM
!insertmacro MUI_UNPAGE_INSTFILES
!insertmacro MUI_UNPAGE_FINISH
!insertmacro MUI_LANGUAGE "English"

;--------------------------------
Section "Install"
    ; Never allow a locked application file to be skipped, which could leave
    ; a mixture of old and new application files after an update.
    AllowSkipFiles off
    SetOutPath "$INSTDIR"
    File "{APP_EXE}"
    File /r "{APP_INTERNAL_DIR}"

    ; Create Start Menu shortcut (user only)
    CreateDirectory "$SMPROGRAMS\{APP_NAME}"
    CreateShortCut "$SMPROGRAMS\{APP_NAME}\{APP_NAME}.lnk" \
        "$INSTDIR\{APP_FULLNAME}.exe" "" "$INSTDIR\{APP_FULLNAME}.exe" 0

    ; Create Desktop shortcut (user only)
    CreateShortCut "$DESKTOP\{APP_NAME}.lnk" \
        "$INSTDIR\{APP_FULLNAME}.exe" "" "$INSTDIR\{APP_FULLNAME}.exe" 0

    ; Write uninstaller
    WriteUninstaller "$INSTDIR\Uninstall_{APP_SHORT_NAME}.exe"

    ; Add to Add/Remove Programs (per-user)
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}" "DisplayName" "{APP_NAME}"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}" "DisplayVersion" "{APP_VERSION}"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}" "UninstallString" "$INSTDIR\Uninstall_{APP_SHORT_NAME}.exe"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}" "InstallLocation" "$INSTDIR"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}" "Publisher" "TNR Software"
    WriteRegStr HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}" "DisplayIcon" "$INSTDIR\{APP_FULLNAME}.exe"

    ; Set app environment variable (user only)
    WriteRegExpandStr HKCU "Environment" "{APP_SHORT_NAME}" "$INSTDIR"
    System::Call 'user32::SendMessageTimeout(i ${{HWND_BROADCAST}}, i ${{WM_SETTINGCHANGE}}, i 0, t "Environment", i 0, i 1000, *i .r0)'
SectionEnd

;--------------------------------
Section "Uninstall"

    ; Delete Start Menu shortcut
    Delete "$SMPROGRAMS\{APP_NAME}\{APP_NAME}.lnk"
    RMDir "$SMPROGRAMS\{APP_NAME}"

    ; Delete Desktop shortcut
    Delete "$DESKTOP\{APP_NAME}.lnk"

    ; Remove uninstaller
    Delete "$INSTDIR\Uninstall_{APP_SHORT_NAME}.exe"

    ; Remove from Add/Remove Programs
    DeleteRegKey HKCU "Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}"

    ; Remove app environment variable
    DeleteRegValue HKCU "Environment" "{APP_SHORT_NAME}"

    ; Refresh environment variables
    System::Call 'user32::SendMessageTimeout(i ${{HWND_BROADCAST}}, i ${{WM_SETTINGCHANGE}}, i 0, t "Environment", i 0, i 1000, *i .r0)'

    ; Remove BMTB registry branch only
    DeleteRegKey HKCU "Software\BM\BMTB"

    ; Remove only files and directories owned by this application.
    RMDir /r "$INSTDIR\_internal"
    Delete "$INSTDIR\{APP_FULLNAME}.exe"
    Delete "$INSTDIR\Uninstall_{APP_SHORT_NAME}.exe"
    RMDir "$INSTDIR"

SectionEnd

"""
# Build executable


def check_prerequisites():
    if sys.platform != "win32":
        raise RuntimeError("The installer can only be built on Windows.")
    if importlib.util.find_spec("PyInstaller") is None:
        raise RuntimeError(
            "PyInstaller is missing. Install project dependencies with "
            "'python -m pip install -r requirements-dev.txt'."
        )
    if shutil.which("makensis") is None:
        raise RuntimeError(
            "NSIS was not found on PATH. Install NSIS and make sure "
            "'makensis.exe' is available in a new terminal."
        )
    for asset in (APP_ICON, APP_PHOTO, PROJECT_ROOT / "imgs" / "banner_h.bmp",
                  PROJECT_ROOT / "imgs" / "banner_v.bmp"):
        if not asset.is_file():
            raise RuntimeError(f"Required build asset not found: {asset}")


def write_build_version(version):
    """Create a temporary module so the frozen app reports its beta version."""
    build_info_path = PROJECT_ROOT / "scripts" / "build_info.py"
    if build_info_path.exists():
        raise RuntimeError(
            f"Refusing to overwrite an existing build version file: {build_info_path}"
        )
    build_info_path.write_text(
        f"APP_VERSION = {version!r}\n",
        encoding="utf-8",
    )
    return build_info_path


def build_exe(script_path=PROJECT_ROOT / "main.py"):
    script_path = Path(script_path).resolve()
    if not script_path.is_file():
        raise FileNotFoundError(f"Application entry point not found: {script_path}")

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    DIST_DIR.mkdir(parents=True, exist_ok=True)
    command = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--windowed",
        "--contents-directory", "_internal",
        "--collect-all", "argon2",
        "--icon", str(APP_ICON),
        "--add-data", f"{APP_PHOTO};data/imgs",
        "--add-data", f"{APP_ICON};data/imgs",
        "--name", APP_FULLNAME,
        "--distpath", str(DIST_DIR),
        "--workpath", str(BUILD_DIR / "pyinstaller"),
        "--specpath", str(BUILD_DIR),
        str(script_path),
    ]
    subprocess.run(command, cwd=PROJECT_ROOT, check=True)

    exe_path = DIST_DIR / APP_FULLNAME / f"{APP_FULLNAME}.exe"
    if not exe_path.is_file():
        raise RuntimeError(f"PyInstaller did not produce the expected executable: {exe_path}")
    return exe_path

# Write NSIS script


def write_nsi(version):
    finished_app_installer = f"{APP_SHORT_NAME}_Installer_{version}.exe"
    nsi_path = BUILD_DIR / f"{APP_SHORT_NAME}.nsi"
    nsi_path.parent.mkdir(parents=True, exist_ok=True)
    nsi_path.write_text(
        NSIS_INSTALLER_TEMPLATE.format(
            APP_NAME=APP_NAME,
            APP_VERSION=version,
            APP_FULLNAME=APP_FULLNAME,
            APP_ICON=APP_ICON,
            APP_BANNER_H=PROJECT_ROOT / "imgs" / "banner_h.bmp",
            APP_BANNER_V=PROJECT_ROOT / "imgs" / "banner_v.bmp",
            APP_EXE=DIST_DIR / APP_FULLNAME / f"{APP_FULLNAME}.exe",
            APP_INTERNAL_DIR=DIST_DIR / APP_FULLNAME / "_internal",
            APP_SHORT_NAME=APP_SHORT_NAME,
            finished_app_installer=finished_app_installer,
            APP_INSTALLER_OUTPUT=DIST_DIR / finished_app_installer,
        ),
        encoding="utf-8",
    )
    return nsi_path, finished_app_installer

# Compile installer


def compile_installer(nsi_path):
    subprocess.run(
        ["makensis", "/V2", str(Path(nsi_path).resolve())],
        cwd=PROJECT_ROOT,
        check=True,
    )

# Main deployment flow


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Build the Windows Thought Book executable and installer."
    )
    parser.add_argument(
        "--version", default=APP_VERSION,
        help=f"Version to embed in the installer (default: {APP_VERSION}).",
    )
    args = parser.parse_args(argv)

    try:
        version = str(Version(args.version))
        check_prerequisites()
        print(f"Building Thought Book {version}...")
        build_info_path = write_build_version(version)
        try:
            exe_path = build_exe()
        finally:
            build_info_path.unlink(missing_ok=True)
        print(f"Built executable: {exe_path}")

        nsi_path, installer_name = write_nsi(version)
        compile_installer(nsi_path)

        installer_path = DIST_DIR / installer_name
        if not installer_path.is_file():
            raise RuntimeError(f"NSIS did not produce the expected installer: {installer_path}")
        print(f"Installer built successfully: {installer_path}")
        return 0
    except InvalidVersion:
        print(
            f"Invalid --version value: {args.version!r}",
            file=sys.stderr,
        )
        return 1
    except (OSError, RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"Deployment failed: {exc}", file=sys.stderr)
        return 1


def open_output_folder(path):
    import os
    try:
        # This command uses the default application for the path,
        # which is File Explorer for a folder.
        os.startfile(path)
    except FileNotFoundError:
        print(f"Error: Folder not found at {path}")
    # Downsides: This will not select/highlight a specific file.
    # It only opens the folder.


if __name__ == "__main__":
    raise SystemExit(main())
