package com.example.mw_project.data

import org.json.JSONArray
import org.json.JSONObject

/** 친구 · 받은/보낸 요청 1건. id 는 관계(Friendship) id — 사용자 id 나 전화번호는 서버가 보내지 않는다. */
data class FriendItem(val id: Int, val displayName: String)

/** GET /api/friends/ (Service_System/study/friends_api.py overview) */
data class FriendsOverview(
    val myPhone: String?,          // 내 번호 (본인에게만 옴, 없으면 null)
    val friends: List<FriendItem>,
    val received: List<FriendItem>,
    val sent: List<FriendItem>,
    val searchesLeft: Int,
)

/** POST /api/friends/search/ — 찾으면 표시 이름만. target 은 요청을 보낼 때 쓰는 서명값 (10분 유효) */
data class PhoneSearchResult(
    val found: Boolean,
    val displayName: String?,
    val relation: String?,         // null · "self" · "friends" · "sent" · "received"
    val target: String?,
    val searchesLeft: Int,
)

/** POST /api/friends/invites/ */
data class FriendInviteLink(val url: String, val expiresAt: String)

private fun items(arr: JSONArray?): List<FriendItem> =
    if (arr == null) emptyList()
    else (0 until arr.length()).map { arr.getJSONObject(it).let { o -> FriendItem(o.getInt("id"), o.getString("display_name")) } }

private fun JSONObject.optStr(key: String): String? = if (isNull(key) || !has(key)) null else optString(key).ifBlank { null }

fun parseFriendsOverview(json: String): FriendsOverview = JSONObject(json).let { o ->
    FriendsOverview(
        myPhone = o.optStr("my_phone"),
        friends = items(o.optJSONArray("friends")),
        received = items(o.optJSONArray("received")),
        sent = items(o.optJSONArray("sent")),
        searchesLeft = o.optInt("searches_left", 0),
    )
}

fun parsePhoneSearch(json: String): PhoneSearchResult = JSONObject(json).let { o ->
    PhoneSearchResult(
        found = o.optBoolean("found"),
        displayName = o.optStr("display_name"),
        relation = o.optStr("relation"),
        target = o.optStr("target"),
        searchesLeft = o.optInt("searches_left", 0),
    )
}

fun parseInvite(json: String): FriendInviteLink = JSONObject(json).let { FriendInviteLink(it.getString("url"), it.getString("expires_at")) }

suspend fun FocusApi.friendsOverview(): ApiResult<FriendsOverview> = get("/api/friends/", ::parseFriendsOverview)

suspend fun FocusApi.searchPhone(phone: String): ApiResult<PhoneSearchResult> =
    sendJson("POST", "/api/friends/search/", JSONObject().put("phone", phone).toString(), ::parsePhoneSearch)

/** 결과: 서버의 관계 상태 ("pending" · "accepted") */
suspend fun FocusApi.sendFriendRequest(target: String): ApiResult<String> =
    sendJson("POST", "/api/friends/requests/", JSONObject().put("target", target).toString()) { JSONObject(it).getString("status") }

suspend fun FocusApi.acceptFriend(id: Int): ApiResult<Unit> = sendJson("POST", "/api/friends/requests/$id/accept/", null) { }

suspend fun FocusApi.rejectFriend(id: Int): ApiResult<Unit> = sendJson("POST", "/api/friends/requests/$id/reject/", null) { }

/** 친구 삭제 · 보낸 요청 취소 */
suspend fun FocusApi.removeFriend(id: Int): ApiResult<Unit> = sendJson("DELETE", "/api/friends/$id/", null) { }

suspend fun FocusApi.createInvite(): ApiResult<FriendInviteLink> = sendJson("POST", "/api/friends/invites/", null, ::parseInvite)

suspend fun FocusApi.setMyPhone(phone: String): ApiResult<String> =
    sendJson("PUT", "/api/friends/phone/", JSONObject().put("phone", phone).toString()) { JSONObject(it).getString("my_phone") }
