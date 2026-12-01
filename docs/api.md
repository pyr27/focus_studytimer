# Focus — API 명세 (초안)

Base: `https://pyr.pythonanywhere.com` · 인증: `Authorization: Token <token>` (쓰기 전부 필수)

| Method | Path | 설명 | 권한 |
|---|---|---|---|
| POST | `/api-token-auth/` | username/password → token | - |
| GET/POST/PUT/PATCH/DELETE | `/api_root/Post/` | 게시글 = 웹 '스터디 기록' · 앱 '기록' 탭 · Edge `UPLOAD_POSTS` 게시 (응답 형식 예전 그대로) | **Token 필수**, 본인 글만 조회 · 수정 · 삭제 (다른 사람 글은 404), 작성자 = Token 사용자 (본문의 `author` 는 무시) |
| POST | `/api/sessions/` | 세션 생성 `{client_uuid, started_at, ended_at, present_sec, distracted_sec}` (멱등) ✅ | owner |
| GET | `/api/sessions/?date=YYYY-MM-DD` · `/api/sessions/{id}/` | 내 세션 목록 / 1건 ✅ | owner |
| POST | `/api/events/` | 상태 전이 이벤트 `{type, at, session_uuid?}` ✅ | owner |
| GET | `/api/events/?date=YYYY-MM-DD` · `/api/events/{id}/` | 내 이벤트 목록 / 1건 ✅ | owner |
| GET | `/api/stats/daily/?date=` | 하루 집계 `{present_sec, distracted_sec, focus_sec, sessions, focus_rate}` ✅ | owner |
| GET/PUT | `/api/control/` | 측정 시작/종료 `{enabled}` ✅ | owner |
| GET/PUT | `/api/status/` | Edge 실시간 상태 보고(PUT, 5초) · 조회(GET, 15초 무보고 → OFFLINE) ✅ | owner |
| GET | `/api/stats/weekly/?week=` | 요일별 집계 + 시간대 히스토그램 | owner |
| GET | `/api/stats/monthly/?month=` | 날짜별 focus_sec (달력 히트맵용) + 뱃지 | owner |
| GET/PUT | `/api/goals/` | 일/주/월 목표 | owner |
| GET | `/api/badges/` | 획득 뱃지, 현재 스트릭 | owner |
| GET/POST/PUT | `/api/notes/?date=` | 날짜별 공부 기록 (content, image, tags) | owner |
| GET/POST | `/api/friends/` | 친구 목록 / 요청 `{username}` | owner |
| POST | `/api/friends/{id}/accept/` | 수락 | 대상자 |
| GET | `/api/ranking/?period=day\|week&scope=friends\|all` | 순공시간 랭킹 + `studying_now` 플래그 (cache 60s, 30/min) | 로그인 |
| GET | `/api/me/` | 프로필, 현재 상태(PRESENT/...) | owner |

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

### 집계 캐시 (일 · 월 공통)
- 결과를 **60초** 캐시 (LocMemCache). 응답 헤더 `X-Cache: HIT` (캐시) / `MISS` (새로 계산)
- 캐시 키는 사용자별 → 다른 사용자 값이 섞이지 않음
- 세션이 생성 · 수정 · 삭제되면(API · admin 모두) **그 사용자의** 일/월 캐시만 즉시 무효화 → 방금 끝난 세션이 바로 반영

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

## 응답 예시 (목표) — `/api/stats/daily/` + 목표 (S3 이후)
```json
{"date":"2026-12-05","present_sec":14520,"distracted_sec":720,"focus_sec":13800,"sessions":4,"focus_rate":0.95,"goal_sec":14400,"goal_met":false}
```

## 오류 규약
- 401 토큰 없음/무효 · 403 권한 없음 · 404 타인 리소스(존재 숨김) · 429 스로틀 · 400 검증 실패(`{"field":["msg"]}`)
