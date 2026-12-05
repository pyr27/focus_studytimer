package com.example.mw_project.data

import com.example.mw_project.Post
import com.example.mw_project.home.Format
import org.json.JSONArray
import org.json.JSONObject

/** 스터디 기록에 연결된 측정 구간 (/api_root/Post/ 의 sessions — 연결은 작성 · 수정 화면에서 session_ids 로) */
data class LinkedSession(val startedAt: String, val endedAt: String, val focusSec: Double, val id: Int = 0)

/** 측정 구간 묶음 (서버 blog/records.py group_sessions — 사이 간격 10분 이하 세션은 한 묶음).
 *  label 예: "16:02 ~ 17:58 · 순공 1시간 52분 · 딴짓 4분" */
data class SessionGroup(
    val ids: List<Int>,
    val start: String,
    val end: String,
    val focusSec: Double,
    val distractedSec: Double,
    val count: Int,
    val label: String,
) {
    val key: String get() = ids.sorted().joinToString(",")
}

fun parseSessionGroups(arr: JSONArray?): List<SessionGroup> {
    if (arr == null) return emptyList()
    return (0 until arr.length()).map { i ->
        val g = arr.getJSONObject(i)
        val ids = g.optJSONArray("ids") ?: JSONArray()
        SessionGroup(
            ids = (0 until ids.length()).map { ids.getInt(it) },
            start = g.optString("start"), end = g.optString("end"),
            focusSec = g.optDouble("focus_sec", 0.0), distractedSec = g.optDouble("distracted_sec", 0.0),
            count = g.optInt("count", ids.length()), label = g.optString("label"),
        )
    }
}

/** GET /api_root/Post/ 응답 → Post 목록. 예전 서버 응답(sessions · study_date 없음)도 그대로 읽는다. */
fun parsePosts(json: String): List<Post> {
    val arr = JSONArray(json)
    return (0 until arr.length()).map { i -> parsePost(arr.getJSONObject(i)) }
}

fun parsePost(o: JSONObject): Post {
    val sessions = o.optJSONArray("sessions") ?: JSONArray()
    return Post(
        id = o.optInt("id"),
        author = o.optInt("author"),
        authorName = o.optString("author_name"),
        title = o.optString("title"),
        text = o.optString("text"),
        publishedDate = o.optString("published_date"),
        imageUrl = if (o.isNull("image")) null else o.optString("image").ifBlank { null },
        studyDate = if (o.isNull("study_date") || !o.has("study_date")) null else o.optString("study_date").ifBlank { null },
        sessions = (0 until sessions.length()).map { j ->
            sessions.getJSONObject(j).let { s ->
                LinkedSession(s.optString("started_at"), s.optString("ended_at"), s.optDouble("focus_sec", 0.0), s.optInt("id"))
            }
        },
        sessionGroups = parseSessionGroups(o.optJSONArray("session_groups")),
    )
}

/** 목록 · 상세 표시 규칙 (웹 /records/ 와 같게). */
object Records {
    private const val DEFAULT_IMAGE = "images/default_error.png"

    /** 공부한 날짜 "2026-12-01" (없으면 게시일) */
    fun day(p: Post): String = p.studyDate ?: Format.dateOf(p.publishedDate)

    /** 사진이 실제로 있을 때만 (사진 없이 만든 글은 서버 기본 이미지 경로) */
    fun hasPhoto(p: Post): Boolean = !p.imageUrl.isNullOrBlank() && !p.imageUrl.endsWith(DEFAULT_IMAGE)

    fun focusSec(p: Post): Double = p.sessions.sumOf { it.focusSec }

    /** "12월 1일 · 16:02~17:58 · 순공 1시간 52분" — 연결된 측정이 없으면 "12월 1일" */
    fun whenLine(p: Post): String {
        val date = shortDate(day(p))
        if (p.sessions.isEmpty()) return date
        val start = p.sessions.minOf { it.startedAt }
        val end = p.sessions.maxOf { it.endedAt }
        return "$date · ${Format.clock(start)}~${Format.clock(end)} · 순공 ${Format.duration(focusSec(p))}"
    }

    /** 상세: 구간마다 "16:02 ~ 16:40 · 순공 37분" */
    fun sessionLine(s: LinkedSession): String = "${Format.clock(s.startedAt)} ~ ${Format.clock(s.endedAt)} · 순공 ${Format.duration(s.focusSec)}"

    /** 최신 날짜가 위, 같은 날은 최근에 쓴 글이 위 → 날짜별 묶음 [(날짜, 글들)] */
    fun groupByDay(posts: List<Post>): List<Pair<String, List<Post>>> =
        posts.sortedWith(compareByDescending<Post> { day(it) }.thenByDescending { it.publishedDate })
            .groupBy { day(it) }.toList()

    /** "2026-12-01" → "12월 1일" */
    fun shortDate(date: String): String {
        val parts = date.split("-")
        return if (parts.size == 3) "${parts[1].toIntOrNull() ?: parts[1]}월 ${parts[2].toIntOrNull() ?: parts[2]}일" else date
    }
}
