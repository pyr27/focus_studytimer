package com.example.mw_project

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.DateRange
import androidx.compose.material.icons.filled.Edit
import androidx.compose.material.icons.filled.Home
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Star
import androidx.compose.material3.Icon
import androidx.compose.ui.graphics.vector.ImageVector
import com.example.mw_project.data.SessionGroup
import com.example.mw_project.records.RecordsState
import com.example.mw_project.records.RecordsTab
import com.example.mw_project.data.API_BASE_URL
import com.example.mw_project.data.LinkedSession
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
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
import com.example.mw_project.data.AuthSession
import com.example.mw_project.data.FocusApi
import com.example.mw_project.data.TokenStore
import androidx.compose.foundation.background
import androidx.compose.foundation.selection.selectable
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
import kotlinx.coroutines.launch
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
    val sessions: List<LinkedSession> = emptyList(),  // 연결된 측정 구간
    val sessionGroups: List<SessionGroup> = emptyList(),  // 연결된 구간 묶음 (서버가 묶어서 줌, 예전 서버는 비어 있음)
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
    val recordsState = remember(session.token) { RecordsState() }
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
            Tab.BLOG -> ScreenHeader(
                title = "스터디 기록", subtitle = "${session.username} 님", onLogout = api::logout,
                onRefresh = { scope.launch { recordsState.load(api) } }, refreshing = recordsState.loading,
            )
        }
        Box(Modifier.weight(1f)) {
            when (tab) {
                Tab.HOME -> HomeScreen(api, homeState)
                Tab.CALENDAR -> CalendarWithNotes(api, calendarState)
                Tab.RANKING -> RankingScreen(api, rankingState)
                Tab.FRIENDS -> FriendsScreen(api, friendsState)
                Tab.BLOG -> RecordsTab(api, recordsState)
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
