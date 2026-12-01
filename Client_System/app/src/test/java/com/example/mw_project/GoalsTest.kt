package com.example.mw_project

import com.example.mw_project.data.parseBadges
import com.example.mw_project.data.parseGoal
import com.example.mw_project.home.Format
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 일일 목표 · 뱃지 응답 파싱 (Service_System/study/goals.py) + 표시 형식 (#20) */
class GoalsTest {
    @Test
    fun goal() {
        val g = parseGoal("""{"date": "2026-12-01", "goal_sec": 7200, "focus_sec": 5400.0, "rate": 0.75, "achieved": false, "streak": 2}""")
        assertEquals(7200, g.goalSec)
        assertEquals(0.75, g.rate!!, 1e-9)
        assertFalse(g.achieved)
        assertEquals(2, g.streak)
        val none = parseGoal("""{"date": "2026-12-01", "goal_sec": null, "focus_sec": 0, "rate": null, "achieved": false, "streak": 0}""")
        assertNull(none.goalSec)
        assertNull(none.rate)
    }

    @Test
    fun badges() {
        val b = parseBadges("""{"badges": [
            {"code": "first_session", "name": "첫 측정", "description": "…", "earned": true, "earned_at": "2026-12-01T10:00:00+09:00"},
            {"code": "streak3", "name": "3일 연속 목표 달성", "description": "…", "earned": false, "earned_at": null}], "streak": 1}""")
        assertEquals(listOf("first_session", "streak3"), b.badges.map { it.code })
        assertTrue(b.badges[0].earned)
        assertNull(b.badges[1].earnedAt)
        assertEquals(1, b.streak)
    }

    @Test
    fun format() {
        assertEquals("150%", Format.percentUncapped(1.5))
        assertEquals("100%", Format.percent(1.5))
        assertEquals("목표 없음", Format.goalLabel(0))
        assertEquals("40분", Format.goalLabel(40))
        assertEquals("2시간", Format.goalLabel(120))
        assertEquals("2시간 30분", Format.goalLabel(150))
    }
}
