# liinc · ShortenURL

작은 브랜드, 전시, 모임을 위한 **운영자 1인용 단축 링크 관리 도구**입니다. 한 번 인쇄한 QR 코드의 목적지를 바꾸고, 행사가 끝나면 링크를 중지하거나 만료시킬 수 있습니다. 방문자는 로그인 없이 이동합니다. 링크 생성·수정·통계는 운영자에게만 열립니다.

## 시작하기

### Python 3.12

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --no-access-log --no-proxy-headers
```

[http://localhost:8000](http://localhost:8000)에서 첫 비밀번호를 설정하세요. 이 화면은 로컬 주소에서 루프백으로 직접 접속한 경우에만 열립니다. 링크와 통계는 기본적으로 `runtime/liinc.sqlite3`에 보관됩니다. Redis나 별도 웹 빌드 도구는 필요하지 않습니다.

### Docker Compose

저장소 루트에서 실행합니다. 맨 처음 한 번만 터미널에서 운영자 비밀번호를 등록하세요. 비밀번호 입력은 화면에 표시되지 않습니다.

```bash
docker compose build
docker compose run --rm web python admin.py setup
docker compose up -d --wait
```

[운영 화면](http://localhost:8000)에서 로그인하세요. 상태는 [health](http://localhost:8000/health)에서 확인합니다. 종료할 때는 `docker compose down`을 실행합니다. `liinc_data` 볼륨에 DB가 남아 있어 재시작해도 링크가 유지됩니다. 볼륨을 삭제하면 데이터가 사라집니다.

## 사용하기

1. **새 링크**에서 원래 주소를 입력합니다. 필요하면 별칭, 이름, 태그와 기기 시간대 기준 만료 시각을 정하세요. 별칭은 대소문자를 구분하고 3~48자의 영문, 숫자, `-`, `_`를 지원합니다. 비우면 무작위 8자를 배정합니다.
2. **목적지 미리보기**로 정확한 주소를 확인한 뒤 링크를 복사하거나 SVG QR 코드를 저장하세요. 예를 들어 `/exhibit+`는 미리보기, `/exhibit`는 이동입니다. 로컬 주소로 만든 QR 코드는 그 PC에서만 작동합니다. 외부 배포용 QR은 공개 도메인 설정을 마친 뒤 생성하세요.
3. 링크 이름을 누르면 목적지와 30일 이동 수를 확인할 수 있습니다. **수정**은 별칭을 유지합니다. 바뀐 목적지에도 기존 공유 주소가 동작합니다. 다른 화면이 먼저 수정했다면 새로고침 후 다시 확인하세요.
4. **중지**한 링크는 다시 켤 수 있습니다. **보관**하면 별칭을 계속 보호하고 복원해도 중지 상태로 둡니다. 만료된 주소는 종료 시각을 연장하거나 지우면 됩니다. 중지·보관·만료는 410, 미등록은 404로 응답합니다.

통계는 UTC 날짜별로 성공한 GET 이동을 1건씩 더합니다. 방문자 IP, 쿠키, 기기 정보는 통계에 저장하지 않습니다. HEAD와 미리보기는 제외하지만 자동 미리보기 봇이 GET으로 이동하면 포함됩니다. 고유 방문자나 실제 구매자 수를 뜻하지 않습니다. 링크에 덧붙인 임의 쿼리는 목적지로 넘기지 않습니다. 추적 파라미터가 필요하면 등록한 원래 주소에 포함하세요.

## 공개 운영 설정

| 변수 | 동작 |
| --- | --- |
| `LIINC_BASE_URL` | 링크에 사용할 서비스 주소. 기본값은 `http://localhost:8000`입니다. 외부는 `https://go.example.org`처럼 HTTPS와 별도 호스트를 사용합니다. 직접 실행할 때 기존 환경 변수 `HOST`도 대체 값으로 읽습니다. |
| `LIINC_DOMAINS` | 목적지로 허용할 도메인을 쉼표로 구분합니다. 예를 들어 `example.org,shop.example.org`. 하위 도메인을 개별 지정합니다. 비우면 공개 HTTP(S) 주소를 허용합니다. 기존 링크도 이동 직전에 다시 검사합니다. |
| `LIINC_DB` | 직접 실행할 때 사용할 DB 경로입니다. Compose는 영속 볼륨 내부 경로를 고정합니다. |
| `LIINC_PORT` | Compose가 127.0.0.1에 바인딩하는 포트입니다. 기본 8000. 외부 포트와 내부 포트가 다르면 브라우저 주소에 맞춰 `LIINC_BASE_URL`도 바꾸세요. |

- Compose는 프로젝트의 `.env` 또는 셸 변수를 읽습니다. Python 직접 실행 시에는 셸에 변수를 설정합니다. 환경 변경 후 재시작하세요. 공개 운영 전 반드시 `python admin.py setup`으로 초기화합니다. 운영자 비밀번호를 분실했다면 서버에서 `python admin.py reset-password`를 실행하세요. 웹과 CLI에서 비밀번호를 변경하면 이전 세션은 종료됩니다.
- HTTPS 프록시 뒤에 두고 원래 Host를 전달합니다. 접근·요청 횟수 제한은 앞단에서도 설정하세요. 앱의 인증 요청 제한은 분당 20회이며 프록시 뒤에서는 요청자가 같은 주소로 보일 수 있습니다. 서버를 단일 인스턴스로 운영하세요.
- 목적지 내용을 조회하거나 외부 서비스에 전송하지 않습니다. 주소 형식과 로컬 주소를 검사하지만 DNS나 사이트 내용은 확인하지 않습니다. 허용 도메인 설정을 권장합니다. 짧은 주소는 접근 권한을 보호하지 않으므로 비공개 문서나 인증 토큰이 포함된 주소를 쓰지 마세요. 프록시의 요청 주소와 본문 로그도 점검하세요.

## 백업과 복원

```bash
python admin.py backup private/liinc-copy.sqlite3
```

새 파일만 생성합니다. 세션을 제외하고 운영자 비밀번호 해시, 링크, 통계를 저장한 뒤 무결성을 검사합니다. 암호화된 저장소로 옮기세요. Compose에서는 `docker compose exec web python admin.py backup runtime/snapshot.backup` 후 `docker compose cp web:/srv/runtime/snapshot.backup ./private-copy.backup`으로 서버 밖에 보관합니다. 매회 새 파일 이름을 사용합니다.

복원할 때는 원본을 보존하고 백업 사본을 새 디렉터리에 둡니다. 직접 실행하는 경우 `LIINC_DB`에 그 사본을 지정해 다른 포트에서 열고 운영자 로그인, 목록, 미리보기를 확인하세요. 운영 전환은 기존 서버를 중지한 뒤 수행합니다. 기존 DB의 WAL 파일과 섞지 마세요.

### 이전 단축 주소 가져오기

기존 Redis에서 관리하던 **별칭과 주소만** UTF-8 JSON 객체로 준비하세요. 원래 대소문자를 유지합니다. 다른 서비스 데이터나 비밀키를 섞지 마세요.

```json
{"a_B9-B": "https://example.org/docs?edition=1&lang=ko#start"}
```

```bash
python admin.py import-legacy private/links.json
python admin.py import-legacy private/links.json --apply
```

첫 명령은 검사만 합니다. 중복·잘못된 별칭 또는 주소가 있으면 전체를 취소합니다. 두 번째 명령만 저장합니다. 새 서비스가 기존 도메인을 그대로 받아야 이미 배포한 주소도 계속 작동합니다.

## 개발용 API와 테스트

운영자 로그인 `POST /api/account/login`에 JSON으로 `password`를 보냅니다. 기본은 HttpOnly 쿠키, `X-Client: api`를 추가하면 12시간 유효한 Bearer 토큰도 응답합니다. 변경에는 JSON을 사용합니다. 입력 주소가 웹서버 로그와 URL에 노출되지 않도록 기존 GET 생성 방식은 종료했습니다.

| 요청 | 용도 |
| --- | --- |
| `POST /api/links` 또는 `POST /url/short` | `{"target":"https://example.org/docs","code":"docs-26"}`로 생성. `target` 대신 기존 `url` 필드도 허용합니다. 선택 헤더 `Idempotency-Key`에는 요청별 무작위 UUID를 보냅니다. |
| `GET /api/links` | `q`, `status`, `tag`, `order`, `limit`, `offset`으로 조회합니다. |
| `GET /api/links/{code}` | 상세와 30일 통계. `/qr.svg`를 붙이면 QR 코드 파일을 받습니다. |
| `PATCH /api/links/{code}` | 예를 들어 `{"version":1,"paused":true}`. 동시 수정은 409로 알립니다. `expires`는 시간대가 포함된 ISO 8601 또는 `null`입니다. |

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
ruff check .
ruff format --check .
python -m pytest -q
```

테스트는 임시 DB에서 실행합니다. 외부 주소로 실제 요청을 보내지 않습니다. 라이선스는 [MIT](LICENCE)입니다.
