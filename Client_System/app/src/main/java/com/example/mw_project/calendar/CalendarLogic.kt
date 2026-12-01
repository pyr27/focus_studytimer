package com.example.mw_project.calendar

import java.util.Calendar
import java.util.GregorianCalendar

/** 연-월 (minSdk 24 라 java.time 대신 직접 계산). month = 1..12 */
data class YearMonth(val year: Int, val month: Int) {
    init {
        require(month in 1..12) { "month=$month" }
    }

    /** API 파라미터 · 비교용 "2026-12" */
    val key: String get() = "%04d-%02d".format(year, month)

    /** 헤더 "2026년 12월" */
    val label: String get() = "${year}년 ${month}월"

    fun prev(): YearMonth = if (month == 1) YearMonth(year - 1, 12) else YearMonth(year, month - 1)
    fun next(): YearMonth = if (month == 12) YearMonth(year + 1, 1) else YearMonth(year, month + 1)

    val lengthOfMonth: Int
        get() = GregorianCalendar(year, month - 1, 1).getActualMaximum(Calendar.DAY_OF_MONTH)

    /** 1일의 요일 칸: 일=0 … 토=6 (달력은 일요일부터) */
    val firstWeekday: Int
        get() = GregorianCalendar(year, month - 1, 1).get(Calendar.DAY_OF_WEEK) - Calendar.SUNDAY

    fun date(day: Int): String = "%s-%02d".format(key, day)

    companion object {
        fun of(date: String): YearMonth = YearMonth(date.substring(0, 4).toInt(), date.substring(5, 7).toInt())

        fun now(cal: Calendar = Calendar.getInstance()): YearMonth =
            YearMonth(cal.get(Calendar.YEAR), cal.get(Calendar.MONTH) + 1)
    }
}

object CalendarLogic {
    /** 달력 칸: 앞쪽 빈칸(null) + 1..말일, 7 의 배수가 되도록 뒤쪽도 null 로 채운다. */
    fun grid(ym: YearMonth): List<Int?> {
        val cells = MutableList<Int?>(ym.firstWeekday) { null } + (1..ym.lengthOfMonth).toList()
        val tail = (7 - cells.size % 7) % 7
        return cells + List(tail) { null }
    }

    /**
     * 히트맵 4단계 (0 = 공부 안 한 날).
     * 1: 1시간 미만 · 2: 1~2시간 · 3: 2~4시간 · 4: 4시간 이상 (순공부시간 focus_sec 기준)
     */
    val LEVEL_BOUNDS_SEC = doubleArrayOf(3600.0, 7200.0, 14400.0)

    fun heatLevel(focusSec: Double): Int = when {
        focusSec < 1.0 -> 0
        focusSec < LEVEL_BOUNDS_SEC[0] -> 1
        focusSec < LEVEL_BOUNDS_SEC[1] -> 2
        focusSec < LEVEL_BOUNDS_SEC[2] -> 3
        else -> 4
    }

    /** "2026-12-05" → "12월 5일 (토)" */
    fun dayTitle(date: String): String {
        val ym = YearMonth.of(date)
        val d = date.substring(8, 10).toInt()
        val wd = GregorianCalendar(ym.year, ym.month - 1, d).get(Calendar.DAY_OF_WEEK) - Calendar.SUNDAY
        return "${ym.month}월 ${d}일 (${WEEKDAYS[wd]})"
    }

    /** 41h 20m 형식 (이달 총합) */
    fun hm(sec: Double): String {
        val m = (sec / 60).toLong().coerceAtLeast(0)
        return if (m >= 60) "${m / 60}h ${m % 60}m" else "${m}m"
    }

    val WEEKDAYS = listOf("일", "월", "화", "수", "목", "금", "토")
}
