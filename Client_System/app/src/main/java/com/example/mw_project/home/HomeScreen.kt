package com.example.mw_project.home

import com.example.mw_project.data.Badges
import com.example.mw_project.data.GoalProgress
import com.example.mw_project.data.badges
import com.example.mw_project.data.goal
import com.example.mw_project.data.setGoal
import com.example.mw_project.ui.theme.FocusGold
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Slider
import androidx.compose.material3.SliderDefaults
import androidx.compose.material3.TextButton
import androidx.compose.foundation.shape.CircleShape
import kotlin.math.roundToInt
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxHeight
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.ExperimentalMaterial3Api
import androidx.compose.material3.Text
import androidx.compose.material3.pulltorefresh.PullToRefreshBox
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
import androidx.compose.ui.draw.shadow
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.geometry.Size
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.semantics.LiveRegionMode
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.liveRegion
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.mw_project.data.ApiError
import com.example.mw_project.data.ApiResult
import com.example.mw_project.data.DailyStats
import com.example.mw_project.data.FocusApi
import com.example.mw_project.data.LiveStatus
import com.example.mw_project.data.StudySession
import com.example.mw_project.data.control
import com.example.mw_project.data.dailyStats
import com.example.mw_project.data.liveStatus
import com.example.mw_project.data.recentSessions
import com.example.mw_project.data.setMeasuring
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import kotlinx.coroutines.delay
import com.example.mw_project.ui.theme.FocusBg
import com.example.mw_project.ui.theme.FocusGreen
import com.example.mw_project.ui.theme.FocusGreenSoft
import com.example.mw_project.ui.theme.FocusIndigo
import com.example.mw_project.ui.theme.FocusIndigoSoft
import com.example.mw_project.ui.theme.FocusInk
import com.example.mw_project.ui.theme.FocusMute
import com.example.mw_project.ui.theme.FocusOrange
import com.example.mw_project.ui.theme.FocusOrangeSoft
import com.example.mw_project.ui.theme.FocusRed
import com.example.mw_project.ui.theme.FocusRedSoft
import com.example.mw_project.ui.theme.FocusRingTrack
import com.example.mw_project.ui.theme.FocusTrack
import kotlinx.coroutines.async
import kotlinx.coroutines.launch

/** 홈 데이터: 오늘 집계 + 최근 세션. */
data class HomeData(val stats: DailyStats, val sessions: List<StudySession>)

/**
 * 홈 상태 보관. 새로고침 중에도 이전 데이터를 유지하고, 실패하면 오류만 덧붙인다.
 * 401 은 AuthInterceptor 가 토큰을 지워 로그인 화면으로 전환하므로 여기서는 따로 처리하지 않는다.
 */
class HomeState {
    var data by mutableStateOf<HomeData?>(null)
    var loading by mutableStateOf(false)
    var error by mutableStateOf<ApiError?>(null)

    /** 실시간 상태 (GET /api/status/, 5초마다) · 측정 제어값 (GET/PUT /api/control/) */
    var live by mutableStateOf<LiveStatus?>(null)
    var measuring by mutableStateOf<Boolean?>(null)
    var controlBusy by mutableStateOf(false)
    var controlError by mutableStateOf<String?>(null)

    /** 일일 목표 (GET/PUT /api/goal/) · 뱃지 (GET /api/badges/) — 실패해도 홈은 그대로 보여 준다 (#20) */
    var goal by mutableStateOf<GoalProgress?>(null)
    var badges by mutableStateOf<Badges?>(null)
    var goalBusy by mutableStateOf(false)
    var goalError by mutableStateOf<String?>(null)

    suspend fun load(api: FocusApi) {
        if (loading) return
        loading = true
        error = null
        kotlinx.coroutines.coroutineScope {
            val stats = async { api.dailyStats() }
            val sessions = async { api.recentSessions() }
            val control = async { api.control() }
            val goalReq = async { api.goal() }
            val badgeReq = async { api.badges() }
            val s = stats.await()
            val l = sessions.await()
            when {
                s is ApiResult.Success && l is ApiResult.Success -> data = HomeData(s.data, l.data)
                s is ApiResult.Failure -> error = s.error
                l is ApiResult.Failure -> error = l.error
            }
            (control.await() as? ApiResult.Success)?.let { if (!controlBusy) measuring = it.data.enabled }
            (goalReq.await() as? ApiResult.Success)?.let { goal = it.data }
            (badgeReq.await() as? ApiResult.Success)?.let { badges = it.data }
        }
        refreshLive(api)
        loading = false
    }

    /** 실시간 상태만 갱신. 진행 중이던 세션이 끝났으면 true (→ 통계 다시 불러오기). */
    suspend fun refreshLive(api: FocusApi): Boolean {
        val r = api.liveStatus() as? ApiResult.Success ?: return false
        val wasInSession = live?.inSession == true
        live = r.data
        if (!controlBusy && measuring == null) measuring = r.data.enabled
        return wasInSession && !r.data.inSession
    }

    /** 일일 목표 저장 (분, 0 = 해제) → 뱃지도 다시 불러온다. 성공하면 true */
    suspend fun saveGoal(api: FocusApi, minutes: Int): Boolean {
        if (goalBusy) return false
        goalBusy = true
        goalError = null
        val ok = when (val r = api.setGoal(if (minutes <= 0) null else minutes * 60)) {
            is ApiResult.Success -> { goal = r.data; true }
            is ApiResult.Failure -> { goalError = r.error.message; false }
        }
        if (ok) (api.badges() as? ApiResult.Success)?.let { badges = it.data }
        goalBusy = false
        return ok
    }

    /** 측정 시작/종료. 실패하면 원래 값으로 되돌리고 안내. */
    suspend fun toggle(api: FocusApi, enabled: Boolean) {
        if (controlBusy) return
        val before = measuring
        measuring = enabled
        controlBusy = true
        controlError = null
        val ok = when (val r = api.setMeasuring(enabled)) {
            is ApiResult.Success -> { measuring = r.data.enabled; true }
            is ApiResult.Failure -> { measuring = before; controlError = r.error.message; false }
        }
        controlBusy = false
        if (ok && enabled) refreshLive(api)   // 켜자마자 Edge 가 꺼져 있는지 확인 → 경고 (5초 기다리지 않음)
    }
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun HomeScreen(api: FocusApi, state: HomeState, modifier: Modifier = Modifier) {
    val scope = rememberCoroutineScope()
    LaunchedEffect(Unit) { if (state.data == null) state.load(api) }
    // 홈이 보이는 동안 5초마다 실시간 상태 확인. 세션이 끝나면(측정 종료 등) 통계 갱신
    LaunchedEffect(Unit) {
        while (true) {
            delay(5_000)
            if (state.refreshLive(api)) state.load(api)
        }
    }
    val refresh: () -> Unit = { scope.launch { state.load(api) } }
    val toggle: (Boolean) -> Unit = { on -> scope.launch { state.toggle(api, on) } }
    val data = state.data
    var editGoal by remember { mutableStateOf(false) }
    if (editGoal) {
        GoalDialog(
            current = (state.goal?.goalSec ?: 0) / 60, busy = state.goalBusy, error = state.goalError,
            onDismiss = { editGoal = false; state.goalError = null },
            onSave = { minutes -> scope.launch { if (state.saveGoal(api, minutes)) editGoal = false } },
        )
    }

    PullToRefreshBox(
        isRefreshing = state.loading && data != null,
        onRefresh = refresh,
        modifier = modifier.fillMaxSize().background(FocusBg),
    ) {
        when {
            data == null && state.loading -> CenterBox { CircularProgressIndicator(color = FocusIndigo) }
            data == null -> CenterBox {
                ErrorCard(state.error?.message ?: "데이터를 불러오지 못했습니다.", onRetry = refresh)
            }
            else -> LazyColumn(
                contentPadding = PaddingValues(14.dp),
                verticalArrangement = Arrangement.spacedBy(11.dp),
                modifier = Modifier.fillMaxSize(),
            ) {
                // 측정 ON 인데 Edge 가 OFFLINE → 홈 맨 위에 경고 (Edge 가 다시 보고하거나 측정을 끌 때까지)
                Format.edgeOffWarning(state.measuring, state.live)?.let { w -> item { EdgeOffBanner(w) } }
                state.error?.let { err -> item { ErrorCard(err.message, onRetry = refresh) } }
                item { FocusTimeCard(data.stats, state.live, state.goal, onEditGoal = { editGoal = true }) }
                item { MeasureCard(state.measuring, state.live, state.controlBusy, state.controlError, toggle) }
                state.badges?.let { b -> item { BadgesCard(b) } }
                item { BreakdownCard(data.stats) }
                item { SessionsCard(data.sessions, today = data.stats.date) }
            }
        }
    }
}

// ---------------------------------------------------------------- 카드

@Composable
internal fun FocusCard(modifier: Modifier = Modifier, content: @Composable ColumnScope.() -> Unit) {
    Column(
        modifier.fillMaxWidth()
            .shadow(6.dp, RoundedCornerShape(18.dp), ambientColor = FocusIndigo.copy(alpha = .08f), spotColor = FocusIndigo.copy(alpha = .08f))
            .background(Color.White, RoundedCornerShape(18.dp))
            .padding(16.dp),
        content = content,
    )
}

@Composable
internal fun CardLabel(text: String) = Text(text, fontSize = 12.sp, color = FocusMute, fontWeight = FontWeight.Medium)

@Composable
internal fun Pill(text: String, fg: Color, bg: Color) = Text(
    text, color = fg, fontSize = 11.sp, fontWeight = FontWeight.Bold,
    modifier = Modifier.background(bg, RoundedCornerShape(999.dp)).padding(horizontal = 9.dp, vertical = 3.dp),
)

@Composable
private fun LivePill(live: LiveStatus?) {
    val (text, kind) = Format.live(live)
    val (fg, bg) = when (kind) {
        Format.LiveKind.STUDY -> FocusGreen to FocusGreenSoft
        Format.LiveKind.DISTRACTED -> FocusOrange to FocusOrangeSoft
        Format.LiveKind.AWAY -> FocusRed to FocusRedSoft
        Format.LiveKind.WAITING -> FocusIndigo to FocusIndigoSoft
        Format.LiveKind.OFFLINE -> FocusMute to FocusTrack
    }
    Box(Modifier.semantics { contentDescription = "실시간 상태: $text" }) { Pill(text, fg, bg) }
}

/** 홈 맨 위 경고: 측정을 켰는데 PC 의 Edge 가 꺼져 있음 */
@Composable
private fun EdgeOffBanner(text: String) {
    Row(
        Modifier.fillMaxWidth()
            .background(FocusRedSoft, RoundedCornerShape(14.dp))
            .padding(horizontal = 14.dp, vertical = 12.dp)
            .semantics { liveRegion = LiveRegionMode.Polite; contentDescription = "경고: $text" },
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Text("⚠", color = FocusRed, fontSize = 18.sp, fontWeight = FontWeight.Bold)
        Spacer(Modifier.width(10.dp))
        Text(text, color = FocusRed, fontSize = 14.sp, fontWeight = FontWeight.Bold, lineHeight = 20.sp)
    }
}

/** 카드: 측정 ON/OFF (목업 '측정' 카드 + 초록 토글). PUT /api/control/ → PC 의 Edge 가 5초 안에 반영 */
@Composable
private fun MeasureCard(
    measuring: Boolean?,
    live: LiveStatus?,
    busy: Boolean,
    error: String?,
    onToggle: (Boolean) -> Unit,
) {
    val on = measuring == true
    FocusCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                CardLabel("측정")
                Spacer(Modifier.height(2.dp))
                Text("카메라 측정 ${if (on) "ON" else "OFF"}", fontSize = 15.sp, fontWeight = FontWeight.Bold, color = FocusInk)
                val warning = Format.edgeOffWarning(measuring, live)
                Text(
                    when {
                        warning != null -> "⚠ $warning"     // 토글 옆에도 같은 경고
                        on -> "끄면 진행 중인 세션을 닫아 저장해요"
                        else -> "켜면 PC 의 Edge 가 얼굴 식별을 시작해요"
                    },
                    fontSize = 12.sp, color = if (warning != null) FocusRed else FocusMute,
                    fontWeight = if (warning != null) FontWeight.Bold else FontWeight.Normal,
                )
            }
            Switch(
                checked = on,
                onCheckedChange = onToggle,
                enabled = measuring != null && !busy,
                colors = SwitchDefaults.colors(
                    checkedTrackColor = FocusGreen, checkedThumbColor = Color.White,
                    checkedBorderColor = FocusGreen,
                ),
                modifier = Modifier.semantics { contentDescription = if (on) "측정 종료" else "측정 시작" },
            )
        }
        error?.let {
            Spacer(Modifier.height(8.dp))
            Text(it, color = FocusRed, fontSize = 12.sp)
        }
        live?.hint?.takeIf { it.isNotBlank() }?.let {   // Edge 안내 (예: 얼굴을 못 알아봄 → 다시 등록)
            Spacer(Modifier.height(8.dp))
            Text("⚠ $it", color = FocusRed, fontSize = 12.sp)
        }
    }
}

/** 카드 1: 오늘 순공부시간 (큰 숫자) + 실시간 상태 + 원형 차트 (목표가 있으면 목표 대비 달성률, 없으면 집중도) */
@Composable
private fun FocusTimeCard(s: DailyStats, live: LiveStatus?, goal: GoalProgress?, onEditGoal: () -> Unit) {
    val (h, m) = Format.hoursMinutes(s.focusSec)
    FocusCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Column(Modifier.weight(1f)) {
                CardLabel("오늘 순공부시간")
                Spacer(Modifier.height(4.dp))
                Text(
                    buildAnnotatedString {
                        append("$h"); withStyle(SpanStyle(fontSize = 16.sp, color = FocusMute)) { append("h ") }
                        append("$m"); withStyle(SpanStyle(fontSize = 16.sp, color = FocusMute)) { append("m") }
                    },
                    fontSize = 34.sp, fontWeight = FontWeight.Black, color = FocusInk,
                    modifier = Modifier.semantics { contentDescription = "오늘 순공부시간 ${h}시간 ${m}분" },
                )
                Spacer(Modifier.height(8.dp))
                LivePill(live)
                Spacer(Modifier.height(4.dp))
                Text(if (s.isEmpty) "오늘 기록 없음" else "오늘 세션 ${s.sessions}개", fontSize = 11.sp, color = FocusMute)
            }
            val goalRate = goal?.rate
            if (goal?.goalSec != null && goalRate != null) GoalRing(goalRate, goal.achieved)
            else FocusRing(s.focusRate, empty = s.isEmpty)
        }
        Spacer(Modifier.height(10.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                goal?.goalSec?.let { "일일 목표 ${Format.duration(it.toDouble())} · 집중도 ${if (s.isEmpty) "–" else Format.percent(s.focusRate)}" }
                    ?: "일일 목표를 정하면 원형 차트가 달성률로 바뀌어요",
                fontSize = 12.sp, color = FocusMute, modifier = Modifier.weight(1f),
            )
            TextButton(onClick = onEditGoal) { Text(if (goal?.goalSec == null) "목표 정하기" else "목표 변경", color = FocusIndigo) }
        }
        if (s.isEmpty && live?.inSession != true) {
            Spacer(Modifier.height(10.dp))
            Text(
                "아래에서 측정을 켜고 PC 에서 Edge(start_focus.bat)를 실행하면, 세션이 끝날 때 여기에 기록돼요.",
                fontSize = 12.sp, color = FocusMute,
            )
        }
    }
}

@Composable
private fun FocusRing(rate: Double, empty: Boolean) {
    val pct = if (empty) "–" else Format.percent(rate)
    Box(
        Modifier.size(100.dp).semantics { contentDescription = "집중도 $pct" },
        contentAlignment = Alignment.Center,
    ) {
        Canvas(Modifier.fillMaxSize()) {
            val stroke = 12.dp.toPx()
            val inset = stroke / 2
            val arcSize = Size(size.width - stroke, size.height - stroke)
            drawArc(FocusRingTrack, -90f, 360f, false, Offset(inset, inset), arcSize, style = Stroke(stroke))
            if (!empty) drawArc(
                FocusIndigo, -90f, 360f * rate.coerceIn(0.0, 1.0).toFloat(), false,
                Offset(inset, inset), arcSize, style = Stroke(stroke, cap = StrokeCap.Round),
            )
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(pct, fontSize = 18.sp, fontWeight = FontWeight.Black, color = FocusIndigo)
            Text("집중도", fontSize = 10.sp, color = FocusMute)
        }
    }
}

/** 목표 대비 달성률 링 — 100% 를 넘으면 링은 가득, 숫자는 실제 값. 달성하면 초록 */
@Composable
private fun GoalRing(rate: Double, achieved: Boolean) {
    val pct = Format.percentUncapped(rate)
    val color = if (achieved) FocusGreen else FocusIndigo
    Box(Modifier.size(100.dp).semantics { contentDescription = "목표 달성률 $pct" }, contentAlignment = Alignment.Center) {
        Canvas(Modifier.fillMaxSize()) {
            val stroke = 12.dp.toPx()
            val inset = stroke / 2
            val arcSize = Size(size.width - stroke, size.height - stroke)
            drawArc(FocusRingTrack, -90f, 360f, false, Offset(inset, inset), arcSize, style = Stroke(stroke))
            drawArc(color, -90f, 360f * rate.coerceIn(0.0, 1.0).toFloat(), false,
                Offset(inset, inset), arcSize, style = Stroke(stroke, cap = StrokeCap.Round))
        }
        Column(horizontalAlignment = Alignment.CenterHorizontally) {
            Text(pct, fontSize = 18.sp, fontWeight = FontWeight.Black, color = color)
            Text("목표 달성", fontSize = 10.sp, color = FocusMute)
        }
    }
}

/** 일일 목표 선택 (10분 단위, 0 = 해제) */
@Composable
private fun GoalDialog(current: Int, busy: Boolean, error: String?, onDismiss: () -> Unit, onSave: (Int) -> Unit) {
    var minutes by remember { mutableStateOf(current.coerceIn(0, 960).toFloat()) }
    AlertDialog(
        onDismissRequest = onDismiss,
        title = { Text("일일 목표 순공시간") },
        text = {
            Column {
                Text(Format.goalLabel(minutes.toInt()), fontSize = 26.sp, fontWeight = FontWeight.Black, color = FocusIndigo)
                Slider(
                    value = minutes, onValueChange = { minutes = (it / 10).roundToInt() * 10f },
                    valueRange = 0f..960f, steps = 95,
                    colors = SliderDefaults.colors(thumbColor = FocusIndigo, activeTrackColor = FocusIndigo),
                )
                Text("10분 ~ 16시간 · 맨 왼쪽은 목표 없음. 오늘부터 적용돼요.", fontSize = 12.sp, color = FocusMute)
                error?.let { Text(it, fontSize = 12.sp, color = FocusRed, modifier = Modifier.padding(top = 6.dp)) }
            }
        },
        confirmButton = {
            TextButton(onClick = { onSave(minutes.toInt()) }, enabled = !busy && (minutes.toInt() == 0 || minutes >= 10f)) {
                Text(if (busy) "저장 중…" else "저장", color = FocusIndigo)
            }
        },
        dismissButton = { TextButton(onClick = onDismiss) { Text("취소") } },
    )
}

/** 뱃지 (서버 판정) — 받은 것은 금색, 아직인 것은 회색 + 조건 */
@Composable
private fun BadgesCard(b: Badges) {
    FocusCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            CardLabel("뱃지")
            Spacer(Modifier.weight(1f))
            if (b.streak > 0) Pill("${b.streak}일 연속 목표 달성 중", FocusGreen, FocusGreenSoft)
        }
        Spacer(Modifier.height(8.dp))
        b.badges.forEach { badge ->
            Row(Modifier.fillMaxWidth().padding(vertical = 5.dp), verticalAlignment = Alignment.CenterVertically) {
                Box(
                    Modifier.size(34.dp).background(if (badge.earned) FocusGold else FocusTrack, CircleShape)
                        .semantics { contentDescription = "${badge.name} ${if (badge.earned) "획득" else "아직"}" },
                    contentAlignment = Alignment.Center,
                ) { Text(if (badge.earned) "★" else "☆", color = if (badge.earned) Color.White else FocusMute, fontSize = 17.sp) }
                Spacer(Modifier.size(10.dp))
                Column(Modifier.weight(1f)) {
                    Text(badge.name, fontWeight = FontWeight.Bold, fontSize = 14.sp, color = if (badge.earned) FocusInk else FocusMute)
                    Text(if (badge.earned) "획득 · ${badge.earnedAt?.take(10).orEmpty()}" else badge.description,
                        fontSize = 11.sp, color = FocusMute)
                }
            }
        }
    }
}

/** 카드 2: 착석 · 딴짓 · 순공 구성 막대 */
@Composable
private fun BreakdownCard(s: DailyStats) {
    FocusCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            CardLabel("착석 시간 구성")
            Spacer(Modifier.weight(1f))
            Pill("집중도 ${if (s.isEmpty) "–" else Format.percent(s.focusRate)}", FocusIndigo, FocusIndigoSoft)
        }
        Spacer(Modifier.height(10.dp))
        // 순공(인디고→그린) + 딴짓(주황) = 착석
        val focusFrac = if (s.presentSec > 0) (s.focusSec / s.presentSec).toFloat().coerceIn(0f, 1f) else 0f
        val distFrac = if (s.presentSec > 0) (s.distractedSec / s.presentSec).toFloat().coerceIn(0f, 1f - focusFrac) else 0f
        Row(Modifier.fillMaxWidth().height(8.dp).clip(RoundedCornerShape(6.dp)).background(FocusTrack)) {
            if (focusFrac > 0f) Box(
                Modifier.weight(focusFrac).fillMaxHeight()
                    .background(Brush.horizontalGradient(listOf(FocusIndigo, FocusGreen)))
            )
            if (distFrac > 0f) Box(Modifier.weight(distFrac).fillMaxHeight().background(FocusOrange))
            val rest = 1f - focusFrac - distFrac
            if (rest > 0.0001f) Spacer(Modifier.weight(rest))
        }
        Spacer(Modifier.height(12.dp))
        StatRow("착석 시간", Format.duration(s.presentSec), FocusInk)
        StatRow("딴짓 시간", Format.duration(s.distractedSec), FocusOrange)
        StatRow("순공부시간", Format.duration(s.focusSec), FocusIndigo)
        Spacer(Modifier.height(4.dp))
        Text("딴짓 = 휴대폰 사용 감지 기준", fontSize = 11.sp, color = FocusMute)
    }
}

@Composable
private fun StatRow(label: String, value: String, color: Color) {
    Row(Modifier.fillMaxWidth().padding(vertical = 3.dp), verticalAlignment = Alignment.CenterVertically) {
        Box(Modifier.size(8.dp).background(color, RoundedCornerShape(2.dp)))
        Spacer(Modifier.width(8.dp))
        Text(label, fontSize = 13.sp, color = FocusInk, modifier = Modifier.weight(1f))
        Text(value, fontSize = 13.sp, fontWeight = FontWeight.Bold, color = color)
    }
}

/** 카드 3: 최근 세션 (GET /api/sessions/ 최신 10건) */
@Composable
private fun SessionsCard(sessions: List<StudySession>, today: String) {
    FocusCard {
        CardLabel("최근 세션")
        Spacer(Modifier.height(4.dp))
        if (sessions.isEmpty()) {
            Text("아직 저장된 세션이 없어요.", fontSize = 13.sp, color = FocusMute, modifier = Modifier.padding(vertical = 10.dp))
        }
        sessions.forEachIndexed { i, s ->
            if (i > 0) Box(Modifier.fillMaxWidth().height(1.dp).background(FocusTrack))
            Row(Modifier.fillMaxWidth().padding(vertical = 9.dp), verticalAlignment = Alignment.CenterVertically) {
                Text(
                    Format.dayLabel(s.startedAt, today), fontSize = 11.sp, color = FocusMute,
                    modifier = Modifier.width(36.dp),
                )
                Text("${Format.clock(s.startedAt)} – ${Format.clock(s.endedAt)}", fontSize = 13.sp, color = FocusInk)
                if (s.distractedSec >= 1) {
                    Spacer(Modifier.width(6.dp))
                    Pill("딴짓 ${Format.minutes(s.distractedSec)}", FocusOrange, FocusOrangeSoft)
                }
                Spacer(Modifier.weight(1f))
                Text(Format.minutes(s.focusSec), fontSize = 14.sp, fontWeight = FontWeight.Black, color = FocusIndigo)
            }
        }
    }
}

@Composable
internal fun ErrorCard(message: String, onRetry: () -> Unit) {
    Column(
        Modifier.fillMaxWidth().background(FocusRedSoft, RoundedCornerShape(14.dp)).padding(14.dp),
        verticalArrangement = Arrangement.spacedBy(8.dp),
    ) {
        Text(message, color = FocusRed, fontSize = 13.sp)
        Button(
            onClick = onRetry, shape = RoundedCornerShape(10.dp),
            colors = ButtonDefaults.buttonColors(containerColor = FocusIndigo),
        ) { Text("다시 시도") }
    }
}

@Composable
private fun CenterBox(content: @Composable () -> Unit) {
    // PullToRefreshBox 안에서 당기기가 동작하도록 스크롤 가능한 컨테이너로 감싼다
    LazyColumn(Modifier.fillMaxSize(), verticalArrangement = Arrangement.Center, horizontalAlignment = Alignment.CenterHorizontally) {
        item { Box(Modifier.padding(24.dp)) { content() } }
    }
}
