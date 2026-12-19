"""Command-line access to HIVE's local knowledge store."""

import argparse
import sqlite3

from hive.config import Settings
from hive.knowledge.store import KnowledgeStore


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(prog="python -m hive", description="HIVE AI - Local notes")
    commands = parser.add_subparsers(dest="command")
    add = commands.add_parser("add", help="Save a note with its source")
    add.add_argument("title")
    add.add_argument("content")
    add.add_argument("--source", required=True)
    search = commands.add_parser("search", help="Find notes by title or content")
    search.add_argument("query")
    args = parser.parse_args(argv)
    if args.command is None:
        parser.print_help()
        return
    try:
        path = Settings.from_env().data_dir / "hive.sqlite3"
        if args.command == "add":
            key = KnowledgeStore(path).add(args.title, args.content, args.source)
            print(f"Saved note {key} in {path}")
        else:
            rows = KnowledgeStore(path).search(args.query) if path.exists() else []
            if not rows:
                print("No matching notes.")
            for row in rows:
                print(f"[{row['id']}] {row['title']} ({row['source_uri']})")
                print(row["content"])
    except (ValueError, OSError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
