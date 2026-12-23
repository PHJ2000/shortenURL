import hashlib
import json
import stat
from concurrent.futures import ThreadPoolExecutor

import pytest
from fastapi.testclient import TestClient

import data
import export_redis
import legacy
from config import Settings
from main import create_app
from shorten import destination

ORIGINAL = {
    "AbC9-z": "https://example.org/문서?a=1&a=2&x=%2F#항목",
    "aBc9-Z": "https://example.org/case?keep=1+2",
}


@pytest.fixture
def migration(tmp_path):
    settings = Settings(db=tmp_path / "new.db", allowed=("example.org",))
    data.initialize(settings.db)
    path = tmp_path / "old.json"
    path.write_text(json.dumps(ORIGINAL, ensure_ascii=False), encoding="utf-8-sig")
    return settings, path


def test_migration_and_resume_preserve_case_and_do_not_increment_counts(migration):
    settings, path = migration
    with data.connect(settings.db) as db:
        report = legacy.transfer(db, settings, path)
        assert report.digest == hashlib.sha256(path.read_bytes()).hexdigest()
        assert report.added == report.total == 2
        assert not db.execute("SELECT code FROM links").fetchall()
        with pytest.raises(ValueError, match="등록된 별칭"):
            legacy.transfer(db, settings, path, verify=True)
        legacy.transfer(db, settings, path, expected=report.digest, apply=True)
        with TestClient(create_app(settings), base_url=settings.base, follow_redirects=False) as client:
            for code, url in ORIGINAL.items():
                assert client.get("/" + code + "+").status_code == 200
                head = client.head("/" + code)
                assert head.headers["location"] == destination(url, settings)
                assert head.status_code == 302
                follow = client.get("/" + code + "?ignore=1")
                assert follow.headers["location"] == head.headers["location"]
                assert follow.status_code == 302
            assert client.get("/abc9-z").status_code == 404
        before = [tuple(r) for r in db.execute("SELECT * FROM links ORDER BY code")]
        assert legacy.transfer(db, settings, path, verify=True).identical == 2
        assert legacy.transfer(db, settings, path, apply=True, skip_identical=True).added == 0
        assert before == [tuple(r) for r in db.execute("SELECT * FROM links ORDER BY code")]
        assert [data.find(db, code)["clicks"] for code in ORIGINAL] == [1, 1]


def test_changes_after_review_and_conflicting_targets_are_atomic(migration):
    settings, path = migration
    with data.connect(settings.db) as db:
        report = legacy.transfer(db, settings, path, apply=True)
        path.write_text(
            json.dumps(
                {
                    "new123": "https://example.org",
                    "AbC9-z": "https://example.org/private?hidden=123",
                }
            )
        )
        with pytest.raises(ValueError, match="SHA-256"):
            legacy.transfer(db, settings, path, apply=True, expected=report.digest)
        with pytest.raises(ValueError, match="목적지가 다릅니다") as error:
            legacy.transfer(db, settings, path, apply=True, skip_identical=True)
        assert "hidden" not in str(error.value)
        assert db.execute("SELECT count(*) FROM links").fetchone()[0] == 2


@pytest.mark.parametrize("column", ["paused", "archived", "expires"])
def test_import_never_reactivates_or_extends_existing_links(migration, column):
    settings, path = migration
    with data.connect(settings.db) as db:
        legacy.transfer(db, settings, path, apply=True)
        db.execute(f"UPDATE links SET {column}=1 WHERE code='AbC9-z'")
        for options in ({"verify": True}, {"apply": True, "skip_identical": True}):
            with pytest.raises(ValueError, match="보관·중지·만료"):
                legacy.transfer(db, settings, path, **options)
        assert data.find(db, "AbC9-z")[column] == 1


def test_concurrent_resume_only_inserts_once(migration):
    settings, path = migration

    def run(_):
        with data.connect(settings.db) as db:
            return legacy.transfer(db, settings, path, apply=True, skip_identical=True).added

    with ThreadPoolExecutor(max_workers=6) as pool:
        assert sorted(pool.map(run, range(6))) == [0, 0, 0, 0, 0, 2]


@pytest.mark.parametrize(
    "raw",
    [
        b'{"same":"https://example.org/1","same":"https://example.org/2"}',
        b'{"assets":"https://example.org"}',
        b'{"A1BC23":"https://other.example"}',
        b'{"AbC123":42}',
        b'{"":"https://example.org"}',
        b'{"AbC123":"http://localhost/"}',
        b"\xff",
    ],
)
def test_bad_source_rejected_whole(migration, raw):
    settings, path = migration
    path.write_bytes(raw)
    with data.connect(settings.db) as db, pytest.raises(ValueError):
        legacy.transfer(db, settings, path, apply=True)


def test_legacy_get_has_instructions_without_echoing_the_destination(migration):
    settings, _ = migration
    with TestClient(create_app(settings), base_url=settings.base) as client:
        reply = client.get("/url/short?url=https://example.org/private-note")
        assert reply.status_code == 405 and reply.headers["allow"] == "POST"
        assert "POST /url/short" in reply.json()["detail"]
        assert "private-note" not in reply.text
        assert client.post("/url/short", json={"url": "https://example.org"}).status_code == 401
    with data.connect(settings.db) as db:
        assert db.execute("SELECT count(*) FROM links").fetchone()[0] == 0


class Copy:
    def __init__(self):
        self.keys = {k.encode(): v.encode() for k, v in ORIGINAL.items()}
        self.ttl = -1
        self.calls = 0

    def dbsize(self):
        return len(self.keys)

    def scan_iter(self, count):
        self.calls += 1
        yield from self.keys
        yield next(iter(self.keys))

    def pttl(self, key):
        return self.ttl

    def type(self, key):
        return b"string"

    def getrange(self, key, start, end):
        return self.keys[key][start : end + 1]


def test_export_checks_two_reads_and_never_replaces_or_publishes_incomplete_maps(migration):
    settings, path = migration
    target = path.with_name("new.json")
    client = Copy()
    client.ttl = 30
    with pytest.raises(ValueError):
        export_redis.export(client, settings, target)
    assert not target.exists()
    client.ttl = -1
    with pytest.raises(FileExistsError):
        export_redis.export(client, settings, path)
    count, digest = export_redis.export(client, settings, target)
    assert count == 2 and legacy.read_map(target) == (ORIGINAL, digest)
    assert stat.S_IMODE(target.stat().st_mode) & 0o077 == 0


def test_export_detects_changed_value_despite_same_count(migration):
    class Changing(Copy):
        def getrange(self, key, start, end):
            return super().getrange(key, start, end) + str(self.calls).encode()

    settings, path = migration
    target = path.with_name("changed.json")
    with pytest.raises(ValueError, match="두 번"):
        export_redis.export(Changing(), settings, target)
    assert not target.exists()


def test_legacy_resume_does_not_skip_a_scheduled_destination(migration):
    settings, path = migration
    with data.connect(settings.db) as db:
        legacy.transfer(db, settings, path, apply=True)
        future = data.now() + 60
        db.execute("UPDATE links SET starts=? WHERE code='AbC9-z'", (future,))
        for options in ({"verify": True}, {"apply": True, "skip_identical": True}):
            with pytest.raises(ValueError, match="공개 시각"):
                legacy.transfer(db, settings, path, **options)
        assert data.find(db, "AbC9-z")["starts"] == future
