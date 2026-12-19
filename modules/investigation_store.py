import json
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, Iterator, List, Optional


DATABASE_PATH = Path(__file__).parent.parent / "data" / "investigations.sqlite3"


def _connect(database_path: Path) -> sqlite3.Connection:
    database_path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(str(database_path))
    connection.row_factory = sqlite3.Row
    try:
        connection.execute(
            """
            CREATE TABLE IF NOT EXISTS investigations (
                id TEXT PRIMARY KEY,
                created_at TEXT NOT NULL,
                discom TEXT NOT NULL,
                amount REAL,
                units REAL,
                status TEXT NOT NULL,
                potential_discrepancy INTEGER NOT NULL,
                is_demo INTEGER NOT NULL,
                snapshot_json TEXT NOT NULL
            )
            """
        )
        connection.commit()
    except Exception:
        connection.close()
        raise
    return connection


@contextmanager
def _database(database_path: Path) -> Iterator[sqlite3.Connection]:
    connection = _connect(database_path)
    try:
        yield connection
        connection.commit()
    except Exception:
        connection.rollback()
        raise
    finally:
        connection.close()


def save_investigation(snapshot: Dict[str, Any], database_path: Path = DATABASE_PATH) -> Dict[str, Any]:
    created_at = datetime.now().astimezone().isoformat(timespec="seconds")
    investigation_id = str(uuid.uuid4())
    current = snapshot["current"]
    consumer = snapshot["consumer"]
    record = {
        "id": investigation_id,
        "time": created_at,
        "discom": consumer.get("discom") or "—",
        "amount": current.get("amount"),
        "units": current.get("units"),
        "status": snapshot["status"],
        "potential_discrepancy": bool(snapshot["potential_discrepancy"]),
        "is_demo": bool(snapshot.get("is_demo")),
        "snapshot": snapshot,
    }
    encoded_snapshot = json.dumps(snapshot, ensure_ascii=False, allow_nan=False)
    with _database(database_path) as connection:
        connection.execute(
            """
            INSERT INTO investigations
                (id, created_at, discom, amount, units, status,
                 potential_discrepancy, is_demo, snapshot_json)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                record["id"], record["time"], record["discom"], record["amount"],
                record["units"], record["status"], int(record["potential_discrepancy"]),
                int(record["is_demo"]), encoded_snapshot,
            ),
        )
    return record


def list_investigations(database_path: Path = DATABASE_PATH) -> List[Dict[str, Any]]:
    with _database(database_path) as connection:
        rows = connection.execute(
            """
            SELECT id, created_at, discom, amount, units, status,
                   potential_discrepancy, is_demo, snapshot_json
            FROM investigations
            ORDER BY created_at DESC, rowid DESC
            """
        ).fetchall()
    return [
        {
            "id": row["id"],
            "time": row["created_at"],
            "discom": row["discom"],
            "amount": row["amount"],
            "units": row["units"],
            "status": row["status"],
            "potential_discrepancy": bool(row["potential_discrepancy"]),
            "is_demo": bool(row["is_demo"]),
            "snapshot": json.loads(row["snapshot_json"]),
        }
        for row in rows
    ]


def get_investigation(investigation_id: str, database_path: Path = DATABASE_PATH) -> Optional[Dict[str, Any]]:
    with _database(database_path) as connection:
        row = connection.execute(
            """
            SELECT id, created_at, discom, amount, units, status,
                   potential_discrepancy, is_demo, snapshot_json
            FROM investigations WHERE id = ?
            """,
            (investigation_id,),
        ).fetchone()
    if row is None:
        return None
    return {
        "id": row["id"],
        "time": row["created_at"],
        "discom": row["discom"],
        "amount": row["amount"],
        "units": row["units"],
        "status": row["status"],
        "potential_discrepancy": bool(row["potential_discrepancy"]),
        "is_demo": bool(row["is_demo"]),
        "snapshot": json.loads(row["snapshot_json"]),
    }


def delete_all_investigations(database_path: Path = DATABASE_PATH) -> None:
    with _database(database_path) as connection:
        connection.execute("DELETE FROM investigations")
