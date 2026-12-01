package com.example.mw_project

import com.example.mw_project.data.ApiError
import com.example.mw_project.data.detailError
import com.example.mw_project.data.parseFriendsOverview
import com.example.mw_project.data.parseInvite
import com.example.mw_project.data.parsePhoneSearch
import org.junit.Assert.assertEquals
import org.junit.Assert.assertFalse
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 친구 API 응답 파싱 (Service_System/study/friends_api.py) — 전화번호 · 사용자 id 없이 표시 이름만. */
class FriendsTest {
    @Test
    fun overview() {
        val o = parseFriendsOverview("""{"my_phone": "010-1111-0000",
            "friends": [{"id": 7, "display_name": "ann", "since": "2026-12-01T10:00:00+09:00"}],
            "received": [{"id": 9, "display_name": "bob", "created_at": "…"}], "sent": [], "searches_left": 8}""")
        assertEquals("010-1111-0000", o.myPhone)
        assertEquals(listOf("ann"), o.friends.map { it.displayName })
        assertEquals(7, o.friends[0].id)
        assertEquals(9, o.received[0].id)
        assertTrue(o.sent.isEmpty())
        assertEquals(8, o.searchesLeft)
        assertNull(parseFriendsOverview("""{"my_phone": null, "friends": [], "received": [], "sent": []}""").myPhone)
    }

    @Test
    fun search() {
        val r = parsePhoneSearch("""{"found": true, "display_name": "ann", "relation": null, "target": "abc:1", "searches_left": 9}""")
        assertTrue(r.found)
        assertEquals("ann", r.displayName)
        assertNull(r.relation)
        assertEquals("abc:1", r.target)
        val none = parsePhoneSearch("""{"found": false, "searches_left": 3}""")
        assertFalse(none.found)
        assertNull(none.displayName)
        assertNull(none.target)
        assertEquals("friends", parsePhoneSearch("""{"found": true, "display_name": "x", "relation": "friends", "searches_left": 1}""").relation)
    }

    @Test
    fun inviteAndDetailError() {
        val link = parseInvite("""{"token": "t", "url": "https://pyr.pythonanywhere.com/friends/invite/t/", "expires_at": "2026-12-04T10:00:00+09:00"}""")
        assertTrue(link.url.endsWith("/friends/invite/t/"))
        val e = detailError(429, """{"detail": "전화번호 찾기는 1시간에 10번까지예요.", "code": "rate_limited"}""")
        assertTrue(e is ApiError.Detail)
        assertEquals("전화번호 찾기는 1시간에 10번까지예요.", e.message)
        assertTrue(detailError(500, "<html>") is ApiError.Http)
    }
}

/** 랭킹 응답 파싱 (Service_System/study/ranking.py) */
class RankingTest {
    @Test
    fun parse() {
        val r = com.example.mw_project.data.parseRanking("""{"period": "week", "start": "2026-11-30", "end": "2026-12-02",
            "my_rank": 2, "total": 3, "entries": [
            {"rank": 1, "display_name": "ann", "focus_sec": 7200.0, "me": false},
            {"rank": 2, "display_name": "me", "focus_sec": 3600, "me": true},
            {"rank": 2, "display_name": "bob", "focus_sec": 3600, "me": false}]}""")
        assertEquals("week", r.period)
        assertEquals(2, r.myRank)
        assertEquals(listOf("ann", "me", "bob"), r.entries.map { it.displayName })
        assertEquals(listOf(1, 2, 2), r.entries.map { it.rank })
        assertTrue(r.entries[1].me)
        assertEquals(7200.0, r.entries[0].focusSec, 0.001)
    }
}
