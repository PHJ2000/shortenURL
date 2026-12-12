"""Local maintenance commands. These do not contact destination sites or a Redis server."""

import argparse
import json
from getpass import getpass
from pathlib import Path

import auth
import data
from config import Settings


def check(db):
    if (
        db.execute("PRAGMA quick_check").fetchone()[0] != "ok"
        or db.execute("PRAGMA foreign_key_check").fetchone()
    ):
        raise ValueError("데이터베이스 무결성 검사 실패")
    db.execute("SELECT code FROM links LIMIT 1")


def backup(db, destination):
    # SQLite's online backup includes committed data in the WAL. Exclude web sessions.
    destination.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    destination.touch(mode=0o600, exist_ok=False)
    try:
        with data.connect(destination) as copy:
            db.backup(copy)
            copy.execute("PRAGMA secure_delete=ON")
            copy.execute("DELETE FROM sessions")
            copy.execute("PRAGMA journal_mode=DELETE")
            copy.execute("VACUUM")
            check(copy)
    except BaseException:
        destination.unlink(missing_ok=True)
        raise


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("중복 별칭을 확인하세요.")
        result[key] = value
    return result


def migrate(db, settings, source, apply):
    if source.stat().st_size > 10 * 1024 * 1024:
        raise ValueError("10MB 이하의 JSON을 준비하세요.")
    pairs = json.loads(source.read_text(encoding="utf-8-sig"), object_pairs_hook=unique)
    if not isinstance(pairs, dict) or not pairs:
        raise ValueError("별칭과 주소가 들어 있는 JSON 객체를 준비하세요.")
    with data.transaction(db):
        for i, (alias, url) in enumerate(pairs.items(), start=1):
            if not isinstance(url, str):
                raise ValueError(f"{i}번째 주소 형식을 확인하세요.")
            try:
                data.create(db, settings, {"target": url, "tag": "이전"}, data.now(), code=alias or " ")
            except (data.Problem, ValueError) as exc:
                raise ValueError(f"{i}번째 링크를 확인하세요. {exc}") from None
        if not apply:
            db.rollback()
    return len(pairs)


def main():
    parser = argparse.ArgumentParser(description="liinc 운영 관리")
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("setup", help="운영자 비밀번호를 처음 설정합니다.")
    sub.add_parser("reset-password", help="운영자 비밀번호를 교체하고 모든 세션을 종료합니다.")
    sub.add_parser("backup", help="새 파일에 복구용 사본을 저장합니다.").add_argument("file", type=Path)
    previous = sub.add_parser(
        "import-legacy", help="기존 별칭과 주소를 JSON으로 옮깁니다. 기본은 검사만 합니다."
    )
    previous.add_argument("file", type=Path)
    previous.add_argument("--apply", action="store_true")
    args = parser.parse_args()
    settings = Settings.load()
    if args.cmd != "setup" and not settings.db.is_file():
        raise SystemExit("데이터베이스 경로를 확인하세요.")
    if args.cmd == "setup":
        data.initialize(settings.db)
    with data.connect(settings.db) as db:
        check(db)
        if args.cmd == "backup":
            backup(db, args.file)
            print("세션을 제외한 백업과 검사를 마쳤습니다.")
        elif args.cmd == "import-legacy":
            n = migrate(db, settings, args.file, args.apply)
            print(
                f"링크 {n}건을 "
                + ("저장했습니다." if args.apply else "검사했습니다. 변경 사항이 없습니다.")
            )
        else:
            prior = auth.owner(db)
            if prior and args.cmd == "setup":
                raise SystemExit("운영자가 이미 있습니다.")
            raw = getpass("새 운영자 비밀번호 (12~128자) > ")
            if raw != getpass("비밀번호 확인 > "):
                raise SystemExit("비밀번호가 일치하지 않습니다.")
            auth.change(db, auth.encode(raw), prior)
            print("비밀번호를 설정했습니다.")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, data.Problem) as exc:
        raise SystemExit(str(exc)) from None
