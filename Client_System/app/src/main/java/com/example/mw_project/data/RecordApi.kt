package com.example.mw_project.data

import com.example.mw_project.Post
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.asRequestBody
import org.json.JSONObject
import java.io.File
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

/** 스터디 기록 API (/api_root/Post/, 본인 글만) · 그날 측정 구간 묶음 (/api/records/sessions/). */

suspend fun FocusApi.records(): ApiResult<List<Post>> = get("/api_root/Post/") { parsePosts(it) }

suspend fun FocusApi.record(id: Int): ApiResult<Post> = get("/api_root/Post/$id/") { parsePost(JSONObject(it)) }

/** 그날 내 측정 구간 묶음 (웹 작성 화면과 같은 묶음). */
suspend fun FocusApi.daySessionGroups(date: String): ApiResult<List<SessionGroup>> =
    send("GET", "/api/records/sessions/?date=$date", null, detailErrors = true) {
        parseSessionGroups(JSONObject(it).optJSONArray("groups"))
    }

/** 저장할 내용. photo 가 있으면 새 사진, removePhoto 면 기존 사진 지우기. */
data class RecordDraft(
    val studyDate: String,
    val title: String,
    val text: String,
    val sessionIds: Set<Int>?,          // null = 연결은 그대로 (구간 목록을 못 받았을 때)
    val photo: File? = null,
    val removePhoto: Boolean = false,
)

/** id 가 null 이면 새 기록(POST), 아니면 수정(PATCH). 실패하면 서버가 준 한국어 문구 (예: "본인의 측정 구간만 연결할 수 있어요."). */
suspend fun FocusApi.saveRecord(id: Int?, draft: RecordDraft): ApiResult<Post> {
    val body = MultipartBody.Builder().setType(MultipartBody.FORM)
        .addFormDataPart("title", draft.title)
        .addFormDataPart("text", draft.text)
        .addFormDataPart("study_date", draft.studyDate)
    when {
        draft.sessionIds == null -> Unit
        draft.sessionIds.isEmpty() -> if (id != null) body.addFormDataPart("session_ids", "")   // 수정: 연결 모두 해제
        else -> draft.sessionIds.sorted().forEach { body.addFormDataPart("session_ids", it.toString()) }
    }
    if (id == null) {
        val now = SimpleDateFormat("yyyy-MM-dd'T'HH:mm:ssXXX", Locale.US).format(Date())
        body.addFormDataPart("created_date", now).addFormDataPart("published_date", now)
    }
    if (draft.photo != null) {
        body.addFormDataPart("image", draft.photo.name, draft.photo.asRequestBody("image/jpeg".toMediaType()))
    } else if (draft.removePhoto) {
        body.addFormDataPart("remove_image", "true")
    }
    val path = if (id == null) "/api_root/Post/" else "/api_root/Post/$id/"
    return send(if (id == null) "POST" else "PATCH", path, body.build(), detailErrors = true) { parsePost(JSONObject(it)) }
}

suspend fun FocusApi.deleteRecord(id: Int): ApiResult<Unit> =
    send("DELETE", "/api_root/Post/$id/", null, detailErrors = true) { }
