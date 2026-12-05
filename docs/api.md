# Focus — API 명세 (초안)

Base: `https://pyr.pythonanywhere.com` · 인증: `Authorization: Token <token>` (쓰기 전부 필수)

| Method | Path | 설명 | 권한 |
|---|---|---|---|
| POST | `/api-token-auth/` | username/password → token | - |
| GET/POST/PUT/PATCH/DELETE | `/api_root/Post/` | 게시글 = 웹 '스터디 기록' · 앱 '기록' 탭 · Edge `UPLOAD_POSTS` 게시 (예전 필드 그대로 + `study_date` · 읽기 전용 `sessions` · `sessions_focus_sec` · `session_groups`, 쓰기 전용 `session_ids` · `remove_image` — 모두 선택 항목) | **Token 필수**, 본인 글만 조회 · 수정 · 삭제 (다른 사람 글은 404), 작성자 = Token 사용자 (본문의 `author` 는 무시) |
| POST | `/api/sessions/` | 세션 생성 `{client_uuid, started_at, ended_at, present_sec, distracted_sec}` (멱등) ✅ | owner |
| GET | `/api/sessions/?date=YYYY-MM-DD` · `/api/sessions/{id}/` | 내 세션 목록 / 1건 ✅ | owner |
| POST | `/api/events/` | 상태 전이 이벤트 `{type, at, session_uuid?}` ✅ | owner |
| GET | `/api/events/?date=YYYY-MM-DD` · `/api/events/{id}/` | 내 이벤트 목록 / 1건 ✅ | owner |
| GET | `/api/stats/daily/?date=` | 하루 집계 `{present_sec, distracted_sec, focus_sec, sessions, focus_rate}` ✅ | owner |
| GET/PUT | `/api/control/` | 측정 시작/종료 `{enabled}` ✅ | owner |
| GET/PUT | `/api/status/` | Edge 실시간 상태 보고(PUT, 5초) · 조회(GET, 15초 무보고 → OFFLINE) ✅ | owner |
| GET | `/api/stats/weekly/?week=` | 요일별 집계 + 시간대 히스토그램 | owner |
| GET | `/api/stats/monthly/?month=` | 날짜별 focus_sec (달력 히트맵용) + 뱃지 | owner |
| GET | `/api/stats/grass/?weeks=` | 스터디 잔디: 최근 N주(기본 26, 최대 53) 날짜별 focus_sec · 공부한 날 · 연속 공부 일수 (cache 60s) ✅ | owner |
| GET | `/api/records/sessions/?date=` | 스터디 기록 작성 · 수정(앱): 그날 측정 구간 묶음 (10분 이하 간격, 웹 작성 화면과 같은 묶음) ✅ | owner |
| GET/PUT | `/api/goal/` | 일일 목표 · 오늘 달성률 `{goal_sec, focus_sec, rate, achieved, streak}` ✅ | owner |
| GET | `/api/badges/` | 뱃지 3종 (받은 것 · 아직) + 연속 달성 일수 ✅ | owner |
| GET/POST/PUT | `/api/notes/?date=` | 날짜별 오늘의 메모 (content, image, tags) ✅ | owner |
| GET | `/api/friends/` | 내 번호(본인만) · 친구 · 받은/보낸 요청 ✅ | owner |
| POST | `/api/friends/search/` | 전화번호로 찾기 (정확히 일치, 표시 이름만, 1시간 10번) ✅ | 로그인 |
| POST | `/api/friends/requests/` · `/requests/{id}/accept/` · `/requests/{id}/reject/` · DELETE `/api/friends/{id}/` | 요청 · 수락 · 거절 · 삭제 ✅ | 당사자 |
| POST · GET | `/api/friends/invites/` · `/invites/{token}/` · `/invites/{token}/accept/` | 초대 링크 ✅ | 로그인 |
| GET | `/api/ranking/?period=day\|week` | 나 + 친구 순공 랭킹 (표시 이름 · 순공만, cache 60s) ✅ | 로그인 |

✅ = 구현됨. 나머지는 초안.

## 세션 · 이벤트 · 하루 집계 (S1)

공통: `Authorization: Token <token>` 필수 (없거나 무효면 **401**). `user` 는 요청 사용자로 자동 지정되며 본문으로 받지 않는다.
타인의 세션·이벤트는 목록에 나오지 않고 `/{id}/` 조회는 **404**. 시각은 ISO 8601 (시간대 포함 권장, 없으면 Asia/Seoul).

### `POST /api/sessions/` — 세션 저장 (멱등)
Edge 가 세션 종료 시 1회 전송. `focus_sec` 는 서버가 `present_sec - distracted_sec` 로 계산한다 (본문 값 무시).
```http
POST /api/sessions/
Authorization: Token <token>
Content-Type: application/json

{"client_uuid": "6f1c2a7e-3b7d-4c55-9a1e-2f0d8b3c4e11",
 "started_at": "2026-11-28T09:00:00+09:00", "ended_at": "2026-11-28T09:50:00+09:00",
 "present_sec": 3000, "distracted_sec": 600}
```
```json
201 Created
{"id": 12, "client_uuid": "6f1c2a7e-3b7d-4c55-9a1e-2f0d8b3c4e11",
 "started_at": "2026-11-28T09:00:00+09:00", "ended_at": "2026-11-28T09:50:00+09:00",
 "present_sec": 3000.0, "distracted_sec": 600.0, "focus_sec": 2400.0, "focus_rate": 0.8,
 "created_at": "2026-11-28T09:50:01.123456+09:00"}
```
- 같은 사용자가 같은 `client_uuid` 로 다시 보내면 새로 만들지 않고 기존 건을 **200 OK** 로 반환 (재전송 안전)
- 다른 사용자가 이미 쓴 `client_uuid` → 400 `{"client_uuid": ["이미 사용된 값입니다."]}`
- 검증: `ended_at ≥ started_at`, `0 ≤ distracted_sec ≤ present_sec` → 위반 시 400
- 세션보다 먼저 올라온 이벤트 중 `session_uuid` 가 이 `client_uuid` 인 것은 이때 세션에 연결된다

### `GET /api/sessions/?date=2026-11-28`
`date` 생략 시 전체. 날짜는 `started_at` 의 Asia/Seoul 기준. 최신순.
```json
200 OK
[{"id": 12, "client_uuid": "6f1c2a7e-…", "started_at": "2026-11-28T09:00:00+09:00", "ended_at": "2026-11-28T09:50:00+09:00",
  "present_sec": 3000.0, "distracted_sec": 600.0, "focus_sec": 2400.0, "focus_rate": 0.8, "created_at": "…"}]
```

### `POST /api/events/` — 상태 전이 이벤트
`type`: `present_start` / `present_end` / `distracted_start` / `distracted_end`.
`session_uuid` (선택) = 진행 중인 세션의 `client_uuid`. 세션이 이미 있으면 바로, 없으면 세션 저장 시 연결된다.
```http
POST /api/events/
Authorization: Token <token>
Content-Type: application/json

{"type": "distracted_start", "at": "2026-11-28T09:20:05+09:00",
 "session_uuid": "6f1c2a7e-3b7d-4c55-9a1e-2f0d8b3c4e11"}
```
```json
201 Created
{"id": 57, "type": "distracted_start", "at": "2026-11-28T09:20:05+09:00", "session": null,
 "session_uuid": "6f1c2a7e-3b7d-4c55-9a1e-2f0d8b3c4e11", "created_at": "2026-11-28T09:20:05.410000+09:00"}
```
알 수 없는 `type` → 400 `{"type": ["\"sleep\" is not a valid choice."]}`

같은 사용자가 같은 (`session_uuid`, `type`, `at`) 를 다시 보내면 새로 만들지 않고 기존 건을 **200 OK** 로 반환 (Edge 오프라인 큐 재전송 안전, `session_uuid` 가 있을 때만)

### `GET /api/stats/daily/?date=2026-11-28` — 하루 집계
`date` 생략 시 오늘 (Asia/Seoul). 그날 시작한 내 세션의 합계. `focus_rate = focus_sec / present_sec` (착석 0 이면 0, `present_sec` = 착석 시간).
```json
200 OK
{"date": "2026-11-28", "present_sec": 5400.0, "distracted_sec": 600.0, "focus_sec": 4800.0,
 "sessions": 2, "focus_rate": 0.8889}
```

### `GET /api/stats/monthly/?month=2026-12` — 월 집계 (달력 히트맵용)
`month` 생략 시 이번 달 (Asia/Seoul). 그달 모든 날짜를 1일부터 순서대로, 세션 없는 날은 0. 날짜 기준은 일 집계와 같다 (세션 `started_at`).
```json
200 OK
{"month": "2026-12",
 "days": [{"date": "2026-12-01", "focus_sec": 0.0, "present_sec": 0.0, "distracted_sec": 0.0, "sessions": 0},
          {"date": "2026-12-02", "focus_sec": 0.0, "present_sec": 0.0, "distracted_sec": 0.0, "sessions": 0},
          {"date": "2026-12-03", "focus_sec": 4000.0, "present_sec": 4600.0, "distracted_sec": 600.0, "sessions": 2},
          "… 31일까지"],
 "total_focus_sec": 4400.0, "max_focus_sec": 4000.0, "active_days": 2}
```
형식이 `YYYY-MM` 이 아니면 400 `{"month": ["YYYY-MM 형식이어야 합니다."]}`

### `GET /api/stats/grass/?weeks=26` — 스터디 잔디 (GitHub 잔디 모양)
본인 데이터만 (토큰 필수, 없으면 401). `weeks` 생략 시 **26**, 1~53 정수.
기간 = (weeks-1)주 전 **일요일** ~ **오늘** (Asia/Seoul). `days` 는 일요일부터 하루씩 이어지므로 7개씩 끊으면 열(주) 하나, 마지막 열은 오늘까지.
날짜 기준 · 순공 계산은 월 집계와 같다 (세션 `started_at`, `focus_sec` 합).
```json
200 OK
{"weeks": 26, "start": "2026-06-07", "end": "2026-12-04",
 "days": [{"date": "2026-06-07", "focus_sec": 0.0, "level": 0},
          {"date": "2026-06-08", "focus_sec": 7800.0, "level": 3},
          "… 오늘(2026-12-04)까지 181일"],
 "total_focus_sec": 597600.0, "active_days": 90, "streak_days": 11, "max_focus_sec": 16000.0,
 "level_bounds_sec": [3600, 7200, 14400]}
```
- `level` (칸 색 4단계, 달력 히트맵과 같은 기준): 1초 미만 0 · 1시간 미만 1 · 2시간 미만 2 · 4시간 미만 3 · 그 이상 4
- `active_days` = 기간 안에서 순공 1초 이상인 날 수
- `streak_days` = 오늘까지 이어진 연속 공부 일수. **오늘 기록이 아직 없으면 어제까지** 센다 (아침에 0 으로 끊기지 않게). 기간 시작보다 길면 그 이전도 이어서 센다
- `weeks` 가 정수가 아니거나 1~53 밖이면 400 `{"weeks": "1~53 사이의 정수여야 합니다."}`
- 웹 대시보드(`/`) 맨 위 잔디 카드도 같은 계산(`stats.grass_summary`)을 서버에서 그린다

### 집계 캐시 (일 · 월 · 잔디 공통)
- 결과를 **60초** 캐시 (LocMemCache). 응답 헤더 `X-Cache: HIT` (캐시) / `MISS` (새로 계산)
- 캐시 키는 사용자별 → 다른 사용자 값이 섞이지 않음
- 세션이 생성 · 수정 · 삭제되면(API · admin 모두) **그 사용자의** 일/월/잔디 캐시만 즉시 무효화 → 방금 끝난 세션이 바로 반영
- 잔디 키에는 오늘 날짜가 들어가 자정이 지나면 새로 계산된다 (`grass:{weeks}:{오늘}`)

### curl 예시
```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api-token-auth/ -d username=admin -d password=password | python -c "import sys,json;print(json.load(sys.stdin)['token'])")
curl -s -H "Authorization: Token $TOKEN" http://127.0.0.1:8000/api/stats/daily/
```

## 측정 제어 · 실시간 상태

공통: Token(또는 웹 대시보드의 세션 로그인) 필수 → 없으면 **401**. 사용자당 1개 값이며 본인 것만 읽고 쓴다 (다른 사용자의 값은 URL 로도 접근 불가).
서버에는 상태 문자열과 누적 시간만 저장한다 (얼굴 영상 · 사진 없음).

### `GET /api/control/` · `PUT /api/control/` — 측정 시작/종료
앱 · 웹이 PUT, Edge 가 5초마다 GET. 기본값 `false` (측정 대기).
```http
PUT /api/control/
Authorization: Token <token>
Content-Type: application/json

{"enabled": true}
```
```json
200 OK
{"enabled": true, "enabled_changed_at": "2026-12-01T09:00:00.120000+09:00"}
```
`enabled` 가 없거나 불리언이 아니면 400.

### `PUT /api/status/` — Edge 상태 보고 (5초마다)
```json
{"state": "PRESENT", "measuring": true, "session_started_at": "2026-12-01T09:00:05.200+09:00",
 "present_sec": 2530.4, "distracted_sec": 120.0, "focus_sec": 2410.4}
```
- `state`: `IDLE` / `PRESENT` / `DISTRACTED` (그 외 400), `distracted_sec ≤ present_sec`
- `measuring`: Edge 가 실제로 측정 중인지 (측정 대기면 false). `state=IDLE` 이거나 `measuring=false` 면 누적값은 0 으로 저장
- 응답은 아래 GET 과 같다

### `GET /api/status/` — 실시간 상태 (앱 · 웹이 5초마다)
```json
200 OK
{"state": "PRESENT", "online": true, "last_state": "PRESENT", "measuring": true, "enabled": true,
 "reported_at": "2026-12-01T09:42:15.003+09:00", "session_started_at": "2026-12-01T09:00:05.200+09:00",
 "present_sec": 2530.4, "distracted_sec": 120.0, "focus_sec": 2410.4}
```
마지막 보고가 **15초** 넘게 없으면(또는 보고한 적이 없으면):
```json
{"state": "OFFLINE", "online": false, "last_state": "PRESENT", "measuring": false, "enabled": true,
 "reported_at": "2026-12-01T09:40:01.000+09:00", "session_started_at": null,
 "present_sec": 0.0, "distracted_sec": 0.0, "focus_sec": 0.0}
```
앱 표시: `OFFLINE` → Edge 꺼짐 · `measuring=false` → 측정 대기 · `PRESENT` → 공부 중 · `DISTRACTED` → 딴짓 · `IDLE` → 자리 비움

## 오늘의 메모 (S5, 예전 이름: 공부 기록)

공통: **Token 필수** (웹 세션 로그인으로는 불가) → 없으면 401. 본인 기록만 보이고, 다른 사용자의 기록 id 로 접근하면 404.
사용자 · 날짜당 1개. `tags` 는 앱이 사진에서 ML Kit(온디바이스)로 뽑은 라벨 (사용자가 고칠 수 있음).

| 메서드 | 경로 | 설명 |
|---|---|---|
| GET | `/api/notes/?date=2026-12-05` | 그날 기록 (0 또는 1건 배열) |
| GET | `/api/notes/?month=2026-12` | 그달 기록 (최신 날짜순) · 둘 다 없으면 전체 |
| POST | `/api/notes/` | 새 기록 (그 날짜에 이미 있으면 400) |
| GET · PATCH · PUT · DELETE | `/api/notes/{id}/` | 조회 · 수정 · 삭제 (삭제 시 사진 파일도 지움) |

JSON 또는 multipart (사진 포함). multipart 에서 `tags` 는 JSON 문자열.
```http
POST /api/notes/
Authorization: Token <token>
Content-Type: multipart/form-data; boundary=…

date=2026-12-05
content=• 알고리즘 — DP 점화식 복습 (LIS, 배낭)
tags=["Text", "Notebook", "Handwriting"]
image=<note.jpg>
```
```json
201 Created
{"id": 3, "date": "2026-12-05", "content": "• 알고리즘 — DP 점화식 복습 (LIS, 배낭)",
 "image": "http://127.0.0.1:8000/media/notes/1/c09ebe81c09441c8ac006a2f82e05ca2.jpg",
 "tags": ["Text", "Notebook", "Handwriting"],
 "created_at": "2026-12-05T21:00:00.120000+09:00", "updated_at": "2026-12-05T21:00:00.120000+09:00"}
```
- 수정: `PATCH /api/notes/3/` 에 바꿀 필드만. 새 `image` 를 보내면 교체(옛 파일 삭제), `remove_image=true` 면 사진 삭제
- 검증 (400): 같은 날짜 중복 `{"date": [...]}` · 태그는 문자열 목록, 최대 10개 · 40자 이하 (앞뒤 공백 · 빈 값 · 중복은 정리) · 사진은 이미지 파일 5MB 이하
- 사진 파일 이름은 무작위(`notes/<user id>/<uuid>.jpg`) — 원래 파일 이름 · 날짜가 URL 에 드러나지 않음

## 회원가입 · 계정
- 웹 `/signup/`: 아이디 · 비밀번호 · 전화번호(필수) → **바로 로그인된 상태로 대시보드** (관리자 승인 없음)
- 전화번호: 휴대폰 형식(`01[016789]` + 7~8자리)만, 숫자로 정규화해 저장(`01012345678`), 같은 번호로 두 번 가입 불가
- 전화번호는 본인 친구 화면(`my_phone`)에만 나오고, 다른 사용자 화면 · 어떤 API 응답 · 관리자 목록(가린 값)에도 나오지 않는다
- 앱 · Edge 로그인은 그대로 `POST /api-token-auth/`

## 친구 (S4)
공통: Token(앱) 또는 세션(웹), 본인 관계만. 응답의 `id` 는 **관계 id** — 사용자 id · 전화번호는 내보내지 않는다.

### `GET /api/friends/`
```json
{"my_phone": "010-1111-0000", "searches_left": 9,
 "friends": [{"id": 7, "display_name": "ann", "since": "2026-12-01T10:00:00+09:00"}],
 "received": [{"id": 9, "display_name": "bob", "created_at": "…"}], "sent": []}
```

### `POST /api/friends/search/` `{phone}` — 전화번호로 찾기
- 정확히 일치할 때만 (`010-1234-5678` · `01012345678` 같은 번호로 본다). 결과는 표시 이름(아이디)만
- 요청을 보낼 때 쓰는 `target` = 서명된 값 (10분 유효) — 사용자 id 를 노출하지 않으려고
- 사용자당 1시간에 10번 → 넘으면 **429** `{"detail", "code": "rate_limited"}` + `Retry-After`. 형식이 틀린 입력(400)은 횟수에 안 넣음
```json
{"found": true, "display_name": "ann", "relation": null, "target": "eyJ1Ijo…", "searches_left": 9}
{"found": false, "searches_left": 8}
```
`relation`: `null` · `self` · `friends` · `sent`(내가 보냄) · `received`(상대가 보냄 — 요청하면 바로 친구)

### 요청 · 수락 · 거절 · 삭제
| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/api/friends/requests/` `{target}` | 친구 요청 (201 `{id, status: pending\|accepted, display_name}`) |
| POST | `/api/friends/requests/{id}/accept/` | 받은 사람만 수락 (그 외 404) |
| POST | `/api/friends/requests/{id}/reject/` | 받은 사람만 거절 → 204 |
| DELETE | `/api/friends/{id}/` | 친구 삭제 · 보낸 요청 취소 (양쪽) → 204 |
| PUT | `/api/friends/phone/` `{phone}` | 내 전화번호 등록 · 변경 (예전 계정용, 다른 계정 번호면 400) |

### 초대 링크
- `POST /api/friends/invites/` → 201 `{token, url, expires_at}` — token 은 `secrets.token_urlsafe(32)`, **3일 뒤 만료 · 한 번만** 사용
- `GET /api/friends/invites/{token}/` → `{inviter, expires_at, mine}` · 만료 · 사용됨이면 **410**, 없으면 404
- `POST /api/friends/invites/{token}/accept/` → 수락한 사람과 만든 사람이 바로 친구
- 웹: `url` = `/friends/invite/{token}/` (비로그인이면 로그인 · 가입 뒤 이 화면으로 돌아옴)

## 친구 랭킹 (#21) — `GET /api/ranking/?period=day|week`
- **나 + 수락된 친구만**. 요청 중 · 친구 아닌 사람의 기록은 어떤 경로로도 나오지 않는다
- day = 오늘, week = 이번 주 월요일 ~ 오늘 (Asia/Seoul, 세션 시작 날짜 기준 — 일 집계와 같은 규칙)
- 같은 순공이면 같은 순위 (1, 1, 3). 캐시 60초 (`X-Cache`), 키에 참가자와 각자의 집계 세대 번호 → 친구 새 세션 · 친구 끊기 즉시 반영
```json
{"period": "week", "start": "2026-11-30", "end": "2026-12-01", "my_rank": 2, "total": 4,
 "entries": [{"rank": 1, "display_name": "demo_minsu", "focus_sec": 35400.0, "me": false},
             {"rank": 2, "display_name": "demo", "focus_sec": 15900.0, "me": true}]}
```

## 목표 · 뱃지 (#20)
### `GET /api/goal/` · `PUT /api/goal/` `{daily_focus_sec}`
- 목표는 오늘부터 적용 (지난 날은 그때의 목표로 판정). 10분 ~ 16시간, `null` · `0` = 목표 해제
- `rate` = 순공 ÷ 목표 (1 을 넘을 수 있음, 목표 없으면 null) — 홈 · 대시보드 원형 차트 (목표 없으면 집중도)
```json
{"date": "2026-12-01", "goal_sec": 9000, "focus_sec": 7560.0, "rate": 0.84, "achieved": false, "streak": 3}
```
### `GET /api/badges/` — 서버가 판정 (세션 저장 · 목표 변경 · 조회 때), 한 번 받으면 유지
| code | 이름 | 조건 |
|---|---|---|
| `first_session` | 첫 측정 | 세션 1개 이상 |
| `streak3` | 3일 연속 목표 달성 | 그날의 목표를 3일 연속 채움 |
| `total10h` | 누적 10시간 | 순공 합계 10시간 이상 |
```json
{"badges": [{"code": "first_session", "name": "첫 측정", "description": "…", "earned": true, "earned_at": "…"}, …], "streak": 3}
```

## 스터디 기록 ↔ 측정 구간
- 웹 작성 · 수정 화면에서 공부한 날짜(기본 오늘)를 고르면 그날 본인 세션을 **10분 이하 간격 묶음**으로 보여 주고, 묶음 단위로 여러 개 연결 (선택 항목)
- 본인 세션 · 고른 날짜의 세션만 연결 가능 (다른 사람 세션 id 는 400 폼 오류). 그날 세션이 없으면 안내만 하고 글은 저장
- `GET /records/sessions/?date=YYYY-MM-DD` (웹 세션 로그인) → 그날 묶음 `{"date", "groups": [{"key": "12,13", "label": "16:02 ~ 17:58 · 순공 1시간 52분 · 딴짓 4분", "focus_sec", "count"}]}`
- `GET /api/records/sessions/?date=YYYY-MM-DD` (**Token 필수**, 앱 작성 · 수정 화면) → 같은 묶음, 본인 세션만. `date` 없으면 오늘, 형식이 틀리면 400
```json
{"date": "2026-12-05", "groups": [{"ids": [12, 13], "start": "16:02", "end": "17:58", "focus_sec": 6720.0,
  "distracted_sec": 240.0, "count": 2, "label": "16:02 ~ 17:58 · 순공 1시간 52분 · 딴짓 4분"}]}
```
- `/api_root/Post/` POST · PATCH (앱): 아래 필드는 모두 **선택** — 보내지 않으면 예전 요청 형식 그대로 (Edge 게시 · 예전 앱)
  - `study_date` (YYYY-MM-DD) · `session_ids` (multipart 는 같은 이름 여러 번 또는 `"12,13"`, JSON 은 `[12, 13]`)
  - `session_ids` 를 보내면 연결을 그 목록으로 바꾼다 (빈 값 = 연결 해제). PATCH 에서 보내지 않으면 연결 유지
  - 본인 세션 · 공부 날짜(`study_date`, 없으면 글의 날짜 · 오늘)의 세션만 → 아니면 400 `{"session_ids": ["본인의 측정 구간만 연결할 수 있어요."]}` / `["고른 날짜의 측정 구간만 연결할 수 있어요."]`
  - 제목이 비면 400 `{"title": ["제목을 입력해 주세요."]}` · 내용은 비워도 됨 · `remove_image=true` 면 사진 지우기
- `/api_root/Post/` 응답 (예전 필드 그대로 + 아래 추가, `sessions` 로 보내는 값은 무시):
```json
{"id": 7, "...": "예전 필드 그대로", "study_date": "2026-12-01", "sessions_focus_sec": 6720.0,
 "sessions": [{"id": 12, "started_at": "2026-12-01T16:02:00+09:00", "ended_at": "2026-12-01T16:40:00+09:00", "focus_sec": 2220.0}],
 "session_groups": [{"ids": [12, 13], "start": "16:02", "end": "17:58", "focus_sec": 6720.0, "distracted_sec": 240.0, "count": 2, "label": "…"}]}
```
- 앱 기록 탭: 목록 → 상세(측정 구간 · 순공 합계 · 제목 · 내용 · 사진 · 수정 / 삭제) → 기록 쓰기 · 수정 전체 화면 (웹 작성 화면과 같은 순서)
- 목록(웹 `/records/` · 앱 기록 탭): 날짜별 묶음(공부한 날짜, 없으면 게시일) · "12월 1일 · 16:02~17:58 · 순공 1시간 52분" → 제목 → 내용 3줄, 사진은 있을 때만 작은 썸네일

## 데모 데이터
```bash
DEMO_PASSWORD=<비밀번호> python manage.py seed_demo --friend-of <내 아이디>   # 비밀번호는 환경변수 또는 실행 중 입력
python manage.py seed_demo --reset                                            # 데모 계정과 그 데이터만 삭제
```
- 계정 `demo_friend1` · `demo_friend2` (전화번호는 번호 형식이 아닌 값 → 친구 찾기에 안 나옴)
- 각자 최근 7일 세션(하루 1~4시간, 딴짓 포함, 쉬는 날 1~2일) + 스터디 기록 2~3건(그날 세션 연결). 여러 번 실행해도 중복 없음
- `--friend-of` 사용자와는 **친구 관계만** 맺고 그 사용자의 세션 · 기록 · 목표 · 통계는 만들거나 고치지 않는다

## 오류 규약
- 401 토큰 없음/무효 · 403 권한 없음 · 404 타인 리소스(존재 숨김) · 429 스로틀 · 400 검증 실패(`{"field":["msg"]}`)
