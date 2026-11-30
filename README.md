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
| `Client_System/` | Kotlin/Compose 앱. 로그인, 홈(오늘 순공·집중도), 달력 히트맵·뱃지, 친구 랭킹, 공부 기록(ML Kit 태깅) | 공통평가 02 `PhotoViewer/` |
| `docs/` | PRD, 아키텍처, API 명세, 스프린트 계획, 계획서/보고서 | — |

## 일정 (제출 12/8)
| 마일스톤 | 기간 | 목표 |
|---|---|---|
| M1 최소 기능 | 11/24 – 12/1 | 재석·딴짓 측정 + 정답 비교 검증 도구 + 세션 API + 앱 홈 + PA 배포 |
| M2 완성도 | 12/2 – 12/7 | 튜닝·예외 보완, 오프라인 큐, 집계·달력·기록, 최종 실험·보고서 |

핵심: **측정한 순공시간이 실제(직접 기록한 정답)와 얼마나 맞는가**를 수치로 검증 (`Edge_System/` 프레임 로그 · `gt_logger.py` · `evaluate.py`)

이슈 번호 체계: `E#` Edge · `S#` Server · `C#` Client · `V#` 검증 · `D#` Docs (→ `docs/sprints.md`)

## 빠른 시작
```bash
# server
cd Service_System && python -m venv venv && . venv/bin/activate && pip install -r requirements.txt
python manage.py migrate && python manage.py createsuperuser && python manage.py runserver 0.0.0.0:8000
# edge
cd Edge_System && python -m venv venv && . venv/bin/activate && pip install -r requirements.txt
python enroll_face.py --name <계정> && python detect.py --source 0
```
앱·웹에서 **측정 시작**을 눌러야 Edge 가 측정을 시작한다. 주요 환경변수: `REMOTE_CONTROL=0`(항상 측정) · `SHOW_PREVIEW=0`(창 없이 측정) · `PREVIEW_WIDTH=800`(창 시작 너비, 마우스로 크기 조절 가능) · `LOG_FRAMES=1`(검증용 CSV) · `UPLOAD_POSTS=1`(사진 게시, 기본 꺼짐) · `QUEUE_DB`(오프라인 큐 파일, 기본 `Edge_System/queue.sqlite3` — 서버가 꺼져 있던 동안의 세션은 켜지면 자동 전송)
