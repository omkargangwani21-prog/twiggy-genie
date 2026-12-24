"""Disposable loopback-only browser fixture. Never copied into the application image."""
import os
import sys
import tempfile
import time
from pathlib import Path
# Direct script execution puts tests/, not the repository root, on sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import uvicorn
from alembic import command
from alembic.config import Config

from backend.app.db import make_engine, transaction
from backend.app.main import create_app
from backend.app.seed import seed_database
from test_web_agent import ScriptedAdapter, rate_account


def serve(manual):
    port = 8732 if manual else 8731
    os.environ["PORT"] = str(port)
    os.environ["TWIGGY_WEB_ORIGINS"] = f"http://127.0.0.1:{port}"
    with tempfile.TemporaryDirectory() as folder:
        engine = make_engine(f"sqlite:///{Path(folder).as_posix()}/browser.sqlite3")
        config = Config("alembic.ini")
        with transaction(engine, write=True) as connection:
            config.attributes["connection"] = connection
            command.upgrade(config, "head")
        seed_database(engine, Path(os.environ["TWIGGY_DATASET"]))
        adapter = ScriptedAdapter(fixtures={
            "Paneer under ₹250": {"action": "search", "dish": "Paneer"},
            "Kadai Paneer please": {"action": "search", "dish": "Kadai Paneer"},
            "Mild only": {"action": "search", "max_spice": 1},
            "Kuch teekha": {"action": "search", "min_spice": 3},
            "No dairy": {"action": "view_cart"},
            "Egg fried rice please": {"action": "search", "dish": "Egg fried rice"},
            "Paneer in Delhi": {"action": "search", "dish": "Paneer", "city": "Delhi"},
            "add D1003": {"action": "add", "dish": "D1003"},
            "Review": {"action": "preview"},
            "haan, lekin do kar do": {"action": "set_quantity", "quantity": 2},
            "make it 9": {"action": "set_quantity", "quantity": 9},
        })
        rate_account(engine, lambda: int(time.time()))
        app = create_app(engine, intent_adapter=None if manual else adapter, inference_enabled=not manual)
        try:
            uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning", access_log=False)
        finally:
            engine.dispose()


if __name__ == "__main__":
    serve("--manual" in sys.argv)
