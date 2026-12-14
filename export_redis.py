"""Opt-in reader for a frozen, dedicated copy of the original Redis database."""

import argparse
import hashlib
import json
import os
import tempfile
from pathlib import Path

from config import Settings
from legacy import MAX_BYTES
from shorten import destination, validate_code


def collect(client, settings):
    # SCAN may return duplicates. Never infer an alias from an arbitrary key or
    # silently drop an expiring, unrelated, missing or unsupported entry.
    size = client.dbsize()
    if not size or size > MAX_BYTES // 10:
        raise ValueError("전용 복사본의 링크 수를 확인하세요.")
    records = {}
    budget = 2
    for key in client.scan_iter(count=256):
        try:
            alias = validate_code(key.decode("ascii"))
        except (UnicodeError, ValueError):
            raise ValueError("별칭이 아닌 키가 있습니다. 단축 주소 전용 복사본을 사용하세요.") from None
        if alias in records:
            continue
        if len(alias) != 6:
            raise ValueError("기존 6자리 별칭이 아닌 키가 있습니다. 전용 복사본을 확인하세요.")
        if client.type(key) != b"string" or client.pttl(key) != -1:
            raise ValueError("만료 설정이나 문자열이 아닌 값이 있습니다. 저장하지 않았습니다.")
        raw = client.getrange(key, 0, 16384)
        try:
            url = raw.decode("utf-8")
            destination(url, settings)
        except (UnicodeError, ValueError):
            raise ValueError("허용되지 않은 목적지 또는 잘못된 UTF-8 값이 있습니다.") from None
        budget += len(raw) + len(alias) + 6
        if budget > MAX_BYTES + 1:
            raise ValueError("링크 파일이 10MiB를 초과합니다.")
        records[alias] = url
    if len(records) != size or client.dbsize() != size:
        raise ValueError("복사본의 내용이 변경됐습니다. 쓰기를 멈춘 뒤 다시 시도하세요.")
    return records


def export(client, settings, path):
    if path.exists():
        raise FileExistsError("파일을 덮어쓸 수 없습니다. 새 경로를 지정하세요.")
    records = collect(client, settings)
    if collect(client, settings) != records:
        raise ValueError("두 번 읽은 결과가 다릅니다. 변경되지 않는 복사본을 준비하세요.")
    raw = json.dumps(records, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    if len(raw) > MAX_BYTES:
        raise ValueError("링크 파일이 10MiB를 초과합니다.")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    with tempfile.TemporaryDirectory(dir=path.parent) as folder:
        tmp = Path(folder) / "map"
        tmp.touch(mode=0o600)
        tmp.write_bytes(raw)
        os.link(tmp, path)
    return len(records), hashlib.sha256(raw).hexdigest()


def main():
    parser = argparse.ArgumentParser(description="로컬에 복원한 단축 주소 전용 Redis 사본을 읽습니다.")
    parser.add_argument("file", type=Path)
    parser.add_argument("--port", type=int, required=True, help="127.0.0.1의 Redis 복사본 포트")
    parser.add_argument("--db", type=int, required=True, help="단축 주소 전용 DB 번호")
    args = parser.parse_args()
    if not 1 <= args.port <= 65535 or args.db < 0:
        parser.error("포트와 DB 번호를 확인하세요.")
    try:
        import redis
    except ImportError:
        raise SystemExit("먼저 requirements-redis.txt를 설치하세요.") from None
    try:
        with redis.Redis(
            host="127.0.0.1",
            port=args.port,
            db=args.db,
            password=os.getenv("LIINC_REDIS_PASSWORD"),
            socket_timeout=5,
            socket_connect_timeout=5,
            decode_responses=False,
        ) as client:
            total, digest = export(client, Settings.load(), args.file)
    except redis.RedisError:
        raise SystemExit("Redis 복사본을 읽을 수 없습니다. 연결 및 읽기 권한을 확인하세요.") from None
    except (OSError, ValueError) as exc:
        raise SystemExit(str(exc)) from None
    print(f"링크 {total}건을 저장했습니다. SHA-256 {digest}")


if __name__ == "__main__":
    main()
