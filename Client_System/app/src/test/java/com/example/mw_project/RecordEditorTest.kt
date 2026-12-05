package com.example.mw_project

import com.example.mw_project.data.ApiError
import com.example.mw_project.data.LinkedSession
import com.example.mw_project.data.detailError
import com.example.mw_project.data.parsePost
import com.example.mw_project.data.parseSessionGroups
import com.example.mw_project.records.RecordEditorLogic
import com.example.mw_project.records.appendTag
import org.json.JSONArray
import org.json.JSONObject
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** 스터디 기록 작성 · 수정 화면: 묶음 · 고른 순공 합계 · 기본 제목 (웹 작성 화면과 같은 규칙) */
class RecordEditorTest {
    // GET /api/records/sessions/?date= 응답의 groups
    private val groupsJson = """[
      {"ids": [12, 11], "start": "16:02", "end": "17:58", "focus_sec": 6720.0, "distracted_sec": 240.0, "count": 2,
       "label": "16:02 ~ 17:58 · 순공 1시간 52분 · 딴짓 4분"},
      {"ids": [13], "start": "20:00", "end": "20:30", "focus_sec": 1800.0, "distracted_sec": 0.0, "count": 1,
       "label": "20:00 ~ 20:30 · 순공 30분"}
    ]"""
    private val groups = parseSessionGroups(JSONArray(groupsJson))

    @Test
    fun defaultTitle() {
        assertEquals("12월 5일 공부 기록", RecordEditorLogic.defaultTitle("2026-12-05"))
        assertEquals("1월 31일 공부 기록", RecordEditorLogic.defaultTitle("2027-01-31"))
        assertEquals("공부 기록", RecordEditorLogic.defaultTitle("oops"))
    }

    @Test
    fun parseGroups() {
        assertEquals(2, groups.size)
        assertEquals("11,12", groups[0].key)                       // id 순서와 상관없이 같은 키
        assertEquals(2, groups[0].count)
        assertEquals("16:02 ~ 17:58 · 순공 1시간 52분 · 딴짓 4분", groups[0].label)
        assertTrue(parseSessionGroups(null).isEmpty())
    }

    @Test
    fun selectedTotalAndIds() {
        var selected = emptySet<String>()
        assertEquals(0.0, RecordEditorLogic.selectedFocusSec(groups, selected), 0.0)
        selected = RecordEditorLogic.toggle(selected, groups[0].key)
        assertEquals(6720.0, RecordEditorLogic.selectedFocusSec(groups, selected), 0.0)
        selected = RecordEditorLogic.toggle(selected, groups[1].key)
        assertEquals(8520.0, RecordEditorLogic.selectedFocusSec(groups, selected), 0.0)
        assertEquals(setOf(11, 12, 13), RecordEditorLogic.selectedIds(groups, selected))
        selected = RecordEditorLogic.toggle(selected, groups[0].key)        // 다시 누르면 빠짐
        assertEquals(setOf(13), RecordEditorLogic.selectedIds(groups, selected))
        assertEquals(1800.0, RecordEditorLogic.selectedFocusSec(groups, selected), 0.0)
    }

    @Test
    fun preselectLinkedGroupsWhenEditing() {
        assertEquals(setOf("11,12"), RecordEditorLogic.preselect(groups, setOf(12)))   // 묶음 안 세션 하나만 연결돼도 묶음 선택
        assertEquals(setOf("11,12", "13"), RecordEditorLogic.preselect(groups, setOf(11, 13)))
        assertTrue(RecordEditorLogic.preselect(groups, emptySet()).isEmpty())
    }

    @Test
    fun groupLinkedSessionsByTenMinuteGap() {
        fun s(id: Int, start: String, end: String, focus: Double) =
            LinkedSession("2026-12-01T$start:00+09:00", "2026-12-01T$end:00+09:00", focus, id)
        val out = RecordEditorLogic.group(listOf(
            s(3, "20:00", "20:30", 1800.0),
            s(1, "16:02", "16:40", 2280.0),
            s(2, "16:50", "17:58", 4080.0),     // 앞 구간과 10분 간격 → 같은 묶음 (경계 포함)
            s(4, "20:41", "21:00", 1140.0),     // 11분 간격 → 따로
        ))
        assertEquals(listOf(listOf(1, 2), listOf(3), listOf(4)), out.map { it.ids })
        assertEquals("16:02 ~ 17:58 · 순공 1시간 46분", out[0].label)
        assertEquals(2, out[0].count)
        assertEquals(6360.0, out[0].focusSec, 0.0)
        assertTrue(RecordEditorLogic.group(emptyList()).isEmpty())
    }

    @Test
    fun linkedGroupsPreferServerGroups() {
        val post = parsePost(JSONObject("""{"id": 5, "title": "t", "text": "", "published_date": "2026-12-01T22:00:00+09:00",
            "study_date": "2026-12-01", "image": null,
            "sessions": [{"id": 11, "started_at": "2026-12-01T16:02:00+09:00", "ended_at": "2026-12-01T16:40:00+09:00", "focus_sec": 2280.0}],
            "session_groups": [{"ids": [11], "start": "16:02", "end": "16:40", "focus_sec": 2280.0, "distracted_sec": 120.0,
                                "count": 1, "label": "16:02 ~ 16:40 · 순공 38분 · 딴짓 2분"}]}"""))
        assertEquals(11, post.sessions[0].id)
        assertEquals("16:02 ~ 16:40 · 순공 38분 · 딴짓 2분", RecordEditorLogic.linkedGroups(post).single().label)
        val old = post.copy(sessionGroups = emptyList())                   // 예전 서버: session_groups 없음 → 직접 묶음
        assertEquals("16:02 ~ 16:40 · 순공 38분", RecordEditorLogic.linkedGroups(old).single().label)
    }

    @Test
    fun initialDateAndValidation() {
        assertEquals("2026-12-06", RecordEditorLogic.initialDate(null, "2026-12-06"))
        val p = Post(1, 1, "me", "t", "", "2026-12-02T09:00:00+09:00", null)
        assertEquals("2026-12-02", RecordEditorLogic.initialDate(p, "2026-12-06"))             // study_date 없으면 게시일
        assertEquals("2026-12-01", RecordEditorLogic.initialDate(p.copy(studyDate = "2026-12-01"), "2026-12-06"))
        assertEquals("제목을 입력해 주세요.", RecordEditorLogic.validate("   "))
        assertNull(RecordEditorLogic.validate("12월 5일 공부 기록"))
    }

    @Test
    fun epochSecHandlesFractionAndZ() {
        assertEquals(RecordEditorLogic.epochSec("2026-12-01T07:02:00Z"), RecordEditorLogic.epochSec("2026-12-01T16:02:00.123+09:00"))
        assertNull(RecordEditorLogic.epochSec("nope"))
    }

    @Test
    fun appendMlTagToContent() {
        assertEquals("#책", appendTag("", "책"))
        assertEquals("DP 복습 #책", appendTag("DP 복습  ", "책"))
        assertEquals("DP 복습 #책", appendTag("DP 복습 #책", "책"))     // 이미 있으면 그대로
    }

    @Test
    fun serverFieldErrorShownInKorean() {
        val e = detailError(400, """{"session_ids": ["본인의 측정 구간만 연결할 수 있어요."]}""")
        assertEquals("본인의 측정 구간만 연결할 수 있어요.", e.message)
        assertEquals("제목을 입력해 주세요.", detailError(400, """{"title": ["제목을 입력해 주세요."]}""").message)
        assertTrue(detailError(500, "{}") is ApiError.Http)
    }
}
