import json
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient

import admin
import auth
import data
from config import Settings
from main import create_app
from shorten import destination

KEY = "sample-local-key-12"
TEST = "https://example.org/문서?a=1&b=2#항목"
FORM = {"target": TEST, "title": "겨울 신제품", "tag": "시즌", "code": "Winter-26"}


def browser(settings, addr="127.0.0.1"):
    return TestClient(
        create_app(settings), base_url=settings.base, client=(addr, 1234), follow_redirects=False
    )


@pytest.fixture
def settings(tmp_path):
    return Settings(db=tmp_path / "test.db")


@pytest.fixture
def client(settings):
    with browser(settings) as c:
        assert c.post("/api/account/setup", json={"password": KEY}).status_code == 201
        yield c


def test_external_setup_is_local_command_only(tmp_path):
    with pytest.raises(ValueError):
        Settings(base="http://go.example.com")
    prod = Settings(base="https://go.example.com", db=tmp_path / "external.db")
    with browser(prod) as t:
        assert not t.get("/api/account").json()["setup"]
        assert t.post("/api/account/setup", json={"password": KEY}).status_code == 403
        with data.connect(prod.db) as db:
            auth.change(db, auth.encode(KEY))
        result = t.post("/api/account/login", json={"password": KEY})
        assert "Secure" in result.headers["set-cookie"] and "HttpOnly" in result.headers["set-cookie"]
        assert t.get("/api/links").status_code == 200
        assert t.post("/api/links", json={"url": prod.base + "/again"}).status_code == 422


def test_auth_is_required_and_revoked(settings):
    with browser(settings, "192.0.2.5") as guest:
        assert guest.post("/api/account/setup", json={"password": KEY}).status_code == 403
        assert guest.get("/api/links").status_code == 401
        assert guest.post("/url/short", json={"url": TEST}).status_code == 401
    with browser(settings) as t:
        assert t.post("/api/account/setup", json={"password": " " * 15}).status_code == 422
        assert t.post("/api/account/setup", json={"password": KEY}).status_code == 201
        assert t.post("/api/account/setup", json={"password": KEY}).status_code == 409
        token = t.post("/api/account/login", json={"password": KEY}, headers={"X-Client": "api"}).json()[
            "access_token"
        ]
        old = {"Authorization": "Bearer " + token}
        assert (
            t.post("/api/account/password", json={"current": KEY, "password": KEY + "-new"}).status_code
            == 200
        )
        assert t.get("/api/links", headers=old).status_code == 401
        assert t.post("/api/account/logout").status_code == 200
        assert t.get("/api/links").status_code == 401
        assert t.post("/api/account/login", json={"password": KEY}).status_code == 401


def test_site_boundaries(client):
    assert client.get("/", headers={"Host": "other.example.com"}).status_code == 400
    assert (
        client.post("/api/links", json=FORM, headers={"Origin": "https://other.example.com"}).status_code
        == 403
    )
    assert (
        client.post("/api/links", json=FORM, headers={"Sec-Fetch-Site": "same-site"}).status_code == 403
    )
    assert client.post("/api/links", data=FORM).status_code == 415
    assert client.post("/api/links", json={"url": "x" * 40000}).status_code == 413
    assert client.get("/url/short", params={"url": TEST}).status_code == 405
    assert not client.get("/api/links").json()["items"]


@pytest.mark.parametrize(
    "value",
    [
        "relative",
        "file:///tmp/notes",
        "javascript:void(0)",
        "data:text/plain,abc",
        "https://host",
        "https://name:password@example.org",
        "https://example.com:65536",
        "https://example.com/%zz",
        "https://example.com/space here",
        "https://example.com/\nother",
        "http://localhost:9000",
        "http://127.0.0.1",
        "http://[::1]",
        "http://192.168.1.1",
        "http://photo.local",
        "https://127.1",
        "https://0x7f000001",
        "https://a.example.com\\guest",
        "https://go.example.org/again",
    ],
)
def test_invalid_destination(value):
    with pytest.raises(ValueError):
        destination(value, Settings(base="https://go.example.org"))


def test_exact_domain_policy():
    settings = Settings(allowed=("예시.com", "EXAMPLE.ORG"))
    assert destination("https://예시.com/길", settings).startswith("https://xn--")
    assert destination(TEST, settings).endswith("?a=1&b=2#%ED%95%AD%EB%AA%A9")
    with pytest.raises(ValueError):
        destination("https://sub.example.org", settings)


def test_redirect_no_template_injection_or_preview_counts(client, settings):
    value = client.post("/url/short", json={"url": TEST, "code": "Doc_12", "title": "<u>A</u>"}).json()
    assert value["url"] == settings.base + "/Doc_12"
    with browser(settings) as visitor:
        preview = visitor.get("/Doc_12+")
        assert preview.status_code == 200 and "&amp;b=2" in preview.text and "<u>A" not in preview.text
        assert visitor.head("/Doc_12").status_code == 302
        assert visitor.get("/doc_12").status_code == 404
        assert visitor.get("/api/links/Doc_12/qr.svg").status_code == 401
        response = visitor.get("/Doc_12?other=1")
        assert response.headers["location"] == value["target"]
        assert (
            response.headers["cache-control"] == "no-store"
            and response.headers["referrer-policy"] == "no-referrer"
        )
    qr = client.get("/api/links/Doc_12/qr.svg")
    assert qr.status_code == 200 and "<svg" in qr.text
    stats = client.get("/api/links/Doc_12").json()
    assert (
        stats["clicks"] == 1
        and len(stats["days"]) == 30
        and sum(d["clicks"] for d in stats["days"]) == 1
    )


def test_random_collision_and_reservations(client, monkeypatch):
    client.post("/api/links", json=FORM).raise_for_status()
    names = iter(["Winter-26", "other123"])
    monkeypatch.setattr(data, "shorten_token", lambda: next(names))
    assert client.post("/api/links", json={"target": TEST}).json()["code"] == "other123"
    assert client.post("/api/links", json=FORM).status_code == 409
    for name in ["foo+", "assets", "API", "x" * 49, "two words", "a/a"]:
        assert client.post("/api/links", json={**FORM, "code": name}).status_code == 422


def test_retry_never_overwrites(client):
    key = {"Idempotency-Key": "a" * 22}
    responses = [client.post("/api/links", headers=key, json=FORM) for _ in range(2)]
    assert [r.status_code for r in responses] == [201, 200]
    assert responses[0].json()["url"] == responses[1].json()["url"]
    assert client.post("/api/links", headers=key, json={**FORM, "tag": "신규"}).status_code == 409


def test_parallel_alias_and_counter(client):
    with ThreadPoolExecutor(max_workers=6) as workers:
        results = list(workers.map(lambda _: client.post("/api/links", json=FORM).status_code, range(8)))
        assert sorted(results) == [201] + [409] * 7
        codes = list(workers.map(lambda _: client.get("/Winter-26").status_code, range(50)))
        assert codes == [302] * 50
    stats = client.get("/api/links").json()
    assert stats["total_clicks"] == 50 and sum(x["clicks"] for x in stats["days"]) == 50
    assert stats["items"][0]["version"] == 1


def test_expiry_edit_conflict_archive_and_resume(client, monkeypatch):
    start = data.now()
    monkeypatch.setattr(data, "now", lambda: start)
    end = datetime.fromtimestamp(start, UTC) + timedelta(hours=1)
    response = client.post("/api/links", json={**FORM, "expires": end.isoformat()})
    assert response.json()["status"] == "active"
    route = "/api/links/Winter-26"
    monkeypatch.setattr(data, "now", lambda: start + 3600)
    assert client.get("/Winter-26").status_code == 410
    assert client.get(route).json()["status"] == "expired"
    assert client.patch(route, json={"version": 1, "target": None}).status_code == 422
    assert (
        client.patch(
            route, json={"version": 1, "expires": None, "target": "https://example.com/next"}
        ).status_code
        == 200
    )
    assert client.get("/Winter-26").headers["location"] == "https://example.com/next"
    assert client.patch(route, json={"version": 1, "archived": True}).status_code == 409
    assert client.patch(route, json={"version": 2, "archived": True}).json()["status"] == "archived"
    assert client.get("/Winter-26+").status_code == 410
    assert client.get("/api/links").json()["count"] == 0
    assert client.get("/api/links?status=archived").json()["count"] == 1
    assert client.post("/api/links", json=FORM).status_code == 409
    assert client.patch(route, json={"version": 3, "archived": False}).json()["status"] == "paused"
    assert client.get("/Winter-26").status_code == 410
    assert client.patch(route, json={"version": 4, "paused": False}).json()["status"] == "active"
    assert client.get("/Winter-26").status_code == 302


def test_search_navigation_and_status(client):
    client.post("/api/links", json=FORM).raise_for_status()
    client.post(
        "/api/links", json={"url": TEST, "code": "another", "title": "두 번째"}
    ).raise_for_status()
    client.get("/Winter-26")
    assert client.get("/api/links?limit=1&order=popular").json()["items"][0]["code"] == "Winter-26"
    assert client.get("/api/links?limit=1&offset=1").json()["count"] == 2
    for params in [{"q": "겨울"}, {"q": "wINtEr"}, {"tag": "시즌"}]:
        assert client.get("/api/links", params=params).json()["count"] == 1
    assert client.get("/api/links", params={"q": "%_"}).json()["count"] == 0


def test_backup_and_legacy_aliases(client, tmp_path, settings):
    new = Settings(db=tmp_path / "backup.db")
    source = tmp_path / "old.json"
    with data.connect(settings.db) as db:
        source.write_text(json.dumps({"a_B9-B": TEST}))
        assert admin.migrate(db, settings, source, False) == 1
        assert client.get("/a_B9-B").status_code == 404
        assert admin.migrate(db, settings, source, True) == 1
        source.write_text(json.dumps({"xxxxxx": TEST, "a_B9-B": TEST}))
        with pytest.raises(ValueError):
            admin.migrate(db, settings, source, True)
        assert client.get("/xxxxxx").status_code == 404
        assert client.get("/a_B9-B").status_code == 302
        admin.backup(db, new.db)
        with pytest.raises(FileExistsError):
            admin.backup(db, new.db)
    with browser(new) as restored:
        token = client.cookies.get(auth.COOKIE)
        assert (
            restored.get("/api/links", headers={"Authorization": "Bearer " + token}).status_code == 401
        )
        assert restored.post("/api/account/login", json={"password": KEY}).status_code == 200
        assert restored.get("/api/links").json()["total_clicks"] == 1
        assert restored.get("/a_B9-B").status_code == 302


def test_management_and_redirects_share_only_their_own_app(tmp_path):
    first = Settings(base="http://localhost:8111", db=tmp_path / "first.db")
    second = Settings(base="http://localhost:8222", db=tmp_path / "second.db")
    with browser(first) as a, browser(second) as b:
        for client, cfg, target in [
            (a, first, "https://example.org/first"),
            (b, second, "https://example.org/second"),
        ]:
            assert client.post("/api/account/setup", json={"password": KEY}).status_code == 201
            created = client.post("/api/links", json={"target": target, "code": "Season"})
            assert created.status_code == 201
            assert created.json()["url"] == cfg.base + "/Season"
            assert client.get("/api/account").json()["base"] == cfg.base
        assert a.get("/Season").headers["location"] == "https://example.org/first"
        assert b.head("/Season").headers["location"] == "https://example.org/second"
        assert a.get("/api/links/Season").json()["clicks"] == 1
        assert b.get("/api/links/Season").json()["clicks"] == 0


def test_desk_assets_and_health_take_precedence_over_public_codes(client):
    assert client.get("/health").json() == {"status": "ok"}
    for name in ("main.js", "common.js", "link-dialogs.js"):
        script = client.get("/assets/js/" + name)
        assert script.status_code == 200
        assert "javascript" in script.headers["content-type"]
    old = client.get("/url/short")
    assert old.status_code == 405
    assert old.headers["allow"] == "POST"
    assert client.get("/api/links").json()["count"] == 0
