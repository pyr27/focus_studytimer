# 보고서용 코드 위치표

보고서에서 인용하는 주요 심볼의 최종 경로와 줄 번호 (`chore/submission-format` 기준, 폴더 이름 변경 후).
줄 번호는 정의 줄(`def` · `class` · `fun`)이며, 데코레이터 · `@Composable` 은 그 바로 위에 있다.

## Edge — `Edge_System/`
| 파일 | 심볼 | 줄 | 역할 |
|---|---|---|---|
| `Edge_System/detect.py` | `run` | 78 | YOLOv5 추론 루프 — 프레임마다 검출 결과를 측정 모듈에 넘김 |
| `Edge_System/changedetection.py` | `ChangeDetection` | 9 | 공통평가 02 검출 변화 감지 (침입자 사진 게시글) |
| `Edge_System/changedetection.py` | `ChangeDetection.add` | 29 | 이전 프레임과 검출 결과 비교 → 변화 시 게시글 생성 |
| `Edge_System/api_client.py` | `ApiClient.enqueue` | 147 | 오프라인 큐 적재 → 백그라운드 전송 (E4) |
| `Edge_System/api_client.py` | `ApiClient.send_session` | 253 | 세션 전송 `POST /api/sessions/` (client_uuid 중복 방지) |
| `Edge_System/api_client.py` | `ApiClient.send_event` | 257 | 상태 전이 이벤트 전송 `POST /api/events/` |
| `Edge_System/api_client.py` | `ApiClient.send_post` | 264 | 사진 게시글 업로드 (`UPLOAD_POSTS` 일 때만) |
| `Edge_System/presence.py` | `FocusTracker` | 79 | 재석 · 딴짓 상태머신 (IDLE / PRESENT / DISTRACTED) |
| `Edge_System/presence.py` | `FocusTracker.step` | 116 | 프레임 1개 판정 → 상태 전이 · 시간 누적 |
| `Edge_System/presence.py` | `MeasureGate` | 192 | 측정 시작/종료(원격 제어)에 따라 측정 켜고 끄기 |
| `Edge_System/presence.py` | `MeasureGate.step` | 203 | 측정 OFF 면 진행 중 세션을 닫고 이후 프레임 무시, ON 이면 `FocusTracker.step` |
| `Edge_System/presence.py` | `PresenceDetection` | 344 | 얼굴 식별 + 측정 + 서버 보고를 묶는 Edge 본체 |
| `Edge_System/presence.py` | `PresenceDetection.is_owner` | 438 | 이번 프레임 본인 있음: 얼굴 식별(face_persons) + 세션 중 본인 위치 유지(OwnerTrack, #15) |
| `Edge_System/presence.py` | `PresenceDetection.update` | 455 | 프레임마다 호출: 본인 · 폰 판정 → 상태머신 → 오버레이 |
| `Edge_System/presence.py` | `PresenceDetection.owner_only` | 535 | 등록 사용자만 있는 프레임이면 True → 침입자 판정에서 제외 |
| `Edge_System/params.py` | `is_phone` | 62 | 휴대폰 판정 클래스 (`cell phone` · `remote`, V6) |
| `Edge_System/remote_control.py` | `RemoteControl` | 21 | 서버 측정 제어값 조회기 |
| `Edge_System/remote_control.py` | `RemoteControl.poll_once` | 53 | 상태 보고 `PUT /api/status/` + 제어값 확인 `GET /api/control/` 1회 |
| `Edge_System/offline_queue.py` | `backoff_delay` | 48 | 지수 백오프 대기 시간 (E4) |
| `Edge_System/offline_queue.py` | `OfflineQueue` | 55 | SQLite 오프라인 큐 (재시작 후에도 유지) |
| `Edge_System/evaluate.py` | `evaluate` | 273 | 프레임 로그 vs 정답(GT) 비교 → 오차 지표 (검증) |
| `Edge_System/gt_logger.py` | `GtWriter` | 48 | 정답 라벨 기록기 (키 입력 → CSV) |
| `Edge_System/frame_logger.py` | `FrameLogger` | 42 | 검증용 프레임 로그 CSV (`LOG_FRAMES`) — 맨 뒤 owner_basis 열(face / track / none, #15) |
| `Edge_System/focus_launcher.py` | `main` | 523 | 실행기 전체 흐름: 옵션(--status · --stop · --enroll · 자동 실행) → 로그인 → 백그라운드 시작 / 검증 실험(detect.py) |
| `Edge_System/focus_launcher.py` | `load_config` | 48 | 저장된 서버 주소 · 아이디 불러오기 (`launcher_config.json`) |
| `Edge_System/focus_launcher.py` | `save_config` | 59 | 서버 주소 · 아이디만 저장 (비밀번호 · 토큰은 버림) |
| `Edge_System/focus_launcher.py` | `login_loop` | 226 | 입력 (저장값이 기본값, 비밀번호는 숨김) → 토큰 받기, 실패 시 이유 안내 후 재입력 |
| `Edge_System/focus_launcher.py` | `obtain_token` | 85 | `POST /api-token-auth/` → 토큰 · 실패 이유 한국어 |
| `Edge_System/focus_launcher.py` | `has_face` | 76 | `faces/<아이디>.yml` 로 얼굴 등록 여부 판단 |
| `Edge_System/focus_launcher.py` | `ensure_face` | 301 | 얼굴이 없으면 `enroll_face.py` 실행 |
| `Edge_System/focus_launcher.py` | `build_env` | 176 | 검증 실험 detect.py 환경변수 (BLOG_TOKEN · REMOTE_CONTROL · LOG_FRAMES), 비밀번호는 넘기지 않음 |
| `Edge_System/focus_launcher.py` | `run_child` | 199 | 자식 프로세스 실행 (detect.py · enroll_face.py), Ctrl+C 시 정리될 때까지 대기 |
| `Edge_System/start_focus.bat` | `PY` | 16 | 더블클릭 실행: 후보 가상환경의 python.exe 를 직접 실행해 import 확인 → 다음 후보 → 없으면 안내, 있으면 `focus_launcher.py` · 창 유지 |
| `Edge_System/replay_tune.py` | `replay` | 70 | 프레임 로그 → OwnerTrack · MeasureGate · FocusTracker 재생 (파라미터 조합 · OWNER_TRACK 별 상태 · 세션, #14 · #15) |
| `Edge_System/replay_tune.py` | `reproduction_rate` | 96 | 기록 당시 파라미터 재생 = 로그 state 비율 (재생기 검증, 1 · 2차 로그 6개 100%) |
| `Edge_System/replay_tune.py` | `score` | 103 | 재생 결과를 `evaluate.evaluate` 의 얼굴+폰 지표로 채점 |
| `Edge_System/replay_tune.py` | `run_grid` | 153 | 625개 조합 전체 비교 · 순위 |
| `Edge_System/replay_tune.py` | `sensitivity` | 162 | 파라미터 하나씩 바꾸기 (나머지 기본값) |
| `Edge_System/replay_tune.py` | `EXPERIMENTS` | 53 | 실험 로그 쌍 T1 · T2 · T3 전후 · T5 + 2차 T5 고개 숙임(#15 개선 전) |
| `Edge_System/focus_launcher.py` | `Resident` | 319 | 상주 루프: 대기(2초마다 제어값 확인 · 상태 보고) ↔ 측정(엔진, 모델은 미리) |
| `Edge_System/focus_launcher.py` | `Resident.step` | 371 | 제어값 1번 확인 → 대기 · 측정 · 오프라인 · 재로그인 |
| `Edge_System/focus_launcher.py` | `Resident.measure` | 401 | 얼굴 확인 → 엔진으로 같은 프로세스에서 측정(카메라만 열고 닫음) → 대기로 |
| `Edge_System/focus_launcher.py` | `authenticate` | 260 | 저장된 토큰으로 로그인, 401 이면 지우고 다시 로그인 |
| `Edge_System/focus_launcher.py` | `get_control` | 123 | `GET /api/control/` (대기 중 5초마다) |
| `Edge_System/focus_launcher.py` | `put_status` | 162 | `PUT /api/status/` 대기 중 보고 → 대시보드 · 앱 '대기 중' |
| `Edge_System/credentials.py` | `TokenStore` | 16 | 토큰 ↔ Windows 자격 증명 관리자 (keyring 없으면 사용 안 함) |
| `Edge_System/autostart.py` | `install` | 32 | PC 켤 때 창 없이 자동 실행 등록 (시작프로그램 Focus Edge.vbs) |
| `Edge_System/api_client.py` | `ApiClient.login` | 83 | 로그인 (토큰만 있으면 401 때 비밀번호 로그인 없이 전송 중지) |
| `Edge_System/edge_engine.py` | `MeasureEngine` | 103 | 측정 엔진: 모델은 미리, 측정 때 카메라만 |
| `Edge_System/edge_engine.py` | `MeasureEngine.load` | 119 | torch · YOLO 미리 불러오기 + 워밍업 (대기 중 1번) |
| `Edge_System/edge_engine.py` | `MeasureEngine.measure` | 149 | 카메라 열기 → detect.py 와 같은 프레임 처리 → 측정 꺼지면 세션 저장 · 카메라 해제 |
| `Edge_System/edge_engine.py` | `open_camera` | 91 | Windows CAP_DSHOW 로 웹캠 열기 (실패하면 기본 방식) |
| `Edge_System/edge_engine.py` | `UnknownFaceMonitor` | 26 | 본인을 30초 넘게 못 알아보면 재등록 안내(hint) |
| `Edge_System/edge_engine.py` | `StepTimer` | 70 | 단계별 시간: 감지 · 모델 · 카메라 열기 · 첫 프레임 |
| `Edge_System/background.py` | `redirect_output` | 65 | 백그라운드 출력 → logs/launcher.log (시각 붙임) |
| `Edge_System/background.py` | `stop` | 236 | --stop: 정지 파일 → 정상 종료 대기 → 강제 종료 |
| `Edge_System/background.py` | `spawn_background` | 206 | 창 없는 실행기 시작 (pythonw, 토큰은 환경변수로만) |
| `Edge_System/focus_launcher.py` | `background_main` | 634 | 백그라운드 본체: 입력 없이 로그인 · 상주 루프 · 상태 파일 |
| `Edge_System/focus_launcher.py` | `start_background` | 616 | 더블클릭: 로그인 후 백그라운드를 띄우고 창 닫기 |
| `Edge_System/focus_launcher.py` | `enroll_main` | 656 | --enroll: 측정 중이 아니면 얼굴 재등록 (기존 샘플에 추가) |
| `Edge_System/enroll_face.py` | `save_model` | 181 | 얼굴 모델 저장 — --append 면 LBPH update 로 샘플 추가 (.bak 보관) |
| `Edge_System/params.py` | `DEFAULT_FACE_THRESHOLD` | 13 | 얼굴 식별 임계값 기본 70 (11/30 실험부터 검증한 값) |
| `Edge_System/presence.py` | `OwnerTrack` | 228 | #15 본인 위치 유지 — 얼굴이 안 보여도 직전 본인 위치와 겹치는 person 박스면 재석 |
| `Edge_System/presence.py` | `OwnerTrack.update` | 250 | 얼굴 → face / 같은 자리 박스 → track / 박스 끊김 · 다른 사람 CONFIRM_FRAMES 연속 → none |
| `Edge_System/presence.py` | `PresenceDetection.face_persons` | 413 | person 박스마다 Haar 얼굴 → LBPH 판정 (본인 얼굴 / 다른 사람 얼굴) |
| `Edge_System/params.py` | `owner_track` | 46 | OWNER_TRACK 환경변수 (기본 켜짐, 0 이면 얼굴로만 — 전후 비교용) |
| `Edge_System/replay_tune.py` | `owner_track_table` | 197 | #15 전후 표: 같은 로그를 OWNER_TRACK 0 · 1 로 재생 (공부→비움 · 비움 감지) |
| `Edge_System/enroll_face.py` | `StagedCollector` | 56 | #15 자세별 얼굴 등록: 정면 → 좌 → 우 → 숙이기 → 공부 자세, 3초 카운트다운 · 0.5초 간격 · 못 찾으면 다음 단계 |
| `Edge_System/enroll_face.py` | `STAGES` | 34 | 등록 단계별 안내 문구 · 예시 설명 |
| `Edge_System/presence.py` | `shutdown` | 332 | 종료 순서 고정: 진행 중 세션 닫기 → 큐 저장 → 전송 시도 → 큐 닫기 (atexit 순서에 기대지 않음, 12/3) |
| `Edge_System/api_client.py` | `ApiClient.close` | 229 | 종료 마지막 단계: 백오프 무시하고 한 번 더 전송 → 큐 닫기 |
| `Edge_System/api_client.py` | `ApiClient._late_put` | 156 | 닫힌 뒤 들어온 항목은 새 연결로 큐 파일에만 저장 (닫힌 DB 미사용) |
| `Edge_System/focus_launcher.py` | `Resident._watch_stop` | 438 | 측정 중에도 정지 파일(--stop · --logout)을 보고 측정 루프를 끝냄 · 10분마다 측정 중 기록 |
| `Edge_System/focus_launcher.py` | `Resident.heartbeat` | 343 | 대기 · 측정 중 10분마다 한 줄 + 상태 파일 last_activity |
| `Edge_System/background.py` | `install_crash_logging` | 79 | faulthandler · 예외 훅(메인 · 스레드) · 종료 줄을 launcher.log 에 |
| `Edge_System/background.py` | `describe_stopped` | 186 | --status: 실행 중이 아닐 때 마지막 활동 · 비정상 종료 안내 |

## Service — `Service_System/`
| 파일 | 심볼 | 줄 | 역할 |
|---|---|---|---|
| `Service_System/mysite/urls.py` | `home` | 15 | 첫 화면 `/` → `study.web.landing` |
| `Service_System/mysite/urls.py` | `api-token-auth/` | 17 | 토큰 발급 (`obtain_auth_token`) |
| `Service_System/blog/urls.py` | `post_list` | 10 | 스터디 기록 목록 주소 `/records/` (예전 블로그, url name 유지) |
| `Service_System/blog/urls.py` | `blog_redirect` | 11 | 예전 주소 `/blog/` → `/records/` 이동 (검색어 유지) |
| `Service_System/blog/views.py` | `attach_record_meta` | 37 | 글마다 공부한 날짜 · 사진 여부 · 연결된 측정 구간 요약 붙이기 |
| `Service_System/blog/views.py` | `default_title` | 68 | 작성 화면 제목 기본값 '12월 1일 공부 기록' |
| `Service_System/blog/views.py` | `post_list` | 80 | 내 스터디 기록 카드 목록 · 검색 · 12개씩 페이지 (로그인 필수, 공통평가 02 게시글) |
| `Service_System/blog/views.py` | `post_new` | 106 | 기록 쓰기 (`@login_required` 105) |
| `Service_System/blog/views.py` | `post_delete` | 163 | 기록 삭제 — 본인 글만, 다른 사람 글은 404 (`@login_required` 162) |
| `Service_System/blog/views.py` | `signup` | 177 | 회원가입 (비활성 생성 → 관리자 승인, 완료 후 `/dashboard/`) |
| `Service_System/blog/views.py` | `IntruderImage` | 199 | 게시글 REST API `/api_root/Post/` (Edge · 앱 스터디 기록 탭) |
| `Service_System/study/models.py` | `StudySession` | 9 | 공부 세션 (present · distracted · focus 초, client_uuid 유일) |
| `Service_System/study/models.py` | `MeasureState` | 33 | 사용자별 측정 시작/종료 상태 · Edge 실시간 상태 |
| `Service_System/study/models.py` | `FocusEvent` | 66 | 상태 전이 이벤트 |
| `Service_System/study/models.py` | `note_image_path` | 95 | 공부 기록 사진 경로 (무작위 파일 이름) |
| `Service_System/study/models.py` | `StudyNote` | 101 | 공부 기록 (사용자 · 날짜당 1개, ML Kit 태그) |
| `Service_System/study/views.py` | `parse_date` | 26 | `?date=` 파라미터 해석 |
| `Service_System/study/views.py` | `OwnedViewSet` | 37 | 본인 데이터만 조회 · 생성하는 공통 뷰셋 |
| `Service_System/study/views.py` | `StudySessionViewSet` | 51 | `/api/sessions/` (`create` 53: client_uuid 중복 시 기존 건 반환) |
| `Service_System/study/views.py` | `FocusEventViewSet` | 85 | `/api/events/` (`create` 87: 같은 이벤트 재전송 시 기존 건 반환) |
| `Service_System/study/views.py` | `StudyNoteViewSet` | 109 | `/api/notes/` 공부 기록 CRUD (Token 필수, 본인 것만) |
| `Service_System/study/views.py` | `daily_stats` | 143 | `GET /api/stats/daily/` (데코레이터 140–142) |
| `Service_System/study/views.py` | `monthly_stats` | 153 | `GET /api/stats/monthly/` (데코레이터 150–152) |
| `Service_System/study/views.py` | `control` | 222 | `GET · PUT /api/control/` 측정 시작/종료 (데코레이터 219–221) |
| `Service_System/study/views.py` | `status_view` | 236 | `GET · PUT /api/status/` Edge 실시간 상태 (데코레이터 233–235) |
| `Service_System/study/stats.py` | `invalidate_stats` | 32 | 사용자 집계 캐시 무효화 |
| `Service_System/study/stats.py` | `cached_stats` | 36 | 집계 60초 캐시 (HIT / MISS) |
| `Service_System/study/stats.py` | `live_status` | 47 | 실시간 측정 상태 (15초 넘게 보고 없으면 OFFLINE) |
| `Service_System/study/stats.py` | `daily_focus_map` | 93 | 여러 사용자 · 날짜의 순공을 쿼리 1번으로 (스터디 기록 카드, `daily_summary` 와 같은 기준) |
| `Service_System/study/stats.py` | `monthly_summary` | 114 | 월 집계 (날짜별 순공, 빈 날 0) |
| `Service_System/study/signals.py` | `_invalidate_user_stats` | 17 | 세션 저장 · 삭제 시 캐시 무효화 (`@receiver` 15–16) |
| `Service_System/study/web.py` | `landing` | 47 | 첫 화면: 비로그인 → 서비스 소개, 로그인 → `/dashboard/` |
| `Service_System/study/web.py` | `dashboard` | 55 | 웹 대시보드 (`@login_required` 54) |
| `Service_System/study/web.py` | `control_toggle` | 92 | 대시보드 측정 시작/종료 버튼 (`@login_required` · `@require_POST` 90–91) |
| `Service_System/blog/phone.py` | `normalize_phone` | 13 | 전화번호 휴대폰 형식 검증 · 숫자만으로 정규화 (가입 · 친구 찾기 공용) |
| `Service_System/blog/views.py` | `own_post_or_404` | 74 | 스터디 기록 본인 글만 — 다른 사람 글은 관리자라도 404 |
| `Service_System/blog/views.py` | `safe_next` | 170 | 가입 뒤 돌아갈 주소 (초대 링크), 외부 주소 무시 |
| `Service_System/blog/views.py` | `IntruderImage.get_queryset` | 213 | `/api_root/Post/` 본인 글만 (Token 필수) |
| `Service_System/study/models.py` | `Friendship` | 121 | 친구 요청 → 수락 (두 사람 사이 1행) |
| `Service_System/study/models.py` | `FriendInvite` | 149 | 초대 링크 (추측 불가 token · 3일 · 1회) |
| `Service_System/study/models.py` | `PhoneSearch` | 163 | 전화번호 찾기 횟수 제한 기록 (번호 저장 안 함) |
| `Service_System/study/models.py` | `DailyGoal` | 170 | 일일 목표 (그날부터 적용 · 이력) |
| `Service_System/study/models.py` | `Badge` | 186 | 서버 판정 뱃지 |
| `Service_System/study/friends.py` | `search_by_phone` | 125 | 정확히 일치 · 표시 이름만 · 서명된 target · 1시간 10번 (429) |
| `Service_System/study/friends.py` | `request_user` | 162 | 친구 요청 (서로 요청이면 바로 친구) |
| `Service_System/study/friends.py` | `accept` | 186 | 받은 사람만 수락 |
| `Service_System/study/friends.py` | `accept_invite` | 223 | 초대 링크 수락 → 바로 친구 (만료 · 사용됨 410) |
| `Service_System/study/friends.py` | `overview` | 68 | 친구 · 받은/보낸 요청 (관계 id, 사용자 id · 번호 없음) |
| `Service_System/study/friends_api.py` | `search` | 48 | `POST /api/friends/search/` (데코레이터 45–47) |
| `Service_System/study/ranking.py` | `compute` | 32 | 나 + 수락된 친구 순공 합계 · 같은 순공 같은 순위 |
| `Service_System/study/ranking.py` | `cache_name` | 51 | 캐시 키 = 참가자 + 각자 집계 세대 (친구 새 세션 · 끊기 즉시 반영) |
| `Service_System/study/views.py` | `ranking_view` | 183 | `GET /api/ranking/` (`period` = day · week) (데코레이터 180–182) |
| `Service_System/study/goals.py` | `progress` | 53 | 목표 대비 달성률 (목표 없으면 None → 집중도) |
| `Service_System/study/goals.py` | `achieved_days` | 70 | 그날의 목표로 달성한 날짜 |
| `Service_System/study/goals.py` | `check_badges` | 110 | 뱃지 판정 (첫 측정 · 3일 연속 목표 달성 · 누적 10시간) |
| `Service_System/study/views.py` | `goal_view` | 195 | `GET · PUT /api/goal/` (데코레이터 192–194) |
| `Service_System/study/views.py` | `badges_view` | 214 | `GET /api/badges/` (데코레이터 211–213) |
| `Service_System/study/signals.py` | `_check_badges` | 22 | 세션 저장 → 뱃지 판정 (실패해도 세션 저장 계속) (데코레이터 21) |
| `Service_System/study/web.py` | `friends_page` | 104 | 웹 친구 화면 (찾기 · 요청 · 초대 링크 · 내 번호) (데코레이터 103) |
| `Service_System/study/web.py` | `friend_invite` | 152 | 초대 링크 화면 (수락하면 친구) (데코레이터 151) |
| `Service_System/study/web.py` | `ranking_page` | 178 | 웹 친구 랭킹 (오늘 / 이번 주) (데코레이터 177) |
| `Service_System/study/web.py` | `goal_update` | 193 | 대시보드 일일 목표 설정 (데코레이터 191–192) |
| `Service_System/study/management/commands/seed_demo.py` | `Command` | 45 | `manage.py seed_demo` 데모 친구 2명 · 7일 세션 · 기록, `--friend-of` |
| `Service_System/blog/records.py` | `group_sessions` | 26 | 측정 세션 → 10분 이하 간격 묶음 (작성 화면 · 상세 · 목록) |
| `Service_System/blog/records.py` | `summary` | 55 | 연결된 구간 요약 (시작 ~ 끝 · 순공 합계 · 묶음) |
| `Service_System/blog/forms.py` | `PostForm` | 34 | 스터디 기록 폼: 날짜 · 측정 구간(본인 · 같은 날짜만) · 제목 · 내용 · 사진 |
| `Service_System/blog/forms.py` | `SessionIdsField` | 17 | 선택한 묶음들 → 세션 id 집합 |
| `Service_System/blog/views.py` | `editor_context` | 48 | 작성 · 수정 화면: 고른 날짜의 묶음 · 선택 상태 · 합계 |
| `Service_System/blog/views.py` | `record_sessions` | 136 | `/records/sessions/?date=` 그날 본인 묶음 (JSON) (데코레이터 135) |
| `Service_System/blog/serializers.py` | `LinkedSessionSerializer` | 12 | `/api_root/Post/` 의 연결된 세션 요약 (읽기 전용) |
| `Service_System/blog/serializers.py` | `PostSerializer.validate` | 86 | 앱 작성 · 수정: `session_ids` 본인 세션 · 같은 날짜만 (아니면 400) |
| `Service_System/blog/serializers.py` | `SessionIdsField` | 21 | `session_ids` 목록 · '12,13' · 빈 값(해제) 읽기 |
| `Service_System/blog/views.py` | `api_record_sessions` | 149 | `GET /api/records/sessions/?date=` 앱용 그날 본인 묶음 (Token) |
| `Service_System/study/stats.py` | `grass_level` | 151 | 잔디 칸 색 단계 0~4 (1초 미만 · 1h · 2h · 4h, 달력과 같은 기준) |
| `Service_System/study/stats.py` | `grass_start` | 161 | 잔디 시작일 = (weeks-1)주 전 일요일 |
| `Service_System/study/stats.py` | `current_streak` | 175 | 오늘까지 연속 공부 일수 (오늘 기록 없으면 어제까지, 기간 앞으로도 이어 셈) |
| `Service_System/study/stats.py` | `grass_summary` | 191 | 스터디 잔디 집계: 날짜별 순공 · 총 순공 · 공부한 날 · 연속 공부 |
| `Service_System/study/stats.py` | `parse_weeks` | 221 | `weeks` 파라미터 검증 (기본 26, 1~53) |
| `Service_System/study/views.py` | `grass_stats` | 167 | `GET /api/stats/grass/` 60초 캐시 · 키에 오늘 날짜 (데코레이터 164–166) |
| `Service_System/study/web.py` | `grass_view` | 29 | 대시보드 잔디 카드: 주 단위 열 · 월 표시 · 칸 설명 |
| `Service_System/study/web.py` | `ko_duration` | 20 | "2시간 10분" 형식 (잔디 칸 설명) |

## Client — `Client_System/app/src/main/java/com/example/mw_project/`
| 파일 | 심볼 | 줄 | 역할 |
|---|---|---|---|
| `MainActivity.kt` | `MainShell` | 113 | 로그인 후 화면 틀 (상단 헤더 + 탭 전환) |
| `MainActivity.kt` | `BottomTabs` | 186 | 하단 탭 (홈 · 달력 · 기록) |
| `records/RecordScreens.kt` | `RecordsTab` | 139 | 스터디 기록 탭: 목록 → 상세 → 작성 · 수정 (예전 포토블로그 다이얼로그를 대체) |
| `records/RecordScreens.kt` | `RecordEditorScreen` | 369 | 기록 쓰기 · 수정 전체 화면: 날짜 → 그날 측정 구간(여러 개) → 제목 → 내용 → 사진 · ML Kit 태그 |
| `records/RecordScreens.kt` | `RecordDetailScreen` | 280 | 기록 상세: 측정 구간 · 순공 합계 · 제목 · 내용 · 사진 · 수정 / 삭제(확인) |
| `records/RecordEditorLogic.kt` | `RecordEditorLogic` | 9 | 기본 제목 · 고른 순공 합계 · 미리 고르기 · 10분 묶음 (단위 테스트 RecordEditorTest) |
| `data/RecordApi.kt` | `saveRecord` | 36 | `/api_root/Post/` 작성(POST) · 수정(PATCH) multipart: `study_date` · `session_ids` · `remove_image` |
| `data/RecordApi.kt` | `daySessionGroups` | 20 | `GET /api/records/sessions/?date=` 그날 측정 구간 묶음 |
| `auth/LoginScreen.kt` | `LoginScreen` | 59 | 로그인 → 토큰 저장 |
| `home/HomeScreen.kt` | `HomeState` | 104 | 홈 데이터 상태 (오늘 집계 · 실시간 상태) |
| `home/HomeScreen.kt` | `MeasureCard` | 290 | 측정 시작/종료 카드 |
| `home/HomeScreen.kt` | `FocusTimeCard` | 339 | 오늘 순공시간 · 집중도 카드 |
| `calendar/CalendarScreen.kt` | `CalendarScreen` | 184 | 달력 히트맵 · 날짜별 세션 (C3) |
| `calendar/CalendarLogic.kt` | `CalendarLogic.heatLevel` | 52 | 순공시간 → 색 단계 0~4 |
| `note/NoteViews.kt` | `NoteCard` | 103 | 달력 날짜 카드의 오늘의 메모 (C5) |
| `note/NoteViews.kt` | `NoteEditorDialog` | 139 | 오늘의 메모 작성 · 수정 화면 (C5) |
| `ml/ImageLabels.kt` | `labelImage` | 31 | ML Kit 이미지 라벨링 (기기 안에서) |
| `data/FocusApi.kt` | `sendJson` | 119 | 서버 안내 문구(detail)를 그대로 돌려주는 JSON 요청 |
| `data/Friends.kt` | `searchPhone` | 60 | `POST /api/friends/search/` |
| `friends/FriendsScreen.kt` | `FriendsScreen` | 99 | 친구 탭 (찾기 · 요청 · 받은 요청 · 친구 목록 · 초대 링크 · 내 번호) |
| `friends/RankingScreen.kt` | `RankingScreen` | 76 | 랭킹 탭 (오늘 / 이번 주, 나 + 친구) |
| `home/HomeScreen.kt` | `GoalRing` | 408 | 목표 대비 달성률 링 (100% 넘으면 실제 값) |
| `home/HomeScreen.kt` | `GoalDialog` | 429 | 일일 목표 선택 (10분 단위) |
| `home/HomeScreen.kt` | `BadgesCard` | 457 | 뱃지 카드 |
| `data/Records.kt` | `parsePosts` | 40 | `/api_root/Post/` 파싱 (study_date · sessions · session_groups, 예전 응답도) |
| `data/Records.kt` | `whenLine` | 78 | 목록 첫 줄 '12월 1일 · 16:02~17:58 · 순공 …' |
| `records/RecordScreens.kt` | `RecordRow` | 222 | 기록 목록 한 줄 (측정 시간 → 제목 → 내용, 사진은 작은 썸네일) |
| `data/Models.kt` | `parseGrassStats` | 176 | `/api/stats/grass/` 응답 파싱 (요약 값 없으면 days 로 계산) |
| `calendar/GrassLogic.kt` | `GrassLogic` | 10 | 잔디 열(주) 나누기 · 월 표시 · 칸 설명 · 요약 문구 (단위 테스트 GrassTest) |
| `calendar/GrassCard.kt` | `GrassCard` | 54 | 달력 탭 맨 위 스터디 잔디 (가로 스크롤, 처음엔 최근 주) |
| `calendar/CalendarScreen.kt` | `CalendarState.jumpTo` | 109 | 잔디 칸 누름 → 그 날짜의 달로 이동 · 선택 |

확인 방법 (예): `git grep -n "def step" -- Edge_System/presence.py`
