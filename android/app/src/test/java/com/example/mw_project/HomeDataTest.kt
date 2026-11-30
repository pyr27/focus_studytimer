package com.example.mw_project

import com.example.mw_project.data.parseDailyStats
import com.example.mw_project.data.parseSessions
import com.example.mw_project.home.Format
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertTrue
import org.junit.Test

/** 서버 응답 형식(docs/api.md, server/study) 파싱과 화면 포맷 단위 테스트. */
class HomeDataTest {
    @Test
    fun parseDailyStats_matchesServerResponse() {
        val json = """{"date": "2026-11-28", "present_sec": 5400.0, "distracted_sec": 600.0,
            "focus_sec": 4800.0, "sessions": 2, "focus_rate": 0.8889}"""
        val s = parseDailyStats(json)
        assertEquals("2026-11-28", s.date)
        assertEquals(5400.0, s.presentSec, 0.0)
        assertEquals(600.0, s.distractedSec, 0.0)
        assertEquals(4800.0, s.focusSec, 0.0)
        assertEquals(2, s.sessions)
        assertEquals(0.8889, s.focusRate, 1e-9)
        assertFalse(s.isEmpty)
    }

    @Test
    fun parseDailyStats_emptyDay() {
        val s = parseDailyStats("""{"date":"2026-11-30","present_sec":0.0,"distracted_sec":0.0,"focus_sec":0.0,"sessions":0,"focus_rate":0.0}""")
        assertTrue(s.isEmpty)
    }

    @Test
    fun parseSessions_arrayAndPaginated() {
        val item = """{"id": 12, "client_uuid": "6f1c2a7e-3b7d-4c55-9a1e-2f0d8b3c4e11",
            "started_at": "2026-11-28T09:00:00+09:00", "ended_at": "2026-11-28T09:50:00+09:00",
            "present_sec": 3000.0, "distracted_sec": 600.0, "focus_sec": 2400.0, "focus_rate": 0.8,
            "created_at": "2026-11-28T09:50:01.123456+09:00"}"""
        val list = parseSessions("[$item]")
        assertEquals(1, list.size)
        assertEquals(12, list[0].id)
        assertEquals(2400.0, list[0].focusSec, 0.0)
        assertEquals(list, parseSessions("""{"count":1,"results":[$item]}"""))
        assertEquals(0, parseSessions("[]").size)
    }

    @Test
    fun format() {
        assertEquals(2 to 13, Format.hoursMinutes(2 * 3600 + 13 * 60 + 59.0))
        assertEquals("1시간 5분", Format.duration(3900.0))
        assertEquals("2시간", Format.duration(7200.0))
        assertEquals("13분", Format.duration(780.4))
        assertEquals("40초", Format.duration(40.0))
        assertEquals("52분", Format.minutes(3120.0))
        assertEquals("40초", Format.minutes(40.2))
        assertEquals("87%", Format.percent(0.8712))
        assertEquals("100%", Format.percent(1.3))
        assertEquals("09:05", Format.clock("2026-11-28T09:05:30.123+09:00"))
        assertEquals("2026-11-28", Format.dateOf("2026-11-28T09:05:30+09:00"))
        assertEquals("11월 30일 월요일", Format.koreanDate("2026-11-30"))
        assertEquals("오늘", Format.dayLabel("2026-11-30T09:00:00+09:00", "2026-11-30"))
        assertEquals("11/8", Format.dayLabel("2026-11-08T09:00:00+09:00", "2026-11-30"))
    }
}
