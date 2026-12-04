"""스터디 잔디 GET /api/stats/grass/ + 웹 대시보드 잔디 카드 테스트."""
from datetime import date, timedelta
from unittest import mock

from django.utils import timezone
from rest_framework import status

from . import stats, web
from .test_stats import StatsTestBase, aware

TODAY = date(2026, 12, 4)          # 금요일 → 이번 주 일요일 11/29


def at(d, h=9):
    return aware(d.year, d.month, d.day, h)


class GrassLogicTest(StatsTestBase):
    def test_level_bounds_match_calendar(self):
        """앱 달력(CalendarLogic.heatLevel)과 같은 기준: 1초 미만 0 · 1h · 2h · 4h."""
        self.assertEqual(stats.GRASS_LEVEL_BOUNDS_SEC, (3600, 7200, 14400))
        cases = [(0, 0), (0.9, 0), (1, 1), (3599, 1), (3600, 2), (7199, 2), (7200, 3), (14399, 3), (14400, 4), (50000, 4)]
        for sec, level in cases:
            self.assertEqual(stats.grass_level(sec), level, sec)

    def test_start_is_sunday_weeks_ago(self):
        self.assertEqual(stats.grass_start(TODAY, 1), date(2026, 11, 29))
        self.assertEqual(stats.grass_start(TODAY, 26), date(2026, 11, 29) - timedelta(weeks=25))
        self.assertEqual(stats.grass_start(date(2026, 11, 29), 1), date(2026, 11, 29))   # 오늘이 일요일
        self.assertEqual(stats.grass_start(date(2026, 12, 5), 1), date(2026, 11, 29))    # 오늘이 토요일
        for weeks in (1, 26, 53):
            self.assertEqual(stats.grass_start(TODAY, weeks).weekday(), 6)

    def test_parse_weeks(self):
        self.assertEqual(stats.parse_weeks(None), 26)
        self.assertEqual(stats.parse_weeks(''), 26)
        self.assertEqual(stats.parse_weeks('53'), 53)
        for bad in ('0', '54', '-1', 'abc', '2.5'):
            with self.assertRaises(ValueError):
                stats.parse_weeks(bad)

    def test_summary_days_totals_and_streak(self):
        self.make_session(self.me, at(TODAY), 4000, 1000)                       # 오늘 3000
        self.make_session(self.me, at(TODAY - timedelta(days=1)), 8000)         # 어제 8000
        self.make_session(self.me, at(TODAY - timedelta(days=1), 21), 1000)     # 어제 +1000 = 9000
        self.make_session(self.me, at(TODAY - timedelta(days=2)), 600)          # 그제 600
        self.make_session(self.me, at(TODAY - timedelta(days=5)), 15000)        # 끊긴 뒤 (연속 아님)
        self.make_session(self.me, at(date(2026, 1, 1)), 99999)                 # 26주 밖 → 제외
        self.make_session(self.other, at(TODAY), 5000)                          # 타인 → 제외
        s = stats.grass_summary(self.me, 26, TODAY)
        self.assertEqual(s['start'], '2026-06-07')
        self.assertEqual(s['end'], '2026-12-04')
        self.assertEqual(len(s['days']), 25 * 7 + 6)                           # 이번 주는 일~금
        self.assertEqual(s['days'][0]['date'], '2026-06-07')
        by = {d['date']: d for d in s['days']}
        self.assertEqual((by['2026-12-04']['focus_sec'], by['2026-12-04']['level']), (3000.0, 1))
        self.assertEqual((by['2026-12-03']['focus_sec'], by['2026-12-03']['level']), (9000.0, 3))
        self.assertEqual(by['2026-11-29']['level'], 4)
        self.assertEqual(s['total_focus_sec'], 3000 + 9000 + 600 + 15000)
        self.assertEqual(s['active_days'], 4)
        self.assertEqual(s['streak_days'], 3)
        self.assertEqual(s['max_focus_sec'], 15000)
        self.assertEqual(s['level_bounds_sec'], [3600, 7200, 14400])

    def test_streak_counts_until_yesterday_when_today_empty(self):
        for k in (1, 2):
            self.make_session(self.me, at(TODAY - timedelta(days=k)), 600)
        self.assertEqual(stats.grass_summary(self.me, 26, TODAY)['streak_days'], 2)
        self.assertEqual(stats.grass_summary(self.me, 26, TODAY + timedelta(days=2))['streak_days'], 0)

    def test_streak_continues_before_window(self):
        """1주 잔디라도 연속 일수는 구간 앞까지 이어서 센다."""
        for k in range(0, 12):
            self.make_session(self.me, at(TODAY - timedelta(days=k)), 600)
        s = stats.grass_summary(self.me, 1, TODAY)
        self.assertEqual((len(s['days']), s['active_days'], s['streak_days']), (6, 6, 12))

    def test_tiny_sessions_do_not_count_as_study_day(self):
        self.make_session(self.me, at(TODAY), 0.4)
        s = stats.grass_summary(self.me, 26, TODAY)
        self.assertEqual((s['active_days'], s['streak_days'], s['days'][-1]['level']), (0, 0, 0))


@mock.patch('django.utils.timezone.localdate', return_value=TODAY)
class GrassApiTest(StatsTestBase):
    def test_requires_token(self, _):
        self.client.credentials()
        self.assertEqual(self.client.get('/api/stats/grass/').status_code, status.HTTP_401_UNAUTHORIZED)

    def test_default_26_weeks_and_max_53(self, _):
        res = self.client.get('/api/stats/grass/')
        self.assertEqual(res.status_code, status.HTTP_200_OK)
        self.assertEqual((res.data['weeks'], res.data['start'], len(res.data['days'])), (26, '2026-06-07', 181))
        res = self.client.get('/api/stats/grass/', {'weeks': 53})
        self.assertEqual((res.data['weeks'], len(res.data['days'])), (53, 52 * 7 + 6))

    def test_invalid_weeks_400(self, _):
        for bad in ('0', '54', 'x'):
            res = self.client.get('/api/stats/grass/', {'weeks': bad})
            self.assertEqual(res.status_code, status.HTTP_400_BAD_REQUEST, bad)
            self.assertIn('weeks', res.data)

    def test_only_my_sessions(self, _):
        self.make_session(self.me, at(TODAY), 3000)
        self.make_session(self.other, at(TODAY), 9000)
        self.assertEqual(self.client.get('/api/stats/grass/').data['total_focus_sec'], 3000.0)
        self.auth(self.other)
        self.assertEqual(self.client.get('/api/stats/grass/').data['total_focus_sec'], 9000.0)

    def test_cache_hit_then_invalidated_by_session_save(self, _):
        first = self.client.get('/api/stats/grass/')
        self.assertEqual(first['X-Cache'], 'MISS')
        with self.assertNumQueries(1):                                   # 토큰 확인뿐, 집계 쿼리 없음
            second = self.client.get('/api/stats/grass/')
        self.assertEqual((second['X-Cache'], second.data), ('HIT', first.data))
        self.assertEqual(self.client.get('/api/stats/grass/', {'weeks': 10})['X-Cache'], 'MISS')   # weeks 별 키

        self.auth(self.other)
        self.client.get('/api/stats/grass/')
        self.auth(self.me)
        start = timezone.make_aware(timezone.datetime(2026, 12, 4, 10))
        self.assertEqual(self.post_session(start, present=3000, distracted=600).status_code, status.HTTP_201_CREATED)
        res = self.client.get('/api/stats/grass/')                       # 세션 저장 → 내 캐시만 무효화
        self.assertEqual((res['X-Cache'], res.data['total_focus_sec']), ('MISS', 2400.0))
        self.auth(self.other)
        self.assertEqual(self.client.get('/api/stats/grass/')['X-Cache'], 'HIT')

    def test_new_day_recomputes(self, localdate):
        self.client.get('/api/stats/grass/')
        localdate.return_value = TODAY + timedelta(days=1)
        res = self.client.get('/api/stats/grass/')
        self.assertEqual((res['X-Cache'], res.data['end']), ('MISS', '2026-12-05'))

    def test_monthly_api_unchanged(self, _):
        self.make_session(self.me, at(TODAY), 3000)
        res = self.client.get('/api/stats/monthly/', {'month': '2026-12'})
        self.assertEqual(set(res.data), {'month', 'days', 'total_focus_sec', 'max_focus_sec', 'active_days'})
        self.assertEqual(set(res.data['days'][0]), {'date', 'focus_sec', 'present_sec', 'distracted_sec', 'sessions'})


class GrassWebTest(StatsTestBase):
    def test_ko_duration(self):
        self.assertEqual(web.ko_duration(7800), '2시간 10분')
        self.assertEqual(web.ko_duration(7200), '2시간')
        self.assertEqual(web.ko_duration(2700), '45분')
        self.assertEqual(web.ko_duration(0), '0분')

    def test_columns_weekday_rows_and_labels(self):
        self.make_session(self.me, at(TODAY), 7800)
        view = web.grass_view(stats.grass_summary(self.me, 26, TODAY))
        cols = view['columns']
        self.assertEqual(len(cols), 26)
        self.assertTrue(all(len(c['cells']) == 7 for c in cols))
        self.assertEqual(date.fromisoformat(cols[0]['cells'][0]['date']).weekday(), 6)   # 행 0 = 일요일
        last = cols[-1]['cells']
        self.assertEqual(last[5]['label'], '12월 4일 · 순공 2시간 10분')               # 금요일 칸
        self.assertIsNone(last[6])                                                      # 토요일(내일) 빈칸
        months = [c['month'] for c in cols if c['month']]
        self.assertEqual(months, ['6월', '7월', '8월', '9월', '10월', '11월', '12월'])
        self.assertEqual(view['total'], '2시간 10분')

    @mock.patch('django.utils.timezone.localdate', return_value=TODAY)
    def test_dashboard_shows_grass_card(self, _):
        self.make_session(self.me, at(TODAY), 7800)
        self.make_session(self.me, at(TODAY - timedelta(days=1)), 600)
        self.client.credentials()
        self.client.force_login(self.me)
        html = self.client.get('/dashboard/').content.decode()
        self.assertIn('스터디 잔디 · 최근 26주', html)
        self.assertIn('data-tip="12월 4일 · 순공 2시간 10분"', html)
        self.assertIn('data-tip="12월 3일 · 순공 10분"', html)
        self.assertIn('최근 26주 총 순공 <b>2시간 20분</b> · 공부한 날 <b>2일</b> · 연속 공부 <b>2일</b>', html)
        self.assertEqual(html.count(' data-tip="'), 181)                             # 6/7 ~ 12/4 (범례 칸 제외)

    def test_dashboard_card_order(self):
        """측정(가로 전체) → 오늘 순공 | 스터디 잔디 → 뱃지 | 착석 시간 구성 → 최근 세션(가로 전체)"""
        self.client.credentials()
        self.client.force_login(self.me)
        html = self.client.get('/dashboard/').content.decode()
        main = html[html.index('<main'):html.index('</main>')]
        order = ['<h3>측정</h3>', '오늘 순공부시간</h3>', 'id="grass-title"', '<h3>뱃지</h3>',
                 '<h3>착석 시간 구성</h3>', '<h3>최근 세션']
        pos = [main.index(k) for k in order]
        self.assertEqual(pos, sorted(pos))
        # 측정만 가로 전체, 오늘 순공 · 잔디는 한 칸씩 (900px 이상에서 나란히)
        self.assertIn('<section class="card span2 measure">', main)
        self.assertIn('<section class="card grass-card"', main)
        self.assertNotIn('span2 grass-card', main)
        # 뱃지 · 착석 시간 구성도 한 칸씩 나란히, 최근 세션만 가로 전체
        badge = main.rindex('<section', 0, main.index('<h3>뱃지</h3>'))
        self.assertTrue(main.startswith('<section class="card">', badge))
        self.assertIn('<section class="card seat">', main)
        recent = main.rindex('<section', 0, main.index('<h3>최근 세션'))
        self.assertTrue(main.startswith('<section class="card span2">', recent))
