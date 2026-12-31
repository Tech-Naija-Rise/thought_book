# Development guide

## Environment

The current application is a Windows desktop app built with PyQt5. Use Windows and Python 3.12 for the supported development path.

Create and activate a virtual environment from Windows Command Prompt:

```cmd
py -3.12 -m venv .venv
.venv\Scripts\activate
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Run the application:

```cmd
python main.py
```

Do not use `release/deploy.py` as the development launch command. It only builds the Windows executable and installer.

## Important paths

- `main.py`: development entry point.
- `note_app.py`: main application window and UI coordination.
- `scripts/`: imported application modules.
- `imgs/`: application and installer artwork.
- `docs/`: user and developer documentation.
- `tests/`: automated checks.

Read [architecture.md](architecture.md) before moving modules or changing imports.

## Building a Windows installer

The deployment script expects Windows packaging tools, including PyInstaller and NSIS (`makensis`). It is intended for maintainers preparing a release, not for first-time setup.

The deployment script builds the executable and installer. Pass an explicit PEP 440
version with `--version` when building a release, for example:

```cmd
python release\deploy.py --version 2.0.2b1
```

It does not create tags, publish releases, or edit `update.json`. It requires Windows,
Python 3.12+, PyInstaller, and NSIS.

## Development rules

- Keep pull requests focused and explain the user problem they solve.
- Preserve existing app behaviour unless a behaviour change has been agreed.
- Do not change local data paths, database formats, encryption, licence checks, or updater behaviour as part of unrelated cleanup.
- Do not commit generated files, secrets, user data, or local environment files.
- Update docs when a developer workflow changes.
- Add tests for new behaviour where practical.

See [CONTRIBUTING.md](../CONTRIBUTING.md) for the full contribution process.
