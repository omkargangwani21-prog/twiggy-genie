"""Disposable TCP fixture. The clock file is test-only and has no HTTP endpoint."""
import os
from pathlib import Path

from backend.app.main import create_app


def now():
    return int(Path(os.environ["TWIGGY_TEST_CLOCK"]).read_text())


app = create_app(now=now)
