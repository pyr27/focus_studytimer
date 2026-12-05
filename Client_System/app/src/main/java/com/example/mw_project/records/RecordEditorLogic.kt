package com.example.mw_project.records

import com.example.mw_project.Post
import com.example.mw_project.data.LinkedSession
import com.example.mw_project.data.SessionGroup
import com.example.mw_project.home.Format

/** 스터디 기록 작성 · 수정 화면 규칙 (순수 함수 → 단위 테스트). 웹 작성 화면(blog/views.py · records.py)과 같은 규칙. */
object RecordEditorLogic {
    /** 사이 간격이 이 값(10분) 이하면 한 묶음 — 서버 GROUP_GAP 과 같다 */
    const val GROUP_GAP_SEC = 600L

    /** "2026-12-05" → "12월 5일 공부 기록" */
    fun defaultTitle(date: String): String {
        val p = date.split("-")
        if (p.size != 3) return "공부 기록"
        return "${p[1].toIntOrNull() ?: p[1]}월 ${p[2].toIntOrNull() ?: p[2]}일 공부 기록"
    }

    /** 고른 묶음들의 순공 합계 (초) */
    fun selectedFocusSec(groups: List<SessionGroup>, selected: Set<String>): Double =
        groups.filter { it.key in selected }.sumOf { it.focusSec }

    /** 고른 묶음 → 저장할 세션 id */
    fun selectedIds(groups: List<SessionGroup>, selected: Set<String>): Set<Int> =
        groups.filter { it.key in selected }.flatMap { it.ids }.toSet()

    fun toggle(selected: Set<String>, key: String): Set<String> = if (key in selected) selected - key else selected + key

    /** 수정 화면: 이미 연결된 세션이 들어 있는 묶음을 미리 고른다 (웹 editor_context 와 같은 규칙) */
    fun preselect(groups: List<SessionGroup>, linkedIds: Set<Int>): Set<String> =
        groups.filter { g -> g.ids.any { it in linkedIds } }.map { it.key }.toSet()

    /** 수정 화면 시작 상태: 기록의 날짜(없으면 게시일) · 제목 · 내용 · 연결된 세션 id */
    fun initialDate(post: Post?, today: String): String = post?.let { it.studyDate ?: Format.dateOf(it.publishedDate) } ?: today

    /**
     * 연결된 세션 → 묶음 (서버가 session_groups 를 주지 않은 예전 응답일 때 상세 화면용).
     * 정렬은 ISO 문자열 그대로 (서버는 한 시간대로 보내므로 문자열 순서 = 시간 순서), 간격은 epoch 초로 계산.
     */
    fun group(sessions: List<LinkedSession>, gapSec: Long = GROUP_GAP_SEC): List<SessionGroup> {
        val out = mutableListOf<MutableList<LinkedSession>>()
        var lastEnd: Long? = null
        sessions.sortedBy { it.startedAt }.forEach { s ->
            val start = epochSec(s.startedAt)
            val end = epochSec(s.endedAt)
            val prev = lastEnd
            if (out.isNotEmpty() && start != null && prev != null && start - prev <= gapSec) {
                out.last() += s
                lastEnd = maxOf(prev, end ?: prev)
            } else {
                out += mutableListOf(s)
                lastEnd = end
            }
        }
        return out.map { list ->
            val focus = list.sumOf { it.focusSec }
            val start = Format.clock(list.first().startedAt)
            val end = Format.clock(list.maxBy { it.endedAt }.endedAt)
            SessionGroup(list.map { it.id }, start, end, focus, 0.0, list.size, "$start ~ $end · 순공 ${Format.duration(focus)}")
        }
    }

    /** 상세 · 수정 화면에서 쓸 연결 묶음: 서버 session_groups 우선, 없으면 직접 묶음 */
    fun linkedGroups(post: Post): List<SessionGroup> = post.sessionGroups.ifEmpty { group(post.sessions) }

    /** 저장 전 확인 — 문제 있으면 한국어 문구, 없으면 null */
    fun validate(title: String): String? = if (title.isBlank()) "제목을 입력해 주세요." else null

    /** ISO 8601 → epoch 초 (minSdk 24 라 java.time 대신 SimpleDateFormat, 소수 초는 버림) */
    internal fun epochSec(iso: String): Long? = try {
        val clean = iso.replace(Regex("""(T\d{2}:\d{2}:\d{2})\.\d+"""), "$1")
        java.text.SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssXXX", java.util.Locale.US).parse(clean)!!.time / 1000
    } catch (e: Exception) {
        null
    }
}
