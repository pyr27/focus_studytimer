# 보고서용 코드 위치표

보고서에서 인용하는 주요 심볼의 최종 경로와 줄 번호 (`chore/submission-format` 기준, 폴더 이름 변경 후).
줄 번호는 정의 줄(`def` · `class` · `fun`)이며, 데코레이터 · `@Composable` 은 그 바로 위에 있다.

## Edge — `Edge_System/`
| 파일 | 심볼 | 줄 | 역할 |
|---|---|---|---|
| `Edge_System/detect.py` | `run` | 77 | YOLOv5 추론 루프 — 프레임마다 검출 결과를 측정 모듈에 넘김 |
| `Edge_System/changedetection.py` | `ChangeDetection` | 9 | 공통평가 02 검출 변화 감지 (침입자 사진 게시글) |
| `Edge_System/changedetection.py` | `ChangeDetection.add` | 29 | 이전 프레임과 검출 결과 비교 → 변화 시 게시글 생성 |
| `Edge_System/api_client.py` | `ApiClient.enqueue` | 134 | 오프라인 큐 적재 → 백그라운드 전송 (E4) |
| `Edge_System/api_client.py` | `ApiClient.send_session` | 222 | 세션 전송 `POST /api/sessions/` (client_uuid 중복 방지) |
| `Edge_System/api_client.py` | `ApiClient.send_event` | 226 | 상태 전이 이벤트 전송 `POST /api/events/` |
| `Edge_System/api_client.py` | `ApiClient.send_post` | 233 | 사진 게시글 업로드 (`UPLOAD_POSTS` 일 때만) |
| `Edge_System/presence.py` | `FocusTracker` | 78 | 재석 · 딴짓 상태머신 (IDLE / PRESENT / DISTRACTED) |
| `Edge_System/presence.py` | `FocusTracker.step` | 115 | 프레임 1개 판정 → 상태 전이 · 시간 누적 |
| `Edge_System/presence.py` | `MeasureGate` | 191 | 측정 시작/종료(원격 제어)에 따라 측정 켜고 끄기 |
| `Edge_System/presence.py` | `MeasureGate.step` | 202 | 측정 OFF 면 진행 중 세션을 닫고 이후 프레임 무시, ON 이면 `FocusTracker.step` |
| `Edge_System/presence.py` | `PresenceDetection` | 267 | 얼굴 식별 + 측정 + 서버 보고를 묶는 Edge 본체 |
| `Edge_System/presence.py` | `PresenceDetection.is_owner` | 329 | YOLO person 영역 → Haar 얼굴 → LBPH 로 등록 사용자 판정 |
| `Edge_System/presence.py` | `PresenceDetection.update` | 356 | 프레임마다 호출: 본인 · 폰 판정 → 상태머신 → 오버레이 |
| `Edge_System/presence.py` | `PresenceDetection.owner_only` | 432 | 등록 사용자만 있는 프레임이면 True → 침입자 판정에서 제외 |
| `Edge_System/params.py` | `is_phone` | 40 | 휴대폰 판정 클래스 (`cell phone` · `remote`, V6) |
| `Edge_System/remote_control.py` | `RemoteControl` | 21 | 서버 측정 제어값 조회기 |
| `Edge_System/remote_control.py` | `RemoteControl.poll_once` | 48 | 상태 보고 `PUT /api/status/` + 제어값 확인 `GET /api/control/` 1회 |
| `Edge_System/offline_queue.py` | `backoff_delay` | 48 | 지수 백오프 대기 시간 (E4) |
| `Edge_System/offline_queue.py` | `OfflineQueue` | 55 | SQLite 오프라인 큐 (재시작 후에도 유지) |
| `Edge_System/evaluate.py` | `evaluate` | 269 | 프레임 로그 vs 정답(GT) 비교 → 오차 지표 (검증) |
| `Edge_System/gt_logger.py` | `GtWriter` | 48 | 정답 라벨 기록기 (키 입력 → CSV) |
| `Edge_System/frame_logger.py` | `FrameLogger` | 40 | 검증용 프레임 로그 CSV (`LOG_FRAMES`) |
| `Edge_System/focus_launcher.py` | `main` | 184 | 실행기 전체 흐름: 로그인 → 설정 저장 → 얼굴 확인 → `detect.py` 실행, `--always-measure` · `--log-frames` |
| `Edge_System/focus_launcher.py` | `load_config` | 35 | 저장된 서버 주소 · 아이디 불러오기 (`launcher_config.json`) |
| `Edge_System/focus_launcher.py` | `save_config` | 46 | 서버 주소 · 아이디만 저장 (비밀번호 · 토큰은 버림) |
| `Edge_System/focus_launcher.py` | `login_loop` | 148 | 입력 (저장값이 기본값, 비밀번호는 숨김) → 로그인 실패 시 이유 안내 후 재입력 |
| `Edge_System/focus_launcher.py` | `check_login` | 72 | `POST /api-token-auth/` 로그인 확인 → 실패 이유 한국어 |
| `Edge_System/focus_launcher.py` | `has_face` | 63 | `faces/<아이디>.yml` 로 얼굴 등록 여부 판단 |
| `Edge_System/focus_launcher.py` | `ensure_face` | 169 | 얼굴이 없으면 `enroll_face.py` 실행 |
| `Edge_System/focus_launcher.py` | `build_env` | 102 | `detect.py` 환경변수 (BLOG_* · REMOTE_CONTROL · LOG_FRAMES), 비밀번호는 여기로만 전달 |
| `Edge_System/focus_launcher.py` | `run_child` | 120 | 자식 프로세스 실행, Ctrl+C 시 정리될 때까지 대기 |
| `Edge_System/start_focus.bat` | `VENV` | 9 | 더블클릭 실행: venv 찾기 → 없으면 안내 후 종료, 있으면 `focus_launcher.py` 실행 · 창 유지 |
| `Edge_System/replay_tune.py` | `replay` | 60 | 프레임 로그 → MeasureGate + FocusTracker 재생 (파라미터 조합별 상태 · 세션, #14) |
| `Edge_System/replay_tune.py` | `reproduction_rate` | 79 | 기록 당시 파라미터 재생 = 로그 state 비율 (재생기 검증, 1차 로그 5개 100%) |
| `Edge_System/replay_tune.py` | `score` | 86 | 재생 결과를 `evaluate.evaluate` 의 얼굴+폰 지표로 채점 |
| `Edge_System/replay_tune.py` | `run_grid` | 132 | 625개 조합 전체 비교 · 순위 |
| `Edge_System/replay_tune.py` | `sensitivity` | 141 | 파라미터 하나씩 바꾸기 (나머지 기본값) |
| `Edge_System/replay_tune.py` | `EXPERIMENTS` | 50 | 1차 실험 로그 쌍 T1 · T2 · T3 전후 · T5 |

## Service — `Service_System/`
| 파일 | 심볼 | 줄 | 역할 |
|---|---|---|---|
| `Service_System/mysite/urls.py` | `home` | 11 | 첫 화면 `/` → `study.web.landing` |
| `Service_System/mysite/urls.py` | `api-token-auth/` | 13 | 토큰 발급 (`obtain_auth_token`) |
| `Service_System/blog/urls.py` | `post_list` | 10 | 스터디 기록 목록 주소 `/records/` (예전 블로그, url name 유지) |
| `Service_System/blog/urls.py` | `blog_redirect` | 11 | 예전 주소 `/blog/` → `/records/` 이동 (검색어 유지) |
| `Service_System/blog/views.py` | `attach_day_focus` | 29 | 스터디 기록 카드에 그날 작성자 순공 붙이기 (`study.stats.daily_focus_map`) |
| `Service_System/blog/views.py` | `default_title` | 41 | 작성 화면 제목 기본값 '12월 1일 공부 기록' |
| `Service_System/blog/views.py` | `post_list` | 52 | 스터디 기록 카드 목록 · 검색 · 12개씩 페이지 (공통평가 02 게시글) |
| `Service_System/blog/views.py` | `post_new` | 74 | 기록 쓰기 (`@login_required` 73) |
| `Service_System/blog/views.py` | `post_delete` | 103 | 기록 삭제 — 작성자 · 관리자만 (`@login_required` 102) |
| `Service_System/blog/views.py` | `signup` | 112 | 회원가입 (비활성 생성 → 관리자 승인, 완료 후 `/dashboard/`) |
| `Service_System/blog/views.py` | `IntruderImage` | 131 | 게시글 REST API `/api_root/Post/` (Edge · 앱 스터디 기록 탭) |
| `Service_System/study/models.py` | `StudySession` | 9 | 공부 세션 (present · distracted · focus 초, client_uuid 유일) |
| `Service_System/study/models.py` | `MeasureState` | 33 | 사용자별 측정 시작/종료 상태 · Edge 실시간 상태 |
| `Service_System/study/models.py` | `FocusEvent` | 64 | 상태 전이 이벤트 |
| `Service_System/study/models.py` | `note_image_path` | 93 | 공부 기록 사진 경로 (무작위 파일 이름) |
| `Service_System/study/models.py` | `StudyNote` | 99 | 공부 기록 (사용자 · 날짜당 1개, ML Kit 태그) |
| `Service_System/study/views.py` | `parse_date` | 23 | `?date=` 파라미터 해석 |
| `Service_System/study/views.py` | `OwnedViewSet` | 34 | 본인 데이터만 조회 · 생성하는 공통 뷰셋 |
| `Service_System/study/views.py` | `StudySessionViewSet` | 48 | `/api/sessions/` (`create` 53: client_uuid 중복 시 기존 건 반환) |
| `Service_System/study/views.py` | `FocusEventViewSet` | 82 | `/api/events/` (`create` 87: 같은 이벤트 재전송 시 기존 건 반환) |
| `Service_System/study/views.py` | `StudyNoteViewSet` | 106 | `/api/notes/` 공부 기록 CRUD (Token 필수, 본인 것만) |
| `Service_System/study/views.py` | `daily_stats` | 140 | `GET /api/stats/daily/` (데코레이터 137–139) |
| `Service_System/study/views.py` | `monthly_stats` | 150 | `GET /api/stats/monthly/` (데코레이터 147–149) |
| `Service_System/study/views.py` | `control` | 164 | `GET · PUT /api/control/` 측정 시작/종료 (데코레이터 161–163) |
| `Service_System/study/views.py` | `status_view` | 178 | `GET · PUT /api/status/` Edge 실시간 상태 (데코레이터 175–177) |
| `Service_System/study/stats.py` | `invalidate_stats` | 32 | 사용자 집계 캐시 무효화 |
| `Service_System/study/stats.py` | `cached_stats` | 36 | 집계 60초 캐시 (HIT / MISS) |
| `Service_System/study/stats.py` | `live_status` | 47 | 실시간 측정 상태 (15초 넘게 보고 없으면 OFFLINE) |
| `Service_System/study/stats.py` | `daily_focus_map` | 92 | 여러 사용자 · 날짜의 순공을 쿼리 1번으로 (스터디 기록 카드, `daily_summary` 와 같은 기준) |
| `Service_System/study/stats.py` | `monthly_summary` | 113 | 월 집계 (날짜별 순공, 빈 날 0) |
| `Service_System/study/signals.py` | `_invalidate_user_stats` | 12 | 세션 저장 · 삭제 시 캐시 무효화 (`@receiver` 10–11) |
| `Service_System/study/web.py` | `landing` | 15 | 첫 화면: 비로그인 → 서비스 소개, 로그인 → `/dashboard/` |
| `Service_System/study/web.py` | `dashboard` | 23 | 웹 대시보드 (`@login_required` 22) |
| `Service_System/study/web.py` | `control_toggle` | 49 | 대시보드 측정 시작/종료 버튼 (`@login_required` · `@require_POST` 47–48) |

## Client — `Client_System/app/src/main/java/com/example/mw_project/`
| 파일 | 심볼 | 줄 | 역할 |
|---|---|---|---|
| `MainActivity.kt` | `MainShell` | 111 | 로그인 후 화면 틀 (상단 헤더 + 탭 전환) |
| `MainActivity.kt` | `BottomTabs` | 168 | 하단 탭 (홈 · 달력 · 기록) |
| `MainActivity.kt` | `PhotoBlogScreen` | 228 | 스터디 기록 탭 (예전 포토블로그, 공통평가 02) |
| `MainActivity.kt` | `syncPosts` | 241 | `PhotoBlogScreen` 안의 게시글 동기화 |
| `auth/LoginScreen.kt` | `LoginScreen` | 59 | 로그인 → 토큰 저장 |
| `home/HomeScreen.kt` | `HomeState` | 90 | 홈 데이터 상태 (오늘 집계 · 실시간 상태) |
| `home/HomeScreen.kt` | `MeasureCard` | 224 | 측정 시작/종료 카드 |
| `home/HomeScreen.kt` | `FocusTimeCard` | 267 | 오늘 순공시간 · 집중도 카드 |
| `calendar/CalendarScreen.kt` | `CalendarScreen` | 150 | 달력 히트맵 · 날짜별 세션 (C3) |
| `calendar/CalendarLogic.kt` | `CalendarLogic.heatLevel` | 52 | 순공시간 → 색 단계 0~4 |
| `note/NoteViews.kt` | `NoteCard` | 103 | 달력 날짜 카드의 오늘의 메모 (C5) |
| `note/NoteViews.kt` | `NoteEditorDialog` | 139 | 오늘의 메모 작성 · 수정 화면 (C5) |
| `ml/ImageLabels.kt` | `labelImage` | 31 | ML Kit 이미지 라벨링 (기기 안에서) |

확인 방법 (예): `git grep -n "def step" -- Edge_System/presence.py`
