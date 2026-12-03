"""V3 측정 정확도 평가 — Edge 프레임 로그 vs 정답 로그.

입력
  logs/edge_*.csv  (frame_logger.py) : ts, owner_seen, phone_seen, person_count, state(IDLE/PRESENT/DISTRACTED)
                                       [, owner_basis(face/track/none) — #15 이후 로그. 없으면 얼굴 판정만]
  logs/gt_*.csv    (gt_logger.py)    : ts, label(study/phone/away)
  상태 대응: PRESENT=study · DISTRACTED=phone · IDLE=away

정렬
  두 로그가 겹치는 구간을 1초 칸으로 나눈다. 정답은 칸 중앙 시각의 라벨(직전 행 유지),
  측정은 칸 안 프레임의 다수결(프레임이 없으면 직전 칸 유지).

'측정' 은 Edge 가 세션 결과로 기록하는 값과 같도록 프레임 로그의 실시간 state 를 보정한다
(presence.FocusTracker 와 같은 규칙):
  - 딴짓: DISTRACTED 는 PHONE_SEC(5초) 확인 뒤에 표시되므로 시작을 휴대폰 첫 검출(PHONE_GAP_SEC 이내 연속)로,
          PHONE_END_SEC(3초) 미검출 뒤에 해제되므로 끝을 마지막 검출로 당긴다.
          phone_seen 은 Edge 가 PHONE_CLASSES(기본 cell phone · remote)로 집계한 값이다 (V6 이전 로그는 cell phone 만).
  기본 파라미터는 params.py 를 Edge 와 함께 쓴다.
  - 세션 종료: IDLE 은 ABSENT_SEC 미인식 뒤에 표시되므로 마지막 '본인 있음' 이후를 away 로 바꾼다.
    본인 있음 = 얼굴 인식, #15 위치 유지(owner_basis=track) 로그면 위치로 유지한 프레임도 포함 (Edge 세션 종료 시각과 같은 기준).
감지 지연은 보정 전 실시간 state 로 잰다 (화면 표시가 실제 전환을 얼마나 늦게 따라오는가).

비교군
  수동 타이머 : 평가 구간 전체를 공부로 기록 (켜 놓기)
  얼굴만      : 얼굴+폰 결과에서 딴짓을 공부로 (폰 판정은 재석 판정에 영향이 없어 얼굴만 측정과 같다)
  얼굴+폰     : 현재 Edge

출력: 콘솔 표 + logs/eval_YYYYMMDD_HHMM.md (+ 타임라인 PNG, matplotlib 있을 때)

사용
  cd Edge_System && python evaluate.py                         # logs/ 의 가장 최근 쌍
  python evaluate.py logs/edge_X.csv logs/gt_Y.csv [--out-dir ../docs/results] [--no-plot]
"""
import argparse
import bisect
import csv
import statistics
import sys
import unicodedata
from collections import Counter, namedtuple
from datetime import datetime
from pathlib import Path

import params
from frame_logger import default_log_dir, new_log_path

LABELS = ('study', 'phone', 'away')
KO = {'study': '공부', 'phone': '딴짓', 'away': '비움'}
STATE_TO_LABEL = {'PRESENT': 'study', 'DISTRACTED': 'phone', 'IDLE': 'away'}

# owner = '본인 있음' (얼굴 인식, 또는 #15 위치 유지). basis = owner_basis 열 (예전 로그는 '')
Frame = namedtuple('Frame', 'ts owner phone persons state basis', defaults=('',))


# ---------------------------------------------------------------------- 읽기
def read_edge(path):
    frames = []
    with open(path, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            try:
                basis = row.get('owner_basis') or ''
                frames.append(Frame(float(row['ts']), row['owner_seen'] == '1' or basis == 'track',
                                    row['phone_seen'] == '1', int(row['person_count']), row['state'], basis))
            except (KeyError, TypeError, ValueError):
                continue  # 끊긴 마지막 줄 등
    frames.sort(key=lambda fr: fr.ts)
    return frames


def read_gt(path):
    rows = []
    with open(path, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            try:
                ts, label = float(row['ts']), row['label']
            except (KeyError, TypeError, ValueError):
                continue
            if label in LABELS:
                rows.append((ts, label))
    rows.sort()
    return rows


def ts_range(path):
    """CSV 첫/마지막 ts (파일 선택용)."""
    first = last = None
    with open(path, newline='', encoding='utf-8') as f:
        for row in csv.DictReader(f):
            try:
                ts = float(row['ts'])
            except (KeyError, TypeError, ValueError):
                continue
            first = ts if first is None else first
            last = ts
    return first, last


def find_latest_pair(log_dir):
    """가장 최근 gt_*.csv 와, 그 시간 범위와 가장 많이 겹치는 edge_*.csv."""
    log_dir = Path(log_dir)
    gts = sorted(log_dir.glob('gt_*.csv'), key=lambda p: p.stat().st_mtime)
    edges = list(log_dir.glob('edge_*.csv'))
    if not gts or not edges:
        raise FileNotFoundError(f'{log_dir} 에 edge_*.csv 와 gt_*.csv 가 모두 있어야 합니다')
    gt = gts[-1]
    g0, g1 = ts_range(gt)
    best, best_overlap = None, 0.0
    for e in edges:
        e0, e1 = ts_range(e)
        if None in (g0, g1, e0, e1):
            continue
        overlap = min(g1, e1) - max(g0, e0)
        if overlap > best_overlap:
            best, best_overlap = e, overlap
    if best is None:
        raise FileNotFoundError(f'{gt.name} 과 시간이 겹치는 edge_*.csv 가 없습니다')
    return best, gt


# ---------------------------------------------------------------------- 보정
def runs(labels):
    """연속 구간 [(label, start_idx, end_idx_exclusive)]."""
    out, i = [], 0
    while i < len(labels):
        j = i
        while j < len(labels) and labels[j] == labels[i]:
            j += 1
        out.append((labels[i], i, j))
        i = j
    return out


def correct_labels(frames, phone_gap=params.DEFAULT_PHONE_GAP_SEC):
    """실시간 state → Edge 세션 결과 기준 라벨 (프레임별). 규칙은 모듈 설명 참고."""
    live = [STATE_TO_LABEL.get(fr.state, 'away') for fr in frames]
    out = list(live)
    n = len(frames)
    # 1) 딴짓 구간: 시작은 휴대폰 첫 검출로 소급, 끝은 마지막 검출까지
    for label, a, b in runs(live):
        if label != 'phone':
            continue
        p = next((k for k in range(a, -1, -1) if frames[k].phone), None)
        if p is not None and frames[a].ts - frames[p].ts <= phone_gap:
            start, k = p, p
            while k > 0:
                k -= 1
                if live[k] == 'away' or frames[start].ts - frames[k].ts > phone_gap:
                    break
                if frames[k].phone:
                    start = k
            for k in range(start, a):
                out[k] = 'phone'
        if b < n:
            last = next((k for k in range(b - 1, a - 1, -1) if frames[k].phone), None)
            if last is not None:
                for k in range(last + 1, b):
                    out[k] = 'study'
    # 2) 세션 종료: 마지막 얼굴 인식 이후 ~ IDLE 표시 전까지는 away
    for in_session, a, b in runs([lab != 'away' for lab in live]):
        if not in_session or b == n:  # 로그 끝까지 진행 중인 세션은 아직 끝나지 않음
            continue
        last = next((k for k in range(b - 1, a - 1, -1) if frames[k].owner), None)
        if last is not None:
            for k in range(last + 1, b):
                out[k] = 'away'
    return live, out


def face_only(labels):
    return ['study' if lab == 'phone' else lab for lab in labels]


# ---------------------------------------------------------------------- 1초 정렬
def bin_frames(times, labels, start, nbins):
    """칸 [start+i, start+i+1) 안 프레임 다수결. 빈 칸은 직전 칸 값."""
    out, prev = [], labels[0] if labels else 'away'
    j = bisect.bisect_left(times, start)
    for i in range(nbins):
        hi = start + i + 1
        c = Counter()
        while j < len(times) and times[j] < hi:
            c[labels[j]] += 1
            j += 1
        if c:
            top = max(c.values())
            prev = next(lab for lab in reversed(labels[j - sum(c.values()):j]) if c[lab] == top)  # 동률이면 나중 값
        out.append(prev)
    return out


def bin_gt(gt, start, nbins):
    times = [ts for ts, _ in gt]
    out = []
    for i in range(nbins):
        k = bisect.bisect_right(times, start + i + 0.5) - 1
        out.append(gt[max(k, 0)][1])
    return out


# ---------------------------------------------------------------------- 지표
def segments(bins, label):
    return [(a, b) for lab, a, b in runs(bins) if lab == label]


def overlaps(seg, others):
    return any(a < seg[1] and seg[0] < b for a, b in others)


def ratio(num, den):
    return num / den if den else None


def compare(gt, pred):
    conf = {g: {p: 0 for p in LABELS} for g in LABELS}
    for g, p in zip(gt, pred):
        conf[g][p] += 1
    focus_gt, focus_pred = gt.count('study'), pred.count('study')
    tp = conf['phone']['phone']
    gseg, pseg = segments(gt, 'phone'), segments(pred, 'phone')
    return {
        'focus_gt': focus_gt, 'focus_pred': focus_pred, 'err': focus_pred - focus_gt,
        'err_pct': ratio(100.0 * (focus_pred - focus_gt), focus_gt),
        'agree': ratio(sum(conf[lab][lab] for lab in LABELS), len(gt)), 'confusion': conf,
        'precision': ratio(tp, pred.count('phone')), 'recall': ratio(tp, gt.count('phone')),
        'seg_gt': len(gseg), 'seg_pred': len(pseg),
        'seg_precision': ratio(sum(overlaps(s, gseg) for s in pseg), len(pseg)),
        'seg_recall': ratio(sum(overlaps(s, pseg) for s in gseg), len(gseg)),
    }


def latencies(gt, times, live, start, end, collapse=lambda lab: lab):
    """정답 전환 시각 → 실시간 state 가 새 라벨이 될 때까지(초). 이미 먼저 바뀌었으면 음수, 다음 전환까지 못 따라오면 None."""
    labels = [(ts, collapse(lab)) for ts, lab in gt]
    trans = [(labels[k][0], labels[k - 1][1], labels[k][1]) for k in range(1, len(labels))
             if labels[k][1] != labels[k - 1][1]]
    live = [collapse(lab) for lab in live]
    out = []
    for idx, (t, prev, new) in enumerate(trans):
        if not start <= t <= end:
            continue
        prev_t = trans[idx - 1][0] if idx else start
        next_t = trans[idx + 1][0] if idx + 1 < len(trans) else end
        j = bisect.bisect_left(times, t)
        lat = None
        if j < len(times) and live[j] == new:
            while j > 0 and live[j - 1] == new and times[j - 1] > prev_t:
                j -= 1
            lat = times[j] - t
        else:
            while j < len(times) and times[j] < next_t:
                if live[j] == new:
                    lat = times[j] - t
                    break
                j += 1
        out.append({'kind': f'{prev}→{new}', 'at': t, 'latency': lat})
    return out


def latency_table(items):
    by = {}
    for it in items:
        by.setdefault(it['kind'], []).append(it['latency'])
    rows = []
    for kind, vals in by.items():
        ok = [v for v in vals if v is not None]
        rows.append({'kind': kind, 'count': len(vals), 'detected': len(ok),
                     'mean': statistics.mean(ok) if ok else None,
                     'median': statistics.median(ok) if ok else None,
                     'max': max(ok) if ok else None})
    return rows


def evaluate(frames, gt, phone_gap=params.DEFAULT_PHONE_GAP_SEC):
    if not frames or not gt:
        raise ValueError('빈 로그')
    start, end = max(frames[0].ts, gt[0][0]), min(frames[-1].ts, gt[-1][0])
    nbins = int(end - start)
    if nbins <= 0:
        raise ValueError('두 로그의 시간 범위가 겹치지 않습니다')
    times = [fr.ts for fr in frames]
    live, corrected = correct_labels(frames, phone_gap)
    gt_bins = bin_gt(gt, start, nbins)
    preds = {
        'manual': ['study'] * nbins,
        'face': bin_frames(times, face_only(corrected), start, nbins),
        'face_phone': bin_frames(times, corrected, start, nbins),
    }
    lat = {
        'manual': None,
        'face': latencies(gt, times, face_only(live), start, end, collapse=lambda lab: 'study' if lab == 'phone' else lab),
        'face_phone': latencies(gt, times, live, start, end),
    }
    methods = []
    for key, name in (('manual', '수동 타이머'), ('face', '얼굴만'), ('face_phone', '얼굴+폰')):
        m = compare(gt_bins, preds[key])
        m.update(key=key, name=name, latencies=lat[key])
        ok = [it['latency'] for it in lat[key] or [] if it['latency'] is not None]
        m['lat_mean'] = statistics.mean(ok) if ok else None
        m['lat_missed'] = sum(it['latency'] is None for it in lat[key]) if lat[key] is not None else None
        methods.append(m)
    in_range = [fr for fr in frames if start <= fr.ts <= end]
    return {'start': start, 'end': end, 'nbins': nbins, 'frames': len(in_range),
            'fps': len(in_range) / (end - start), 'phone_gap': phone_gap,
            'gt_bins': gt_bins, 'preds': preds, 'methods': methods}


# ---------------------------------------------------------------------- 출력
def f1(v, suffix=''):
    return '-' if v is None else f'{v:.1f}{suffix}'


def pct(v):
    return '-' if v is None else f'{100 * v:.1f}%'


def hms(ts):
    return datetime.fromtimestamp(ts).strftime('%H:%M:%S')


def summary_rows(rep):
    rows = []
    for m in rep['methods']:
        lat = '-' if m['lat_mean'] is None and m['lat_missed'] is None else f1(m['lat_mean'])
        if m['lat_missed']:
            lat += f' (미감지 {m["lat_missed"]})'
        rows.append([m['name'], str(m['focus_gt']), str(m['focus_pred']), f'{m["err"]:+d}', f1(m['err_pct'], '%'),
                     pct(m['agree']), pct(m['precision']), pct(m['recall']), lat])
    return rows


SUMMARY_HEAD = ['비교군', '정답 순공(초)', '측정 순공(초)', '오차(초)', '오차(%)', '상태 일치율',
                '딴짓 정밀도', '딴짓 재현율', '평균 감지 지연(초)']
LAT_HEAD = ['전환', '횟수', '감지', '평균(초)', '중앙값(초)', '최대(초)']


def confusion_rows(m):
    return [[f'정답 {KO[g]}'] + [str(m['confusion'][g][p]) for p in LABELS] for g in LABELS]


def lat_rows(m):
    return [[r['kind'], str(r['count']), str(r['detected']), f1(r['mean']), f1(r['median']), f1(r['max'])]
            for r in latency_table(m['latencies'] or [])]


def dwidth(s):
    return sum(2 if unicodedata.east_asian_width(c) in 'WF' else 1 for c in s)


def text_table(head, rows):
    widths = [max(dwidth(r[i]) for r in [head] + rows) for i in range(len(head))]
    line = lambda r: '  '.join(c + ' ' * (w - dwidth(c)) for c, w in zip(r, widths))  # noqa: E731
    return [line(head), '  '.join('-' * w for w in widths)] + [line(r) for r in rows]


def md_table(head, rows):
    return ['| ' + ' | '.join(head) + ' |', '|' + '---|' * len(head)] + ['| ' + ' | '.join(r) + ' |' for r in rows]


def by_key(rep, key):
    return next(m for m in rep['methods'] if m['key'] == key)


def render_console(rep, edge_path, gt_path):
    main = by_key(rep, 'face_phone')
    out = [f'Edge {edge_path}  ·  정답 {gt_path}',
           f'평가 구간 {hms(rep["start"])} ~ {hms(rep["end"])}  ({rep["nbins"]}초, {rep["frames"]}프레임, {rep["fps"]:.1f} FPS)', '']
    out += ['[비교군 요약]'] + text_table(SUMMARY_HEAD, summary_rows(rep)) + ['']
    out += ['[혼동표 · 얼굴+폰 (초, 행=정답 열=측정)]'] + text_table([''] + [KO[p] for p in LABELS], confusion_rows(main)) + ['']
    out += ['[감지 지연 · 얼굴+폰 (실시간 표시 기준)]'] + (text_table(LAT_HEAD, lat_rows(main)) if main['latencies'] else ['(전환 없음)'])
    out += ['', f'딴짓 구간: 정답 {main["seg_gt"]}개 · 측정 {main["seg_pred"]}개 · '
                f'구간 정밀도 {pct(main["seg_precision"])} · 구간 재현율 {pct(main["seg_recall"])}']
    return '\n'.join(out)


def render_md(rep, edge_path, gt_path, png_name=None):
    main = by_key(rep, 'face_phone')
    out = [f'# 측정 정확도 평가 — {datetime.fromtimestamp(rep["start"]):%Y-%m-%d %H:%M}', '',
           f'- Edge 로그: `{edge_path}` ({rep["frames"]}프레임, {rep["fps"]:.1f} FPS)',
           f'- 정답 로그: `{gt_path}`',
           f'- 평가 구간: {hms(rep["start"])} ~ {hms(rep["end"])} ({rep["nbins"]}초, 1초 단위)',
           f'- 보정 파라미터: PHONE_GAP_SEC={rep["phone_gap"]:g}',
           f'- Edge 판정 기준 (이 PC 의 환경변수/기본값): PHONE_CLASSES={",".join(params.phone_classes())} · '
           f'PHONE_SEC={params.phone_sec():g} · PHONE_END_SEC={params.phone_end_sec():g}', '',
           '## 비교군 요약', ''] + md_table(SUMMARY_HEAD, summary_rows(rep))
    for m in rep['methods']:
        out += ['', f'## 혼동표 — {m["name"]} (초, 행=정답 열=측정)', '']
        out += md_table([''] + [KO[p] for p in LABELS], confusion_rows(m))
    out += ['', '## 감지 지연 — 얼굴+폰 (실시간 표시 기준)', '']
    out += md_table(LAT_HEAD, lat_rows(main)) if main['latencies'] else ['전환 없음']
    out += ['', '## 딴짓 구간 — 얼굴+폰', '',
            f'- 1초 단위: 정밀도 {pct(main["precision"])} · 재현율 {pct(main["recall"])}',
            f'- 구간 단위 (겹치면 일치): 정답 {main["seg_gt"]}개 · 측정 {main["seg_pred"]}개 · '
            f'정밀도 {pct(main["seg_precision"])} · 재현율 {pct(main["seg_recall"])}']
    if png_name:
        out += ['', '## 타임라인 (정답 vs 측정)', '', f'![timeline]({png_name})']
    out += ['', '## 정의', '',
            '- 순공 = 공부(study / PRESENT) 칸 수. 오차 = 측정 − 정답',
            '- 측정(얼굴만·얼굴+폰)은 Edge 세션 결과 기준: 딴짓은 휴대폰 첫~마지막 검출로, 세션 종료는 마지막 얼굴 인식으로 보정',
            '- 감지 지연 = 정답 전환 시각 → 실시간 state 가 새 상태가 된 시각. 음수는 정답 키 입력보다 먼저 바뀐 경우, 미감지는 다음 전환까지 못 따라온 경우',
            '- 수동 타이머 = 평가 구간 전체를 공부로 기록. 얼굴만 = 얼굴+폰 결과에서 딴짓을 공부로 간주', '']
    return '\n'.join(out)


def plot(rep, path):
    """정답 vs 측정(얼굴+폰) 타임라인 PNG. matplotlib 없으면 False."""
    try:
        import matplotlib
        matplotlib.use('Agg')
        import matplotlib.pyplot as plt
    except ImportError:
        return False
    level = {'away': 0, 'phone': 1, 'study': 2}
    x = list(range(rep['nbins']))
    fig, axes = plt.subplots(2, 1, figsize=(12, 3.6), sharex=True)
    for ax, (title, bins) in zip(axes, (('ground truth', rep['gt_bins']), ('measured (face+phone)', rep['preds']['face_phone']))):
        ax.step(x, [level[b] for b in bins], where='post', lw=1.5)
        ax.set_yticks([0, 1, 2], ['away', 'phone', 'study'])
        ax.set_ylim(-0.4, 2.4)
        ax.set_title(title, fontsize=10, loc='left')
        ax.grid(axis='x', alpha=0.3)
    axes[-1].set_xlabel(f'seconds from {hms(rep["start"])}')
    fig.tight_layout()
    fig.savefig(path, dpi=120)
    plt.close(fig)
    return True


def main(argv=None):
    ap = argparse.ArgumentParser(description='Edge 프레임 로그 vs 정답 로그 정확도 평가')
    ap.add_argument('edge_csv', nargs='?', help='logs/edge_*.csv (생략 시 최근 쌍)')
    ap.add_argument('gt_csv', nargs='?', help='logs/gt_*.csv')
    ap.add_argument('--log-dir', default=str(default_log_dir()), help='최근 쌍을 찾을 폴더 (기본 LOG_DIR 또는 Edge_System/logs)')
    ap.add_argument('--out-dir', default=None, help='결과 md/png 폴더 (기본 --log-dir)')
    ap.add_argument('--phone-gap', type=float, default=params.phone_gap_sec(),
                    help='휴대폰 연속 검출로 볼 최대 끊김(초), Edge PHONE_GAP_SEC 과 같게')
    ap.add_argument('--no-plot', action='store_true', help='타임라인 PNG 생략')
    args = ap.parse_args(argv)
    if (args.edge_csv is None) != (args.gt_csv is None):
        ap.error('edge_csv 와 gt_csv 는 함께 지정하거나 함께 생략하세요')
    try:
        edge_path, gt_path = ((Path(args.edge_csv), Path(args.gt_csv)) if args.edge_csv
                              else find_latest_pair(args.log_dir))
        rep = evaluate(read_edge(edge_path), read_gt(gt_path), args.phone_gap)
    except (FileNotFoundError, ValueError) as e:
        print(f'[eval] {e}', file=sys.stderr)
        return 1

    md_path = new_log_path('eval', args.out_dir or args.log_dir, ext='.md')
    png_path = md_path.with_suffix('.png')
    png_ok = not args.no_plot and plot(rep, png_path)
    md_path.write_text(render_md(rep, edge_path, gt_path, png_path.name if png_ok else None), encoding='utf-8')
    print(render_console(rep, edge_path, gt_path))
    print(f'\n[eval] {md_path}' + (f' · {png_path}' if png_ok else ''))
    return 0


if __name__ == '__main__':
    sys.exit(main())
