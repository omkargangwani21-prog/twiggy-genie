import argparse
import json
from pathlib import Path

from alembic import command
from alembic.config import Config

from backend.app.bootstrap import bootstrap_catalogue
from backend.app.db import make_engine, transaction
from backend.app.identity import prune_expired_evaluators
from backend.app.seed import seed_database


def main():
    parser = argparse.ArgumentParser(description="Manage the Twiggy Genie database.")
    subcommands = parser.add_subparsers(dest="action", required=True)
    subcommands.add_parser("migrate")
    seed = subcommands.add_parser("seed")
    seed.add_argument("--dataset", type=Path)
    subcommands.add_parser("bootstrap-catalogue")
    subcommands.add_parser("prune-expired-evaluators")
    args = parser.parse_args()
    engine = make_engine()
    try:
        if args.action == "migrate":
            config = Config(Path(__file__).resolve().parents[2] / "alembic.ini")
            with transaction(engine, write=True) as connection:
                config.attributes["connection"] = connection
                command.upgrade(config, "head")
        elif args.action == "seed":
            print(json.dumps(seed_database(engine, args.dataset)))
        elif args.action == "bootstrap-catalogue":
            print(json.dumps(bootstrap_catalogue(engine)))
        else:
            print(json.dumps({"removed": prune_expired_evaluators(engine)}))
    finally:
        engine.dispose()


if __name__ == "__main__":
    main()
