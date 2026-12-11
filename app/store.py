import hashlib
import json
import os
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo


def now():
    return datetime.now(ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds")


@contextmanager
def database():
    path = Path(os.environ.get("PINE_DB_PATH", ".runtime/reports.sqlite3"))
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=15)
    connection.row_factory = sqlite3.Row
    try:
        with connection:
            connection.executescript("""
                CREATE TABLE IF NOT EXISTS reports (
                    number TEXT PRIMARY KEY, access_hash TEXT NOT NULL UNIQUE,
                    created TEXT NOT NULL, details TEXT NOT NULL,
                    stage INTEGER NOT NULL DEFAULT 1, department TEXT DEFAULT '',
                    assignee TEXT DEFAULT '', dispatch TEXT DEFAULT '', result TEXT DEFAULT ''
                );
                CREATE TABLE IF NOT EXISTS photos (
                    number TEXT NOT NULL, position INTEGER NOT NULL, image BLOB NOT NULL,
                    PRIMARY KEY (number, position)
                );
                CREATE TABLE IF NOT EXISTS changes (
                    number TEXT NOT NULL, stage INTEGER NOT NULL, actor TEXT NOT NULL,
                    changed TEXT NOT NULL, snapshot TEXT NOT NULL
                );
            """)
            yield connection
    finally:
        connection.close()


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def report_details(report):
    return json.loads(report["details"])


def submit(token, details, photos):
    lat, lon = details["lat"], details["lon"]
    if not set(details["symptoms"]) or not set(details["symptoms"]) <= set(range(1, 6)):
        raise ValueError("증상을 1개 이상 선택해 주세요.")
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        raise ValueError("신고 위치를 확인해 주세요.")
    if details["count"] not in ("1그루", "2~5그루", "6그루 이상") or len(photos) > 3:
        raise ValueError("나무 수와 첨부 사진을 확인해 주세요.")
    with database() as connection:
        created = now()
        number = f"PN-{created[:4]}-{secrets.token_hex(5).upper()}"
        cursor = connection.execute(
            "INSERT INTO reports(number,access_hash,created,details) VALUES(?,?,?,?) "
            "ON CONFLICT(access_hash) DO NOTHING",
            (number, token_hash(token), created, json.dumps(details, ensure_ascii=False)),
        )
        if cursor.rowcount:
            connection.executemany(
                "INSERT INTO photos VALUES(?,?,?)",
                [(number, index, image) for index, image in enumerate(photos)],
            )
        return connection.execute(
            "SELECT number FROM reports WHERE access_hash=?", (token_hash(token),)
        ).fetchone()["number"]


def lookup(token):
    with database() as connection:
        return connection.execute(
            "SELECT * FROM reports WHERE access_hash=?", (token_hash(token),)
        ).fetchone()


def report_list():
    with database() as connection:
        return connection.execute("SELECT * FROM reports ORDER BY created DESC").fetchall()


def report_photos(number):
    with database() as connection:
        return [row["image"] for row in connection.execute(
            "SELECT image FROM photos WHERE number=? ORDER BY position", (number,)
        )]


def update(number, stage, department, assignee, dispatch, result, actor):
    with database() as connection:
        connection.execute(
            "UPDATE reports SET stage=?, department=?, assignee=?, dispatch=?, result=? WHERE number=?",
            (stage, department, assignee, dispatch, result, number),
        )
        connection.execute(
            "INSERT INTO changes VALUES(?,?,?,?,?)",
            (number, stage, actor, now(), json.dumps([department, assignee, dispatch, result])),
        )
