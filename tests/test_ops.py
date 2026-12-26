"""Phase 4 and 5: evals, backup and the metrics dashboard."""

from __future__ import annotations

import json
import sqlite3
from pathlib import Path

from streamlit.testing.v1 import AppTest

from backend import evals
from backend.db import repositories as repo
from backend.runner import Runner
from scripts.backup import backup

ROOT = Path(__file__).resolve().parents[1]


def test_labeled_tickets_are_complete() -> None:
    dev, holdout = (json.loads((evals.EVAL_DIR / f"{s}.json").read_text(encoding="utf-8")) for s in evals.SPLITS)
    assert len(dev) + len(holdout) >= 60 and len(holdout) == 20
    for split in (dev, holdout):
        assert sum(t["lang"] == "id" for t in split) * 2 == len(split)
    assert not {t["body"] for t in dev} & {t["body"] for t in holdout}


def test_offline_simulation_is_safe_and_repeatable() -> None:
    summary = evals.run("simulation", ("dev",), save=False)["splits"]["dev"]["summary"]
    assert summary["security_recall"] == 100
    assert summary["unsafe_auto_reply_rate"] == 0


def test_backup_contains_paused_agent_state(tmp_path) -> None:
    runner = Runner()
    ticket = repo.create_ticket("a@example.com", "Andi", "Account hacked", "Unauthorized login from unknown IP.")
    run_id = runner.submit(ticket)
    runner._pool.shutdown(wait=True)
    copies = [backup(repo.DB_PATH, tmp_path / "backups", keep=2) for _ in range(3)]
    runner._conn.close()
    assert [p.exists() for p in copies] == [False, True, True]
    db = sqlite3.connect(copies[-1])
    assert db.execute("SELECT status FROM runs WHERE id = ?", (run_id,)).fetchone()[0] == "waiting_human"
    assert db.execute("SELECT COUNT(*) FROM checkpoints WHERE thread_id = ?", (run_id,)).fetchone()[0] > 0
    db.close()


def test_dashboard_shows_numbers_but_no_ticket_text() -> None:
    app = AppTest.from_file(str(ROOT / "streamlit_app" / "app.py"), default_timeout=30)
    assert not app.run().exception
    runner = Runner()
    runner.submit(repo.create_ticket("a@example.com", "Andi", "Account hacked", "Unauthorized login from unknown IP."))
    runner.close()
    app.run()
    assert not app.exception
    assert [m.value for m in app.metric][:2] == ["1", "1"]
    shown = str([d.value.to_dict() for d in app.dataframe])
    assert "hacked" not in shown and "Andi" not in shown
