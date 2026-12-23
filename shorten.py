import hashlib
import ipaddress
import json
import re
from datetime import UTC, datetime, timedelta
from urllib.parse import quote, urlsplit, urlunsplit

from config import Settings, hostname
from randstr import generate_rand_token

CODE = re.compile(r"[A-Za-z0-9_-]{3,48}")
RESERVED = {
    "api",
    "static",
    "health",
    "url",
    "admin",
    "docs",
    "robots",
    "assets",
    "login",
    "setup",
    "preview",
    "openapi",
}
UNSAFE = re.compile(r'[\s\x00-\x1f\x7f\\<>"]|[\u202a-\u202e\u2066-\u2069]')
ESCAPE = re.compile(r"%(?![0-9a-fA-F]{2})")


def shorten_token():
    return generate_rand_token()


def validate_code(code: str) -> str:
    if not CODE.fullmatch(code) or code.lower() in RESERVED:
        raise ValueError(
            "별칭은 영문, 숫자, - 또는 _를 사용해 3~48자로 정하세요. 예약어는 쓸 수 없습니다."
        )
    return code


def destination(raw: str, settings: Settings) -> str:
    """Validate an HTTP(S) destination without resolving it, loading it or reading its metadata."""
    value = raw.strip()
    if not value or len(value) > 4096 or UNSAFE.search(value) or ESCAPE.search(value):
        raise ValueError("공백이나 잘못된 특수 문자가 없는 주소를 입력하세요.")
    try:
        parts = urlsplit(value)
        name = parts.hostname
        port = parts.port
    except ValueError:
        raise ValueError("주소 형식을 확인하세요.") from None
    if (
        not name
        or parts.scheme not in {"http", "https"}
        or "@" in parts.netloc
        or parts.netloc.endswith(":")
        or port == 0
    ):
        raise ValueError("로그인 정보가 없는 http:// 또는 https:// 주소를 입력하세요.")
    try:
        ip = ipaddress.ip_address(name)
    except ValueError:
        host = hostname(name)
        last = host.split(".")[-1]
        if (
            "." not in host
            or re.fullmatch(r"(?i)(\d+|0x[0-9a-f]+)", last)
            or last in {"localhost", "internal", "local", "lan", "home", "onion"}
        ):
            raise ValueError("공개 도메인 주소를 입력하세요.")
    else:
        if not ip.is_global or ip.is_multicast or "%" in name:
            raise ValueError("내부 네트워크 주소는 등록할 수 없습니다.")
        host = f"[{ip}]" if ip.version == 6 else str(ip)
    if host == settings.domain or host in {"localhost", "127.0.0.1"}:
        raise ValueError("이 단축 서비스의 주소는 다시 줄일 수 없습니다.")
    if settings.allowed and host not in settings.allowed:
        raise ValueError("운영자가 허용한 도메인의 주소만 등록할 수 있습니다.")
    authority = host + (f":{port}" if port else "")
    safe = "/:@!$&'()*+,;=-._~%"
    result = urlunsplit(
        (
            parts.scheme,
            authority,
            quote(parts.path, safe=safe),
            quote(parts.query, safe=safe + "?[]"),
            quote(parts.fragment, safe=safe + "?[]#"),
        )
    )
    if len(result) > 4096:
        raise ValueError("변환한 주소가 4,096자를 넘습니다.")
    return result


def deadline(value: datetime | None, now: int, *, label="만료") -> int | None:
    if value is None:
        return None
    if not value.tzinfo or int(value.timestamp()) <= now:
        raise ValueError(f"{label} 시각은 현재보다 뒤여야 합니다.")
    try:
        # Keep the UTC response and the KST visitor notice representable.
        value.astimezone(UTC) + timedelta(hours=9)
    except (ValueError, OverflowError):
        raise ValueError(f"{label} 시각을 확인하세요.") from None
    return int(value.timestamp())


def stamp(epoch):
    if epoch is None:
        return None
    return datetime.fromtimestamp(epoch, UTC).isoformat().replace("+00:00", "Z")


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()
