package com.example.mw_project

import com.example.mw_project.data.parseNoteList
import com.example.mw_project.ml.ImageLabel
import com.example.mw_project.ml.Tags
import org.junit.Assert.assertEquals
import org.junit.Assert.assertNull
import org.junit.Assert.assertTrue
import org.junit.Test

/** C5 오늘의 메모: /api/notes/ 파싱 · ML Kit 라벨 → 태그. */
class NoteTest {
    @Test
    fun parseNotes_matchesServerResponse() {
        val json = """[{"id": 3, "date": "2026-12-05", "content": "알고리즘 DP 복습",
            "image": "http://10.0.2.2:8000/media/notes/1/ab12.jpg", "tags": ["Text", "Paper"],
            "created_at": "2026-12-05T21:00:00+09:00", "updated_at": "2026-12-05T21:10:00+09:00"},
            {"id": 4, "date": "2026-12-06", "content": "", "image": null, "tags": [],
            "created_at": "…", "updated_at": "…"}]"""
        val notes = parseNoteList(json)
        assertEquals(2, notes.size)
        val n = notes[0]
        assertEquals(3, n.id)
        assertEquals("2026-12-05", n.date)
        assertEquals("알고리즘 DP 복습", n.content)
        assertEquals("http://10.0.2.2:8000/media/notes/1/ab12.jpg", n.imageUrl)
        assertEquals(listOf("Text", "Paper"), n.tags)
        assertNull(notes[1].imageUrl)
        assertTrue(notes[1].tags.isEmpty())
        assertTrue(parseNoteList("[]").isEmpty())
        assertEquals(1, parseNoteList("""{"results": [{"id": 1, "date": "2026-12-01", "tags": []}]}""").size)
    }

    @Test
    fun tagsFromLabels_topByConfidence() {
        val labels = listOf(
            ImageLabel("Paper", 0.7f), ImageLabel("Text", 0.95f), ImageLabel("Handwriting", 0.9f),
            ImageLabel("Pen", 0.65f), ImageLabel("Desk", 0.62f), ImageLabel("Room", 0.61f), ImageLabel(" ", 0.99f),
        )
        assertEquals(listOf("Text", "Handwriting", "Paper", "Pen", "Desk"), Tags.fromLabels(labels))
        assertEquals(listOf("Text"), Tags.fromLabels(labels, n = 1))
    }

    @Test
    fun mergeTags_dedupIgnoringCaseAndLimit() {
        assertEquals(listOf("Text", "Paper", "Pen"), Tags.merge(listOf("Text", "Paper"), listOf("text", "Pen", " ")))
        val many = (1..15).map { "t$it" }
        assertEquals(Tags.MAX_TAGS, Tags.merge(emptyList(), many).size)
    }
}
