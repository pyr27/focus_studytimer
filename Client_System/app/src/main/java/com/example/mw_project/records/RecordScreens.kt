package com.example.mw_project.records

import android.content.Intent
import android.net.Uri
import androidx.activity.compose.BackHandler
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ExperimentalLayoutApi
import androidx.compose.foundation.layout.FlowRow
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.systemBarsPadding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.DatePicker
import androidx.compose.material3.DatePickerDialog
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.ExtendedFloatingActionButton
import androidx.compose.material3.HorizontalDivider
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.SelectableDates
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.material3.rememberDatePickerState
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
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import coil.compose.AsyncImage
import com.example.mw_project.Post
import com.example.mw_project.SITE_URL
import com.example.mw_project.data.ApiResult
import com.example.mw_project.data.FocusApi
import com.example.mw_project.data.RecordDraft
import com.example.mw_project.data.Records
import com.example.mw_project.data.SessionGroup
import com.example.mw_project.data.compressForUpload
import com.example.mw_project.data.daySessionGroups
import com.example.mw_project.data.deleteRecord
import com.example.mw_project.data.records
import com.example.mw_project.data.saveRecord
import com.example.mw_project.home.CardLabel
import com.example.mw_project.home.FocusCard
import com.example.mw_project.home.Format
import com.example.mw_project.ml.Tags
import com.example.mw_project.ml.labelImage
import com.example.mw_project.ml.rememberImageLabeler
import com.example.mw_project.todayString
import com.example.mw_project.ui.theme.FocusBg
import com.example.mw_project.ui.theme.FocusDivider
import com.example.mw_project.ui.theme.FocusIndigo
import com.example.mw_project.ui.theme.FocusIndigoSoft
import com.example.mw_project.ui.theme.FocusMute
import com.example.mw_project.ui.theme.FocusRed
import com.example.mw_project.ui.theme.FocusTrack
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

/** 기록 탭 데이터 (탭을 오가도 유지). */
class RecordsState {
    var posts by mutableStateOf<List<Post>>(emptyList())
        private set
    var loading by mutableStateOf(false)
        private set
    var loaded by mutableStateOf(false)
        private set
    var error by mutableStateOf<String?>(null)
        private set

    suspend fun load(api: FocusApi) {
        loading = true
        when (val r = api.records()) {
            is ApiResult.Success -> { posts = r.data; error = null; loaded = true }
            is ApiResult.Failure -> error = r.error.message
        }
        loading = false
    }
}

/** 작성(post == null) 또는 수정 대상 */
private data class EditTarget(val post: Post?)

/** 기록 탭: 목록 → 상세 → 작성 · 수정 (전체 화면). */
@Composable
fun RecordsTab(api: FocusApi, state: RecordsState) {
    val scope = rememberCoroutineScope()
    var detail by remember { mutableStateOf<Post?>(null) }
    var editing by remember { mutableStateOf<EditTarget?>(null) }
    var notice by remember { mutableStateOf<String?>(null) }

    LaunchedEffect(state) { if (!state.loaded) state.load(api) }

    Box(Modifier.fillMaxSize()) {
        RecordList(state, notice, onOpen = { detail = it; notice = null }, onRetry = { scope.launch { state.load(api) } })
        ExtendedFloatingActionButton(
            onClick = { editing = EditTarget(null); notice = null },
            icon = { Icon(Icons.Filled.Edit, contentDescription = null) },
            text = { Text("기록 쓰기", fontWeight = FontWeight.Bold) },
            containerColor = FocusIndigo, contentColor = Color.White,
            modifier = Modifier.align(Alignment.BottomEnd).padding(16.dp),
        )
    }

    detail?.let { post ->
        RecordDetailScreen(
            api = api, post = post,
            onBack = { detail = null },
            onEdit = { editing = EditTarget(post) },
            onDeleted = { detail = null; notice = "기록을 삭제했어요."; scope.launch { state.load(api) } },
        )
    }
    editing?.let { target ->
        RecordEditorScreen(
            api = api, post = target.post,
            onClose = { editing = null },
            onSaved = { saved ->
                editing = null
                if (target.post != null) detail = saved else notice = "기록을 저장했어요."
                scope.launch { state.load(api) }
            },
        )
    }
}

@Composable
private fun RecordList(state: RecordsState, notice: String?, onOpen: (Post) -> Unit, onRetry: () -> Unit) {
    LazyColumn(
        Modifier.fillMaxSize(),
        contentPadding = PaddingValues(start = 14.dp, end = 14.dp, top = 8.dp, bottom = 96.dp),   // 아래 '기록 쓰기' 버튼 자리
        verticalArrangement = Arrangement.spacedBy(6.dp),
    ) {
        notice?.let { item { Text(it, fontSize = 13.sp, color = FocusIndigo, modifier = Modifier.padding(top = 6.dp)) } }
        state.error?.let { msg ->
            item {
                Column(Modifier.padding(top = 12.dp)) {
                    Text(msg, fontSize = 13.sp, color = FocusRed)
                    TextButton(onClick = onRetry) { Text("다시 불러오기", color = FocusIndigo) }
                }
            }
        }
        when {
            !state.loaded && state.loading -> item {
                Row(Modifier.fillMaxWidth().padding(top = 40.dp), horizontalArrangement = Arrangement.Center) {
                    CircularProgressIndicator(color = FocusIndigo)
                }
            }
            state.loaded && state.posts.isEmpty() -> item {
                Column(Modifier.fillMaxWidth().padding(top = 48.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                    Text("아직 스터디 기록이 없어요", fontSize = 16.sp, fontWeight = FontWeight.Bold)
                    Text("오른쪽 아래 '기록 쓰기'로 오늘 공부를 남겨 보세요.", fontSize = 13.sp, color = FocusMute,
                        modifier = Modifier.padding(top = 4.dp))
                }
            }
        }
        // 웹 /records/ 와 같은 순서: 날짜별 묶음(최신 위) · 측정 시간 → 제목 → 내용 3줄 · 사진은 있을 때만 썸네일
        Records.groupByDay(state.posts).forEach { (day, dayPosts) ->
            item(key = "day-$day") {
                Text(Format.koreanDate(day), fontSize = 13.sp, fontWeight = FontWeight.Bold, color = FocusMute,
                    modifier = Modifier.padding(top = 10.dp, bottom = 2.dp))
            }
            items(dayPosts, key = { it.id }) { post -> RecordRow(post) { onOpen(post) } }
        }
    }
}

/** 기록 목록 한 줄: 측정 시간 → 제목 → 내용 3줄, 사진은 있을 때만 오른쪽 작은 썸네일 */
@Composable
fun RecordRow(post: Post, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(14.dp)).background(Color.White).clickable(onClick = onClick)
            .padding(horizontal = 14.dp, vertical = 12.dp),
        verticalAlignment = Alignment.Top,
    ) {
        Column(Modifier.weight(1f)) {
            Text(Records.whenLine(post), fontSize = 12.sp, color = if (post.sessions.isEmpty()) FocusMute else FocusIndigo)
            Text(post.title, fontSize = 16.sp, fontWeight = FontWeight.Bold, modifier = Modifier.padding(top = 2.dp))
            if (post.text.isNotBlank()) {
                Text(post.text, fontSize = 14.sp, color = FocusMute, maxLines = 3, overflow = TextOverflow.Ellipsis,
                    modifier = Modifier.padding(top = 2.dp))
            }
        }
        if (Records.hasPhoto(post)) {
            Spacer(Modifier.width(12.dp))
            AsyncImage(
                model = post.imageUrl, contentDescription = null,
                modifier = Modifier.size(64.dp).clip(RoundedCornerShape(10.dp)), contentScale = ContentScale.Crop,
            )
        }
    }
}

/** 전체 화면 (상단 바 + 스크롤 본문). 키보드가 올라오면 본문이 줄어들어 입력 칸을 가리지 않는다 (imePadding). */
@Composable
private fun FullScreen(
    onBack: () -> Unit,
    title: String,
    actions: @Composable () -> Unit,
    content: @Composable () -> Unit,
) {
    Dialog(onDismissRequest = onBack, properties = DialogProperties(usePlatformDefaultWidth = false, decorFitsSystemWindows = false)) {
        Surface(Modifier.fillMaxSize(), color = FocusBg) {
            Column(Modifier.fillMaxSize().systemBarsPadding().imePadding()) {
                Surface(color = Color.White) {
                    Row(Modifier.fillMaxWidth().height(56.dp).padding(end = 6.dp), verticalAlignment = Alignment.CenterVertically) {
                        IconButton(onClick = onBack) {
                            Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = "뒤로")
                        }
                        Text(title, fontSize = 19.sp, fontWeight = FontWeight.Black, modifier = Modifier.weight(1f))
                        actions()
                    }
                }
                HorizontalDivider(color = FocusDivider)
                Box(Modifier.weight(1f)) { content() }
            }
        }
    }
}

@Composable
private fun SegmentLines(groups: List<SessionGroup>) {
    groups.forEach { g -> Text(g.label, fontSize = 14.sp, modifier = Modifier.padding(top = 6.dp)) }
}

/** 상세: 날짜 · 측정 구간 · 순공 합계 · 제목 · 내용 · 사진 + 수정 / 삭제(확인 후). */
@Composable
fun RecordDetailScreen(api: FocusApi, post: Post, onBack: () -> Unit, onEdit: () -> Unit, onDeleted: () -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var confirm by remember { mutableStateOf(false) }
    var deleting by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    val groups = RecordEditorLogic.linkedGroups(post)

    FullScreen(onBack = onBack, title = "스터디 기록", actions = {
        TextButton(onClick = onEdit, enabled = !deleting) { Text("수정", color = FocusIndigo, fontWeight = FontWeight.Bold) }
        TextButton(onClick = { confirm = true }, enabled = !deleting) { Text("삭제", color = FocusRed) }
    }) {
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            Text(Format.koreanDate(Records.day(post)), fontSize = 13.sp, color = FocusMute, fontWeight = FontWeight.Bold)
            FocusCard {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    CardLabel("측정 구간")
                    Spacer(Modifier.weight(1f))
                    if (groups.isNotEmpty()) {
                        Text("순공 합계 ${Format.duration(Records.focusSec(post))}", fontSize = 15.sp,
                            fontWeight = FontWeight.Bold, color = FocusIndigo)
                    }
                }
                if (groups.isEmpty()) {
                    Text("연결된 측정 구간이 없어요", fontSize = 14.sp, color = FocusMute, modifier = Modifier.padding(top = 6.dp))
                } else {
                    SegmentLines(groups)
                }
            }
            FocusCard {
                Text(post.title, fontSize = 20.sp, fontWeight = FontWeight.Black)
                if (post.text.isNotBlank()) {
                    Text(post.text, fontSize = 15.sp, lineHeight = 23.sp, modifier = Modifier.padding(top = 10.dp))
                }
            }
            if (Records.hasPhoto(post)) {
                AsyncImage(
                    model = post.imageUrl, contentDescription = "기록 사진",
                    modifier = Modifier.fillMaxWidth().heightIn(max = 420.dp).clip(RoundedCornerShape(18.dp)),
                    contentScale = ContentScale.FillWidth,
                )
            }
            if (deleting) Text("삭제하는 중…", fontSize = 13.sp, color = FocusMute)
            error?.let { Text(it, fontSize = 13.sp, color = FocusRed) }
            TextButton(onClick = {
                val intent = Intent(Intent.ACTION_SEND).apply {
                    type = "text/plain"
                    putExtra(Intent.EXTRA_TEXT, "$SITE_URL/post/${post.id}/")
                }
                context.startActivity(Intent.createChooser(intent, "스터디 기록 공유"))
            }, modifier = Modifier.align(Alignment.CenterHorizontally)) { Text("웹 링크 공유", color = FocusMute) }
        }
    }

    if (confirm) {
        AlertDialog(
            onDismissRequest = { confirm = false },
            title = { Text("기록 삭제") },
            text = { Text("'${post.title}' 기록을 삭제할까요? 삭제하면 되돌릴 수 없어요. (측정 기록은 그대로 남아요)") },
            confirmButton = {
                TextButton(onClick = {
                    confirm = false
                    deleting = true; error = null
                    scope.launch {
                        when (val r = api.deleteRecord(post.id)) {
                            is ApiResult.Success -> onDeleted()
                            is ApiResult.Failure -> error = "삭제하지 못했어요. ${r.error.message}"
                        }
                        deleting = false
                    }
                }) { Text("삭제", color = FocusRed) }
            },
            dismissButton = { TextButton(onClick = { confirm = false }) { Text("취소") } },
        )
    }
}

private val utcDay = SimpleDateFormat("yyyy-MM-dd", Locale.US).apply { timeZone = TimeZone.getTimeZone("UTC") }

/** DatePicker 는 UTC 자정 millis 로 날짜를 다룬다 */
private fun dateToMillis(date: String): Long? = try { utcDay.parse(date)?.time } catch (e: Exception) { null }
private fun millisToDate(millis: Long): String = utcDay.format(Date(millis))

/** 작성 · 수정 (전체 화면): 날짜 → 그날 측정 구간 (여러 개 고르기) → 제목 → 내용 → 사진(선택, ML Kit 태그). */
@OptIn(ExperimentalMaterial3Api::class, ExperimentalLayoutApi::class)
@Composable
fun RecordEditorScreen(api: FocusApi, post: Post?, onClose: () -> Unit, onSaved: (Post) -> Unit) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    val labeler = rememberImageLabeler()
    val today = remember { todayString() }
    val initialDate = remember { RecordEditorLogic.initialDate(post, today) }
    val linkedIds = remember { post?.sessions?.map { it.id }?.toSet().orEmpty() }

    var date by remember { mutableStateOf(initialDate) }
    var title by remember { mutableStateOf(post?.title ?: RecordEditorLogic.defaultTitle(initialDate)) }
    var text by remember { mutableStateOf(post?.text.orEmpty()) }
    var groups by remember { mutableStateOf<List<SessionGroup>>(emptyList()) }
    var groupsLoaded by remember { mutableStateOf(false) }
    var groupsError by remember { mutableStateOf<String?>(null) }
    var reloadKey by remember { mutableStateOf(0) }
    var selected by remember { mutableStateOf(emptySet<String>()) }
    var photo by remember { mutableStateOf<Uri?>(null) }
    var removePhoto by remember { mutableStateOf(false) }
    var mlTags by remember { mutableStateOf<List<String>>(emptyList()) }
    var labelStatus by remember { mutableStateOf("") }
    var saving by remember { mutableStateOf(false) }
    var error by remember { mutableStateOf<String?>(null) }
    var titleError by remember { mutableStateOf(false) }
    var pickDate by remember { mutableStateOf(false) }
    var confirmDiscard by remember { mutableStateOf(false) }
    val existingPhoto = post?.takeIf { Records.hasPhoto(it) }?.imageUrl
    val shownPhoto: Any? = photo ?: existingPhoto?.takeUnless { removePhoto }

    val dirty = date != initialDate || text != post?.text.orEmpty() || photo != null || removePhoto ||
        title != (post?.title ?: RecordEditorLogic.defaultTitle(initialDate)) ||
        (groupsLoaded && selected != (if (date == initialDate) RecordEditorLogic.preselect(groups, linkedIds) else emptySet()))
    fun close() { if (dirty && !saving) confirmDiscard = true else if (!saving) onClose() }
    BackHandler(onBack = ::close)

    // 날짜가 바뀌면 그날 묶음을 다시 받는다. 수정 화면에서 원래 날짜면 연결된 묶음을 미리 고른다
    LaunchedEffect(date, reloadKey) {
        groupsLoaded = false; groupsError = null
        when (val r = api.daySessionGroups(date)) {
            is ApiResult.Success -> {
                groups = r.data
                selected = if (date == initialDate) RecordEditorLogic.preselect(r.data, linkedIds) else emptySet()
                groupsLoaded = true
            }
            is ApiResult.Failure -> { groups = emptyList(); selected = emptySet(); groupsError = r.error.message }
        }
    }
    LaunchedEffect(photo) {
        val uri = photo ?: return@LaunchedEffect
        mlTags = emptyList()
        labelStatus = "사진 분석 중…"
        labelStatus = try {
            mlTags = Tags.fromLabels(labelImage(context, labeler, uri))
            if (mlTags.isEmpty()) "인식된 태그가 없어요." else "누르면 내용 끝에 붙어요"
        } catch (e: Exception) {
            "사진을 분석하지 못했어요."
        }
    }
    val pick = rememberLauncherForActivityResult(ActivityResultContracts.GetContent()) { uri ->
        if (uri != null) { photo = uri; removePhoto = false }
    }

    fun save() {
        RecordEditorLogic.validate(title)?.let { error = it; titleError = true; return }
        saving = true; error = null
        scope.launch {
            val file = photo?.let { uri -> withContext(Dispatchers.IO) { compressForUpload(context, uri) } }
            if (photo != null && file == null) {
                error = "사진을 읽을 수 없어요. 다른 사진을 골라 주세요."; saving = false
                return@launch
            }
            val draft = RecordDraft(
                studyDate = date, title = title.trim(), text = text.trim(),
                // 구간 목록을 못 받았으면 연결은 건드리지 않는다 (수정 시 기존 연결 유지)
                sessionIds = if (groupsLoaded) RecordEditorLogic.selectedIds(groups, selected) else null,
                photo = file, removePhoto = removePhoto && photo == null && existingPhoto != null,
            )
            when (val r = api.saveRecord(post?.id, draft)) {
                is ApiResult.Success -> onSaved(r.data)
                is ApiResult.Failure -> error = "저장하지 못했어요. ${r.error.message}"
            }
            saving = false
        }
    }

    FullScreen(onBack = ::close, title = if (post == null) "기록 쓰기" else "기록 수정", actions = {
        if (saving) {
            CircularProgressIndicator(color = FocusIndigo, strokeWidth = 2.5.dp, modifier = Modifier.size(22.dp).padding(end = 2.dp))
            Spacer(Modifier.width(12.dp))
        } else {
            Button(
                onClick = ::save, shape = RoundedCornerShape(12.dp),
                colors = ButtonDefaults.buttonColors(containerColor = FocusIndigo),
                contentPadding = PaddingValues(horizontal = 18.dp),
            ) { Text("저장", fontWeight = FontWeight.Bold) }
        }
    }) {
        Column(
            Modifier.fillMaxSize().verticalScroll(rememberScrollState()).padding(16.dp),
            verticalArrangement = Arrangement.spacedBy(14.dp),
        ) {
            // 1. 날짜
            FocusCard {
                CardLabel("공부한 날짜")
                Row(
                    Modifier.fillMaxWidth().padding(top = 6.dp).clip(RoundedCornerShape(12.dp))
                        .clickable(enabled = !saving) { pickDate = true }.padding(vertical = 6.dp),
                    verticalAlignment = Alignment.CenterVertically,
                ) {
                    Text(Format.koreanDate(date), fontSize = 17.sp, fontWeight = FontWeight.Bold, modifier = Modifier.weight(1f))
                    Icon(Icons.Filled.DateRange, contentDescription = "날짜 바꾸기", tint = FocusIndigo)
                }
            }

            // 2. 그날 측정 구간
            FocusCard {
                Row(verticalAlignment = Alignment.CenterVertically) {
                    CardLabel("측정 구간 · 눌러서 고르기")
                    Spacer(Modifier.weight(1f))
                    if (groups.isNotEmpty()) {
                        Text("고른 순공 ${Format.duration(RecordEditorLogic.selectedFocusSec(groups, selected))}",
                            fontSize = 14.sp, fontWeight = FontWeight.Bold, color = FocusIndigo)
                    }
                }
                Spacer(Modifier.height(8.dp))
                when {
                    groupsError != null -> {
                        Text("측정 구간을 불러오지 못했어요. ${groupsError}", fontSize = 13.sp, color = FocusRed)
                        TextButton(onClick = { reloadKey++ }) { Text("다시 불러오기", color = FocusIndigo) }
                    }
                    !groupsLoaded -> Text("불러오는 중…", fontSize = 14.sp, color = FocusMute)
                    groups.isEmpty() -> Text("이 날은 측정 기록이 없어요", fontSize = 14.sp, color = FocusMute)
                    else -> Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        groups.forEach { g ->
                            SegmentCard(g, on = g.key in selected, enabled = !saving) {
                                selected = RecordEditorLogic.toggle(selected, g.key)
                            }
                        }
                    }
                }
            }

            // 3. 제목 · 4. 내용
            FocusCard {
                CardLabel("제목")
                OutlinedTextField(
                    value = title, onValueChange = { title = it.take(200); if (it.isNotBlank()) titleError = false },
                    singleLine = true, isError = titleError, enabled = !saving,
                    supportingText = if (titleError) ({ Text("제목을 입력해 주세요.") }) else null,
                    modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
                )
                Spacer(Modifier.height(12.dp))
                CardLabel("내용")
                OutlinedTextField(
                    value = text, onValueChange = { text = it }, enabled = !saving,
                    placeholder = { Text("오늘 공부한 내용, 느낀 점, 내일 할 일") },
                    minLines = 8, modifier = Modifier.fillMaxWidth().padding(top = 6.dp),
                )
            }

            // 5. 사진 (선택)
            FocusCard {
                CardLabel("사진 (선택)")
                Spacer(Modifier.height(8.dp))
                if (shownPhoto != null) {
                    AsyncImage(
                        model = shownPhoto, contentDescription = "기록 사진 미리보기",
                        modifier = Modifier.fillMaxWidth().height(200.dp).clip(RoundedCornerShape(14.dp)),
                        contentScale = ContentScale.Crop,
                    )
                    Spacer(Modifier.height(8.dp))
                }
                Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    OutlinedButton(onClick = { pick.launch("image/*") }, enabled = !saving,
                        border = BorderStroke(1.dp, FocusIndigo)) {
                        Text(if (shownPhoto == null) "사진 추가" else "사진 바꾸기", color = FocusIndigo)
                    }
                    if (shownPhoto != null) {
                        TextButton(onClick = {
                            photo = null; removePhoto = existingPhoto != null; mlTags = emptyList(); labelStatus = ""
                        }, enabled = !saving) { Text("사진 빼기", color = FocusMute) }
                    }
                }
                if (labelStatus.isNotEmpty() || mlTags.isNotEmpty()) {
                    Spacer(Modifier.height(10.dp))
                    Text("ML Kit 태그 · $labelStatus", fontSize = 12.sp, color = FocusMute)
                    Spacer(Modifier.height(6.dp))
                    FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
                        mlTags.forEach { tag ->
                            Text(
                                "#$tag", fontSize = 13.sp, fontWeight = FontWeight.Bold, color = FocusIndigo,
                                modifier = Modifier.clip(RoundedCornerShape(999.dp)).background(FocusIndigoSoft)
                                    .clickable(enabled = !saving) { text = appendTag(text, tag) }
                                    .padding(horizontal = 12.dp, vertical = 6.dp),
                            )
                        }
                    }
                }
            }

            error?.let { Text(it, color = FocusRed, fontSize = 14.sp, modifier = Modifier.padding(horizontal = 4.dp)) }
            Spacer(Modifier.height(24.dp))
        }
    }

    if (pickDate) {
        val todayMillis = remember { dateToMillis(today) ?: System.currentTimeMillis() }
        val pickerState = rememberDatePickerState(
            initialSelectedDateMillis = dateToMillis(date),
            selectableDates = object : SelectableDates {
                override fun isSelectableDate(utcTimeMillis: Long) = utcTimeMillis <= todayMillis   // 미래 날짜는 고를 수 없음
            },
        )
        DatePickerDialog(
            onDismissRequest = { pickDate = false },
            confirmButton = {
                TextButton(onClick = {
                    pickerState.selectedDateMillis?.let { millis ->
                        val newDate = millisToDate(millis)
                        // 제목을 손대지 않았으면 새 날짜에 맞춰 바꾼다 ('12월 5일 공부 기록' → '12월 4일 공부 기록')
                        if (title == RecordEditorLogic.defaultTitle(date)) title = RecordEditorLogic.defaultTitle(newDate)
                        date = newDate
                    }
                    pickDate = false
                }) { Text("확인", color = FocusIndigo) }
            },
            dismissButton = { TextButton(onClick = { pickDate = false }) { Text("취소") } },
        ) { DatePicker(state = pickerState, showModeToggle = false) }
    }
    if (confirmDiscard) {
        AlertDialog(
            onDismissRequest = { confirmDiscard = false },
            title = { Text("작성 그만두기") },
            text = { Text("저장하지 않은 내용은 사라져요. 나갈까요?") },
            confirmButton = { TextButton(onClick = { confirmDiscard = false; onClose() }) { Text("나가기", color = FocusRed) } },
            dismissButton = { TextButton(onClick = { confirmDiscard = false }) { Text("계속 쓰기", color = FocusIndigo) } },
        )
    }
}

/** 태그를 내용 끝에 붙인다 (이미 있으면 그대로) */
internal fun appendTag(text: String, tag: String): String {
    val t = "#$tag"
    if (text.split(Regex("\\s+")).contains(t)) return text
    return if (text.isBlank()) t else "${text.trimEnd()} $t"
}

@Composable
private fun SegmentCard(g: SessionGroup, on: Boolean, enabled: Boolean, onToggle: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().clip(RoundedCornerShape(12.dp))
            .background(if (on) FocusIndigoSoft else Color.White)
            .border(if (on) 1.5.dp else 1.dp, if (on) FocusIndigo else FocusTrack, RoundedCornerShape(12.dp))
            .toggleable(value = on, enabled = enabled, role = Role.Checkbox, onValueChange = { onToggle() })
            .padding(horizontal = 12.dp, vertical = 12.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Column(Modifier.weight(1f)) {
            Text(g.label, fontSize = 14.sp, fontWeight = if (on) FontWeight.Bold else FontWeight.Normal,
                color = if (on) FocusIndigo else Color.Unspecified)
            if (g.count > 1) Text("측정 ${g.count}번을 한 묶음으로", fontSize = 11.sp, color = FocusMute)
        }
        Spacer(Modifier.width(8.dp))
        if (on) {
            Icon(Icons.Filled.CheckCircle, contentDescription = "선택됨", tint = FocusIndigo, modifier = Modifier.size(22.dp))
        } else {
            Box(Modifier.size(22.dp).border(1.5.dp, FocusTrack, RoundedCornerShape(999.dp)))
        }
    }
}
