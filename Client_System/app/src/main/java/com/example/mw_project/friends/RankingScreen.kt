package com.example.mw_project.friends

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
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
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.mw_project.data.ApiResult
import com.example.mw_project.data.FocusApi
import com.example.mw_project.data.RankEntry
import com.example.mw_project.data.Ranking
import com.example.mw_project.data.ranking
import com.example.mw_project.home.CardLabel
import com.example.mw_project.home.ErrorCard
import com.example.mw_project.home.FocusCard
import com.example.mw_project.home.Format
import com.example.mw_project.home.Pill
import com.example.mw_project.ui.theme.FocusGold
import com.example.mw_project.ui.theme.FocusGreen
import com.example.mw_project.ui.theme.FocusIndigo
import com.example.mw_project.ui.theme.FocusIndigoSoft
import com.example.mw_project.ui.theme.FocusMute
import com.example.mw_project.ui.theme.FocusTrack
import kotlinx.coroutines.launch

/** 랭킹 화면 상태 — 오늘 / 이번 주 각각 보관 (탭을 오가도 유지). */
class RankingState {
    var period by mutableStateOf("day")
    var data by mutableStateOf<Map<String, Ranking>>(emptyMap())
    var loading by mutableStateOf(false)
    var error by mutableStateOf<String?>(null)

    val current: Ranking? get() = data[period]

    suspend fun load(api: FocusApi, which: String = period) {
        if (loading) return
        loading = true
        when (val r = api.ranking(which)) {
            is ApiResult.Success -> { data = data + (which to r.data); error = null }
            is ApiResult.Failure -> error = r.error.message
        }
        loading = false
    }
}

/** 목업 '친구 랭킹' 화면: 나 + 친구의 오늘 · 이번 주 순공시간 (이름과 시간만). */
@Composable
fun RankingScreen(api: FocusApi, state: RankingState, modifier: Modifier = Modifier) {
    val scope = rememberCoroutineScope()
    LaunchedEffect(state.period) { if (state.current == null) state.load(api) }
    LazyColumn(modifier.fillMaxSize(), contentPadding = PaddingValues(16.dp), verticalArrangement = Arrangement.spacedBy(14.dp)) {
        item {
            Segment(state.period, onSelect = { p -> state.period = p; scope.launch { state.load(api, p) } })
        }
        val r = state.current
        when {
            r != null -> item { RankingCard(r) }
            state.error != null -> item { ErrorCard(state.error!!) { scope.launch { state.load(api) } } }
            else -> item { Text("불러오는 중…", color = FocusMute) }
        }
        item {
            Text("나와 친구의 순공시간만 비교해요. 다른 사람의 기록 · 세션 내용은 보이지 않아요.", fontSize = 12.sp, color = FocusMute)
        }
    }
}

@Composable
private fun Segment(selected: String, onSelect: (String) -> Unit) {
    Row(Modifier.background(FocusTrack, RoundedCornerShape(12.dp)).padding(3.dp)) {
        listOf("day" to "오늘", "week" to "이번 주").forEach { (key, label) ->
            val on = key == selected
            Box(
                Modifier.background(if (on) Color.White else Color.Transparent, RoundedCornerShape(10.dp))
                    .selectable(selected = on, role = Role.Tab, onClick = { onSelect(key) })
                    .padding(horizontal = 18.dp, vertical = 7.dp),
            ) { Text(label, fontSize = 14.sp, fontWeight = FontWeight.Bold, color = if (on) FocusIndigo else FocusMute) }
        }
    }
}

@Composable
private fun RankingCard(r: Ranking) {
    val top = r.entries.maxOfOrNull { it.focusSec } ?: 0.0
    FocusCard {
        CardLabel(if (r.period == "day") "오늘 친구 랭킹" else "이번 주 친구 랭킹 (${r.start.substring(5).replace('-', '/')} ~)")
        Text("${r.total}명 중 ${r.myRank}위", fontSize = 22.sp, fontWeight = FontWeight.Black, modifier = Modifier.padding(top = 2.dp, bottom = 8.dp))
        r.entries.forEach { RankRow(it, top) }
        if (r.total <= 1) {
            Spacer(Modifier.height(8.dp))
            Text("아직 친구가 없어요. 친구 탭에서 친구를 추가하면 함께 비교할 수 있어요.", fontSize = 13.sp, color = FocusMute)
        }
    }
}

@Composable
private fun RankRow(e: RankEntry, top: Double) {
    val medal = when (e.rank) { 1 -> FocusGold; 2 -> Color(0xFFC0C6D4); 3 -> Color(0xFFD59A6A); else -> FocusTrack }
    Row(
        Modifier.fillMaxWidth().padding(vertical = 6.dp)
            .background(if (e.me) FocusIndigoSoft else Color.Transparent, RoundedCornerShape(12.dp))
            .padding(horizontal = 6.dp, vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically,
    ) {
        Box(Modifier.size(28.dp).background(if (e.focusSec > 0 && e.rank <= 3) medal else FocusTrack, CircleShape),
            contentAlignment = Alignment.Center) {
            Text("${e.rank}", fontWeight = FontWeight.Black, fontSize = 13.sp,
                color = if (e.focusSec > 0 && e.rank <= 3) Color.White else FocusMute)
        }
        Spacer(Modifier.width(10.dp))
        Column(Modifier.weight(1f)) {
            Row(verticalAlignment = Alignment.CenterVertically) {
                Text(e.displayName, fontWeight = FontWeight.Bold, fontSize = 15.sp)
                if (e.me) { Spacer(Modifier.width(6.dp)); Pill("나", FocusIndigo, Color.White) }
            }
            val ratio = if (top > 0) (e.focusSec / top).toFloat() else 0f
            Box(Modifier.padding(top = 5.dp).fillMaxWidth().height(7.dp).background(FocusTrack, RoundedCornerShape(6.dp))) {
                Box(Modifier.fillMaxWidth(ratio).fillMaxHeight()
                    .background(Brush.horizontalGradient(listOf(FocusIndigo, FocusGreen)), RoundedCornerShape(6.dp)))
            }
        }
        Spacer(Modifier.width(10.dp))
        Text(Format.duration(e.focusSec), fontWeight = FontWeight.Black, color = FocusIndigo, fontSize = 14.sp)
    }
}
