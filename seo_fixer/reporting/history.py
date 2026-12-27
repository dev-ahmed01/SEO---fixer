"""Lightweight, local SQLite crawl history for trend dashboards and anomaly baselines."""
from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
import sqlite3

CREATE = """
CREATE TABLE IF NOT EXISTS runs (
 id INTEGER PRIMARY KEY AUTOINCREMENT,
 site TEXT NOT NULL,
 created_at TEXT NOT NULL,
 total_pages INTEGER NOT NULL,
 total_issues INTEGER NOT NULL,
 average_content_score REAL,
 average_performance_score REAL,
 average_mobile_parity REAL,
 average_mobile_score REAL,
 findings_json TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS runs_site_date ON runs(site, created_at);
CREATE TABLE IF NOT EXISTS page_metrics (
 run_id INTEGER NOT NULL,
 url TEXT NOT NULL,
 status INTEGER,
 word_count INTEGER,
 content_score REAL,
 link_flow REAL,
 performance_score REAL,
 mobile_parity REAL,
 mobile_score REAL,
 PRIMARY KEY (run_id, url),
 FOREIGN KEY(run_id) REFERENCES runs(id)
);
CREATE INDEX IF NOT EXISTS metrics_url ON page_metrics(url);
"""


def initialize(connection) -> None:
    connection.executescript(CREATE)


def store_run(file: str | Path, summary: dict, graph: dict,
              performance: list[dict], mobile: list[dict]) -> int:
    path = Path(file)
    path.parent.mkdir(parents=True, exist_ok=True)
    scores = [p["content"]["quality_score"] for p in summary["pages"]
              if p.get("content") and p["content"].get("quality_score") is not None]
    perfs = [p["lab_score"] for p in performance if p.get("lab_score") is not None]
    parity = [p["parity_jaccard"] for p in mobile if p.get("parity_jaccard") is not None]
    mobile_scores = [p["mobile_score"] for p in mobile if p.get("mobile_score") is not None]
    from statistics import mean
    node_map = {n["id"]: n["link_flow"] for n in graph["nodes"]}
    perf_map = {x["url"]: x.get("lab_score") for x in performance if x.get("strategy") == "mobile"}
    mob_map = {x["url"]: x.get("parity_jaccard") for x in mobile}
    mob_score_map = {x["url"]: x.get("mobile_score") for x in mobile}
    with sqlite3.connect(path) as db:
        db.execute("PRAGMA foreign_keys = ON")
        initialize(db)
        cur = db.execute(
            """INSERT INTO runs
            (site, created_at, total_pages, total_issues,
             average_content_score, average_performance_score,
             average_mobile_parity, average_mobile_score, findings_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                summary["start_url"], datetime.now(timezone.utc).isoformat(),
                summary["total_pages"], summary["total_issues"],
                mean(scores) if scores else None,
                mean(perfs) if perfs else None, mean(parity) if parity else None,
                mean(mobile_scores) if mobile_scores else None,
                json.dumps(summary.get("issues_by_type", {})),
            ),
        )
        run_id = cur.lastrowid
        for p in summary["pages"]:
            c = p.get("content") or {}
            db.execute(
                """INSERT INTO page_metrics
                (run_id,url,status,word_count,content_score,link_flow,
                 performance_score,mobile_parity,mobile_score) VALUES (?,?,?,?,?,?,?,?,?)""",
                (
                    run_id, p["url"], p.get("status"), c.get("word_count"),
                    c.get("quality_score"), node_map.get(p["url"]),
                    perf_map.get(p["url"]), mob_map.get(p["url"]),
                    mob_score_map.get(p["url"]),
                ),
            )
        return run_id


def load_runs(file: str | Path, site: str | None = None) -> list[dict]:
    if not Path(file).is_file():
        return []
    with sqlite3.connect(f"file:{Path(file).resolve()}?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        if site:
            return [dict(row) for row in db.execute(
                "SELECT * FROM runs WHERE site=? ORDER BY created_at, id", (site,)
            )]
        return [dict(row) for row in db.execute("SELECT * FROM runs ORDER BY created_at, id")]


def load_page_history(file: str | Path, url: str) -> list[dict]:
    if not Path(file).is_file():
        return []
    with sqlite3.connect(f"file:{Path(file).resolve()}?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(
            """SELECT r.created_at, p.* FROM page_metrics p
               JOIN runs r ON r.id=p.run_id WHERE p.url=?
               ORDER BY r.created_at, r.id""", (url,)
        )]
