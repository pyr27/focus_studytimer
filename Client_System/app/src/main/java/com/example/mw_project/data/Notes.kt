package com.example.mw_project.data

import android.content.Context
import android.graphics.Bitmap
import android.graphics.BitmapFactory
import android.net.Uri
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.MultipartBody
import okhttp3.RequestBody.Companion.asRequestBody
import org.json.JSONArray
import org.json.JSONObject
import org.json.JSONTokener
import java.io.File
import java.io.FileOutputStream

/** /api/notes/ 오늘의 메모 (Service_System/study/serializers.py StudyNoteSerializer). 사용자 · 날짜당 1개 */
data class StudyNote(
    val id: Int,
    val date: String,           // "2026-12-05"
    val content: String,
    val imageUrl: String?,      // 서버가 준 절대 URL (없으면 null)
    val tags: List<String>,
)

fun parseNote(o: JSONObject): StudyNote {
    val tags = o.optJSONArray("tags") ?: JSONArray()
    return StudyNote(
        id = o.getInt("id"),
        date = o.getString("date"),
        content = o.optString("content", ""),
        imageUrl = if (o.isNull("image")) null else o.optString("image").ifBlank { null },
        tags = (0 until tags.length()).map { tags.getString(it) },
    )
}

fun parseNoteList(json: String): List<StudyNote> {
    val arr = when (val v = JSONTokener(json).nextValue()) {
        is JSONArray -> v
        is JSONObject -> v.optJSONArray("results") ?: JSONArray()
        else -> JSONArray()
    }
    return (0 until arr.length()).map { parseNote(arr.getJSONObject(it)) }
}

/** 그날 기록 (없으면 null) */
suspend fun FocusApi.noteOn(date: String): ApiResult<StudyNote?> =
    get("/api/notes/?date=$date") { parseNoteList(it).firstOrNull() }

/** 저장할 내용. photo 가 있으면 사진을 새로 올리고, removePhoto 면 기존 사진 삭제. */
data class NoteDraft(
    val date: String,
    val content: String,
    val tags: List<String>,
    val photo: File? = null,
    val removePhoto: Boolean = false,
)

/** existingId 가 null 이면 POST(새로), 아니면 PATCH(수정). multipart: tags 는 JSON 문자열 */
suspend fun FocusApi.saveNote(existingId: Int?, draft: NoteDraft): ApiResult<StudyNote> {
    val body = MultipartBody.Builder().setType(MultipartBody.FORM)
        .addFormDataPart("date", draft.date)
        .addFormDataPart("content", draft.content)
        .addFormDataPart("tags", JSONArray(draft.tags).toString())
    if (draft.photo != null) {
        body.addFormDataPart("image", draft.photo.name, draft.photo.asRequestBody("image/jpeg".toMediaType()))
    } else if (draft.removePhoto) {
        body.addFormDataPart("remove_image", "true")
    }
    val path = if (existingId == null) "/api/notes/" else "/api/notes/$existingId/"
    return send(if (existingId == null) "POST" else "PATCH", path, body.build()) { parseNote(JSONObject(it)) }
}

suspend fun FocusApi.deleteNote(id: Int): ApiResult<Unit> = send("DELETE", "/api/notes/$id/", null) { }

/**
 * 갤러리 사진 → 업로드용 JPEG (긴 변 최대 maxSide px, 품질 85). 서버 한도(5MB) 안으로 줄이고 전송량도 줄인다.
 * 실패하면 null.
 */
fun compressForUpload(context: Context, uri: Uri, maxSide: Int = 1600): File? = try {
    val bounds = BitmapFactory.Options().apply { inJustDecodeBounds = true }
    context.contentResolver.openInputStream(uri)?.use { BitmapFactory.decodeStream(it, null, bounds) }
    var sample = 1
    while (bounds.outWidth / (sample * 2) >= maxSide || bounds.outHeight / (sample * 2) >= maxSide) sample *= 2
    val bitmap = context.contentResolver.openInputStream(uri)?.use {
        BitmapFactory.decodeStream(it, null, BitmapFactory.Options().apply { inSampleSize = sample })
    } ?: throw IllegalStateException("decode failed")
    val scale = maxSide.toFloat() / maxOf(bitmap.width, bitmap.height)
    val scaled = if (scale < 1f) {
        Bitmap.createScaledBitmap(bitmap, (bitmap.width * scale).toInt(), (bitmap.height * scale).toInt(), true)
    } else bitmap
    val out = File(context.cacheDir, "note_upload.jpg")
    FileOutputStream(out).use { scaled.compress(Bitmap.CompressFormat.JPEG, 85, it) }
    out
} catch (e: Exception) {
    null
}
