"""V6 · #14 로그 재생 튜닝 — 저장된 프레임 로그를 FocusTracker 에 다시 넣어 파라미터 조합별 결과를 비교한다.

프레임 로그(frame_logger.py)의 owner_seen(그 프레임의 얼굴 식별 결과) · phone_seen(폰 검출) 은
상태머신 파라미터와 무관한 "원재료"이므로, 같은 로그를 다른 파라미터로 다시 돌리면
"그 파라미터였다면 Edge 가 무엇을 기록했을지"를 카메라 없이 재현할 수 있다.
  - 재생: presence.MeasureGate + FocusTracker 를 그대로 사용 (측정 대기 PAUSED 프레임은 측정 OFF 로)
  - 채점: evaluate.evaluate() 의 '얼굴+폰' 결과를 그대로 사용 (1차 실험 보고와 같은 정의)

재생할 수 있는 파라미터: ABSENT_SEC · CONFIRM_FRAMES · PHONE_SEC · PHONE_END_SEC (· PHONE_GAP_SEC) · OWNER_TRACK(#15)
  OWNER_TRACK 재생: presence.OwnerTrack 을 그대로 쓰되, 로그에는 person 박스 좌표가 없으므로
  'person 박스가 1개 이상 있으면 직전 본인 위치와 겹친다'고 근사한다 (1차 · 2차 실험은 모두 혼자 앉은 장면).
  이 근사로는 '그 자리에서 다른 사람 얼굴' 전환은 재생되지 않는다 (단위 테스트로 확인).
재생할 수 없는 것
  - FACE_THRESHOLD: 로그에는 식별 결과(0/1)만 있고 LBPH 거리값이 없다 → 임계값을 바꾼 결과는 다시 찍어야 한다
  - PHONE_CLASSES: phone_seen 은 기록 당시 클래스로 이미 합쳐진 값이다 (V6 이전 로그는 cell phone 만)

사용
  cd Edge_System && python replay_tune.py                 # 기본 실험 쌍(EXPERIMENTS) → 콘솔 표
  python replay_tune.py --md ../docs/results/replay_tune.md
  python replay_tune.py --pair logs/edge_X.csv logs/gt_Y.csv
"""
import argparse
import itertools
import statistics
import sys
from pathlib import Path

import evaluate
import params
from presence import IDLE, PAUSED, FocusTracker, MeasureGate, OwnerTrack

EDGE_DIR = Path(__file__).resolve().parent
LOG_DIR = EDGE_DIR / 'logs'

# 현재 기본값 (params.py · presence.PresenceDetection)
DEFAULT = {'absent_sec': 30.0, 'confirm_frames': 3, 'phone_sec': params.DEFAULT_PHONE_SEC,
           'phone_end_sec': params.DEFAULT_PHONE_END_SEC}
# V6 이전 기본값 (T1 · T2 · T3 개선 전 기록 당시)
BEFORE_V6 = dict(DEFAULT, phone_sec=10.0, phone_end_sec=10.0)
# 제안 후보 (docs/tuning.md) — 실험별 표를 따로 출력
CANDIDATES = [('후보: CONFIRM_FRAMES 2', dict(DEFAULT, confirm_frames=2))]

GRID = {
    'absent_sec': [10.0, 20.0, 30.0, 45.0, 60.0],
    'confirm_frames': [1, 2, 3, 5, 8],
    'phone_sec': [2.0, 3.0, 5.0, 7.0, 10.0],
    'phone_end_sec': [1.0, 2.0, 3.0, 5.0, 10.0],
}
NAMES = {'absent_sec': 'ABSENT_SEC', 'confirm_frames': 'CONFIRM_FRAMES', 'phone_sec': 'PHONE_SEC',
         'phone_end_sec': 'PHONE_END_SEC'}

# 1차 실험 로그 쌍 (docs/results/round1.md). recorded = 기록 당시 파라미터 (재생 재현 확인용)
EXPERIMENTS = [
    ('T1 평범한 공부', 'edge_20261129_0013.csv', 'gt_20261129_0013.csv', BEFORE_V6),
    ('T2 자리 비움', 'edge_20261130_1524.csv', 'gt_20261130_1526.csv', BEFORE_V6),
    ('T3 폰 사용 (개선 전)', 'edge_20261130_1524.csv', 'gt_20261130_1530.csv', BEFORE_V6),
    ('T3 폰 사용 (개선 후)', 'edge_20261130_1614.csv', 'gt_20261130_1611.csv', DEFAULT),
    ('T5 고개 숙여 필기', 'edge_20261130_1618.csv', 'gt_20261130_1618.csv', DEFAULT),
    ('T5 고개 숙임 (2차, #15 개선 전)', 'edge_20261203_1611.csv', 'gt_20261203_1612.csv', DEFAULT),
]
PROXY_BOX = (0.0, 0.0, 1.0, 1.0)   # 로그에 박스 좌표가 없어 person 박스는 모두 같은 자리로 본다


# ---------------------------------------------------------------------- 재생
def face_seen(fr):
    """그 프레임의 얼굴 식별 원재료 (위치 유지로 '있음' 이 된 프레임은 얼굴로 본 것이 아님)."""
    return fr.owner and fr.basis != 'track'


def replay(frames, absent_sec, confirm_frames, phone_sec, phone_end_sec,
           phone_gap_sec=params.DEFAULT_PHONE_GAP_SEC, owner_track=False):
    """프레임 로그 → (state 를 재생 결과로 바꾼 프레임 목록, 세션 요약 목록).
    실시간 Edge(PresenceDetection.update)와 같은 순서로 OwnerTrack.update → MeasureGate.step 을 호출한다.
    owner_track=True 면 #15 본인 위치 유지 (모듈 설명의 근사). 결과 프레임의 owner 는 '본인 있음', basis 는 판정 근거."""
    tracker = FocusTracker(absent_sec, int(confirm_frames), phone_sec=phone_sec, phone_gap_sec=phone_gap_sec,
                           phone_end_sec=phone_end_sec)
    gate = MeasureGate(tracker)
    track = OwnerTrack(owner_track, other_frames=int(confirm_frames))
    out = []
    for fr in frames:
        if fr.state == PAUSED:  # 기록 당시 측정 대기 → 측정 OFF (얼굴 식별 결과 없음)
            gate.step(fr.ts, enabled=False)
            track.reset()
            out.append(fr)
            continue
        persons = [(PROXY_BOX, face_seen(fr), False)] if fr.persons or face_seen(fr) else []
        present, basis, _ = track.update(fr.ts, tracker.state != IDLE, persons)
        gate.step(fr.ts, True, present, fr.phone)
        if tracker.state == IDLE:
            track.reset()
        out.append(fr._replace(state=tracker.state, owner=present, basis=basis))
    tracker.finish()
    return out, list(tracker.sessions)


def reproduction_rate(frames, recorded):
    """기록 당시 파라미터로 재생한 state 가 로그의 state 와 같은 프레임 비율 (재생기가 실시간과 같은지 확인)."""
    replayed, _ = replay(frames, **recorded)
    same = sum(a.state == b.state for a, b in zip(frames, replayed))
    return same / len(frames) if frames else None


def score(frames, gt, combo, phone_gap=params.DEFAULT_PHONE_GAP_SEC, owner_track=False):
    """조합 1개 → evaluate 의 '얼굴+폰' 지표 (+ 정답 비움 칸 중 비움으로 잡은 비율 · 정답 공부 칸 중 비움으로 잡은 칸)."""
    replayed, _ = replay(frames, phone_gap_sec=phone_gap, owner_track=owner_track, **combo)
    rep = evaluate.evaluate(replayed, gt, phone_gap)
    m = evaluate.by_key(rep, 'face_phone')
    conf = m['confusion']
    away_gt = sum(conf['away'].values())
    return {'focus_gt': m['focus_gt'], 'focus_pred': m['focus_pred'], 'err': m['err'], 'err_pct': m['err_pct'],
            'agree': m['agree'], 'lat': m['lat_mean'], 'missed': m['lat_missed'] or 0,
            'away_gt': away_gt, 'away_hit': conf['away']['away'],
            'study_as_away': conf['study']['away']}


def load_experiments(log_dir=LOG_DIR, experiments=EXPERIMENTS):
    data = []
    for name, edge, gt, recorded in experiments:
        ep, gp = Path(log_dir) / edge, Path(log_dir) / gt
        if not ep.exists() or not gp.exists():
            print(f'[건너뜀] {name}: 로그 없음 ({ep.name}, {gp.name})', file=sys.stderr)
            continue
        data.append({'name': name, 'frames': evaluate.read_edge(ep), 'gt': evaluate.read_gt(gp),
                     'edge': ep.name, 'gt_name': gp.name, 'recorded': recorded})
    return data


# ---------------------------------------------------------------------- 집계
def aggregate(results):
    """실험별 지표 목록 → 평균 |오차|(초) · 평균 |오차%| · 평균 일치율 · 평균 지연 · 놓친 전환 수."""
    lats = [r['lat'] for r in results if r['lat'] is not None]
    return {
        'abs_err': statistics.mean(abs(r['err']) for r in results),
        'abs_err_pct': statistics.mean(abs(r['err_pct']) for r in results if r['err_pct'] is not None),
        'agree': statistics.mean(r['agree'] for r in results),
        'min_agree': min(r['agree'] for r in results),
        'lat': statistics.mean(lats) if lats else None,
        'missed': sum(r['missed'] for r in results),
    }


def combos(grid=GRID):
    keys = list(grid)
    for values in itertools.product(*(grid[k] for k in keys)):
        yield dict(zip(keys, values))


def rank_key(agg):
    """정렬 기준: 평균 상태 일치율 높은 순 → 평균 |순공 오차| 작은 순 → 놓친 전환 적은 순 → 지연 짧은 순."""
    return (-round(agg['agree'], 4), round(agg['abs_err'], 1), agg['missed'], agg['lat'] or 0)


def run_grid(data, grid=GRID):
    rows = []
    for combo in combos(grid):
        results = [score(d['frames'], d['gt'], combo) for d in data]
        rows.append((combo, results, aggregate(results)))
    rows.sort(key=lambda row: rank_key(row[2]))
    return rows


def sensitivity(data, key, values, base=DEFAULT):
    """한 파라미터만 바꾸고 나머지는 기본값 → [(값, 실험별 결과, 집계)]."""
    out = []
    for v in values:
        combo = dict(base, **{key: v})
        results = [score(d['frames'], d['gt'], combo) for d in data]
        out.append((v, results, aggregate(results)))
    return out


# ---------------------------------------------------------------------- 출력
def fmt_combo(c):
    return f"{c['absent_sec']:g} / {c['confirm_frames']} / {c['phone_sec']:g} / {c['phone_end_sec']:g}"


def fmt_lat(v):
    return '-' if v is None else f'{v:.1f}'


def md(head, rows):
    return '\n'.join(['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)] +
                     ['| ' + ' | '.join(str(c) for c in r) + ' |' for r in rows])


def per_experiment_table(data, combo, label):
    rows = []
    for d in data:
        r = score(d['frames'], d['gt'], combo)
        rows.append([d['name'], r['focus_gt'], r['focus_pred'], f"{r['err']:+d}",
                     '-' if r['err_pct'] is None else f"{r['err_pct']:+.1f}%", f"{100 * r['agree']:.1f}%",
                     fmt_lat(r['lat']), r['missed']])
    head = ['실험', '정답 순공(초)', '측정 순공(초)', '오차(초)', '오차(%)', '상태 일치율', '평균 감지 지연(초)', '놓친 전환']
    return f'#### {label} ({fmt_combo(combo)})\n\n' + md(head, rows)


def owner_track_table(data, combo=DEFAULT):
    """#15 전후: 같은 로그를 OWNER_TRACK=0(예전, 얼굴로만) · 1(위치 유지)로 재생한 '얼굴+폰' 결과."""
    rows = []
    for d in data:
        a, b = (score(d['frames'], d['gt'], combo, owner_track=t) for t in (False, True))
        away = f"{a['away_gt']}" if a['away_gt'] else '-'

        def cells(r):
            hit = f"{r['away_hit']}/{r['away_gt']}" if r['away_gt'] else '-'
            return [r['focus_pred'], f"{r['err']:+d}", f"{100 * r['agree']:.1f}%", r['study_as_away'], hit]
        rows.append([d['name'], a['focus_gt'], away] + cells(a) + cells(b))
    head = ['실험', '정답 순공(초)', '정답 비움(초)',
            '전: 측정 순공', '전: 오차(초)', '전: 일치율', '전: 공부→비움(초)', '전: 비움 감지(초)',
            '후: 측정 순공', '후: 오차(초)', '후: 일치율', '후: 공부→비움(초)', '후: 비움 감지(초)']
    return md(head, rows)


def agg_cells(agg):
    return [f"{agg['abs_err']:.1f}", f"{agg['abs_err_pct']:.1f}%", f"{100 * agg['agree']:.1f}%",
            f"{100 * agg['min_agree']:.1f}%", fmt_lat(agg['lat']), agg['missed']]


AGG_HEAD = ['평균 절대오차(초)', '평균 절대오차(%)', '평균 일치율', '최저 일치율', '평균 지연(초)', '놓친 전환']


def report(data, top=10):
    lines = ['### 재생 재현 확인 (기록 당시 파라미터로 재생 → 로그의 state 와 같은 프레임 비율)', '',
             md(['실험', 'Edge 로그', '정답 로그', '기록 당시 (ABSENT / CONFIRM / PHONE / PHONE_END)', '재현율'],
                [[d['name'], d['edge'], d['gt_name'], fmt_combo(d['recorded']),
                  f"{100 * reproduction_rate(d['frames'], d['recorded']):.2f}%"] for d in data]), '']
    lines += ['### #15 본인 위치 유지 전후 (전: OWNER_TRACK=0 얼굴로만 · 후: OWNER_TRACK=1, 나머지는 현재 기본값)', '',
              owner_track_table(data), '',
              '공부→비움 = 정답은 공부인데 자리 비움으로 잡은 칸 (고개 숙임 문제). 비움 감지 = 정답 비움 칸 중 비움으로 잡은 칸.',
              '아래 표들은 얼굴로만 판정(OWNER_TRACK=0) 기준 — 1차 실험 튜닝(#14)과 같은 조건.', '']
    lines += ['### 실험별 결과', '', per_experiment_table(data, DEFAULT, '현재 기본값'), '']
    lines += [f'### 파라미터 하나씩 바꾸기 (나머지는 현재 기본값, {len(data)}개 실험 평균)', '']
    for key, values in GRID.items():
        rows = [[f"{v:g}" + (' (기본)' if v == DEFAULT[key] else '')] + agg_cells(agg)
                for v, _, agg in sensitivity(data, key, values)]
        lines += [f'#### {NAMES[key]}', '', md([NAMES[key]] + AGG_HEAD, rows), '']
    rows = run_grid(data)
    rank = next(i for i, (c, _, _) in enumerate(rows, 1) if c == DEFAULT)
    lines += [f'### 전체 조합 순위 ({len(rows)}개 중 상위 {top}, 기본값은 {rank}위)', '',
              '정렬: 평균 상태 일치율 → 평균 순공 절대오차 → 놓친 전환 → 평균 지연', '',
              md(['순위', 'ABSENT / CONFIRM / PHONE / PHONE_END'] + AGG_HEAD,
                 [[i, fmt_combo(c) + (' (기본)' if c == DEFAULT else '')] + agg_cells(a)
                  for i, (c, _, a) in enumerate(rows[:top], 1)]), '']
    if rank > top:
        c, _, a = rows[rank - 1]
        lines += [md(['순위', '조합'] + AGG_HEAD, [[rank, fmt_combo(c) + ' (기본)'] + agg_cells(a)]), '']
    lines += [per_experiment_table(data, rows[0][0], '1위 조합'), '']
    for label, combo in CANDIDATES:
        lines += [per_experiment_table(data, combo, label), '']
    return '\n'.join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser(description='프레임 로그 재생 파라미터 튜닝 (#14)')
    ap.add_argument('--log-dir', default=str(LOG_DIR))
    ap.add_argument('--pair', nargs=2, metavar=('EDGE_CSV', 'GT_CSV'), help='로그 쌍 1개만 (기본: EXPERIMENTS)')
    ap.add_argument('--top', type=int, default=10)
    ap.add_argument('--md', help='결과를 Markdown 파일로 저장')
    ap.add_argument('--owner-track', action='store_true', help='#15 본인 위치 유지 전후 표만')
    a = ap.parse_args(argv)
    if a.pair:
        exps = [(Path(a.pair[0]).name, str(Path(a.pair[0]).resolve()), str(Path(a.pair[1]).resolve()), DEFAULT)]
        data = load_experiments('/', exps)
    else:
        data = load_experiments(a.log_dir)
    if not data:
        raise SystemExit('재생할 로그가 없습니다 (LOG_FRAMES=1 로 기록한 edge_*.csv 와 gt_*.csv 필요)')
    text = owner_track_table(data) if a.owner_track else report(data, a.top)
    print(text)
    if a.md:
        Path(a.md).write_text(text + '\n', encoding='utf-8')
        print(f'\n저장: {a.md}')


if __name__ == '__main__':
    main()
