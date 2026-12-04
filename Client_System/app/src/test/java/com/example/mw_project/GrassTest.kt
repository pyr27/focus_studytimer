package com.example.mw_project

import com.example.mw_project.calendar.CalendarLogic
import com.example.mw_project.calendar.GrassLogic
import com.example.mw_project.calendar.YearMonth
import com.example.mw_project.data.GrassDay
import com.example.mw_project.data.GrassStats
import com.example.mw_project.data.parseGrassStats
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Test
import java.util.Calendar
import java.util.GregorianCalendar

/** 스터디 잔디: /api/stats/grass/ 파싱 · 열(주) 나누기 · 월 표시 · 칸 설명 · 요약 문구. */
class GrassTest {
    /** start(일요일) ~ end 날짜 목록 (서버와 같은 모양) */
    private fun days(start: String, count: Int, focus: (Int) -> Double = { 0.0 }): List<GrassDay> {
        val ym = YearMonth.of(start)
        val cal = GregorianCalendar(ym.year, ym.month - 1, start.substring(8, 10).toInt())
        return (0 until count).map { i ->
            val d = "%04d-%02d-%02d".format(cal.get(Calendar.YEAR), cal.get(Calendar.MONTH) + 1, cal.get(Calendar.DAY_OF_MONTH))
            cal.add(Calendar.DAY_OF_MONTH, 1)
            GrassDay(d, focus(i))
        }
    }

    private fun stats(list: List<GrassDay>, weeks: Int = 26) =
        GrassStats(weeks, list.first().date, list.last().date, list, list.sumOf { it.focusSec },
            list.count { it.focusSec >= 1 }, 0)

    @Test
    fun parse_fullResponse() {
        val json = """{"weeks": 26, "start": "2026-06-07", "end": "2026-12-04",
            "days": [{"date": "2026-06-07", "focus_sec": 0.0, "level": 0},
                     {"date": "2026-06-08", "focus_sec": 7800.0, "level": 3}],
            "total_focus_sec": 7800.0, "active_days": 1, "streak_days": 3, "max_focus_sec": 7800.0,
            "level_bounds_sec": [3600, 7200, 14400]}"""
        val g = parseGrassStats(json)
        assertEquals(26, g.weeks)
        assertEquals("2026-06-07", g.start)
        assertEquals("2026-12-04", g.end)
        assertEquals(2, g.days.size)
        assertEquals(7800.0, g.days[1].focusSec, 0.0)
        assertEquals(7800.0, g.totalFocusSec, 0.0)
        assertEquals(1, g.activeDays)
        assertEquals(3, g.streakDays)
    }

    @Test
    fun parse_missingSummaryFieldsFallsBack() {
        val g = parseGrassStats("""{"days": [{"date": "2026-11-29", "focus_sec": 600}, {"date": "2026-11-30"}]}""")
        assertEquals(1, g.weeks)
        assertEquals("2026-11-29", g.start)
        assertEquals("2026-11-30", g.end)
        assertEquals(600.0, g.totalFocusSec, 0.0)
        assertEquals(1, g.activeDays)
        assertEquals(0, g.streakDays)
    }

    @Test
    fun columns_weeksOfSevenStartingSunday_todayLast() {
        val list = days("2026-06-07", 25 * 7 + 6)                         // 26주, 이번 주는 일~금 (서버 26주 응답과 같은 길이)
        val cols = GrassLogic.columns(stats(list))
        assertEquals(26, cols.size)
        cols.forEach { assertEquals(7, it.cells.size) }
        assertEquals("2026-06-07", cols[0].cells[0]!!.date)               // 행 0 = 일요일
        assertEquals("2026-12-04", cols.last().cells[5]!!.date)           // 마지막 열 = 이번 주, 금요일 = 오늘
        assertNull(cols.last().cells[6])                                  // 토요일(내일)은 빈칸
    }

    @Test
    fun columns_monthLabelsOnColumnWithFirstDay() {
        val cols = GrassLogic.columns(stats(days("2026-06-07", 25 * 7 + 6)))
        assertEquals(listOf("6월", "7월", "8월", "9월", "10월", "11월", "12월"), cols.map { it.month }.filter { it.isNotEmpty() })
        assertEquals("6월", cols[0].month)                                // 첫 열: 다음 월 표시와 안 겹쳐서 시작 월
        assertEquals("7월", cols[3].month)                                // 6/28 주에 7/1
    }

    @Test
    fun columns_firstLabelSkippedWhenNextMonthIsClose() {
        val cols = GrassLogic.columns(stats(days("2026-11-22", 14 + 6)))   // 11/22 주 → 11/29 주에 12/1
        assertEquals(listOf("", "12월", ""), cols.map { it.month })
    }

    @Test
    fun label_andDuration() {
        assertEquals("12월 4일 · 순공 2시간 10분", GrassLogic.label(GrassDay("2026-12-04", 7800.0)))
        assertEquals("1월 9일 · 순공 0분", GrassLogic.label(GrassDay("2027-01-09", 0.0)))
        assertEquals("2시간", GrassLogic.koDuration(7200.0))
        assertEquals("45분", GrassLogic.koDuration(2700.0))
        assertEquals("0분", GrassLogic.koDuration(59.0))
    }

    @Test
    fun summaryText() {
        val g = GrassStats(26, "2026-06-07", "2026-12-04", emptyList(), 148800.0, 9, 3)
        assertEquals("최근 26주 총 순공 41시간 20분 · 공부한 날 9일 · 연속 공부 3일", GrassLogic.summary(g))
    }

    @Test
    fun cellColorLevelsMatchCalendarAndServer() {
        // 서버 stats.grass_level 과 같은 기준 (1초 미만 0 · 1h · 2h · 4h)
        val cases = listOf(0.0 to 0, 0.9 to 0, 1.0 to 1, 3599.0 to 1, 3600.0 to 2, 7199.0 to 2, 7200.0 to 3, 14399.0 to 3, 14400.0 to 4)
        cases.forEach { (sec, level) -> assertEquals("$sec", level, CalendarLogic.heatLevel(sec)) }
    }
}
