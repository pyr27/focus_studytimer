package com.example.mw_project

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Star
import androidx.compose.material3.Icon
import androidx.compose.ui.graphics.vector.ImageVector
import com.example.mw_project.data.LinkedSession
import com.example.mw_project.data.Records
import com.example.mw_project.data.parsePosts
import com.example.mw_project.ui.theme.FocusIndigoSoft
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.draw.clip
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import android.content.Intent
import android.net.Uri
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import coil.compose.AsyncImage
import com.example.mw_project.auth.LoginScreen
import com.example.mw_project.calendar.CalendarScreen
import com.example.mw_project.calendar.CalendarState
import com.example.mw_project.calendar.calendarSubtitle
import com.example.mw_project.note.NoteCard
import com.example.mw_project.note.NoteEditorDialog
import com.example.mw_project.friends.FriendsScreen
import com.example.mw_project.friends.FriendsState
import com.example.mw_project.friends.RankingScreen
import com.example.mw_project.friends.RankingState
import com.example.mw_project.data.API_BASE_URL
import com.example.mw_project.data.AuthSession
import com.example.mw_project.data.FocusApi
import com.example.mw_project.data.TokenStore
import androidx.compose.foundation.background
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.semantics.Role
import com.example.mw_project.home.Format
import com.example.mw_project.home.HomeScreen
import com.example.mw_project.home.HomeState
import com.example.mw_project.ui.theme.FocusBg
import com.example.mw_project.ui.theme.FocusDivider
import com.example.mw_project.ui.theme.FocusIndigo
import com.example.mw_project.ui.theme.FocusMute
import com.example.mw_project.ui.theme.FocusTrack
import com.example.mw_project.ui.theme.Mw_projectTheme
import com.example.mw_project.ml.ImageLabel
import com.example.mw_project.ml.labelImage
import com.example.mw_project.ml.rememberImageLabeler
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.MediaType.Companion.toMediaTypeOrNull
import okhttp3.MultipartBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.RequestBody.Companion.asRequestBody
import org.json.JSONArray
import java.io.File
import java.io.FileOutputStream
import java.text.SimpleDateFormat
import java.util.*

// 서버 주소: app/build.gradle.kts 의 focusApiBaseUrl 한 곳에서 관리 (기본 http://10.0.2.2:8000)
val SITE_URL: String = API_BASE_URL

data class Post(
    val id: Int,
    val author: Int,
    val authorName: String,
    val title: String,
    val text: String,
    val publishedDate: String,
    val imageUrl: String?,
    val studyDate: String? = null,                    // 공부한 날짜 (웹에서 고름, 없으면 게시일)
    val sessions: List<LinkedSession> = emptyList(),  // 연결된 측정 구간 (읽기 전용)
)

class MainActivity : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        val store = TokenStore(this)
        val api = FocusApi(store)
        setContent {
            Mw_projectTheme {
                Surface(modifier = Modifier.fillMaxSize()) {
                    FocusApp(store, api)
                }
            }
        }
    }
}

/** 토큰이 없으면 로그인, 있으면 메인 화면 (재실행 시 저장된 토큰으로 자동 로그인). */
@Composable
fun FocusApp(store: TokenStore, api: FocusApi) {
    val session by store.session.collectAsState()
    val notice by store.notice.collectAsState()
    val current = session
    if (current == null) {
        LoginScreen(api, notice)
    } else {
        MainShell(current, api)
    }
}

enum class Tab(val label: String, val icon: ImageVector) {
    HOME("홈", Icons.Filled.Home),
    CALENDAR("달력", Icons.Filled.DateRange),
    RANKING("랭킹", Icons.Filled.Star),
    FRIENDS("친구", Icons.Filled.Person),
    BLOG("기록", Icons.Filled.Edit),
}  // BLOG = 스터디 기록 (웹 /records/ 와 같은 글)

@Composable
fun MainShell(session: AuthSession, api: FocusApi) {
    var tab by rememberSaveable { mutableStateOf(Tab.HOME) }
    val homeState = remember(session.token) { HomeState() }  // 탭을 오가도 홈 데이터 유지
    val calendarState = remember(session.token) { CalendarState(todayString()) }
    val friendsState = remember(session.token) { FriendsState() }
    val rankingState = remember(session.token) { RankingState() }
    val scope = rememberCoroutineScope()
    Column(Modifier.fillMaxSize().background(FocusBg).systemBarsPadding()) {
        when (tab) {
            Tab.HOME -> ScreenHeader(
                title = "오늘의 Focus",
                subtitle = listOfNotNull(homeState.data?.stats?.date?.let(Format::koreanDate), "${session.username} 님")
                    .joinToString(" · "),
                onLogout = api::logout,
                onRefresh = { scope.launch { homeState.load(api) } },
                refreshing = homeState.loading,
            )
            Tab.CALENDAR -> ScreenHeader(
                title = calendarState.month.label,
                subtitle = calendarSubtitle(calendarState),
                onLogout = api::logout,
                onRefresh = { scope.launch { calendarState.load(api) } },
                refreshing = calendarState.loading,
            )
            Tab.RANKING -> ScreenHeader(
                title = "친구 랭킹", subtitle = "나 + 친구 · 순공시간", onLogout = api::logout,
                onRefresh = { scope.launch { rankingState.load(api) } }, refreshing = rankingState.loading,
            )
            Tab.FRIENDS -> ScreenHeader(
                title = "친구", subtitle = "${session.username} 님", onLogout = api::logout,
                onRefresh = { scope.launch { friendsState.load(api) } }, refreshing = friendsState.loading,
            )
            Tab.BLOG -> ScreenHeader(title = "스터디 기록", subtitle = "${session.username} 님", onLogout = api::logout)
        }
        Box(Modifier.weight(1f)) {
            when (tab) {
                Tab.HOME -> HomeScreen(api, homeState)
                Tab.CALENDAR -> CalendarWithNotes(api, calendarState)
                Tab.RANKING -> RankingScreen(api, rankingState)
                Tab.FRIENDS -> FriendsScreen(api, friendsState)
                Tab.BLOG -> PhotoBlogScreen(api.http)
            }
        }
        BottomTabs(tab, onSelect = { tab = it })
    }
}

/** 달력 + 날짜를 누르면 그날 세션 · 오늘의 메모, [메모 쓰기/수정] → 편집 화면 (C3 · C5) */
@Composable
fun CalendarWithNotes(api: FocusApi, state: CalendarState) {
    var editing by remember { mutableStateOf<String?>(null) }
    CalendarScreen(api, state) { date ->
        NoteCard(state.note, state.noteLoaded, state.noteError?.message, onEdit = { editing = date })
    }
    editing?.let { date ->
        NoteEditorDialog(
            api = api, date = date, note = state.note.takeIf { it?.date == date },
            day = state.monthly?.day(date),
            onDismiss = { editing = null },
            onSaved = { saved -> state.noteChanged(date, saved); editing = null },
        )
    }
}

/** 기기 시간대 기준 오늘 "2026-12-05" (달력 첫 화면 · 오늘 표시) */
fun todayString(): String = SimpleDateFormat("yyyy-MM-dd", Locale.US).format(Date())

/** 목업 .tab: 흰 배경 · 둥근 사각 아이콘 · 선택 시 인디고. */
@Composable
fun BottomTabs(selected: Tab, onSelect: (Tab) -> Unit) {
    HorizontalDivider(color = FocusTrack)
    Row(Modifier.fillMaxWidth().background(Color.White).height(60.dp), verticalAlignment = Alignment.CenterVertically) {
        Tab.entries.forEach { t ->
            val on = t == selected
            Column(
                Modifier.weight(1f).fillMaxHeight()
                    .selectable(selected = on, role = Role.Tab, onClick = { onSelect(t) }),
                horizontalAlignment = Alignment.CenterHorizontally,
                verticalArrangement = Arrangement.Center,
            ) {
                // 선택된 탭은 인디고, 나머지는 회색 (글자는 아래 Text 가 읽어 주므로 아이콘 설명은 생략)
                Icon(t.icon, contentDescription = null, tint = if (on) FocusIndigo else FocusMute, modifier = Modifier.size(24.dp))
                Spacer(Modifier.height(3.dp))
                Text(t.label, fontSize = 11.sp, color = if (on) FocusIndigo else FocusMute,
                    fontWeight = if (on) FontWeight.Bold else FontWeight.Normal)
            }
        }
    }
}

/** 목업 .head: 흰 배경 · 굵은 제목 · 회색 부제 + (새로고침) · 로그아웃. */
@Composable
fun ScreenHeader(
    title: String,
    subtitle: String,
    onLogout: () -> Unit,
    onRefresh: (() -> Unit)? = null,
    refreshing: Boolean = false,
) {
    var confirm by remember { mutableStateOf(false) }
    Surface(color = Color.White) {
        Row(
            Modifier.fillMaxWidth().padding(start = 18.dp, end = 8.dp, top = 8.dp, bottom = 12.dp),
            verticalAlignment = Alignment.CenterVertically,
        ) {
            Column(Modifier.weight(1f)) {
                Text(title, fontSize = 20.sp, fontWeight = FontWeight.Black)
                Text(subtitle, fontSize = 12.sp, color = FocusMute)
            }
            if (onRefresh != null) {
                TextButton(onClick = onRefresh, enabled = !refreshing) {
                    Text(if (refreshing) "불러오는 중" else "새로고침", color = if (refreshing) FocusMute else FocusIndigo)
                }
            }
            TextButton(onClick = { confirm = true }) { Text("로그아웃", color = FocusIndigo) }
        }
    }
    HorizontalDivider(color = FocusDivider)
    if (confirm) {
        AlertDialog(
            onDismissRequest = { confirm = false },
            title = { Text("로그아웃") },
            text = { Text("저장된 로그인 정보를 삭제할까요?") },
            confirmButton = { TextButton(onClick = { confirm = false; onLogout() }) { Text("로그아웃") } },
            dismissButton = { TextButton(onClick = { confirm = false }) { Text("취소") } },
        )
    }
}

@Composable
fun PhotoBlogScreen(client: OkHttpClient) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()

    var posts by remember { mutableStateOf<List<Post>>(emptyList()) }
    var statusText by remember { mutableStateOf("동기화를 눌러 스터디 기록을 불러오세요") }
    var showUploadDialog by remember { mutableStateOf(false) }

    // 요구사항 3: 상세화면 전환용 상태. null이면 목록, 아니면 해당 Post 상세
    var selectedPost by remember { mutableStateOf<Post?>(null) }
    // 요구사항 3: 수정 다이얼로그 표시 여부
    var showEditDialog by remember { mutableStateOf(false) }

    fun syncPosts() {
        scope.launch {
            statusText = "동기화 중..."
            try {
                val result = withContext(Dispatchers.IO) {
                    val request = Request.Builder().url("$SITE_URL/api_root/Post/").build()
                    client.newCall(request).execute().use { response ->
                        parsePosts(response.body?.string() ?: "[]")
                    }
                }
                // 최신 날짜가 위 (공부한 날짜, 없으면 게시일) — 목록은 날짜별로 묶어서 보여 준다
                posts = result
                statusText = if (result.isEmpty()) "아직 스터디 기록이 없어요. 첫 기록을 남겨 보세요." else "스터디 기록 ${result.size}개를 불러왔어요"
            } catch (e: Exception) {
                statusText = "동기화 실패: ${e.message}"
            }
        }
    }

    fun deletePost(post: Post) {
        scope.launch {
            statusText = "삭제 중..."
            try {
                withContext(Dispatchers.IO) {
                    val request = Request.Builder()
                        .url("$SITE_URL/api_root/Post/${post.id}/")
                        .delete()
                        .build()
                    client.newCall(request).execute().use { response ->
                        if (!response.isSuccessful) {
                            throw Exception("서버 응답 ${response.code}")
                        }
                    }
                }
                statusText = "삭제 완료"
                selectedPost = null
                syncPosts()
            } catch (e: Exception) {
                statusText = "삭제 실패: ${e.message}"
            }
        }
    }

    fun uploadPost(title: String, text: String, imageUri: Uri?) {
        scope.launch {
            statusText = "업로드 중..."
            try {
                withContext(Dispatchers.IO) {
                    val now = SimpleDateFormat(
                        "yyyy-MM-dd'T'HH:mm:ssXXX", Locale.getDefault()
                    ).format(Date())

                    // author 는 보내지 않는다: 토큰(AuthInterceptor)으로 인증된 사용자를 서버가 게시자로 지정
                    val bodyBuilder = MultipartBody.Builder()
                        .setType(MultipartBody.FORM)
                        .addFormDataPart("title", title)
                        .addFormDataPart("text", text)
                        .addFormDataPart("created_date", now)
                        .addFormDataPart("published_date", now)

                    if (imageUri != null) {
                        val inputStream = context.contentResolver.openInputStream(imageUri)
                        val tempFile = File(context.cacheDir, "upload_temp.jpg")
                        FileOutputStream(tempFile).use { out -> inputStream?.copyTo(out) }
                        bodyBuilder.addFormDataPart(
                            "image", tempFile.name,
                            tempFile.asRequestBody("image/jpeg".toMediaTypeOrNull())
                        )
                    }

                    val request = Request.Builder()
                        .url("$SITE_URL/api_root/Post/")
                        .post(bodyBuilder.build())
                        .build()

                    client.newCall(request).execute().use { response ->
                        if (!response.isSuccessful) {
                            throw Exception("서버 응답 ${response.code}: ${response.body?.string()}")
                        }
                    }
                }
                statusText = "업로드 성공!"
                showUploadDialog = false
                syncPosts()
            } catch (e: Exception) {
                statusText = "업로드 실패: ${e.message}"
            }
        }
    }

    // 요구사항 3: 수정 - title/text 갱신 (이미지는 선택 시에만 변경)
    fun editPost(post: Post, title: String, text: String, imageUri: Uri?) {
        scope.launch {
            statusText = "수정 중..."
            try {
                withContext(Dispatchers.IO) {
                    val bodyBuilder = MultipartBody.Builder()
                        .setType(MultipartBody.FORM)
                        .addFormDataPart("title", title)
                        .addFormDataPart("text", text)

                    if (imageUri != null) {
                        val inputStream = context.contentResolver.openInputStream(imageUri)
                        val tempFile = File(context.cacheDir, "edit_temp.jpg")
                        FileOutputStream(tempFile).use { out -> inputStream?.copyTo(out) }
                        bodyBuilder.addFormDataPart(
                            "image", tempFile.name,
                            tempFile.asRequestBody("image/jpeg".toMediaTypeOrNull())
                        )
                    }

                    val request = Request.Builder()
                        .url("$SITE_URL/api_root/Post/${post.id}/")
                        .patch(bodyBuilder.build())
                        .build()

                    client.newCall(request).execute().use { response ->
                        if (!response.isSuccessful) {
                            throw Exception("서버 응답 ${response.code}: ${response.body?.string()}")
                        }
                    }
                }
                statusText = "수정 완료!"
                showEditDialog = false
                selectedPost = null
                syncPosts()
            } catch (e: Exception) {
                statusText = "수정 실패: ${e.message}"
            }
        }
    }

    fun sharePost(post: Post) {
        val link = "$SITE_URL/post/${post.id}/"
        val intent = Intent(Intent.ACTION_SEND).apply {
            type = "text/plain"
            putExtra(Intent.EXTRA_TEXT, link)
        }
        context.startActivity(Intent.createChooser(intent, "스터디 기록 공유"))
    }

    if (selectedPost != null) {
        // 요구사항 3: 상세화면 (title, 게시자, text, date, 수정/삭제) + 요구사항 4: 공유
        PostDetailScreen(
            post = selectedPost!!,
            onBack = { selectedPost = null },
            onEdit = { showEditDialog = true },
            onDelete = { deletePost(selectedPost!!) },
            onShare = { sharePost(selectedPost!!) }
        )

        if (showEditDialog) {
            PostFormDialog(
                title = "기록 수정",
                initialTitle = selectedPost!!.title,
                initialText = selectedPost!!.text,
                requireImage = false,
                onDismiss = { showEditDialog = false },
                onSubmit = { t, txt, uri -> editPost(selectedPost!!, t, txt, uri) }
            )
        }
    } else {
        // 요구사항 1: 목록 화면 - title, 게시자, date만 표시
        Column(modifier = Modifier.fillMaxSize().padding(12.dp)) {
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.spacedBy(8.dp)
            ) {
                Button(onClick = { syncPosts() }, modifier = Modifier.weight(1f)) {
                    Text("동기화")
                }
                Button(onClick = { showUploadDialog = true }, modifier = Modifier.weight(1f)) {
                    Text("기록 쓰기")
                }
            }

            Spacer(modifier = Modifier.height(8.dp))
            Text(statusText)
            Spacer(modifier = Modifier.height(8.dp))

            // 웹 /records/ 와 같은 순서: 측정 시간 → 제목 → 내용(3줄), 사진은 있을 때만 오른쪽 작은 썸네일
            LazyColumn(verticalArrangement = Arrangement.spacedBy(2.dp)) {
                Records.groupByDay(posts).forEach { (day, dayPosts) ->
                    item(key = "day-$day") {
                        Text(Format.koreanDate(day), fontSize = 13.sp, fontWeight = FontWeight.Bold, color = FocusMute,
                            modifier = Modifier.padding(top = 12.dp, bottom = 4.dp))
                    }
                    items(dayPosts, key = { it.id }) { post -> RecordRow(post) { selectedPost = post } }
                }
            }
        }

        if (showUploadDialog) {
            PostFormDialog(
                title = "기록 쓰기",
                initialTitle = "",
                initialText = "",
                requireImage = true,
                onDismiss = { showUploadDialog = false },
                onSubmit = { t, txt, uri -> uploadPost(t, txt, uri) }
            )
        }
    }
}

// 요구사항 3: 게시글 상세화면 - title, 게시자, text, date, 수정/삭제 + 공유 버튼
/** 기록 목록 한 줄: 측정 시간 → 제목 → 내용 3줄, 사진은 있을 때만 오른쪽 작은 썸네일 (없으면 자리도 비우지 않음) */
@Composable
fun RecordRow(post: Post, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().background(Color.White, RoundedCornerShape(14.dp)).clickable(onClick = onClick)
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

@Composable
fun PostDetailScreen(
    post: Post,
    onBack: () -> Unit,
    onEdit: () -> Unit,
    onDelete: () -> Unit,
    onShare: () -> Unit
) {
    var showDeleteConfirm by remember { mutableStateOf(false) }

    Column(modifier = Modifier.fillMaxSize().padding(12.dp)) {
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            TextButton(onClick = onBack) { Text("< 목록으로") }
        }
        Spacer(modifier = Modifier.height(8.dp))

        Text(post.title, style = MaterialTheme.typography.headlineSmall)
        Text(Format.koreanDate(Records.day(post)), style = MaterialTheme.typography.bodyMedium, color = FocusMute)

        // 연결된 측정 구간 (읽기 전용 — 연결 · 변경은 웹 작성 화면에서)
        if (post.sessions.isNotEmpty()) {
            Spacer(modifier = Modifier.height(8.dp))
            Column(Modifier.fillMaxWidth().background(FocusIndigoSoft, RoundedCornerShape(14.dp)).padding(12.dp)) {
                Row {
                    Text("연결된 측정", fontSize = 12.sp, color = FocusMute, modifier = Modifier.weight(1f))
                    Text("순공 합계 ${Format.duration(Records.focusSec(post))}", fontSize = 14.sp,
                        fontWeight = FontWeight.Bold, color = FocusIndigo)
                }
                post.sessions.sortedBy { it.startedAt }.forEach { s ->
                    Text(Records.sessionLine(s), fontSize = 14.sp, modifier = Modifier.padding(top = 4.dp))
                }
            }
        }

        if (Records.hasPhoto(post)) {
            Spacer(modifier = Modifier.height(8.dp))
            AsyncImage(
                model = post.imageUrl,
                contentDescription = post.title,
                modifier = Modifier.fillMaxWidth().height(260.dp),
                contentScale = ContentScale.Crop
            )
        }

        Spacer(modifier = Modifier.height(8.dp))
        Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
            Button(onClick = onEdit) { Text("수정") }
            Button(onClick = { showDeleteConfirm = true }) { Text("삭제") }
            Button(onClick = onShare) { Text("공유") }
        }

        Spacer(modifier = Modifier.height(12.dp))
        Text(post.text)
    }

    if (showDeleteConfirm) {
        AlertDialog(
            onDismissRequest = { showDeleteConfirm = false },
            title = { Text("기록 삭제") },
            text = { Text("'${post.title}' 기록을 삭제할까요?") },
            confirmButton = {
                TextButton(onClick = {
                    showDeleteConfirm = false
                    onDelete()
                }) { Text("삭제") }
            },
            dismissButton = {
                TextButton(onClick = { showDeleteConfirm = false }) { Text("취소") }
            }
        )
    }
}

// 업로드/수정 공용 다이얼로그: initialTitle/initialText가 있으면 수정 모드로 동작
@Composable
fun PostFormDialog(
    title: String,
    initialTitle: String,
    initialText: String,
    requireImage: Boolean,
    onDismiss: () -> Unit,
    onSubmit: (title: String, text: String, imageUri: Uri?) -> Unit
) {
    val context = LocalContext.current
    var titleInput by remember { mutableStateOf(initialTitle) }
    var textInput by remember { mutableStateOf(initialText) }
    var selectedImageUri by remember { mutableStateOf<Uri?>(null) }

    // 편의 기능 ②: 이미지를 고르면 기기 내부에서 ML Kit 라벨링 → 제목/본문 자동 채움
    var labels by remember { mutableStateOf<List<ImageLabel>>(emptyList()) }
    var labelStatus by remember { mutableStateOf("") }
    // ML Kit 라벨러 (ml/ImageLabels.kt, 오늘의 메모 화면과 공용). 다이얼로그가 닫히면 네이티브 리소스 해제
    val labeler = rememberImageLabeler()
    LaunchedEffect(selectedImageUri) {
        val uri = selectedImageUri ?: return@LaunchedEffect
        labelStatus = "온디바이스 이미지 분석 중..."
        try {
            labels = labelImage(context, labeler, uri)
            if (labels.isEmpty()) {
                labelStatus = "인식된 객체가 없습니다."
            } else {
                labelStatus = "온디바이스 인식 완료 (${labels.size}개)"
                if (titleInput.isBlank()) titleInput = labels.first().text
                if (textInput.isBlank()) textInput = labels.joinToString(", ") { it.text }
            }
        } catch (e: Exception) {
            labelStatus = "분석 실패: ${e.message}"
        }
    }

    val pickImageLauncher = rememberLauncherForActivityResult(
        contract = ActivityResultContracts.GetContent()
    ) { uri: Uri? -> selectedImageUri = uri }

    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text(title) },
        text = {
            Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedTextField(
                    value = titleInput,
                    onValueChange = { titleInput = it },
                    label = { Text("제목") },
                    modifier = Modifier.fillMaxWidth()
                )
                OutlinedTextField(
                    value = textInput,
                    onValueChange = { textInput = it },
                    label = { Text("내용") },
                    modifier = Modifier.fillMaxWidth()
                )
                Button(onClick = { pickImageLauncher.launch("image/*") }) {
                    Text(if (selectedImageUri == null) "이미지 선택" else "이미지 선택됨")
                }
                selectedImageUri?.let {
                    AsyncImage(
                        model = it,
                        contentDescription = null,
                        modifier = Modifier.fillMaxWidth().height(150.dp),
                        contentScale = ContentScale.Crop
                    )
                }
                if (labelStatus.isNotEmpty()) {
                    Text(labelStatus, style = MaterialTheme.typography.bodySmall)
                }
                // 인식 결과: 라벨 + 신뢰도. 터치하면 제목으로 채택
                labels.take(5).forEach { label ->
                    Text(
                        "• ${label.text}  ${(label.confidence * 100).toInt()}%",
                        style = MaterialTheme.typography.bodySmall,
                        modifier = Modifier.clickable { titleInput = label.text }
                    )
                }
            }
        },
        confirmButton = {
            TextButton(
                onClick = { onSubmit(titleInput, textInput, selectedImageUri) },
                enabled = titleInput.isNotBlank() && (!requireImage || selectedImageUri != null)
            ) { Text(title) }
        },
        dismissButton = {
            TextButton(onClick = onDismiss) { Text("취소") }
        }
    )
}
