package com.example.mw_project.data

import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener

/** GET /api/stats/daily/ (server/study/views.py daily_stats) */
data class DailyStats(
    val date: String,           // "2026-11-30" (서버 시간대 Asia/Seoul 기준 오늘)
    val presentSec: Double,
    val distractedSec: Double,
    val focusSec: Double,
    val sessions: Int,
    val focusRate: Double,      // focus_sec / present_sec, 0.0 ~ 1.0
) {
    val isEmpty: Boolean get() = sessions == 0
}

/** GET /api/sessions/ 의 항목 (server/study/serializers.py StudySessionSerializer) */
data class StudySession(
    val id: Int,
    val startedAt: String,      // ISO 8601, 예: "2026-11-28T09:00:00+09:00"
    val endedAt: String,
    val presentSec: Double,
    val distractedSec: Double,
    val focusSec: Double,
    val focusRate: Double,
)

fun parseDailyStats(json: String): DailyStats {
    val o = JSONObject(json)
    return DailyStats(
        date = o.getString("date"),
        presentSec = o.optDouble("present_sec", 0.0),
        distractedSec = o.optDouble("distracted_sec", 0.0),
        focusSec = o.optDouble("focus_sec", 0.0),
        sessions = o.optInt("sessions", 0),
        focusRate = o.optDouble("focus_rate", 0.0),
    )
}

/** 목록은 배열. 나중에 페이지네이션이 켜져도({"results": [...]}) 동작하도록 둘 다 받는다. */
fun parseSessions(json: String): List<StudySession> {
    val arr = when (val v = JSONTokener(json).nextValue()) {
        is JSONArray -> v
        is JSONObject -> v.optJSONArray("results") ?: JSONArray()
        else -> JSONArray()
    }
    return (0 until arr.length()).map { i ->
        val o = arr.getJSONObject(i)
        StudySession(
            id = o.getInt("id"),
            startedAt = o.getString("started_at"),
            endedAt = o.getString("ended_at"),
            presentSec = o.optDouble("present_sec", 0.0),
            distractedSec = o.optDouble("distracted_sec", 0.0),
            focusSec = o.optDouble("focus_sec", 0.0),
            focusRate = o.optDouble("focus_rate", 0.0),
        )
    }
}

suspend fun FocusApi.dailyStats(): ApiResult<DailyStats> = get("/api/stats/daily/", ::parseDailyStats)

/** 최신순(서버 정렬 -started_at) 상위 limit 건. */
suspend fun FocusApi.recentSessions(limit: Int = 10): ApiResult<List<StudySession>> =
    get("/api/sessions/") { parseSessions(it).take(limit) }

/** GET/PUT /api/control/ */
data class ControlState(val enabled: Boolean)

/** GET /api/status/ (server/study/stats.py live_status). 15초 넘게 보고가 없으면 state = "OFFLINE" */
data class LiveStatus(
    val state: String,          // PRESENT / DISTRACTED / IDLE / OFFLINE
    val online: Boolean,
    val measuring: Boolean,
    val enabled: Boolean,
    val presentSec: Double,
    val distractedSec: Double,
    val focusSec: Double,
    val reportedAt: String?,
) {
    val inSession: Boolean get() = online && measuring && (state == "PRESENT" || state == "DISTRACTED")
}

fun parseControl(json: String): ControlState = ControlState(JSONObject(json).getBoolean("enabled"))

fun parseLiveStatus(json: String): LiveStatus {
    val o = JSONObject(json)
    return LiveStatus(
        state = o.optString("state", "OFFLINE"),
        online = o.optBoolean("online", false),
        measuring = o.optBoolean("measuring", false),
        enabled = o.optBoolean("enabled", false),
        presentSec = o.optDouble("present_sec", 0.0),
        distractedSec = o.optDouble("distracted_sec", 0.0),
        focusSec = o.optDouble("focus_sec", 0.0),
        reportedAt = if (o.isNull("reported_at")) null else o.optString("reported_at"),
    )
}

suspend fun FocusApi.liveStatus(): ApiResult<LiveStatus> = get("/api/status/", ::parseLiveStatus)

suspend fun FocusApi.control(): ApiResult<ControlState> = get("/api/control/", ::parseControl)

/** 측정 시작(true) / 종료(false). PC 의 Edge 가 5초 안에 반영한다. */
suspend fun FocusApi.setMeasuring(enabled: Boolean): ApiResult<ControlState> =
    putJson("/api/control/", JSONObject().put("enabled", enabled).toString(), ::parseControl)
