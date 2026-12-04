package com.example.mw_project.home

import java.text.SimpleDateFormat
import java.util.Locale
import kotlin.math.roundToInt

/** 화면 표시용 포맷 (순수 함수 → 단위 테스트). */
object Format {
    /** 큰 숫자 표시용 (시, 분). 2h 13m → (2, 13) */
    fun hoursMinutes(sec: Double): Pair<Int, Int> {
        val total = (sec / 60).toInt()
        return total / 60 to total % 60
    }

    /** "1시간 5분" / "13분" / "40초" */
    fun duration(sec: Double): String {
        val s = sec.roundToInt().coerceAtLeast(0)
        val h = s / 3600
        val m = s % 3600 / 60
        return when {
            h > 0 && m > 0 -> "${h}시간 ${m}분"
            h > 0 -> "${h}시간"
            m > 0 -> "${m}분"
            else -> "${s}초"
        }
    }

    /** 세션 오른쪽 숫자: "52분", 1분 미만은 "40초" */
    fun minutes(sec: Double): String {
        val s = sec.roundToInt().coerceAtLeast(0)
        return if (s < 60) "${s}초" else "${(s / 60.0).roundToInt()}분"
    }

    /** 0.8712 → "87%" */
    fun percent(rate: Double): String = "${(rate.coerceIn(0.0, 1.0) * 100).roundToInt()}%"

    /** 목표 달성률 — 100% 를 넘으면 넘은 값 그대로 (예: 150%) */
    fun percentUncapped(rate: Double): String = "${(rate.coerceAtLeast(0.0) * 100).roundToInt()}%"

    /** 목표 선택: 분 → "2시간 30분" · "40분" · "목표 없음"(0) */
    fun goalLabel(minutes: Int): String = when {
        minutes <= 0 -> "목표 없음"
        minutes % 60 == 0 -> "${minutes / 60}시간"
        minutes < 60 -> "${minutes}분"
        else -> "${minutes / 60}시간 ${minutes % 60}분"
    }

    /** ISO 8601 "2026-11-28T09:05:30.123+09:00" → "09:05" (서버가 보낸 현지 시각 그대로) */
    fun clock(iso: String): String = if (iso.length >= 16 && iso[10] == 'T') iso.substring(11, 16) else iso

    /** ISO 8601 → "2026-11-28" */
    fun dateOf(iso: String): String = iso.take(10)

    /** "2026-11-30" → "11월 30일 월요일" (실패 시 원문) */
    fun koreanDate(date: String): String = try {
        val d = SimpleDateFormat("yyyy-MM-dd", Locale.US).parse(date)!!
        SimpleDateFormat("M월 d일 EEEE", Locale.KOREAN).format(d)
    } catch (e: Exception) {
        date
    }

    /** 4210초 → "01:10:10" */
    fun hms(sec: Double): String {
        val s = sec.toLong().coerceAtLeast(0)
        return "%02d:%02d:%02d".format(s / 3600, s % 3600 / 60, s % 60)
    }

    enum class LiveKind { STUDY, DISTRACTED, AWAY, WAITING, OFFLINE }

    /** 실시간 상태 표시 (목업 "● 재석 중 · 00:42:10"). Edge 꺼짐 / 대기 중 / 카메라 켜는 중 / 공부 중 / 딴짓 / 자리 비움
     *  Edge 실행기가 대기 중이면 상태 보고(measuring=false)만 오고, 측정을 켠 직후에는 카메라가 켜지는 중이다. */
    fun live(s: com.example.mw_project.data.LiveStatus?): Pair<String, LiveKind> = when {
        s == null || !s.online -> "Edge 꺼짐" to LiveKind.OFFLINE
        !s.measuring -> (if (s.enabled) "카메라 켜는 중…" else "대기 중") to LiveKind.WAITING
        s.state == "PRESENT" -> "● 공부 중 · ${hms(s.presentSec)}" to LiveKind.STUDY
        s.state == "DISTRACTED" -> "● 딴짓 중 · ${hms(s.presentSec)}" to LiveKind.DISTRACTED
        else -> "자리 비움" to LiveKind.AWAY
    }

    const val EDGE_OFF_WARNING = "Edge 가 꺼져 있어 측정되지 않아요. PC 에서 start_focus.bat 을 실행하세요"

    /** 측정을 켰는데(또는 켜져 있는데) Edge 가 OFFLINE(서버 기준 15초 넘게 보고 없음) → 경고 문구, 아니면 null.
     *  measuring: 이 화면의 토글 값 (방금 누른 값이 바로 반영), null 이면 서버 enabled. 상태를 아직 못 받았으면 경고 안 함. */
    fun edgeOffWarning(measuring: Boolean?, s: com.example.mw_project.data.LiveStatus?): String? {
        if (s == null || s.online) return null
        return if (measuring ?: s.enabled) EDGE_OFF_WARNING else null
    }

    /** 세션 날짜 라벨: 오늘이면 "오늘", 아니면 "11/28" */
    fun dayLabel(iso: String, today: String): String {
        val d = dateOf(iso)
        if (d == today) return "오늘"
        return if (d.length == 10) "${d.substring(5, 7).trimStart('0')}/${d.substring(8, 10).trimStart('0')}" else d
    }
}
