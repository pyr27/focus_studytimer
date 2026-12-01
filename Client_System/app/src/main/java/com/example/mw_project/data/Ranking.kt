package com.example.mw_project.data

import org.json.JSONObject

/** 랭킹 1줄 — 서버는 표시 이름 · 순공 초 · 순위 · 나 여부만 보낸다 (사용자 id 없음). */
data class RankEntry(val rank: Int, val displayName: String, val focusSec: Double, val me: Boolean)

/** GET /api/ranking/?period=day|week (Service_System/study/ranking.py) — 나 + 수락된 친구만 */
data class Ranking(
    val period: String,
    val start: String,
    val end: String,
    val myRank: Int,
    val total: Int,
    val entries: List<RankEntry>,
)

fun parseRanking(json: String): Ranking = JSONObject(json).let { o ->
    val arr = o.getJSONArray("entries")
    Ranking(
        period = o.getString("period"),
        start = o.getString("start"),
        end = o.getString("end"),
        myRank = o.getInt("my_rank"),
        total = o.getInt("total"),
        entries = (0 until arr.length()).map { i ->
            arr.getJSONObject(i).let { e ->
                RankEntry(e.getInt("rank"), e.getString("display_name"), e.getDouble("focus_sec"), e.optBoolean("me"))
            }
        },
    )
}

suspend fun FocusApi.ranking(period: String): ApiResult<Ranking> = get("/api/ranking/?period=$period", ::parseRanking)
