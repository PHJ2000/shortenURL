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

### 인쇄한 QR을 행사 시작 시각에 열기

**새 링크**나 **수정**에서 기기 시간대를 확인한 뒤 **공개 시각**을 지정하고 QR을 저장하세요. 만료 시각은 공개 시각보다 뒤여야 합니다. 방문자가 QR이나 미리보기를 열어도 공개 전에는 한국 기준 공개 시각만 안내합니다(404). 목적지를 표시하거나 이동 수를 올리지 않습니다. 시각이 되면 같은 QR로 이동합니다. 단축 주소 자체에 비공개 정보를 담지 마세요.

- 공개 시각을 지우고 저장하면 즉시 시작합니다. 만료 시각을 지우면 기한 제한이 사라집니다. 중지·보관은 계속 유지되며 복원 뒤에도 별도로 재개해야 합니다.
- 목록의 **공개 예정**에서 대기 중인 링크를 모아 보세요. **공개 예정순**은 가까운 공개 시각부터 정렬합니다. 목록을 열어 두면 다음 공개·만료 시각에 다시 조회합니다. 편집 창을 닫고 새로고침하면 다른 기기에서 변경한 내용도 확인할 수 있습니다.
- 공개 시각부터 만료 시각 직전까지는 서버가 요청마다 현재 시각과 상태를 확인합니다. 기기와 서버 시계를 확인하세요. QR 이미지를 다시 만들 필요가 없습니다.
- 기존 서버를 멈추고 DB 사본을 보관한 뒤 새 버전을 실행하세요. SQLite 버전 1은 시작할 때 또는 이전 자료를 적용할 때 버전 2로 갱신됩니다. 기존 링크의 시작 조건은 유지됩니다. 구버전으로 돌아갈 때는 사전 백업을 사용하세요.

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

기존 도메인과 별칭의 대소문자를 유지해야 배포한 링크가 계속 열립니다. 새 서비스는 이전 링크도 현재 도메인 허용 정책에 따라 검사합니다. 정책과 맞지 않는 항목은 이전 전에 정리하세요. 서비스 전환 작업은 아래와 같이 진행합니다.

1. 이전 서비스의 생성을 멈추고 단축 주소 전용 Redis DB를 별도로 복원합니다. 기존 서비스에는 생성한 6자리 별칭과 목적지만 저장되었습니다. 기존과 신규 DB 모두 사본을 남기세요.
2. 아래 방법 중 하나로 이전용 JSON을 만듭니다. 파일에는 평문 목적지가 있으니 개인 폴더에 보관하고 Git에 올리지 마세요.
3. 신규 DB에서 전체 검사를 실행한 뒤 출력된 파일 지문과 건수를 확인합니다. 실제 반영 전에는 현재 SQLite도 `admin.py backup`으로 보관하세요.
4. 반영 후 `--verify`로 전체 별칭·목적지·활성 상태를 재확인하고 대표 주소의 `HEAD` 응답과 `Location`을 점검합니다. 목적지 서버에 요청할 필요가 없습니다. 서비스 전환 전까지 기존 서버와 사본을 보존하세요.

**Redis 사본에서 내보내기**

로컬에 복원한 전용 사본에서만 사용하세요. 별도 도구이므로 웹 서비스 컨테이너에는 포함되지 않습니다. 예시는 127.0.0.1의 포트 6380, DB 0을 읽습니다. 암호가 있는 경우 작업 셸에서 `LIINC_REDIS_PASSWORD`를 설정하고 작업 뒤 해제하세요.

```bash
python -m pip install -r requirements.txt -r requirements-redis.txt
python export_redis.py private/links.json --port 6380 --db 0
```

원본의 항목 수와 두 번 읽은 결과를 비교합니다. 읽는 동안 쓰기가 있으면 일관성을 보장할 수 없습니다. 다른 형식의 키, 만료 설정, 문자열이 아닌 값, 정책에 맞지 않는 주소, 기존 출력 파일이 있으면 중단합니다. Redis에 쓰거나 URL을 방문하지 않습니다. 다른 자료와 섞인 DB라면 서비스의 별칭과 주소만 직접 골라 아래 JSON 형식으로 준비하세요.

**이미 내보낸 파일 사용**

UTF-8 JSON 객체 한 개가 필요합니다. 최대 10MiB이며 별칭이 중복되면 전체를 거부합니다. 링크 생성 규칙과 같은 3~48자 별칭을 받습니다.

```json
{"a_B9-B": "https://example.org/docs?edition=1&lang=ko#start"}
```

**검사·저장·검증**

```bash
python admin.py import-legacy private/links.json
python admin.py backup private/before-import.sqlite3
# 검사에서 확인한 64자리 SHA-256 값을 사용합니다.
python admin.py import-legacy private/links.json --apply --expect-sha256 "$CHECKED_SHA256"
python admin.py import-legacy private/links.json --verify --expect-sha256 "$CHECKED_SHA256"
```

`--apply`가 없는 검사는 링크를 저장하지 않습니다. 반영은 하나의 트랜잭션으로 처리합니다. 충돌 시 최대 10개 문제의 순번을 보고합니다. 대상 주소는 출력하지 않습니다. 같은 파일로 중단된 이전을 재개할 때는 먼저 `--skip-identical`로 검사하고 그 옵션을 유지해 반영하세요. 목적지가 같고 활성 상태이며 공개·만료 시각 설정이 없는 기존 링크만 건너뜁니다. 클릭 수·태그·제목은 유지됩니다. 목적지가 다르거나 중지·보관·만료 설정된 별칭은 덮어쓰거나 다시 활성화하지 않습니다.

## 개발용 API와 테스트

`main.py`가 앱을 만들고 공개 미리보기와 이동 요청을 처리합니다. `management.py`의 관리 API와 정적 파일 경로를 먼저 등록해 단축 코드와 구분합니다. `web_policy.py`에서 요청별 데이터베이스 연결과 응답 처리를 관리합니다. `public/js/main.js`는 링크 목록을, `link-dialogs.js`는 상세 정보와 생성·수정·공유 창을 담당합니다.

운영자 로그인 `POST /api/account/login`에 JSON으로 `password`를 보냅니다. 기본은 HttpOnly 쿠키, `X-Client: api`를 추가하면 12시간 유효한 Bearer 토큰도 응답합니다. 변경에는 JSON을 사용합니다. 입력 주소가 웹서버 로그와 URL에 노출되지 않도록 기존 GET 생성 방식은 종료했습니다. `GET /url/short`는 405와 `Allow: POST`를 반환합니다. 기존 클라이언트는 로그인 뒤 `POST /url/short`로 `url` 필드를 JSON 본문에 보내면 `message`와 `url`을 그대로 받을 수 있습니다. 방문자의 `GET /{별칭}`과 `HEAD /{별칭}`에는 로그인이 필요 없습니다.

| 요청 | 용도 |
| --- | --- |
| `POST /api/links` 또는 `POST /url/short` | `{"target":"https://example.org/docs","code":"docs-26"}`로 생성. `target` 대신 기존 `url` 필드도 허용합니다. 선택 헤더 `Idempotency-Key`에는 요청별 무작위 UUID를 보냅니다. |
| `GET /api/links` | `q`, `status`, `tag`, `order`, `limit`, `offset`으로 조회합니다. `status=scheduled`와 `order=starts`로 공개 예정 목록을 정렬할 수 있습니다. |
| `GET /api/links/{code}` | 상세와 30일 통계. `/qr.svg`를 붙이면 QR 코드 파일을 받습니다. |
| `PATCH /api/links/{code}` | 예를 들어 `{"version":1,"paused":true}`. 동시 수정은 409로 알립니다. 생성·수정 시 `starts`와 `expires`는 시간대가 포함된 미래 ISO 8601 또는 `null`입니다. 초 단위로 저장합니다. 이미 지난 시각은 수정 요청에서 생략하세요. |

```bash
python -m pip install -r requirements.txt -r requirements-dev.txt
ruff check .
ruff format --check .
python -m pytest -q
```

테스트는 임시 DB에서 실행합니다. 외부 주소로 실제 요청을 보내지 않습니다. 라이선스는 [MIT](LICENCE)입니다.
