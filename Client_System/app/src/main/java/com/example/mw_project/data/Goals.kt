package com.example.mw_project.data

import org.json.JSONObject

/** GET/PUT /api/goal/ (Service_System/study/goals.py progress) — 오늘 목표 대비 진행. goalSec == null 이면 목표 없음 */
data class GoalProgress(
    val date: String,
    val goalSec: Int?,
    val focusSec: Double,
    val rate: Double?,          // 순공 ÷ 목표 (1 을 넘을 수 있음), 목표 없으면 null
    val achieved: Boolean,
    val streak: Int,            // 오늘(못 채웠으면 어제)까지 연속 달성 일수
)

/** GET /api/badges/ — 서버가 조건을 판정한 뱃지 (첫 측정 · 3일 연속 목표 달성 · 누적 10시간) */
data class BadgeInfo(val code: String, val name: String, val description: String, val earned: Boolean, val earnedAt: String?)

data class Badges(val badges: List<BadgeInfo>, val streak: Int)

fun parseGoal(json: String): GoalProgress = JSONObject(json).let { o ->
    GoalProgress(
        date = o.getString("date"),
        goalSec = if (o.isNull("goal_sec")) null else o.getInt("goal_sec"),
        focusSec = o.optDouble("focus_sec", 0.0),
        rate = if (o.isNull("rate")) null else o.getDouble("rate"),
        achieved = o.optBoolean("achieved"),
        streak = o.optInt("streak", 0),
    )
}

fun parseBadges(json: String): Badges = JSONObject(json).let { o ->
    val arr = o.getJSONArray("badges")
    Badges(
        badges = (0 until arr.length()).map { i ->
            arr.getJSONObject(i).let { b ->
                BadgeInfo(b.getString("code"), b.getString("name"), b.optString("description"), b.optBoolean("earned"),
                    if (b.isNull("earned_at")) null else b.optString("earned_at"))
            }
        },
        streak = o.optInt("streak", 0),
    )
}

suspend fun FocusApi.goal(): ApiResult<GoalProgress> = get("/api/goal/", ::parseGoal)

/** seconds = null 또는 0 이면 목표 해제. 범위(10분 ~ 16시간) 밖이면 서버 안내 문구가 ApiError.Detail 대신 Http(400) */
suspend fun FocusApi.setGoal(seconds: Int?): ApiResult<GoalProgress> =
    sendJson("PUT", "/api/goal/", JSONObject().put("daily_focus_sec", seconds ?: JSONObject.NULL).toString(), ::parseGoal)

suspend fun FocusApi.badges(): ApiResult<Badges> = get("/api/badges/", ::parseBadges)
