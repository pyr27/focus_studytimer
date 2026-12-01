"""V6 · #14 로그 재생 튜닝 — 저장된 프레임 로그를 FocusTracker 에 다시 넣어 파라미터 조합별 결과를 비교한다.

프레임 로그(frame_logger.py)의 owner_seen(그 프레임의 얼굴 식별 결과) · phone_seen(폰 검출) 은
상태머신 파라미터와 무관한 "원재료"이므로, 같은 로그를 다른 파라미터로 다시 돌리면
"그 파라미터였다면 Edge 가 무엇을 기록했을지"를 카메라 없이 재현할 수 있다.
  - 재생: presence.MeasureGate + FocusTracker 를 그대로 사용 (측정 대기 PAUSED 프레임은 측정 OFF 로)
  - 채점: evaluate.evaluate() 의 '얼굴+폰' 결과를 그대로 사용 (1차 실험 보고와 같은 정의)

재생할 수 있는 파라미터: ABSENT_SEC · CONFIRM_FRAMES · PHONE_SEC · PHONE_END_SEC (· PHONE_GAP_SEC)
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
from presence import PAUSED, FocusTracker, MeasureGate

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
]


# ---------------------------------------------------------------------- 재생
def replay(frames, absent_sec, confirm_frames, phone_sec, phone_end_sec,
           phone_gap_sec=params.DEFAULT_PHONE_GAP_SEC):
    """프레임 로그 → (state 를 재생 결과로 바꾼 프레임 목록, 세션 요약 목록).
    실시간 Edge(PresenceDetection.update)와 같은 순서로 MeasureGate.step 을 호출한다."""
    tracker = FocusTracker(absent_sec, int(confirm_frames), phone_sec=phone_sec, phone_gap_sec=phone_gap_sec,
                           phone_end_sec=phone_end_sec)
    gate = MeasureGate(tracker)
    out = []
    for fr in frames:
        if fr.state == PAUSED:  # 기록 당시 측정 대기 → 측정 OFF (얼굴 식별 결과 없음)
            gate.step(fr.ts, enabled=False)
            out.append(fr)
            continue
        gate.step(fr.ts, True, fr.owner, fr.phone)
        out.append(fr._replace(state=tracker.state))
    tracker.finish()
    return out, list(tracker.sessions)


def reproduction_rate(frames, recorded):
    """기록 당시 파라미터로 재생한 state 가 로그의 state 와 같은 프레임 비율 (재생기가 실시간과 같은지 확인)."""
    replayed, _ = replay(frames, **recorded)
    same = sum(a.state == b.state for a, b in zip(frames, replayed))
    return same / len(frames) if frames else None


def score(frames, gt, combo, phone_gap=params.DEFAULT_PHONE_GAP_SEC):
    """조합 1개 → evaluate 의 '얼굴+폰' 지표."""
    replayed, _ = replay(frames, phone_gap_sec=phone_gap, **combo)
    rep = evaluate.evaluate(replayed, gt, phone_gap)
    m = evaluate.by_key(rep, 'face_phone')
    return {'focus_gt': m['focus_gt'], 'focus_pred': m['focus_pred'], 'err': m['err'], 'err_pct': m['err_pct'],
            'agree': m['agree'], 'lat': m['lat_mean'], 'missed': m['lat_missed'] or 0}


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


def agg_cells(agg):
    return [f"{agg['abs_err']:.1f}", f"{agg['abs_err_pct']:.1f}%", f"{100 * agg['agree']:.1f}%",
            f"{100 * agg['min_agree']:.1f}%", fmt_lat(agg['lat']), agg['missed']]


AGG_HEAD = ['평균 절대오차(초)', '평균 절대오차(%)', '평균 일치율', '최저 일치율', '평균 지연(초)', '놓친 전환']


def report(data, top=10):
    lines = ['### 재생 재현 확인 (기록 당시 파라미터로 재생 → 로그의 state 와 같은 프레임 비율)', '',
             md(['실험', 'Edge 로그', '정답 로그', '기록 당시 (ABSENT / CONFIRM / PHONE / PHONE_END)', '재현율'],
                [[d['name'], d['edge'], d['gt_name'], fmt_combo(d['recorded']),
                  f"{100 * reproduction_rate(d['frames'], d['recorded']):.2f}%"] for d in data]), '']
    lines += ['### 실험별 결과', '', per_experiment_table(data, DEFAULT, '현재 기본값'), '']
    lines += ['### 파라미터 하나씩 바꾸기 (나머지는 현재 기본값, 5개 실험 평균)', '']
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
    a = ap.parse_args(argv)
    if a.pair:
        exps = [(Path(a.pair[0]).name, str(Path(a.pair[0]).resolve()), str(Path(a.pair[1]).resolve()), DEFAULT)]
        data = load_experiments('/', exps)
    else:
        data = load_experiments(a.log_dir)
    if not data:
        raise SystemExit('재생할 로그가 없습니다 (LOG_FRAMES=1 로 기록한 edge_*.csv 와 gt_*.csv 필요)')
    text = report(data, a.top)
    print(text)
    if a.md:
        Path(a.md).write_text(text + '\n', encoding='utf-8')
        print(f'\n저장: {a.md}')


if __name__ == '__main__':
    main()
