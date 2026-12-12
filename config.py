"""Runtime configuration, independent of HTTP request headers."""

import os
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

import idna

LOCAL = {"127.0.0.1", "localhost"}
SITE = Path(__file__).with_name("public")


def hostname(value: str) -> str:
    try:
        return idna.encode(value.rstrip("."), uts46=True, std3_rules=True).decode("ascii").lower()
    except idna.IDNAError:
        raise ValueError("올바른 도메인 이름을 입력하세요.") from None


@dataclass(frozen=True)
class Settings:
    base: str = "http://localhost:8000"
    db: Path = Path("runtime/liinc.sqlite3")
    allowed: tuple[str, ...] = ()

    def __post_init__(self):
        raw = self.base.rstrip("/")
        parts = urlsplit(raw)
        if (
            not parts.hostname
            or parts.scheme not in {"http", "https"}
            or parts.path
            or parts.query
            or parts.fragment
            or "@" in parts.netloc
            or parts.port == 0
        ):
            raise ValueError("LIINC_BASE_URL은 경로를 제외한 서비스 주소여야 합니다.")
        name = hostname(parts.hostname)
        if parts.scheme == "http" and name not in LOCAL:
            raise ValueError("외부 공개 주소에는 HTTPS가 필요합니다.")
        host = name + (f":{parts.port}" if parts.port else "")
        object.__setattr__(self, "base", f"{parts.scheme}://{host}")
        object.__setattr__(self, "allowed", tuple(dict.fromkeys(hostname(n) for n in self.allowed)))

    @property
    def domain(self):
        return urlsplit(self.base).hostname

    @property
    def local(self):
        return self.domain in LOCAL

    @classmethod
    def load(cls):
        return cls(
            os.getenv("LIINC_BASE_URL") or os.getenv("HOST") or cls.base,
            Path(os.getenv("LIINC_DB") or cls.db),
            tuple(x.strip() for x in os.getenv("LIINC_DOMAINS", "").split(",") if x.strip()),
        )
