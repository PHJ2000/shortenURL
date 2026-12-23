"""Validate an offline alias map without visiting or logging destinations."""

import hashlib
import json
from dataclasses import dataclass
from pathlib import Path

import data
from shorten import destination, validate_code

MAX_BYTES = 10 * 1024 * 1024


@dataclass(frozen=True)
class Report:
    digest: str
    added: int
    identical: int

    @property
    def total(self):
        return self.added + self.identical


def unique(items):
    result = {}
    for key, value in items:
        if key in result:
            raise ValueError("중복 별칭을 확인하세요.")
        result[key] = value
    return result


def read_map(source: Path):
    with source.open("rb") as file:
        raw = file.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("10MiB 이하의 JSON을 준비하세요.")
    try:
        pairs = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique)
    except (UnicodeError, json.JSONDecodeError, RecursionError):
        raise ValueError("올바른 UTF-8 JSON 객체를 준비하세요.") from None
    if not isinstance(pairs, dict) or not pairs:
        raise ValueError("별칭과 주소가 들어 있는 JSON 객체를 준비하세요.")
    return pairs, hashlib.sha256(raw).hexdigest()


def transfer(db, settings, source, *, apply=False, skip_identical=False, verify=False, expected=None):
    if verify and apply:
        raise ValueError("검증과 저장을 동시에 요청할 수 없습니다.")
    pairs, digest = read_map(source)
    if expected is not None and expected.lower() != digest:
        raise ValueError("검사한 파일과 SHA-256이 다릅니다. 변경 사항이 없습니다.")
    # Validate before taking the writer lock. Recheck all database state
    # inside a single transaction, including the previously inspected rows.
    ready = []
    errors = []

    def flag(index, reason):
        if len(errors) < 10:
            errors.append(f"{index}번째 링크 · {reason}")

    for i, (code, url) in enumerate(pairs.items(), 1):
        try:
            if not isinstance(url, str):
                raise ValueError("주소는 문자열이어야 합니다.")
            ready.append((i, validate_code(code), destination(url, settings)))
        except UnicodeError:
            flag(i, "주소의 문자 인코딩을 확인하세요.")
        except ValueError as exc:
            flag(i, str(exc))

    if errors:
        raise ValueError("\n".join(errors))

    pending = []
    with data.transaction(db, write=apply):
        for i, code, target in ready:
            row = db.execute("SELECT * FROM links WHERE code=?", (code,)).fetchone()
            if not row:
                if verify:
                    flag(i, "등록된 별칭이 없습니다.")
                else:
                    pending.append((code, target))
            elif row["target"] != target:
                flag(i, "기존 별칭의 목적지가 다릅니다.")
            elif "starts" in row.keys() and row["starts"] is not None:
                flag(i, "공개 시각이 정해진 링크입니다.")
            elif row["archived"] or row["paused"] or row["expires"] is not None:
                flag(i, "보관·중지·만료 설정을 확인하세요.")
            elif not verify and not skip_identical:
                flag(i, "이미 같은 별칭과 주소가 있습니다. 재개 시 --skip-identical을 사용하세요.")
        if errors:
            raise ValueError("이전 대조 실패 (최대 10건 표시)\n" + "\n".join(errors))
        if apply:
            at = data.now()
            for code, target in pending:
                data.create(db, settings, {"target": target, "tag": "이전"}, at, code=code)
    return Report(digest, len(pending), len(ready) - len(pending))
