"""Local maintenance commands. These do not contact destination sites or a Redis server."""

import argparse
import sqlite3
from getpass import getpass
from pathlib import Path

import auth
import data
import legacy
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


def migrate(db, settings, source, apply):
    """Retain the original strict import API, including the integer count."""
    return legacy.transfer(db, settings, source, apply=apply).total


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
    action = previous.add_mutually_exclusive_group()
    action.add_argument("--apply", action="store_true")
    action.add_argument("--verify", action="store_true", help="모든 이전 별칭과 목적지를 대조합니다.")
    previous.add_argument(
        "--skip-identical", action="store_true", help="같은 활성 링크는 그대로 둡니다."
    )
    previous.add_argument("--expect-sha256", help="검사 때 표시된 파일 지문과 비교합니다.")
    args = parser.parse_args()
    settings = Settings.load()
    if args.cmd != "setup" and not settings.db.is_file():
        raise SystemExit("데이터베이스 경로를 확인하세요.")
    if args.cmd == "setup" or (args.cmd == "import-legacy" and args.apply):
        data.initialize(settings.db)
    with data.connect(settings.db) as db:
        check(db)
        if args.cmd == "backup":
            backup(db, args.file)
            print("세션을 제외한 백업과 검사를 마쳤습니다.")
        elif args.cmd == "import-legacy":
            report = legacy.transfer(
                db,
                settings,
                args.file,
                apply=args.apply,
                skip_identical=args.skip_identical,
                verify=args.verify,
                expected=args.expect_sha256,
            )
            state = (
                "검증 완료" if args.verify else "저장 완료" if args.apply else "검사 완료 · 변경 없음"
            )
            print(
                f"{state} · 전체 {report.total}건 · 신규 {report.added}건 · 기존 일치 {report.identical}건"
            )
            print("SHA-256", report.digest)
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
    except sqlite3.Error:
        raise SystemExit("데이터베이스 작업에 실패했습니다. 무결성과 권한을 확인하세요.") from None
    except (OSError, ValueError, data.Problem) as exc:
        raise SystemExit(str(exc)) from None
