"""Small, single-owner SQLite store. All writers reserve a transaction before reading."""

import sqlite3
import time
from contextlib import contextmanager
from datetime import UTC, datetime, timedelta
from pathlib import Path

from shorten import deadline, destination, shorten_token, stamp, validate_code

SCHEMA = """
CREATE TABLE IF NOT EXISTS owner(
 id INTEGER PRIMARY KEY CHECK (id=1),
 password_hash TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sessions(
 digest TEXT PRIMARY KEY,
 expires INTEGER NOT NULL
);
CREATE TABLE IF NOT EXISTS links(
 code TEXT PRIMARY KEY NOT NULL,
 title TEXT NOT NULL,
 target TEXT NOT NULL,
 tag TEXT NOT NULL,
 paused INTEGER NOT NULL DEFAULT 0 CHECK (paused IN (0,1)),
 archived INTEGER NOT NULL DEFAULT 0 CHECK (archived IN (0,1)),
 starts INTEGER,
 expires INTEGER,
 clicks INTEGER NOT NULL DEFAULT 0,
 version INTEGER NOT NULL DEFAULT 1,
 created INTEGER NOT NULL,
 updated INTEGER NOT NULL,
 request_id TEXT UNIQUE,
 request_fingerprint TEXT
);
CREATE INDEX IF NOT EXISTS recent ON links(archived, created DESC, code);
CREATE TABLE IF NOT EXISTS days(
 code TEXT NOT NULL REFERENCES links(code),
 day TEXT NOT NULL,
 clicks INTEGER NOT NULL,
 PRIMARY KEY(code, day)
);
CREATE INDEX IF NOT EXISTS daily ON days(day,code);

"""


class Problem(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status = status


def now():
    return int(time.time())


def initialize(path: Path):
    path.parent.mkdir(parents=True, mode=0o700, exist_ok=True)
    path.touch(mode=0o600, exist_ok=True)
    with connect(path) as db:
        if db.execute("PRAGMA user_version").fetchone()[0] not in (0, 1, 2):
            raise RuntimeError("지원하지 않는 데이터베이스 버전입니다.")
        db.execute("PRAGMA journal_mode=WAL")
        db.executescript("BEGIN IMMEDIATE;\n" + SCHEMA)
        if not any(row["name"] == "starts" for row in db.execute("PRAGMA table_info(links)")):
            db.execute("ALTER TABLE links ADD COLUMN starts INTEGER")
        db.execute("PRAGMA user_version=2")
        db.commit()


@contextmanager
def connect(path):
    # FastAPI may resume a synchronous dependency on another worker thread.
    # Every request owns its connection and never shares it with another request.
    db = sqlite3.connect(path, timeout=8, isolation_level=None, check_same_thread=False)
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys=ON")
        yield db
    finally:
        db.close()


@contextmanager
def transaction(db, write=True):
    db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
    try:
        yield
        db.commit()
    except BaseException:
        db.rollback()
        raise


def find(db, code):
    row = db.execute("SELECT * FROM links WHERE code=?", (code,)).fetchone()
    if row is None:
        raise Problem(404, "등록된 링크가 없습니다.")
    return row


def state(row, at):
    if row["archived"]:
        return "archived"
    if row["expires"] is not None and row["expires"] <= at:
        return "expired"
    if row["paused"]:
        return "paused"
    return "scheduled" if row["starts"] is not None and at < row["starts"] else "active"


def detail(row, settings, at):
    return {
        "code": row["code"],
        "title": row["title"],
        "target": row["target"],
        "tag": row["tag"],
        "paused": bool(row["paused"]),
        "archived": bool(row["archived"]),
        "clicks": row["clicks"],
        "version": row["version"],
        "status": state(row, at),
        "url": settings.base + "/" + row["code"],
        **{key: stamp(row[key]) for key in ("created", "updated", "starts", "expires")},
    }


def window(values, at, current=None):
    # Unchanged instants may be in the past. Only newly supplied values must be future.
    result = {}
    for name, label in (("starts", "공개"), ("expires", "만료")):
        result[name] = (
            deadline(values.get(name), at, label=label)
            if name in values or current is None
            else current[name]
        )
    if (
        result["starts"] is not None
        and result["expires"] is not None
        and result["starts"] >= result["expires"]
    ):
        raise ValueError("만료 시각은 공개 시각보다 뒤여야 합니다.")
    return result


def create(db, settings, values, at, *, code="", request_id=None, fingerprint=None):
    if request_id:
        existing = db.execute("SELECT * FROM links WHERE request_id=?", (request_id,)).fetchone()
        if existing:
            if existing["request_fingerprint"] != fingerprint:
                raise Problem(409, "같은 요청 번호에 다른 내용이 담겼습니다.")
            return existing, False
    period = window(values, at)
    target = destination(values["target"], settings)
    for _ in range(10):
        candidate = validate_code(code) if code else shorten_token()
        if db.execute("SELECT 1 FROM links WHERE code=?", (candidate,)).fetchone():
            if code:
                raise Problem(409, "사용 중이거나 보관된 별칭입니다. 다른 이름을 선택하세요.")
            continue
        db.execute(
            """INSERT INTO links(code,title,target,tag,starts,expires,created,updated,request_id,request_fingerprint)
                      VALUES(?,?,?,?,?,?,?,?,?,?)""",
            (
                candidate,
                values.get("title", ""),
                target,
                values.get("tag", ""),
                period["starts"],
                period["expires"],
                at,
                at,
                request_id,
                fingerprint,
            ),
        )
        return find(db, candidate), True
    raise Problem(503, "현재 별칭을 생성할 수 없습니다. 잠시 후 다시 시도하세요.")


def change(db, settings, code, version, patch, at):
    row = find(db, code)
    if row["version"] != version:
        raise Problem(409, "다른 화면에서 먼저 수정했습니다. 목록을 새로고침해 주세요.")
    if row["archived"] and patch != {"archived": False}:
        raise Problem(409, "먼저 보관함에서 복원하세요.")
    values = {**dict(row), **patch, **window(patch, at, row)}
    if "target" in patch:
        values["target"] = destination(values["target"], settings)
    # Restoring takes an explicit second action to resume traffic.
    if patch.get("archived") is True or row["archived"]:
        values["paused"] = True
    db.execute(
        """UPDATE links SET title=?,target=?,tag=?,paused=?,starts=?,expires=?,archived=?,updated=?,version=version+1
        WHERE code=?""",
        (
            values["title"],
            values["target"],
            values["tag"],
            values["paused"],
            values["starts"],
            values["expires"],
            values["archived"],
            at,
            code,
        ),
    )
    return find(db, code)


class Scheduled(Problem):
    def __init__(self, starts):
        self.starts = starts
        super().__init__(404, "아직 공개 전입니다.")


def follow(db, settings, code, *, count):
    with transaction(db, write=count):
        at = now()
        row = find(db, code)
        status = state(row, at)
        if status == "scheduled":
            raise Scheduled(row["starts"])
        if status != "active":
            raise Problem(410, "이 링크는 현재 사용할 수 없습니다.")
        try:
            target = destination(row["target"], settings)
        except ValueError:
            raise Problem(410, "이 링크는 현재 사용할 수 없습니다.") from None
        if count:
            key = datetime.fromtimestamp(at, UTC).date().isoformat()
            db.execute("UPDATE links SET clicks=clicks+1 WHERE code=?", (code,))
            db.execute(
                """INSERT INTO days(code,day,clicks) VALUES(?,?,1)
              ON CONFLICT(code,day) DO UPDATE SET clicks=clicks+1""",
                (code, key),
            )
        return target


def series(db, at, days=7, code=None, *, selection=None):
    end = datetime.fromtimestamp(at, UTC).date()
    start = end - timedelta(days=days - 1)
    params = {"first": start.isoformat(), "last": end.isoformat()}
    clause = "day BETWEEN :first AND :last"
    if code:
        params["code"] = code
        clause += " AND code=:code"
    if selection is not None:
        where, fields = selection
        params.update(fields)
        clause += " AND code IN (SELECT code FROM links WHERE " + where + ")"
    totals = dict(
        db.execute("SELECT day,SUM(clicks) FROM days WHERE " + clause + " GROUP BY day", params)
    )
    labels = [(start + timedelta(days=i)).isoformat() for i in range(days)]
    return [{"date": d, "clicks": totals.get(d, 0)} for d in labels]


FILTERS = {
    "all": "archived=0",
    "archived": "archived=1",
    "active": "archived=0 AND paused=0 AND (expires IS NULL OR expires>:at) AND (starts IS NULL OR starts<=:at)",
    "scheduled": "archived=0 AND paused=0 AND (expires IS NULL OR expires>:at) AND starts>:at",
    "paused": "archived=0 AND paused=1 AND (expires IS NULL OR expires>:at)",
    "expired": "archived=0 AND expires IS NOT NULL AND expires<=:at",
}


def selection_clause(category):
    return (
        FILTERS[category]
        + """ AND (:tag='' OR tag=:tag)
       AND (:q='' OR instr(lower(title||' '||code||' '||target||' '||tag),:q)>0)"""
    )


def selection_fields(q, tag):
    return {"at": now(), "q": q.strip().lower(), "tag": tag}


def traffic(db, q, category, tag):
    # Compare the same set of links across both windows. Historical tag/state
    # values are not stored, and no link identifiers leave this endpoint.
    where = selection_clause(category)
    fields = selection_fields(q, tag)
    with transaction(db, write=False):
        count = db.execute("SELECT COUNT(*) FROM links WHERE " + where, fields).fetchone()[0]
        days = series(db, fields["at"], 180, selection=(where, fields))
        return {"count": count, "days": days}


def catalog(db, settings, q, category, tag, order, limit, offset):
    params = selection_fields(q, tag)
    at = params["at"]
    sorting = {
        "recent": "created DESC, rowid DESC",
        "popular": "clicks DESC,created DESC,rowid DESC",
        "expires": "expires IS NULL,expires,code",
        "starts": "starts IS NULL OR starts<=:at,starts,code",
    }
    params.update(limit=limit, offset=offset)
    clause = selection_clause(category)
    with transaction(db, write=False):
        counts = {
            k: db.execute("SELECT COUNT(*) FROM links WHERE " + condition, params).fetchone()[0]
            for k, condition in FILTERS.items()
        }
        count = db.execute("SELECT COUNT(*) FROM links WHERE " + clause, params).fetchone()[0]
        records = db.execute(
            "SELECT * FROM links WHERE "
            + clause
            + " ORDER BY "
            + sorting[order]
            + " LIMIT :limit OFFSET :offset",
            params,
        )
        items = [detail(row, settings, at) for row in records]
        tags = [r[0] for r in db.execute("SELECT DISTINCT tag FROM links WHERE tag<>'' ORDER BY tag")]
        next_change = db.execute(
            """SELECT MIN(boundary) FROM (
               SELECT MIN(starts) AS boundary FROM links WHERE archived=0 AND paused=0 AND starts>:at
               UNION ALL
               SELECT MIN(expires) FROM links WHERE archived=0 AND expires>:at)""",
            params,
        ).fetchone()[0]
        return {
            "refresh_after": None if next_change is None else next_change - at,
            "items": items,
            "count": count,
            "counts": counts,
            "tags": tags,
            "days": series(db, at),
            "total_clicks": db.execute("SELECT COALESCE(SUM(clicks),0) FROM links").fetchone()[0],
        }
