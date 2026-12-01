package com.example.mw_project

import com.example.mw_project.calendar.CalendarLogic
import com.example.mw_project.calendar.YearMonth
import com.example.mw_project.data.parseMonthlyStats
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test

/** C3 달력 히트맵: 월 계산 · 4단계 색 기준 · /api/stats/monthly/ 파싱. */
class CalendarTest {
    @Test
    fun yearMonth_prevNextAcrossYear() {
        assertEquals(YearMonth(2026, 11), YearMonth(2026, 12).prev())
        assertEquals(YearMonth(2027, 1), YearMonth(2026, 12).next())
        assertEquals(YearMonth(2025, 12), YearMonth(2026, 1).prev())
        assertEquals("2026-01", YearMonth(2026, 1).key)
        assertEquals("2026년 12월", YearMonth(2026, 12).label)
        assertEquals("2026-12-05", YearMonth(2026, 12).date(5))
        assertEquals(YearMonth(2026, 12), YearMonth.of("2026-12-31"))
    }

    @Test
    fun yearMonth_lengthAndFirstWeekday() {
        assertEquals(31, YearMonth(2026, 12).lengthOfMonth)
        assertEquals(28, YearMonth(2026, 2).lengthOfMonth)
        assertEquals(29, YearMonth(2028, 2).lengthOfMonth)
        assertEquals(2, YearMonth(2026, 12).firstWeekday)   // 2026-12-01 = 화요일
        assertEquals(5, YearMonth(2027, 1).firstWeekday)    // 2027-01-01 = 금요일 (일=0)
    }

    @Test
    fun grid_padsToFullWeeks() {
        val g = CalendarLogic.grid(YearMonth(2026, 12))
        assertEquals(35, g.size)
        assertNull(g[0]); assertNull(g[1])
        assertEquals(1, g[2])
        assertEquals(31, g[32])
        assertNull(g[34])
        // 2026-02: 1일 = 일요일, 28일 → 정확히 4주
        assertEquals((1..28).toList(), CalendarLogic.grid(YearMonth(2026, 2)))
    }

    @Test
    fun heatLevel_fourSteps() {
        assertEquals(0, CalendarLogic.heatLevel(0.0))
        assertEquals(1, CalendarLogic.heatLevel(60.0))
        assertEquals(1, CalendarLogic.heatLevel(3599.0))
        assertEquals(2, CalendarLogic.heatLevel(3600.0))
        assertEquals(3, CalendarLogic.heatLevel(7200.0))
        assertEquals(3, CalendarLogic.heatLevel(14399.0))
        assertEquals(4, CalendarLogic.heatLevel(14400.0))
        assertEquals(4, CalendarLogic.heatLevel(50000.0))
    }

    @Test
    fun dayTitleAndHm() {
        assertEquals("12월 5일 (토)", CalendarLogic.dayTitle("2026-12-05"))
        assertEquals("41h 20m", CalendarLogic.hm(41 * 3600.0 + 20 * 60))
        assertEquals("45m", CalendarLogic.hm(45 * 60.0))
    }

    @Test
    fun parseMonthly_matchesServerResponse() {
        val json = """{"month": "2026-12",
            "days": [{"date": "2026-12-01", "focus_sec": 0.0, "present_sec": 0.0, "distracted_sec": 0.0, "sessions": 0},
                     {"date": "2026-12-03", "focus_sec": 4000.0, "present_sec": 4600.0, "distracted_sec": 600.0, "sessions": 2}],
            "total_focus_sec": 4000.0, "max_focus_sec": 4000.0, "active_days": 1}"""
        val m = parseMonthlyStats(json)
        assertEquals("2026-12", m.month)
        assertEquals(2, m.days.size)
        assertEquals(4000.0, m.day("2026-12-03")!!.focusSec, 0.0)
        assertEquals(2, m.day("2026-12-03")!!.sessions)
        assertEquals(4000.0 / 4600.0, m.day("2026-12-03")!!.focusRate, 1e-9)
        assertEquals(0.0, m.day("2026-12-01")!!.focusRate, 0.0)
        assertNull(m.day("2026-12-02"))
        assertEquals(1, m.activeDays)
        assertEquals(4000.0, m.totalFocusSec, 0.0)
    }
}
