# Focus — 아키텍처

```
┌──────────────── EDGE (PC, Python) ────────────────┐   HTTPS/Token   ┌────────── SERVICE (Pythonanywhere) ──────────┐
│ webcam → YOLOv5 (person, cell phone, book, laptop)│ ─────────────▶ │ Django REST Framework                          │
│        → LBPH 얼굴 식별 (등록 사용자 / unknown)    │  POST events   │  TokenAuth · IsOwner · throttling              │
│        → 상태머신 IDLE/PRESENT/DISTRACTED/PAUSED  │  POST sessions │  models: StudySession FocusEvent StudyNote     │
│        → SQLite 오프라인 큐 → 재전송              │  POST posts    │          Goal Badge Friendship Post            │
│   (영상·얼굴 데이터는 PC 밖으로 나가지 않음)       │                │  services: 집계(일/주/월, cache 60s) · 뱃지 엔진│
└───────────────────────────────────────────────────┘                │  web: 스터디 기록 · 달력 · 랭킹 대시보드      │
                                                                     └──────────────┬───────────────────────────────┘
                                                                                    │ HTTPS/REST (+FCM, 선택)
                                                                     ┌──────────────▼───────────────────────────────┐
                                                                     │ ANDROID (Kotlin · Compose · OkHttp)           │
                                                                     │  로그인(Token) · 홈 · 달력 · 랭킹 · 기록(ML Kit)│
                                                                     └──────────────────────────────────────────────┘
```

## 측정 시작 · 종료 흐름
```
앱/웹 [측정 시작] ── PUT /api/control/ {enabled:true} ──▶ 서버 MeasureState.enabled
Edge  (5초마다)  ── GET /api/control/ ◀──────────────────┘   → enabled 면 얼굴 식별 · 상태 판정 시작
Edge  (5초마다)  ── PUT /api/status/ {state, present_sec…} ─▶ 서버 MeasureState (reported_at)
앱/웹 (5초마다)  ── GET /api/status/ ◀── 공부 중 / 딴짓 / 자리 비움 / 측정 대기 / Edge 꺼짐(15초 무보고)
앱/웹 [측정 종료] ── PUT /api/control/ {enabled:false} → Edge 가 진행 중 세션을 닫아 POST /api/sessions/ → 앱 통계 갱신
```
- 측정 대기 중 Edge 는 얼굴 식별을 하지 않고(카메라 프레임은 YOLO 만), 화면에 "측정 대기 중" 표시. 시간 누적 없음
- 서버 연결 실패 시 Edge 는 마지막으로 받은 제어값 유지 (처음부터 못 받으면 측정 대기). `REMOTE_CONTROL=0` 이면 항상 측정
- 미리보기 창은 마우스로 크기 조절(`PREVIEW_WIDTH` 시작 너비, `SHOW_PREVIEW=0` 창 없음). 표시용일 뿐 분석 프레임 해상도와 측정 결과에는 영향 없음

## 모듈 경계
| 계층 | 모듈 | 책임 | 02에서 가져옴 |
|---|---|---|---|
| edge | `detect.py` | YOLO 루프, 모듈 호출 | ✔ (수정 5+3곳) |
| edge | `presence.py` | 얼굴 식별 + 재석/비움/딴짓 상태. 세션 중에는 얼굴이 안 보여도 같은 자리의 person 박스로 본인 유지(OwnerTrack, #15) | ✔ |
| edge | `params.py` | 폰 판정 기본값 (PHONE_CLASSES · PHONE_SEC · PHONE_END_SEC), 변경 기록은 `docs/tuning.md` | |
| edge | `distraction.py` | cell phone 기반 딴짓 판정 (신규) | |
| edge | `offline_queue.py` | 세션 · 이벤트 SQLite 오프라인 큐 (`Edge_System/queue.sqlite3`), 지수 백오프 재전송 (E4, 신규) | |
| edge | `focus_launcher.py` · `start_focus.bat` | 상주 실행기: 저장된 토큰으로 로그인 → 창 없는 백그라운드(pythonw) → 대기(2초마다 `/api/control/` 확인 + `/api/status/` 보고, 카메라 닫힘) ↔ 측정(같은 프로세스에서 카메라만 열고 닫음). `--status` · `--stop` · `--enroll` · `--foreground`. `--always-measure` · `--log-frames` 는 예전처럼 detect.py 로 바로 측정 | |
| edge | `edge_engine.py` | 측정 엔진: torch · YOLO 를 대기 중에 미리 불러 두고, 측정 때 카메라(CAP_DSHOW)만 열어 detect.py 와 같은 처리(letterbox → 모델 → NMS → PresenceDetection · ChangeDetection). 단계별 시간 로그, 본인 얼굴을 30초 넘게 못 알아보면 재등록 안내(hint) | |
| edge | `background.py` · `credentials.py` · `autostart.py` | 백그라운드 실행 (logs/launcher.log · 상태 파일 · 정지 파일 · 강제 종료) · 로그인 기억(토큰 → Windows 자격 증명 관리자) · PC 켤 때 창 없이 자동 실행(시작프로그램 `Focus Edge.vbs`) | |
| edge | `replay_tune.py` | 프레임 로그를 FocusTracker 에 다시 넣어 파라미터 조합별 순공 오차 · 일치율 · 지연 비교 (#14, 결과는 `docs/tuning.md`, 신규) | |
| edge | `api_client.py` | 서버 REST 클라이언트 (로그인 · 백그라운드 전송 · 큐 연결) | |
| edge | `remote_control.py` | 측정 시작/종료 제어값 폴링 · 5초 상태 보고 (신규) | |
| edge | `changedetection.py` | 미등록 인원 침입 게시 | ✔ |
| server | `blog/` | Post — 웹 '스터디 기록' (`/records/` 카드 목록, 그날 순공 표시), 회원가입 · 인증 (기존 블로그를 이름 · 화면만 변경, 모델 · API 그대로) | ✔ |
| server | `study/` | Session/Event/Note/Goal/Badge/Friendship, 집계·랭킹 API (신규 앱) | |
| server | `study/friends.py` · `friends_api.py` | 친구 (S4): 전화번호 찾기(정확히 일치 · 표시 이름만 · 1시간 10번) · 요청/수락/거절/삭제 · 초대 링크(3일 · 1회), 웹 `/friends/` | |
| server | `study/ranking.py` | 친구 랭킹 (#21): 나 + 수락된 친구, 오늘 / 이번 주, 캐시 키에 참가자 · 집계 세대 | |
| server | `study/goals.py` | 일일 목표 · 달성률 · 뱃지 판정 (#20), 세션 저장 신호에서 판정 | |
| server | `blog/records.py` | 스터디 기록 ↔ 측정 구간: 10분 이하 간격 묶음 · 구간 문구 · 요약 (작성 화면 · 목록 · 상세 · API 공용) | |
| server | `study/management/commands/seed_demo.py` | 데모 친구 2명 · 7일 세션 · 기록, `--friend-of` (그 사용자 데이터는 건드리지 않음) | |
| android | `friends/` | 랭킹 탭 (오늘 / 이번 주) · 친구 탭 (찾기 · 요청 · 초대 링크 복사/보내기 · 내 번호) | |
| android | `MainActivity.kt` → 패키지 분리 | `auth/ home/ calendar/ ranking/ note/` (신규) | ML Kit 부분 ✔ |
| android | `note/` · `ml/` | 오늘의 메모 작성 · 수정 (C5): 달력에서 날짜 → 메모 카드 → 편집 화면, 사진 첨부 시 `ml/ImageLabels.kt`(기록 탭과 공용 ML Kit 라벨링, 기기 안에서 분석) → 상위 라벨 5개를 태그로, `/api/notes/` multipart 업로드 (긴 변 1600px JPEG 로 줄여서) | ML Kit 부분 ✔ |
| android | `calendar/` | 달력 히트맵 (C3): `GET /api/stats/monthly/` 로 월 달력, 순공부시간 4단계 색(1h 미만 · 1–2h · 2–4h · 4h 이상, 목업 그린 톤), 날짜 → `GET /api/sessions/?date=` 세션 목록, ‹ › 이전 · 다음 달 | |

## 데이터 모델 (Service_System/study)
```
StudySession(user, started_at, ended_at, present_sec, distracted_sec, focus_sec, source='edge', client_uuid unique)
FocusEvent(user, session?, type[present_start|present_end|distracted_start|distracted_end|pause|resume], at, snapshot?)
StudyNote(user, date, content, image?, tags[])   # (user, date) 유일, tags = ML Kit 라벨 (S5)
DailyGoal(user, date, goal_sec)            # 그날부터 적용 (이력), 0 = 목표 없음 (#20)
Badge(user, code, earned_at)               # first_session · streak3 · total10h, (user, code) 유일 (#20)
Friendship(requester, recipient, status[pending|accepted], via_invite, accepted_at)   # 두 사람 사이 1행 (S4)
FriendInvite(token unique, inviter, expires_at, used_by?, used_at?)                    # 3일 · 1회 (S4)
PhoneSearch(user, at)                      # 전화번호 찾기 횟수 제한용 (번호는 저장 안 함)
blog.Profile(user, phone unique)           # 숫자만, 본인 외 비노출
blog.Post(+ study_date?, sessions[] → StudySession)   # 스터디 기록 ↔ 측정 구간 (선택, 본인 · 같은 날짜 세션만)
```
`client_uuid` 로 오프라인 큐 재전송 시 중복 생성 방지 (멱등 POST).

## 비기능
- 보안: 모든 쓰기 API Token 필수, 소유자 외 404, 이미지 업로드 크기/형식 검증.
  스터디 기록(`/records/` · `/api_root/Post/`)은 로그인 · Token 필수, 본인 글만 (다른 사람 글은 관리자라도 404).
  회원가입은 승인 없이 바로 사용, 전화번호는 본인 외 비노출 (친구 찾기는 정확히 일치 · 표시 이름만 · 1시간 10번).
  랭킹 · 친구 응답에는 사용자 id · 전화번호가 없고 표시 이름(아이디)만
- 성능 (S2): 일/월 집계 API LocMemCache 60s (`X-Cache: HIT|MISS`), 사용자별 세대 번호 키 → 세션 저장 · 삭제 시그널(`study/signals.py`)이 그 사용자 캐시만 무효화. 친구 랭킹도 같은 캐시 (키 = 참가자 + 각자 세대 → 친구 새 세션 · 친구 끊기 즉시 반영)
- 상주 실행기: 대기 중에는 카메라를 열지 않고, 모델은 프로세스 안에 계속 둔다 (토글 → 첫 프레임: 예전 10.6~32.6초 → 지금 1.9~4.2초, 이 PC 웹캠 실측).
  측정을 끄면 MeasureGate 가 세션을 닫아 ApiClient 큐로 보내고 카메라만 놓는다 (프로세스는 그대로 대기). `--stop` 은 정지 파일 → 진행 중 세션 저장 →
  (측정 중에도 정지 파일을 0.5초마다 확인. 종료 순서는 `presence.shutdown` 과 같이 세션 닫기 → 큐 저장 → 전송 시도 → 큐 닫기로 고정, atexit 에 기대지 않음) →
  종료, 20초 안에 안 끝나면 강제 종료 (미전송분은 오프라인 큐 파일에 남음). 토큰은 OS 자격 증명 저장소와 실행기 프로세스 메모리 · 환경변수에만
- 오프라인 (E4): Edge 는 세션 · 이벤트를 먼저 `Edge_System/queue.sqlite3` 에 저장하고 보낸 뒤 지운다.
  서버 불통 · 5xx 면 남겨 두고 2 → 4 → 8 … 최대 300초 간격으로 재전송, 프로그램을 다시 켜도 남은 것부터 전송.
  중복 방지: 큐는 같은 세션(`client_uuid`)을 한 번만 저장, 서버는 같은 `client_uuid` 세션 · 같은 (`session_uuid`, `type`, `at`) 이벤트를 기존 건(200)으로 반환.
  서버가 내용을 거부(4xx, 401 · 408 · 429 제외)하면 다시 보내도 안 되므로 경고 후 큐에서 뺀다. 큐에는 시간 · 상태 값만 저장 (사진 없음)
- 프라이버시: 얼굴 영상은 Edge(PC) 안에서만 처리하고 서버에는 시간·상태만 전송 (세션·이벤트·5초 상태 보고 = 상태 문자열 + 누적 초). 얼굴 사진·영상은 전송하지 않음 (사진 게시글은 기본 꺼짐 · `UPLOAD_POSTS=1` 일 때만 320×240 썸네일). 측정 OFF 면 얼굴 식별도 하지 않음. 오늘의 메모 · 스터디 기록 사진은 사용자가 직접 첨부하고 저장할 때만 서버로 올라가며, ML Kit 라벨링은 기기 안에서 한다
