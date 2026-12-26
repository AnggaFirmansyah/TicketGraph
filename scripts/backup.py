"""Copy the live database safely, tickets and paused agent state included.

    python scripts/backup.py [folder] [--keep 14]

SQLite's own backup API is used, so the server can keep running. To restore, stop the server and copy a
backup over the database file.
"""

from __future__ import annotations

import argparse
import os
import sqlite3
from contextlib import closing
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def backup(source: Path, folder: Path, keep: int) -> Path:
    if not source.is_file():
        raise SystemExit(f"No database at {source}")
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f"tickets-{datetime.now():%Y%m%d-%H%M%S-%f}.db"
    with closing(sqlite3.connect(source)) as src, closing(sqlite3.connect(target)) as dst:
        src.backup(dst)
        if dst.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise SystemExit(f"Backup {target} is damaged")
    for old in sorted(folder.glob("tickets-*.db"))[:-keep]:
        old.unlink()
    return target


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("folder", nargs="?", type=Path, default=ROOT / "backups")
    parser.add_argument("--keep", type=int, default=14, choices=range(1, 1000), metavar="N")
    args = parser.parse_args()
    print(backup(Path(os.getenv("TICKETGRAPH_DB") or ROOT / "data" / "tickets.db"), args.folder, args.keep))
