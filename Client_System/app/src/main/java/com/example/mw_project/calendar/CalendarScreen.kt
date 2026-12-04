package com.example.mw_project.calendar

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.aspectRatio
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.mw_project.data.ApiError
import com.example.mw_project.data.ApiResult
import com.example.mw_project.data.FocusApi
import com.example.mw_project.data.GrassStats
import com.example.mw_project.data.grassStats
import com.example.mw_project.data.MonthlyStats
import com.example.mw_project.data.StudyNote
import com.example.mw_project.data.StudySession
import com.example.mw_project.data.noteOn
import com.example.mw_project.data.monthlyStats
import com.example.mw_project.data.sessionsOn
import com.example.mw_project.home.ErrorCard
import com.example.mw_project.home.FocusCard
import com.example.mw_project.home.Format
import com.example.mw_project.home.Pill
import com.example.mw_project.ui.theme.FocusGold
import com.example.mw_project.ui.theme.FocusIndigo
import com.example.mw_project.ui.theme.FocusInk
import com.example.mw_project.ui.theme.FocusMute
import com.example.mw_project.ui.theme.FocusOrange
import com.example.mw_project.ui.theme.FocusOrangeSoft
import com.example.mw_project.ui.theme.FocusRed
import com.example.mw_project.ui.theme.FocusTrack
import com.example.mw_project.ui.theme.Heat1
import com.example.mw_project.ui.theme.Heat2
import com.example.mw_project.ui.theme.Heat2Text
import com.example.mw_project.ui.theme.Heat3
import com.example.mw_project.ui.theme.Heat4
import com.example.mw_project.ui.theme.HeatEmpty
import com.example.mw_project.ui.theme.HeatEmptyText
import kotlinx.coroutines.async
import kotlinx.coroutines.coroutineScope
import kotlinx.coroutines.launch

/** 스터디 잔디 기간 (서버 기본값과 같음) */
const val GRASS_WEEKS = 26

/** 달력 탭 상태 (탭을 오가도 유지되도록 MainShell 에서 remember). */
class CalendarState(today: String) {
    var today by mutableStateOf(today)
    var month by mutableStateOf(YearMonth.of(today))
    var monthly by mutableStateOf<MonthlyStats?>(null)
    var loading by mutableStateOf(false)
    var error by mutableStateOf<ApiError?>(null)

    var selected by mutableStateOf<String?>(today)
    var daySessions by mutableStateOf<List<StudySession>>(emptyList())
    var dayLoading by mutableStateOf(false)
    var dayError by mutableStateOf<ApiError?>(null)

    // 그날 오늘의 메모 (C5, /api/notes/)
    var note by mutableStateOf<StudyNote?>(null)
    var noteLoaded by mutableStateOf(false)
    var noteError by mutableStateOf<ApiError?>(null)

    // 스터디 잔디 (/api/stats/grass/, 최근 26주)
    var grass by mutableStateOf<GrassStats?>(null)
    var grassLoading by mutableStateOf(false)
    var grassError by mutableStateOf<ApiError?>(null)

    suspend fun loadGrass(api: FocusApi) {
        grassLoading = true
        when (val r = api.grassStats(GRASS_WEEKS)) {
            is ApiResult.Success -> { grass = r.data; grassError = null }
            is ApiResult.Failure -> grassError = r.error
        }
        grassLoading = false
    }

    /** 잔디 칸을 누름 → 그 날짜가 있는 달로 달력을 옮기고 그날을 선택 */
    suspend fun jumpTo(api: FocusApi, date: String) {
        val target = YearMonth.of(date)
        if (target == month && monthly != null) {
            select(api, date)
            return
        }
        month = target
        monthly = null
        selected = date
        daySessions = emptyList()
        note = null; noteLoaded = false
        load(api)                       // 달 집계를 받은 뒤 선택한 날의 세션 · 메모도 불러온다
    }

    suspend fun load(api: FocusApi) {
        loading = true
        val target = month
        when (val r = api.monthlyStats(target.key)) {
            is ApiResult.Success -> if (target == month) { monthly = r.data; error = null }
            is ApiResult.Failure -> if (target == month) error = r.error
        }
        loading = false
        selected?.let { if (YearMonth.of(it) == month) loadDay(api, it) }
    }

    suspend fun move(api: FocusApi, next: Boolean) {
        month = if (next) month.next() else month.prev()
        monthly = null
        // 오늘이 있는 달이면 오늘, 아니면 선택 해제
        selected = today.takeIf { YearMonth.of(it) == month }
        daySessions = emptyList()
        note = null; noteLoaded = false
        load(api)
    }

    suspend fun select(api: FocusApi, date: String) {
        if (selected != date) { note = null; noteLoaded = false; daySessions = emptyList() }
        selected = date
        loadDay(api, date)
    }

    /** 그날 세션 목록 + 오늘의 메모를 함께 불러온다 (세션 없는 날은 세션 요청 생략). */
    private suspend fun loadDay(api: FocusApi, date: String) = coroutineScope {
        dayLoading = true
        val noteReq = async { api.noteOn(date) }
        if ((monthly?.day(date)?.sessions ?: 1) == 0) {
            daySessions = emptyList(); dayError = null
        } else when (val r = api.sessionsOn(date)) {
            is ApiResult.Success -> if (selected == date) { daySessions = r.data; dayError = null }
            is ApiResult.Failure -> if (selected == date) dayError = r.error
        }
        when (val r = noteReq.await()) {
            is ApiResult.Success -> if (selected == date) { note = r.data; noteLoaded = true; noteError = null }
            is ApiResult.Failure -> if (selected == date) noteError = r.error
        }
        dayLoading = false
    }

    /** 기록 저장 · 삭제 후 화면 반영 */
    fun noteChanged(date: String, updated: StudyNote?) {
        if (selected == date) { note = updated; noteLoaded = true; noteError = null }
    }
}

/** 헤더 부제: "이달 총 41h 20m · 공부한 날 9일" */
fun calendarSubtitle(state: CalendarState): String {
    val m = state.monthly ?: return if (state.loading) "불러오는 중" else ""
    return "이달 총 ${CalendarLogic.hm(m.totalFocusSec)} · 공부한 날 ${m.activeDays}일"
}

/**
 * 달력 히트맵 (C3). 위: 월 달력 (순공부시간 4단계 색), 아래: 누른 날의 세션 목록.
 * dayExtra: 선택한 날 카드 아래에 붙일 내용 (오늘의 메모, C5).
 */
@Composable
fun CalendarScreen(
    api: FocusApi,
    state: CalendarState,
    modifier: Modifier = Modifier,
    dayExtra: @Composable (date: String) -> Unit = {},
) {
    val scope = rememberCoroutineScope()
    LaunchedEffect(state) { if (state.monthly == null) state.load(api) }
    LaunchedEffect(state) { if (state.grass == null) state.loadGrass(api) }
    LazyColumn(
        modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item {
            GrassCard(
                stats = state.grass,
                loading = state.grassLoading,
                error = state.grassError?.message,
                today = state.today,
                selected = state.selected,
                onSelect = { date -> scope.launch { state.jumpTo(api, date) } },
                onRetry = { scope.launch { state.loadGrass(api) } },
            )
        }
        state.error?.let { err ->
            item { ErrorCard(err.message, onRetry = { scope.launch { state.load(api) } }) }
        }
        item {
            MonthCard(
                state = state,
                onPrev = { scope.launch { state.move(api, next = false) } },
                onNext = { scope.launch { state.move(api, next = true) } },
                onSelect = { date -> scope.launch { state.select(api, date) } },
            )
        }
        state.selected?.let { date ->
            item { DayCard(state, date) }
            item { dayExtra(date) }
        }
    }
}

@Composable
private fun MonthCard(state: CalendarState, onPrev: () -> Unit, onNext: () -> Unit, onSelect: (String) -> Unit) {
    val ym = state.month
    FocusCard {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            TextButton(onClick = onPrev, modifier = Modifier.semantics { contentDescription = "이전 달" }) {
                Text("‹", fontSize = 22.sp, color = FocusIndigo)
            }
            Text(
                ym.label, fontSize = 16.sp, fontWeight = FontWeight.Bold, color = FocusInk,
                textAlign = TextAlign.Center, modifier = Modifier.weight(1f),
            )
            if (state.loading) CircularProgressIndicator(Modifier.size(16.dp), strokeWidth = 2.dp, color = FocusIndigo)
            TextButton(onClick = onNext, modifier = Modifier.semantics { contentDescription = "다음 달" }) {
                Text("›", fontSize = 22.sp, color = FocusIndigo)
            }
        }
        Spacer(Modifier.height(6.dp))
        Row(Modifier.fillMaxWidth()) {
            CalendarLogic.WEEKDAYS.forEachIndexed { i, w ->
                Text(
                    w, fontSize = 12.sp, textAlign = TextAlign.Center, modifier = Modifier.weight(1f),
                    color = when (i) { 0 -> FocusRed; 6 -> FocusIndigo; else -> FocusInk },
                )
            }
        }
        Spacer(Modifier.height(8.dp))
        CalendarLogic.grid(ym).chunked(7).forEach { week ->
            Row(Modifier.fillMaxWidth().padding(vertical = 3.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                week.forEach { day ->
                    Box(Modifier.weight(1f)) {
                        if (day != null) {
                            val date = ym.date(day)
                            DayCell(
                                day = day,
                                focusSec = state.monthly?.day(date)?.focusSec ?: 0.0,
                                isToday = date == state.today,
                                isSelected = date == state.selected,
                                onClick = { onSelect(date) },
                            )
                        }
                    }
                }
            }
        }
        Spacer(Modifier.height(10.dp))
        Legend()
    }
}

@Composable
private fun DayCell(day: Int, focusSec: Double, isToday: Boolean, isSelected: Boolean, onClick: () -> Unit) {
    val level = CalendarLogic.heatLevel(focusSec)
    val (bg, fg) = heatColors(level)
    val shape = RoundedCornerShape(10.dp)
    var m = Modifier.fillMaxWidth().aspectRatio(1f)
    m = when {
        isSelected -> m.border(2.5.dp, FocusIndigo, shape)
        isToday -> m.border(2.dp, FocusGold, shape)
        else -> m
    }
    Box(
        m.padding(if (isSelected || isToday) 2.dp else 0.dp)
            .background(bg, RoundedCornerShape(8.dp))
            .clickable(role = Role.Button, onClick = onClick)
            .semantics {
                contentDescription = "${day}일, 순공부 ${if (level == 0) "없음" else Format.duration(focusSec)}" +
                    (if (isToday) ", 오늘" else "")
            },
        contentAlignment = Alignment.Center,
    ) {
        Text("$day", fontSize = 13.sp, color = fg, fontWeight = if (isToday) FontWeight.Bold else FontWeight.Normal)
    }
}

/** 단계 → (배경, 글자) 색 */
fun heatColors(level: Int): Pair<Color, Color> = when (level) {
    1 -> Heat1 to Heat2Text
    2 -> Heat2 to Heat2Text
    3 -> Heat3 to Color.White
    4 -> Heat4 to Color.White
    else -> HeatEmpty to HeatEmptyText
}

@Composable
private fun Legend() {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.End, verticalAlignment = Alignment.CenterVertically) {
        Text("적음", fontSize = 11.sp, color = FocusMute)
        Spacer(Modifier.width(6.dp))
        (0..4).forEach { lv ->
            Box(Modifier.padding(horizontal = 2.dp).size(14.dp).background(heatColors(lv).first, RoundedCornerShape(4.dp)))
        }
        Spacer(Modifier.width(6.dp))
        Text("많음 · 1h / 2h / 4h", fontSize = 11.sp, color = FocusMute)
    }
}

/** 선택한 날: "12월 5일 (금) · 3h 40m", 세션 수 · 집중도, 세션 목록(시간순). */
@Composable
private fun DayCard(state: CalendarState, date: String) {
    val stat = state.monthly?.day(date)
    FocusCard {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text(
                CalendarLogic.dayTitle(date) + (stat?.let { " · ${CalendarLogic.hm(it.focusSec)}" } ?: ""),
                fontSize = 14.sp, color = FocusMute, modifier = Modifier.weight(1f),
            )
            if (state.dayLoading) CircularProgressIndicator(Modifier.size(14.dp), strokeWidth = 2.dp, color = FocusIndigo)
        }
        Spacer(Modifier.height(8.dp))
        if (stat == null || stat.sessions == 0) {
            Text("이날은 측정한 세션이 없어요.", fontSize = 13.sp, color = FocusMute, modifier = Modifier.padding(vertical = 6.dp))
            return@FocusCard
        }
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("세션 ${stat.sessions}개 · 집중도 ${Format.percent(stat.focusRate)}", fontSize = 15.sp, color = FocusInk,
                modifier = Modifier.weight(1f))
            if (stat.distractedSec >= 1) Pill("딴짓 ${Format.minutes(stat.distractedSec)}", FocusOrange, FocusOrangeSoft)
        }
        state.dayError?.let {
            Text(it.message, fontSize = 12.sp, color = FocusRed, modifier = Modifier.padding(top = 6.dp))
        }
        Spacer(Modifier.height(4.dp))
        state.daySessions.forEach { s ->
            Box(Modifier.fillMaxWidth().height(1.dp).background(FocusTrack))
            Row(Modifier.fillMaxWidth().padding(vertical = 9.dp), verticalAlignment = Alignment.CenterVertically) {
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
