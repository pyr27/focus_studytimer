package com.example.mw_project.note

import android.net.Uri
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import coil.compose.AsyncImage
import com.example.mw_project.calendar.CalendarLogic
import com.example.mw_project.data.ApiResult
import com.example.mw_project.data.DayStat
import com.example.mw_project.data.FocusApi
import com.example.mw_project.data.NoteDraft
import com.example.mw_project.data.StudyNote
import com.example.mw_project.data.compressForUpload
import com.example.mw_project.data.deleteNote
import com.example.mw_project.data.saveNote
import com.example.mw_project.home.CardLabel
import com.example.mw_project.home.FocusCard
import com.example.mw_project.ml.Tags
import com.example.mw_project.ml.labelImage
import com.example.mw_project.ml.rememberImageLabeler
import com.example.mw_project.ui.theme.FocusBg
import com.example.mw_project.ui.theme.FocusDivider
import com.example.mw_project.ui.theme.FocusIndigo
import com.example.mw_project.ui.theme.FocusIndigoSoft
import com.example.mw_project.ui.theme.FocusInk
import com.example.mw_project.ui.theme.FocusMute
import com.example.mw_project.ui.theme.FocusRed
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext

private val MlTagBg = Color(0xFFFFF2CC)   // mock.html "ML Kit 자동 태그"
private val MlTagFg = Color(0xFF8A6D00)

@OptIn(ExperimentalLayoutApi::class)
@Composable
private fun TagChips(tags: List<String>, mlTags: Set<String>, onRemove: ((String) -> Unit)? = null) {
    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
        tags.forEach { t ->
            val label = if (onRemove != null) "$t  ×" else t
            Text(
                label, fontSize = 12.sp, fontWeight = FontWeight.Bold, color = FocusIndigo,
                modifier = Modifier.clip(RoundedCornerShape(999.dp)).background(FocusIndigoSoft)
                    .then(if (onRemove != null) Modifier.clickable { onRemove(t) } else Modifier)
                    .padding(horizontal = 10.dp, vertical = 4.dp),
            )
        }
        if (tags.any { it in mlTags }) {
            Text(
                "ML Kit 자동 태그", fontSize = 12.sp, fontWeight = FontWeight.Bold, color = MlTagFg,
                modifier = Modifier.background(MlTagBg, RoundedCornerShape(999.dp)).padding(horizontal = 10.dp, vertical = 4.dp),
            )
        }
    }
}

/** 달력에서 날짜를 눌렀을 때 세션 카드 아래에 보이는 그날 메모 (오늘의 메모, /api/notes/). */
@Composable
fun NoteCard(note: StudyNote?, loaded: Boolean, error: String?, onEdit: () -> Unit) {
    FocusCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) { CardLabel("오늘의 메모") }
            TextButton(onClick = onEdit, enabled = loaded) {
                Text(if (note == null) "메모 쓰기" else "수정", color = FocusIndigo, fontWeight = FontWeight.Bold)
            }
        }
        when {
            error != null -> Text(error, fontSize = 12.sp, color = FocusRed)
            !loaded -> Text("불러오는 중…", fontSize = 13.sp, color = FocusMute)
            note == null -> Text("이날의 메모가 없어요. 공부한 내용을 짧게 남겨 보세요.", fontSize = 13.sp, color = FocusMute)
            else -> {
                if (note.content.isNotBlank()) Text(note.content, fontSize = 15.sp, color = FocusInk, lineHeight = 22.sp)
                note.imageUrl?.let {
                    Spacer(Modifier.height(10.dp))
                    AsyncImage(
                        model = it, contentDescription = "메모 사진",
                        modifier = Modifier.fillMaxWidth().height(160.dp).clip(RoundedCornerShape(14.dp)),
                        contentScale = ContentScale.Crop,
                    )
                }
                if (note.tags.isNotEmpty()) {
                    Spacer(Modifier.height(10.dp))
                    TagChips(note.tags, mlTags = emptySet())
                }
            }
        }
    }
}

/**
 * 오늘의 메모 작성 · 수정 (C5). 전체 화면 다이얼로그.
 * 사진을 고르면 기기 안에서 ML Kit 라벨링 → 상위 라벨을 태그에 추가 (사용자가 × 로 뺄 수 있음).
 */
@Composable
fun NoteEditorDialog(
    api: FocusApi,
    date: String,
    note: StudyNote?,
    day: DayStat?,
    onDismiss: () -> Unit,
    onSaved: (StudyNote?) -> Unit,
) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val labeler = rememberImageLabeler()

    var content by remember { mutableStateOf(note?.content.orEmpty()) }
    var tags by remember { mutableStateOf(note?.tags.orEmpty()) }
    var mlTags by remember { mutableStateOf(emptySet<String>()) }
    var newTag by remember { mutableStateOf("") }
    var photo by remember { mutableStateOf<Uri?>(null) }
    var removePhoto by remember { mutableStateOf(false) }
    var labelStatus by remember { mutableStateOf("") }
    var saving by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var confirmDelete by remember { mutableStateOf(false) }

    val pick = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) { photo = uri; removePhoto = false }
    }
    LaunchedEffect(photo) {
        val uri = photo ?: return@LaunchedEffect
        labelStatus = "온디바이스 이미지 분석 중…"
        labelStatus = try {
            val found = Tags.fromLabels(labelImage(context, labeler, uri))
            tags = Tags.merge(tags, found)
            mlTags = mlTags + found
            if (found.isEmpty()) "인식된 라벨이 없습니다." else "ML Kit 라벨 ${found.size}개를 태그에 추가했어요 (눌러서 빼기)"
        } catch (e: Exception) {
            "분석 실패: ${e.message}"
        }
    }

    fun save() {
        saving = true; error = null
        scope.launch {
            val file = photo?.let { uri -> withContext(Dispatchers.IO) { compressForUpload(context, uri) } }
            if (photo != null && file == null) {
                error = "사진을 읽을 수 없습니다."; saving = false
                return@launch
            }
            val draft = NoteDraft(date, content.trim(), tags, photo = file, removePhoto = removePhoto)
            when (val r = api.saveNote(note?.id, draft)) {
                is ApiResult.Success -> onSaved(r.data)
                is ApiResult.Failure -> error = r.error.message
            }
            saving = false
        }
    }

    fun delete() {
        val id = note?.id ?: return
        saving = true; error = null
        scope.launch {
            when (val r = api.deleteNote(id)) {
                is ApiResult.Success -> onSaved(null)
                is ApiResult.Failure -> error = r.error.message
            }
            saving = false
        }
    }

    Dialog(onDismissRequest = onDismiss, properties = DialogProperties(usePlatformDefaultWidth = false)) {
        Surface(Modifier.fillMaxSize(), color = FocusBg) {
            Column(Modifier.fillMaxSize().systemBarsPadding().imePadding()) {
                Surface(color = Color.White) {
                    Row(Modifier.fillMaxWidth().padding(start = 18.dp, end = 8.dp, top = 8.dp, bottom = 12.dp),
                        verticalAlignment = Alignment.CenterVertically) {
                        Column(Modifier.weight(1f)) {
                            Text("오늘의 메모", fontSize = 20.sp, fontWeight = FontWeight.Black)
                            Text(
                                listOfNotNull(
                                    CalendarLogic.dayTitle(date),
                                    day?.takeIf { it.sessions > 0 }?.let { "순공 ${CalendarLogic.hm(it.focusSec)} · 세션 ${it.sessions}개" },
                                ).joinToString(" · "),
                                fontSize = 12.sp, color = FocusMute,
                            )
                        }
                        TextButton(onClick = onDismiss, enabled = !saving) { Text("닫기", color = FocusIndigo) }
                    }
                }
                HorizontalDivider(color = FocusDivider)

                Column(
                    Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(16.dp),
                    verticalArrangement = Arrangement.spacedBy(14.dp),
                ) {
                    FocusCard {
                        CardLabel("메모")
                        Spacer(Modifier.height(6.dp))
                        OutlinedTextField(
                            value = content, onValueChange = { content = it },
                            placeholder = { Text("오늘 공부한 내용 · 느낀 점") },
                            minLines = 5, modifier = Modifier.fillMaxWidth(),
                        )
                    }
                    FocusCard {
                        CardLabel("사진")
                        Spacer(Modifier.height(8.dp))
                        val shown: Any? = photo ?: note?.imageUrl?.takeUnless { removePhoto }
                        if (shown != null) {
                            AsyncImage(
                                model = shown, contentDescription = "기록 사진",
                                modifier = Modifier.fillMaxWidth().height(180.dp).clip(RoundedCornerShape(14.dp)),
                                contentScale = ContentScale.Crop,
                            )
                            Spacer(Modifier.height(8.dp))
                        }
                        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            OutlinedButton(onClick = { pick.launch("image/*") }, enabled = !saving) {
                                Text(if (shown == null) "📷 사진 첨부" else "사진 바꾸기", color = FocusIndigo)
                            }
                            if (shown != null) {
                                TextButton(onClick = { photo = null; removePhoto = note?.imageUrl != null; labelStatus = "" },
                                    enabled = !saving) { Text("사진 빼기", color = FocusMute) }
                            }
                        }
                        if (labelStatus.isNotEmpty()) {
                            Spacer(Modifier.height(6.dp))
                            Text(labelStatus, fontSize = 12.sp, color = FocusMute)
                        }
                        Text("사진은 기기 안에서 분석되고, 저장을 누르면 사진과 태그가 서버에 올라갑니다.",
                            fontSize = 11.sp, color = FocusMute, modifier = Modifier.padding(top = 6.dp))
                    }
                    FocusCard {
                        CardLabel("태그 (최대 ${Tags.MAX_TAGS}개)")
                        Spacer(Modifier.height(8.dp))
                        if (tags.isEmpty()) Text("사진을 첨부하면 ML Kit 가 자동으로 태그를 붙여요.", fontSize = 13.sp, color = FocusMute)
                        TagChips(tags, mlTags, onRemove = { t -> tags = tags - t })
                        Spacer(Modifier.height(8.dp))
                        Row(verticalAlignment = Alignment.CenterVertically) {
                            OutlinedTextField(
                                value = newTag, onValueChange = { newTag = it.take(40) }, singleLine = true,
                                placeholder = { Text("태그 직접 추가") }, modifier = Modifier.weight(1f),
                            )
                            TextButton(
                                onClick = { tags = Tags.merge(tags, listOf(newTag)); newTag = "" },
                                enabled = newTag.isNotBlank() && tags.size < Tags.MAX_TAGS,
                            ) { Text("추가", color = FocusIndigo) }
                        }
                    }
                    error?.let { Text(it, color = FocusRed, fontSize = 13.sp) }
                    if (note != null) {
                        TextButton(onClick = { confirmDelete = true }, enabled = !saving,
                            modifier = Modifier.align(Alignment.CenterHorizontally)) { Text("메모 삭제", color = FocusRed) }
                    }
                }
                Button(
                    onClick = ::save, enabled = !saving,
                    shape = RoundedCornerShape(14.dp),
                    colors = ButtonDefaults.buttonColors(containerColor = FocusIndigo),
                    modifier = Modifier.fillMaxWidth().padding(16.dp).height(52.dp),
                ) { Text(if (saving) "저장 중…" else "저장", fontSize = 16.sp, fontWeight = FontWeight.Bold) }
            }
        }
    }

    if (confirmDelete) {
        AlertDialog(
            onDismissRequest = { confirmDelete = false },
            title = { Text("메모 삭제") },
            text = { Text("${CalendarLogic.dayTitle(date)} 메모를 삭제할까요?") },
            confirmButton = { TextButton(onClick = { confirmDelete = false; delete() }) { Text("삭제", color = FocusRed) } },
            dismissButton = { TextButton(onClick = { confirmDelete = false }) { Text("취소") } },
        )
    }
}
