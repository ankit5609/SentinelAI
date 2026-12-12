"""Durable history of the latest 500 diagnoses, without raw log windows."""

import json
import sqlite3
from contextlib import closing
from pathlib import Path


class IncidentStore:
    def __init__(self, path: Path):
        path.parent.mkdir(parents=True, exist_ok=True)
        self.path = path
        with closing(sqlite3.connect(path)) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS incidents (id INTEGER PRIMARY KEY, body TEXT NOT NULL)"
            )

    def add(self, incident: dict):
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("INSERT INTO incidents(body) VALUES (?)", (json.dumps(incident),))
            db.execute("DELETE FROM incidents WHERE id <= (SELECT max(id)-500 FROM incidents)")

    def recent(self):
        with closing(sqlite3.connect(self.path)) as db:
            return [
                dict(json.loads(body), id=i)
                for i, body in db.execute(
                    "SELECT id,body FROM incidents ORDER BY id DESC LIMIT 500"
                )
            ]
