package com.example.mw_project

import com.example.mw_project.data.Records
import com.example.mw_project.data.parsePosts
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 스터디 기록 목록 (/api_root/Post/ → 웹 /records/ 와 같은 표시) */
class RecordsTest {
    private val json = """[
      {"id": 1, "author": 3, "author_name": "me", "title": "DP 복습", "text": "점화식", "created_date": "…",
       "published_date": "2026-12-02T09:00:00+09:00", "image": "http://x/media/images/2026/12/02/a.jpg",
       "study_date": "2026-12-01", "sessions_focus_sec": 6720.0, "sessions": [
         {"id": 9, "started_at": "2026-12-01T16:45:00+09:00", "ended_at": "2026-12-01T17:58:00+09:00", "focus_sec": 4200.0},
         {"id": 8, "started_at": "2026-12-01T16:02:00+09:00", "ended_at": "2026-12-01T16:40:00+09:00", "focus_sec": 2520.0}]},
      {"id": 2, "author": 3, "author_name": "me", "title": "Edge 캡처", "text": "", "created_date": "…",
       "published_date": "2026-12-03T10:00:00+09:00", "image": "http://x/media/images/default_error.png"},
      {"id": 3, "author": 3, "author_name": "me", "title": "같은 날", "text": "t", "created_date": "…",
       "published_date": "2026-12-01T22:00:00+09:00", "image": null, "study_date": null, "sessions": []}
    ]"""

    @Test
    fun parseNewAndOldResponses() {
        val posts = parsePosts(json)
        assertEquals("2026-12-01", posts[0].studyDate)
        assertEquals(2, posts[0].sessions.size)
        assertNull(posts[1].studyDate)              // 예전 형식 (필드 없음)
        assertTrue(posts[1].sessions.isEmpty())
        assertNull(posts[2].imageUrl)
    }

    @Test
    fun whenLineAndPhoto() {
        val (linked, edge, plain) = parsePosts(json)
        assertEquals("12월 1일 · 16:02~17:58 · 순공 1시간 52분", Records.whenLine(linked))
        assertEquals("12월 3일", Records.whenLine(edge))           // 연결 없으면 날짜만 (게시일)
        assertTrue(Records.hasPhoto(linked))
        assertFalse(Records.hasPhoto(edge))                         // 서버 기본 이미지 = 사진 없음
        assertFalse(Records.hasPhoto(plain))
        assertEquals("16:02 ~ 16:40 · 순공 42분", Records.sessionLine(linked.sessions[1]))
    }

    @Test
    fun groupedByDayNewestFirst() {
        val groups = Records.groupByDay(parsePosts(json))
        assertEquals(listOf("2026-12-03", "2026-12-01"), groups.map { it.first })
        assertEquals(listOf("DP 복습", "같은 날"), groups[1].second.map { it.title })   // 같은 날은 최근에 쓴 글(12/2 09:00 작성)이 위
    }
}
