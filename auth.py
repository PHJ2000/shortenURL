"""One operator per installation. The database holds only a digest of each session token."""

import hashlib
import secrets

from argon2 import PasswordHasher
from argon2.exceptions import VerificationError
from fastapi import Request

from data import Problem, now, transaction

COOKIE = "liinc_session"
LIFETIME = 12 * 3600
HASH = PasswordHasher(time_cost=3, memory_cost=32768, parallelism=2)


def encode(password):
    if not 12 <= len(password.strip()) or len(password) > 128:
        raise ValueError("비밀번호는 앞뒤 공백을 제외하고 12~128자로 입력하세요.")
    return HASH.hash(password)


def matches(encoded, password):
    if not encoded:
        return False
    try:
        return HASH.verify(encoded, password)
    except VerificationError:
        return False


def digest(raw):
    return hashlib.sha256(raw.encode()).hexdigest()


def session(request):
    header = request.headers.get("Authorization", "")
    if header:
        return digest(header[7:] if header.startswith("Bearer ") else "")
    return digest(request.cookies.get(COOKIE, ""))


def signed_in(db, request: Request):
    return bool(
        db.execute(
            "SELECT 1 FROM sessions WHERE digest=? AND expires>?", (session(request), now())
        ).fetchone()
    )


def can_setup(request):
    return (
        request.app.state.settings.local
        and request.client
        and request.client.host in {"127.0.0.1", "::1"}
    )


def owner(db):
    row = db.execute("SELECT password_hash FROM owner WHERE id=1").fetchone()
    return row[0] if row else None


def change(db, new_hash, previous=None):
    with transaction(db):
        if owner(db) != previous:
            raise Problem(409, "계정이 이미 설정되었거나 변경되었습니다.")
        db.execute("INSERT OR REPLACE INTO owner(id,password_hash) VALUES(1,?)", (new_hash,))
        db.execute("DELETE FROM sessions")


def start(db, encoded, request, response):
    raw = secrets.token_urlsafe(42)
    with transaction(db):
        if owner(db) != encoded:
            raise Problem(401, "비밀번호가 변경되었습니다. 다시 로그인하세요.")
        db.execute("DELETE FROM sessions WHERE expires<=?", (now(),))
        db.execute("INSERT INTO sessions(digest,expires) VALUES(?,?)", (digest(raw), now() + LIFETIME))
    response.set_cookie(
        COOKIE,
        raw,
        max_age=LIFETIME,
        secure=request.app.state.settings.base.startswith("https://"),
        httponly=True,
        samesite="strict",
    )
    if request.headers.get("x-client") == "api":
        return {"token_type": "bearer", "access_token": raw}
    return {"ok": True}
