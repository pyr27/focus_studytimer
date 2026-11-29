# Focus — API 명세 (초안)

Base: `https://pyr.pythonanywhere.com` · 인증: `Authorization: Token <token>` (쓰기 전부 필수)

| Method | Path | 설명 | 권한 |
|---|---|---|---|
| POST | `/api-token-auth/` | username/password → token | - |
| GET/POST | `/api_root/Post/` | 이벤트 이미지 블로그 (기존) | 읽기 공개 / 쓰기 Token |
| POST | `/api/sessions/` | 세션 생성 `{client_uuid, started_at, ended_at, present_sec, distracted_sec}` (멱등) ✅ | owner |
| GET | `/api/sessions/?date=YYYY-MM-DD` · `/api/sessions/{id}/` | 내 세션 목록 / 1건 ✅ | owner |
| POST | `/api/events/` | 상태 전이 이벤트 `{type, at, session_uuid?}` ✅ | owner |
| GET | `/api/events/?date=YYYY-MM-DD` · `/api/events/{id}/` | 내 이벤트 목록 / 1건 ✅ | owner |
| GET | `/api/stats/daily/?date=` | 하루 집계 `{present_sec, distracted_sec, focus_sec, sessions, focus_rate}` ✅ | owner |
| GET | `/api/stats/weekly/?week=` | 요일별 집계 + 시간대 히스토그램 | owner |
| GET | `/api/stats/monthly/?month=` | 날짜별 focus_sec (달력 히트맵용) + 뱃지 | owner |
| GET/PUT | `/api/goals/` | 일/주/월 목표 | owner |
| GET | `/api/badges/` | 획득 뱃지, 현재 스트릭 | owner |
| GET/POST/PUT | `/api/notes/?date=` | 날짜별 공부 기록 (content, image, tags) | owner |
| GET/POST | `/api/friends/` | 친구 목록 / 요청 `{username}` | owner |
| POST | `/api/friends/{id}/accept/` | 수락 | 대상자 |
| GET | `/api/ranking/?period=day\|week&scope=friends\|all` | 순공시간 랭킹 + `studying_now` 플래그 (cache 60s, 30/min) | 로그인 |
| GET | `/api/me/` | 프로필, 현재 상태(PRESENT/...) | owner |

✅ = 구현됨 (S1). 나머지는 초안.

## 세션 · 이벤트 · 하루 집계 (S1)

공통: `Authorization: Token <token>` 필수 (없거나 무효면 **401**). `user` 는 요청 사용자로 자동 지정되며 본문으로 받지 않는다.
타인의 세션·이벤트는 목록에 나오지 않고 `/{id}/` 조회는 **404**. 시각은 ISO 8601 (시간대 포함 권장, 없으면 Asia/Seoul).

### `POST /api/sessions/` — 세션 저장 (멱등)
Edge 가 세션 종료 시 1회 전송. `focus_sec` 는 서버가 `present_sec - distracted_sec` 로 계산한다 (본문 값 무시).
```http
POST /api/sessions/
Authorization: Token 9944b09199c62bcf9418ad846dd0e4bbdfc6ee4b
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
Authorization: Token 9944b09199c62bcf9418ad846dd0e4bbdfc6ee4b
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

### `GET /api/stats/daily/?date=2026-11-28` — 하루 집계
`date` 생략 시 오늘 (Asia/Seoul). 그날 시작한 내 세션의 합계. `focus_rate = focus_sec / present_sec` (재석 0 이면 0).
```json
200 OK
{"date": "2026-11-28", "present_sec": 5400.0, "distracted_sec": 600.0, "focus_sec": 4800.0,
 "sessions": 2, "focus_rate": 0.8889}
```

### curl 예시
```bash
TOKEN=$(curl -s -X POST http://127.0.0.1:8000/api-token-auth/ -d username=admin -d password=password | python -c "import sys,json;print(json.load(sys.stdin)['token'])")
curl -s -H "Authorization: Token $TOKEN" http://127.0.0.1:8000/api/stats/daily/
```

## 응답 예시 (목표) — `/api/stats/daily/` + 목표 (S3 이후)
```json
{"date":"2026-12-05","present_sec":14520,"distracted_sec":720,"focus_sec":13800,"sessions":4,"focus_rate":0.95,"goal_sec":14400,"goal_met":false}
```

## 오류 규약
- 401 토큰 없음/무효 · 403 권한 없음 · 404 타인 리소스(존재 숨김) · 429 스로틀 · 400 검증 실패(`{"field":["msg"]}`)
