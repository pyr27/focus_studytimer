package com.example.mw_project.calendar

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.layout.wrapContentSize
import androidx.compose.foundation.lazy.LazyRow
import androidx.compose.foundation.lazy.itemsIndexed
import androidx.compose.foundation.lazy.rememberLazyListState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.mw_project.data.GrassDay
import com.example.mw_project.data.GrassStats
import com.example.mw_project.home.FocusCard
import com.example.mw_project.home.Pill
import com.example.mw_project.ui.theme.FocusGold
import com.example.mw_project.ui.theme.FocusGreen
import com.example.mw_project.ui.theme.FocusGreenSoft
import com.example.mw_project.ui.theme.FocusIndigo
import com.example.mw_project.ui.theme.FocusMute
import com.example.mw_project.ui.theme.FocusRed

private val CELL = 14.dp
private val GAP = 3.dp

/**
 * 스터디 잔디 (달력 탭 맨 위). 열 = 주, 행 = 요일(일~토), 색은 달력 히트맵과 같은 4단계.
 * 가로 스크롤, 처음에는 최근 주(오른쪽 끝)가 보인다. 칸을 누르면 onSelect(date) → 그 날짜로 달력 이동.
 */
@Composable
fun GrassCard(
    stats: GrassStats?,
    loading: Boolean,
    error: String?,
    today: String,
    selected: String?,
    onSelect: (String) -> Unit,
    onRetry: () -> Unit,
) {
    FocusCard {
        Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
            Text(
                "스터디 잔디" + (stats?.let { " · 최근 ${it.weeks}주" } ?: ""),
                fontSize = 14.sp, color = FocusMute, modifier = Modifier.weight(1f),
            )
            if (loading) CircularProgressIndicator(Modifier.size(14.dp), strokeWidth = 2.dp, color = FocusIndigo)
            stats?.takeIf { it.streakDays > 0 }?.let { Pill("${it.streakDays}일 연속 공부 중", FocusGreen, FocusGreenSoft) }
        }
        Spacer(Modifier.height(10.dp))
        when {
            stats != null -> GrassGrid(stats, today, selected, onSelect)
            error != null -> Row(verticalAlignment = Alignment.CenterVertically) {
                Text(error, fontSize = 12.sp, color = FocusRed, modifier = Modifier.weight(1f))
                TextButton(onClick = onRetry) { Text("다시 시도", color = FocusIndigo) }
            }
            else -> Spacer(Modifier.height((CELL + GAP) * 7))
        }
        stats?.let {
            Spacer(Modifier.height(8.dp))
            Text(GrassLogic.summary(it), fontSize = 12.sp, color = FocusMute)
        }
    }
}

@Composable
private fun GrassGrid(stats: GrassStats, today: String, selected: String?, onSelect: (String) -> Unit) {
    val columns = remember(stats) { GrassLogic.columns(stats) }
    val listState = rememberLazyListState()
    LaunchedEffect(columns.size) { if (columns.isNotEmpty()) listState.scrollToItem(columns.lastIndex) }
    Row {
        // 요일 (월 · 수 · 금만 표시, GitHub 와 같은 방식)
        Column(Modifier.padding(end = 4.dp), verticalArrangement = Arrangement.spacedBy(GAP)) {
            Spacer(Modifier.height(14.dp))
            CalendarLogic.WEEKDAYS.forEachIndexed { i, w ->
                Box(Modifier.height(CELL), contentAlignment = Alignment.CenterStart) {
                    Text(
                        if (i % 2 == 1) w else "", fontSize = 10.sp, color = FocusMute, maxLines = 1,
                        modifier = Modifier.wrapContentSize(Alignment.CenterStart, unbounded = true),
                    )
                }
            }
        }
        // 끝 여백: 마지막 열들 위의 월 이름(예: "12월")이 오른쪽 끝에서 잘리지 않게
        LazyRow(state = listState, horizontalArrangement = Arrangement.spacedBy(GAP), contentPadding = PaddingValues(end = 12.dp)) {
            itemsIndexed(columns) { _, col ->
                Column(verticalArrangement = Arrangement.spacedBy(GAP)) {
                    Box(Modifier.height(14.dp).width(CELL)) {
                        // 월 이름은 칸보다 넓어 옆 열 위로 넘친다 (unbounded 로 재야 칸 크기에 잘리지 않는다)
                        Text(
                            col.month, fontSize = 10.sp, color = FocusMute, softWrap = false, maxLines = 1,
                            modifier = Modifier.wrapContentSize(Alignment.BottomStart, unbounded = true),
                        )
                    }
                    col.cells.forEach { day ->
                        if (day == null) Spacer(Modifier.size(CELL))
                        else GrassCell(day, day.date == today, day.date == selected, onSelect)
                    }
                }
            }
        }
    }
}

@Composable
private fun GrassCell(day: GrassDay, isToday: Boolean, isSelected: Boolean, onSelect: (String) -> Unit) {
    val level = CalendarLogic.heatLevel(day.focusSec)
    val shape = RoundedCornerShape(3.dp)
    var m = Modifier.size(CELL)
    m = when {
        isSelected -> m.border(2.dp, FocusIndigo, shape)
        isToday -> m.border(1.5.dp, FocusGold, shape)
        else -> m
    }
    Box(
        m.padding(if (isSelected || isToday) 2.dp else 0.dp)
            .background(heatColors(level).first, RoundedCornerShape(2.dp))
            .clickable(role = Role.Button) { onSelect(day.date) }
            .semantics { contentDescription = GrassLogic.label(day) + if (isToday) ", 오늘" else "" },
    )
}
