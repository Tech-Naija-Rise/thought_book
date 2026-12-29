"""Shared test isolation for application data created during imports."""

import os
import logging
import tempfile


# scripts.constants opens the app log during import. Keep that write away from
# a developer's real AppData directory and the repository's personal data.
_TEST_APP_DATA = tempfile.TemporaryDirectory(prefix="thought-book-test-appdata-")
os.environ["APPDATA"] = _TEST_APP_DATA.name


def pytest_sessionfinish(session, exitstatus):
    """Close the app log before Windows removes the temporary app-data root."""
    logging.shutdown()
