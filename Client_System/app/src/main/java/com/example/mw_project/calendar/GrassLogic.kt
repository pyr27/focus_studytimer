package com.example.mw_project.calendar

import com.example.mw_project.data.GrassDay
import com.example.mw_project.data.GrassStats

/** 잔디 열(주) 하나: 일~토 7칸 (오늘 뒤는 null) + 위에 붙일 월 표시 ("12월", 없으면 ""). */
data class GrassColumn(val cells: List<GrassDay?>, val month: String)

/** 스터디 잔디 계산 (Compose 비의존 → 단위 테스트). 색 단계는 달력과 같은 CalendarLogic.heatLevel. */
object GrassLogic {
    /** 서버가 일요일부터 보내므로 7개씩 끊으면 열. 월 표시는 1일이 든 열 (첫 열은 다음 월 표시와 안 겹치면 시작 월). */
    fun columns(stats: GrassStats): List<GrassColumn> {
        val cols = stats.days.chunked(7).map { week ->
            val cells = week + List(7 - week.size) { null }
            val first = week.firstOrNull { it.date.endsWith("-01") }
            GrassColumn(cells, first?.let { monthLabel(it.date) } ?: "")
        }
        if (cols.isNotEmpty() && cols[0].month.isEmpty() && cols.drop(1).take(2).all { it.month.isEmpty() }) {
            return listOf(cols[0].copy(month = monthLabel(cols[0].cells.first()!!.date))) + cols.drop(1)
        }
        return cols
    }

    private fun monthLabel(date: String) = "${date.substring(5, 7).toInt()}월"

    /** "2026-12-04", 7800초 → "12월 4일 · 순공 2시간 10분" (웹 대시보드 칸 설명과 같은 문구) */
    fun label(day: GrassDay): String {
        val m = day.date.substring(5, 7).toInt()
        val d = day.date.substring(8, 10).toInt()
        return "${m}월 ${d}일 · 순공 ${koDuration(day.focusSec)}"
    }

    /** 분 단위: "2시간 10분" · "2시간" · "45분" · "0분" */
    fun koDuration(sec: Double): String {
        val minutes = (sec / 60).toLong().coerceAtLeast(0)
        val h = minutes / 60
        val m = minutes % 60
        return when {
            h > 0 && m > 0 -> "${h}시간 ${m}분"
            h > 0 -> "${h}시간"
            else -> "${m}분"
        }
    }

    /** "최근 26주 총 순공 41시간 20분 · 공부한 날 9일 · 연속 공부 3일" */
    fun summary(stats: GrassStats): String =
        "최근 ${stats.weeks}주 총 순공 ${koDuration(stats.totalFocusSec)} · 공부한 날 ${stats.activeDays}일 · " +
            "연속 공부 ${stats.streakDays}일"
}
