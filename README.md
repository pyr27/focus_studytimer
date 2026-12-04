# Focus — 카메라가 재는 순공타이머

경희대 모바일/웹서비스 프로젝트 기말 (2026-2) · 박예림 (2022105689)

YOLOv5 + 온디바이스 얼굴 식별로 **등록 사용자가 실제로 앉아 있는 시간**만 측정하고,
휴대폰 사용(딴짓)·자리 비움을 자동 차감해 순공부시간을 기록·집계·랭킹하는 서비스.

> 🔒 얼굴 영상은 PC(Edge) 안에서만 처리하고 **서버에는 시간과 상태(공부 중·딴짓·자리 비움, 누적 초)만 보낸다** — 얼굴 사진·영상은 전송하지 않음 (공통평가 02의 사진 게시 기능은 `UPLOAD_POSTS=1` 일 때만 동작).
> 측정은 앱·웹의 **측정 시작/종료** 버튼으로 켜고 끈다. 끄면 Edge 는 얼굴 식별도 하지 않는다 (`REMOTE_CONTROL=0` 이면 항상 측정).

| 디렉터리 | 역할 | 기반 |
|---|---|---|
| `Edge_System/` | PC + 웹캠. YOLOv5 검출 → 얼굴 식별 → 상태머신(재석/비움/딴짓) → REST 전송, 오프라인 큐 | 공통평가 02 `YOLOv5/` |
| `Service_System/` | Django REST (Pythonanywhere). 세션·이벤트·기록·목표·뱃지·친구 모델, 집계·랭킹 API(캐시), 웹 대시보드 | 공통평가 02 `PhotoBlogServer/` |
| `Client_System/` | Kotlin/Compose 앱. 로그인, 홈(오늘 순공·집중도), 스터디 잔디·달력 히트맵·뱃지, 친구 랭킹, 스터디 기록 · 오늘의 메모(ML Kit 태깅) | 공통평가 02 `PhotoViewer/` |
| `docs/` | PRD, 아키텍처, API 명세, 스프린트 계획, 계획서/보고서 | — |

## 일정 (제출 12/8)
| 마일스톤 | 기간 | 목표 |
|---|---|---|
| M1 최소 기능 | 11/24 – 12/1 | 착석·딴짓 측정 + 정답 비교 검증 도구 + 세션 API + 앱 홈 + PA 배포 |
| M2 완성도 | 12/2 – 12/7 | 튜닝·예외 보완, 오프라인 큐, 집계·달력·기록, 최종 실험·보고서 |

핵심: **측정한 순공시간이 실제(직접 기록한 정답)와 얼마나 맞는가**를 수치로 검증 (`Edge_System/` 프레임 로그 · `gt_logger.py` · `evaluate.py`)

이슈 번호 체계: `E#` Edge · `S#` Server · `C#` Client · `V#` 검증 · `D#` Docs (→ `docs/sprints.md`)

## 실행 방법
명령은 Windows PowerShell 기준 (macOS · Linux 는 `venv\Scripts\activate` → `source venv/bin/activate`, `gradlew.bat` → `./gradlew`).
환경변수 설정: PowerShell `$env:이름 = "값"` · bash `export 이름=값`. 서비스 URL · 조회용 계정은 `url.txt`.

### Service — `Service_System/` (Django REST · 웹 대시보드)
```powershell
cd Service_System
python -m venv venv; venv\Scripts\activate; pip install -r requirements.txt
$env:DJANGO_DEBUG = "1"            # 로컬 개발만 (배포 서버에서는 설정하지 않음)
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver 0.0.0.0:8000
```
- 웹 화면: `/` 서비스 소개(로그인 상태면 대시보드로) · `/accounts/login/` · `/signup/`(가입하면 바로 로그인) · `/dashboard/`(목표 · 뱃지) · `/records/` 스터디 기록(본인 글만, 예전 `/blog/`) · `/ranking/` 친구 랭킹 · `/friends/` 친구
- 데모 데이터: `python manage.py seed_demo --friend-of <내 아이디>` — 데모 친구 2명 · 7일 세션 · 기록 (비밀번호는 `DEMO_PASSWORD` 환경변수 또는 입력, `--reset` 으로 삭제)
- 배포(Pythonanywhere): WSGI 설정 파일에서 `DJANGO_SECRET_KEY` 를 지정하고 `python manage.py collectstatic` · `migrate` 후 Reload
- 테스트: `python manage.py test`

### Edge — `Edge_System/` (PC + 웹캠, YOLOv5 · 얼굴 식별 · 측정)
**더블클릭 실행 (일반 사용자, 창 없이 상주)** — `Edge_System/start_focus.bat` 더블클릭
1. 처음 한 번: 서버 주소 · 아이디 · 비밀번호 입력 → 받은 로그인(토큰)을 **Windows 자격 증명 관리자**에 저장 → 다음부터는 비밀번호 없이 바로 시작
   (keyring 을 쓸 수 없는 PC 면 매번 비밀번호를 물음. 서버가 로그인을 거부하면 저장값을 지우고 다시 물음)
2. 로그인이 끝나면 **창 없는 백그라운드 실행기**가 뜨고 cmd 창은 바로 닫힌다. 진행 상황은 `Edge_System/logs/launcher.log`
3. **대기 중**: 카메라는 꺼져 있고 torch · YOLO 모델은 미리 불러 둔 상태. 2초마다 앱 · 웹의 측정 버튼을 확인 (대시보드 · 앱에 "대기 중")
4. 앱 · 웹에서 **측정 시작** → 카메라만 열어 바로 측정 (이 PC 실측 2~4초, 로그에 감지 · 모델 · 카메라 열기 · 첫 프레임 시간)
5. **측정 종료** → 세션 저장 · 카메라 해제 · 대기 복귀 (조작 필요 없음, 몇 번이든 반복)
6. 본인 얼굴을 30초 넘게 못 알아보면 대시보드 · 앱에 "얼굴을 다시 등록해 보세요" 안내 → `start_focus.bat --enroll`
7. 측정을 켰는데 Edge 가 꺼져 있으면(15초 넘게 보고 없음) 대시보드 토글 아래 · 앱 홈 맨 위에 "Edge 가 꺼져 있어 측정되지 않아요" 경고
8. `launcher.log` 에는 대기 · 측정 중에도 10분마다 한 줄, 처리 안 된 예외 · 크래시(faulthandler)와 정상 종료 줄이 남는다
   → 종료 줄 없이 끊겼으면 밖에서 강제로 꺼진 것 (작업 관리자 · 로그오프 · 전원). `--foreground` 실행도 같은 로그에 남음

| 옵션 | 하는 일 |
|---|---|
| `start_focus.bat --status` | 실행 중인지 · 대기/측정 상태 · 마지막 시작 시간 · 마지막 활동 시각 · 자동 실행 여부 (꺼져 있으면 비정상 종료였는지) |
| `start_focus.bat --stop` | 백그라운드 실행기 끄기 (진행 중 세션 저장 · 카메라 해제 후 종료) |
| `start_focus.bat --enroll` | 얼굴 다시 등록 — 정면 → 왼쪽 · 오른쪽 → 살짝 숙이기 → 공부 자세 순서로 안내하며 찍고, 기존 샘플에 더해 여러 조명 · 자세를 함께 학습 (측정 중에는 안 됨) |
| `start_focus.bat --install-autostart` | PC 를 켤 때 **창 없이** 자동 실행 (시작프로그램 폴더에 `Focus Edge.vbs`) |
| `start_focus.bat --remove-autostart` | 자동 실행 해제 |
| `start_focus.bat --logout` | 저장된 로그인(토큰) 삭제 (실행 중이면 끔) |
| `start_focus.bat --foreground` | 문제 확인용: 이 창에서 실행 (Ctrl+C 로 종료, 로그가 화면에) |
| `start_focus.bat --always-measure --log-frames` | 검증 실험: 대기 없이 바로 카메라 · 측정 (= `REMOTE_CONTROL=0` · `LOG_FRAMES=1`, detect.py) |

bat 의 마지막 `pause` 는 오류로 끝났을 때만 (정상이면 창이 바로 닫힘).
가상환경은 처음 한 번 `python -m venv venv` → `venv\Scripts\python.exe -m pip install -r requirements.txt`.
bat 은 `Edge_System\venv` → `Edge_System\.venv` → 저장소 루트 `venv` 순서로 `python.exe` 를 직접 실행해 보고, 필요한 패키지를 불러올 수 없으면 다음 후보로 넘어간다.

**명령으로 실행 (기존 방식)**
```powershell
cd Edge_System
python -m venv venv; venv\Scripts\activate; pip install -r requirements.txt
$env:BLOG_HOST = "<서버 주소>"; $env:BLOG_USER = "<계정>"; $env:BLOG_PASS = "<비밀번호>"   # 또는 $env:BLOG_TOKEN = "<토큰>"
python enroll_face.py --name <계정>      # 얼굴 등록 (1회, faces/<계정>.yml) — 자세별 5단계 안내 · 3초 카운트다운 · 단계별 장수 요약
python detect.py --weights yolov5s.pt --source 0
```
- 이 방식은 실행하자마자 카메라가 켜지고, 앱 · 웹의 **측정 시작** 버튼을 눌러야 측정이 시작된다 (`REMOTE_CONTROL` 로 끌 수 있음)
- 검증 실험: `LOG_FRAMES` 를 켜고 `detect.py` 와 `python gt_logger.py` 를 함께 실행 → `python evaluate.py` (→ `docs/tuning.md`)
- 테스트: `python -m unittest tests/test_focus_tracker.py tests/test_offline_queue.py …` (전체 목록은 `.github/workflows/ci.yml` 의 edge job)

### Client — `Client_System/` (Android · Kotlin/Compose)
```powershell
cd Client_System
.\gradlew.bat assembleDebug -PfocusApiBaseUrl=<서버 주소>
adb install -r app\build\outputs\apk\debug\app-debug.apk
```
- Android Studio 로 `Client_System/` 을 열어 실행해도 된다 (JDK 17, Android SDK)
- `-PfocusApiBaseUrl` 을 빼면 에뮬레이터에서 PC 의 로컬 서버(8000번 포트)에 접속한다
- 테스트: `.\gradlew.bat testDebugUnitTest`

## 환경변수
값은 적지 않는다 (기본값 · 형식은 오른쪽 파일의 설명 참고). 비밀번호 · 키는 저장소에 넣지 말고 실행 환경에서만 설정한다.

| 구분 | 이름 | 용도 | 정의 위치 |
|---|---|---|---|
| Service | `DJANGO_SECRET_KEY` | Django 비밀 키 — **배포 시 필수** (없으면 실행할 때마다 임시 키 생성) | `Service_System/mysite/settings.py` |
| Service | `DJANGO_DEBUG` | 디버그 모드 (기본 꺼짐, 로컬 개발에서만 켬) | `Service_System/mysite/settings.py` |
| Edge | `BLOG_HOST` | 서버 주소 | `Edge_System/api_client.py` |
| Edge | `BLOG_USER` | 서버 계정 (얼굴 등록 이름과 같게) — **필수** | `Edge_System/api_client.py` |
| Edge | `BLOG_PASS` | 서버 계정 비밀번호 — 직접 실행할 때 필수 (`BLOG_TOKEN` 이 있으면 불필요) | `Edge_System/api_client.py` |
| Edge | `BLOG_TOKEN` | 서버 토큰 (상주 실행기가 자격 증명 관리자에서 꺼내 detect.py 에만 넘김) | `Edge_System/api_client.py` |
| Edge | `FOCUS_CONFIG` · `FOCUS_STATE_DIR` | 실행기 설정 파일 · 로그/상태 폴더 위치 (개발 · 확인용, 보통은 설정하지 않음) | `Edge_System/focus_launcher.py` · `background.py` |
| Edge | `API_TIMEOUT` | API 요청 제한 시간 | `Edge_System/api_client.py` |
| Edge | `RETRY_LOGIN_SEC` | 로그인 실패 후 재시도 간격 | `Edge_System/api_client.py` |
| Edge | `UPLOAD_POSTS` | 공통평가 02 사진 게시글 업로드 (기본 꺼짐) | `Edge_System/api_client.py` |
| Edge | `QUEUE_DB` | 오프라인 큐 SQLite 파일 경로 | `Edge_System/offline_queue.py` |
| Edge | `RETRY_BASE_SEC` · `RETRY_MAX_SEC` | 오프라인 큐 재전송 백오프 시작 · 최대 간격 | `Edge_System/offline_queue.py` |
| Edge | `REMOTE_CONTROL` | 앱 · 웹의 측정 시작/종료 버튼 따르기 (끄면 항상 측정) | `Edge_System/remote_control.py` |
| Edge | `CONTROL_POLL_SEC` | 측정 제어값 조회 간격 | `Edge_System/remote_control.py` |
| Edge | `ABSENT_SEC` · `CONFIRM_FRAMES` · `FACE_THRESHOLD` | 세션 종료 기준 · 재석 확정 프레임 수 · 얼굴 식별 임계값(기본 70, `params.py`) | `Edge_System/presence.py` |
| Edge | `OWNER_TRACK` · `OWNER_TRACK_IOU` · `OWNER_TRACK_GAP_SEC` | 본인 위치 유지(기본 켜짐, 0 이면 얼굴로만) · 같은 자리 IoU(0.3) · 박스 끊김 허용(1초) — 고개를 숙여 얼굴이 안 보여도 같은 자리에 있으면 재석 (#15, docs/tuning.md) | `Edge_System/presence.py` · `params.py` |
| Edge | `PHONE_CLASSES` · `PHONE_SEC` · `PHONE_END_SEC` · `PHONE_GAP_SEC` | 딴짓(휴대폰) 판정 클래스 · 시작 · 해제 · 깜빡임 허용 시간 | `Edge_System/params.py` |
| Edge | `SHOW_PREVIEW` · `PREVIEW_WIDTH` | 미리보기 창 표시 · 시작 너비 | `Edge_System/preview.py` |
| Edge | `LOG_FRAMES` · `LOG_DIR` | 검증용 프레임 로그 CSV 켜기 · 저장 폴더 | `Edge_System/frame_logger.py` |
| Client | `ANDROID_HOME` | Android SDK 위치 (`Client_System/local.properties` 가 없을 때) | Gradle |
| Client | `focusApiBaseUrl` (Gradle 속성, `-P`) | 앱이 접속할 서버 주소 | `Client_System/app/build.gradle.kts` |
