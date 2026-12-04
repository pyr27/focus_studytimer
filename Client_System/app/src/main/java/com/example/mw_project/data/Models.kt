package com.example.mw_project.data

import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener

/** GET /api/stats/daily/ (Service_System/study/views.py daily_stats) */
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

/** GET /api/sessions/ 의 항목 (Service_System/study/serializers.py StudySessionSerializer) */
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

/** GET /api/status/ (Service_System/study/stats.py live_status). 15초 넘게 보고가 없으면 state = "OFFLINE" */
data class LiveStatus(
    val state: String,          // PRESENT / DISTRACTED / IDLE / OFFLINE
    val online: Boolean,
    val measuring: Boolean,
    val enabled: Boolean,
    val presentSec: Double,
    val distractedSec: Double,
    val focusSec: Double,
    val reportedAt: String?,
    val hint: String = "",      // Edge 안내 (예: 얼굴 재등록), 예전 서버 응답에는 없음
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
        hint = if (o.optBoolean("online", false)) o.optString("hint", "") else "",
    )
}

suspend fun FocusApi.liveStatus(): ApiResult<LiveStatus> = get("/api/status/", ::parseLiveStatus)

suspend fun FocusApi.control(): ApiResult<ControlState> = get("/api/control/", ::parseControl)

/** 측정 시작(true) / 종료(false). PC 의 Edge 가 5초 안에 반영한다. */
suspend fun FocusApi.setMeasuring(enabled: Boolean): ApiResult<ControlState> =
    putJson("/api/control/", JSONObject().put("enabled", enabled).toString(), ::parseControl)

/** GET /api/stats/monthly/ 의 하루 (Service_System/study/stats.py monthly_summary) */
data class DayStat(
    val date: String,           // "2026-12-03"
    val focusSec: Double,
    val presentSec: Double,
    val distractedSec: Double,
    val sessions: Int,
) {
    val focusRate: Double get() = if (presentSec > 0) focusSec / presentSec else 0.0
}

/** GET /api/stats/monthly/?month=YYYY-MM — 그달 모든 날짜 (세션 없는 날은 0) */
data class MonthlyStats(
    val month: String,          // "2026-12"
    val days: List<DayStat>,
    val totalFocusSec: Double,
    val maxFocusSec: Double,
    val activeDays: Int,
) {
    fun day(date: String): DayStat? = days.firstOrNull { it.date == date }
}

fun parseMonthlyStats(json: String): MonthlyStats {
    val o = JSONObject(json)
    val arr = o.optJSONArray("days") ?: JSONArray()
    val days = (0 until arr.length()).map { i ->
        val d = arr.getJSONObject(i)
        DayStat(
            date = d.getString("date"),
            focusSec = d.optDouble("focus_sec", 0.0),
            presentSec = d.optDouble("present_sec", 0.0),
            distractedSec = d.optDouble("distracted_sec", 0.0),
            sessions = d.optInt("sessions", 0),
        )
    }
    return MonthlyStats(
        month = o.getString("month"),
        days = days,
        totalFocusSec = o.optDouble("total_focus_sec", days.sumOf { it.focusSec }),
        maxFocusSec = o.optDouble("max_focus_sec", days.maxOfOrNull { it.focusSec } ?: 0.0),
        activeDays = o.optInt("active_days", days.count { it.focusSec > 0 }),
    )
}

suspend fun FocusApi.monthlyStats(month: String): ApiResult<MonthlyStats> =
    get("/api/stats/monthly/?month=$month", ::parseMonthlyStats)

/** 스터디 잔디 하루 */
data class GrassDay(val date: String, val focusSec: Double)

/**
 * GET /api/stats/grass/?weeks=26 — 첫 주 일요일(start) ~ 오늘(end) 날짜별 순공.
 * days 는 일요일부터 이어지므로 7개씩 끊으면 열(주) 하나 (마지막 열은 오늘까지).
 */
data class GrassStats(
    val weeks: Int,
    val start: String,
    val end: String,
    val days: List<GrassDay>,
    val totalFocusSec: Double,
    val activeDays: Int,
    val streakDays: Int,
)

fun parseGrassStats(json: String): GrassStats {
    val o = JSONObject(json)
    val arr = o.optJSONArray("days") ?: JSONArray()
    val days = (0 until arr.length()).map { i ->
        val d = arr.getJSONObject(i)
        GrassDay(d.getString("date"), d.optDouble("focus_sec", 0.0))
    }
    return GrassStats(
        weeks = o.optInt("weeks", (days.size + 6) / 7),
        start = o.optString("start", days.firstOrNull()?.date ?: ""),
        end = o.optString("end", days.lastOrNull()?.date ?: ""),
        days = days,
        totalFocusSec = o.optDouble("total_focus_sec", days.sumOf { it.focusSec }),
        activeDays = o.optInt("active_days", days.count { it.focusSec >= 1 }),
        streakDays = o.optInt("streak_days", 0),
    )
}

suspend fun FocusApi.grassStats(weeks: Int = 26): ApiResult<GrassStats> =
    get("/api/stats/grass/?weeks=$weeks", ::parseGrassStats)

/** 그날(Asia/Seoul, 세션 시작 기준) 내 세션. 서버는 최신순 → 화면은 시간순으로 뒤집어 쓴다. */
suspend fun FocusApi.sessionsOn(date: String): ApiResult<List<StudySession>> =
    get("/api/sessions/?date=$date") { parseSessions(it).sortedBy { s -> s.startedAt } }
