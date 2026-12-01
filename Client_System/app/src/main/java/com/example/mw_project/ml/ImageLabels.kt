package com.example.mw_project.ml

import android.content.Context
import android.net.Uri
import androidx.compose.runtime.Composable
import androidx.compose.runtime.DisposableEffect
import androidx.compose.runtime.remember
import com.google.mlkit.vision.common.InputImage
import com.google.mlkit.vision.label.ImageLabeler
import com.google.mlkit.vision.label.ImageLabeling
import com.google.mlkit.vision.label.defaults.ImageLabelerOptions
import kotlinx.coroutines.tasks.await

/**
 * 온디바이스 이미지 라벨링 (ML Kit, 번들 모델) — 스터디 기록(예전 포토블로그, 공통평가 02) 업로드 다이얼로그에서 쓰던 코드를
 * 오늘의 메모(C5)에서도 쓰도록 여기로 옮겼다. 사진은 기기 안에서만 분석되고, 결과 라벨 문자열만 쓴다.
 */
data class ImageLabel(val text: String, val confidence: Float)

/** 신뢰도 0.6 이상만. 컴포저블이 사라지면 네이티브 리소스 해제. */
@Composable
fun rememberImageLabeler(threshold: Float = 0.6f): ImageLabeler {
    val labeler = remember {
        ImageLabeling.getClient(ImageLabelerOptions.Builder().setConfidenceThreshold(threshold).build())
    }
    DisposableEffect(labeler) { onDispose { labeler.close() } }
    return labeler
}

/** 사진 → 라벨 (신뢰도 높은 순). */
suspend fun labelImage(context: Context, labeler: ImageLabeler, uri: Uri): List<ImageLabel> =
    labeler.process(InputImage.fromFilePath(context, uri)).await()
        .map { ImageLabel(it.text, it.confidence) }
        .sortedByDescending { it.confidence }

object Tags {
    const val MAX_TAGS = 10        // 서버 StudyNoteSerializer 와 같은 한도
    const val FROM_PHOTO = 5       // 사진 1장에서 태그로 쓸 라벨 수

    /** 라벨 → 태그 후보: 신뢰도 순 상위 n 개, 중복 제거 */
    fun fromLabels(labels: List<ImageLabel>, n: Int = FROM_PHOTO): List<String> =
        labels.sortedByDescending { it.confidence }.map { it.text.trim() }.filter { it.isNotEmpty() }.distinct().take(n)

    /** 기존 태그 뒤에 새 태그를 붙인다 (대소문자 무시 중복 제거, 최대 MAX_TAGS) */
    fun merge(current: List<String>, added: List<String>): List<String> {
        val out = mutableListOf<String>()
        (current + added).map { it.trim() }.filter { it.isNotEmpty() }.forEach { t ->
            if (out.none { it.equals(t, ignoreCase = true) }) out += t
        }
        return out.take(MAX_TAGS)
    }
}
