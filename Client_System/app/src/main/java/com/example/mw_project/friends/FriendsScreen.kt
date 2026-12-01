package com.example.mw_project.friends

import android.content.Intent
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.OutlinedButton
import androidx.compose.material3.OutlinedTextField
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
import androidx.compose.ui.platform.LocalClipboardManager
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.AnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.mw_project.data.ApiResult
import com.example.mw_project.data.FocusApi
import com.example.mw_project.data.FriendInviteLink
import com.example.mw_project.data.FriendItem
import com.example.mw_project.data.FriendsOverview
import com.example.mw_project.data.PhoneSearchResult
import com.example.mw_project.data.acceptFriend
import com.example.mw_project.data.createInvite
import com.example.mw_project.data.friendsOverview
import com.example.mw_project.data.rejectFriend
import com.example.mw_project.data.removeFriend
import com.example.mw_project.data.searchPhone
import com.example.mw_project.data.sendFriendRequest
import com.example.mw_project.data.setMyPhone
import com.example.mw_project.home.CardLabel
import com.example.mw_project.home.ErrorCard
import com.example.mw_project.home.FocusCard
import com.example.mw_project.home.Pill
import com.example.mw_project.ui.theme.FocusGreen
import com.example.mw_project.ui.theme.FocusGreenSoft
import com.example.mw_project.ui.theme.FocusIndigo
import com.example.mw_project.ui.theme.FocusIndigoSoft
import com.example.mw_project.ui.theme.FocusMute
import com.example.mw_project.ui.theme.FocusRed
import com.example.mw_project.ui.theme.FocusTrack
import kotlinx.coroutines.launch

/** 친구 화면 상태 (탭을 오가도 유지). */
class FriendsState {
    var overview by mutableStateOf<FriendsOverview?>(null)
    var loading by mutableStateOf(false)
    var error by mutableStateOf<String?>(null)
    var busy by mutableStateOf(false)
    var message by mutableStateOf<String?>(null)     // 직전 동작 결과 안내
    var search by mutableStateOf<PhoneSearchResult?>(null)
    var invite by mutableStateOf<FriendInviteLink?>(null)

    suspend fun load(api: FocusApi) {
        if (loading) return
        loading = true
        when (val r = api.friendsOverview()) {
            is ApiResult.Success -> { overview = r.data; error = null }
            is ApiResult.Failure -> error = r.error.message
        }
        loading = false
    }

    /** 동작 1개 → 성공하면 안내 문구 + 목록 새로고침, 실패하면 서버 안내 문구. */
    suspend fun <T> act(api: FocusApi, call: suspend () -> ApiResult<T>, ok: (T) -> String?) {
        if (busy) return
        busy = true
        message = when (val r = call()) {
            is ApiResult.Success -> ok(r.data).also { load(api) }
            is ApiResult.Failure -> r.error.message
        }
        busy = false
    }
}

@Composable
fun FriendsScreen(api: FocusApi, state: FriendsState, modifier: Modifier = Modifier) {
    val scope = rememberCoroutineScope()
    LaunchedEffect(Unit) { if (state.overview == null) state.load(api) }
    val o = state.overview
    LazyColumn(
        modifier.fillMaxSize(),
        contentPadding = PaddingValues(16.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp),
    ) {
        item {
            Text("친구가 되면 서로의 오늘 · 이번 주 순공시간 랭킹만 보여요. 기록 · 세션 내용은 보이지 않아요.",
                fontSize = 12.sp, color = FocusMute)
        }
        state.message?.let { msg -> item { Pill(msg, FocusIndigo, FocusIndigoSoft) } }
        if (o == null) {
            item {
                if (state.error != null) ErrorCard(state.error!!) { scope.launch { state.load(api) } }
                else Text("불러오는 중…", color = FocusMute)
            }
            return@LazyColumn
        }
        item { SearchCard(api, state) }
        item { InviteCard(api, state) }
        item { RequestsCard(api, state, o) }
        item { FriendListCard(api, state, o.friends) }
        item { MyPhoneCard(api, state, o.myPhone) }
    }
}

@Composable
private fun SearchCard(api: FocusApi, state: FriendsState) {
    val scope = rememberCoroutineScope()
    var phone by remember { mutableStateOf("") }
    FocusCard {
        CardLabel("전화번호로 친구 찾기")
        Spacer(Modifier.height(8.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(
                value = phone, onValueChange = { phone = it.take(20) }, singleLine = true,
                placeholder = { Text("010-1234-5678") }, modifier = Modifier.weight(1f),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
            )
            Spacer(Modifier.width(8.dp))
            Button(
                onClick = {
                    scope.launch {
                        state.act(api, { api.searchPhone(phone) }) { r -> state.search = r; null }
                    }
                },
                enabled = phone.isNotBlank() && !state.busy,
                colors = ButtonDefaults.buttonColors(containerColor = FocusIndigo),
            ) { Text("찾기") }
        }
        Text("번호가 정확히 같을 때만 찾아요 · 남은 횟수 ${state.overview?.searchesLeft ?: 0}번 (1시간)",
            fontSize = 11.sp, color = FocusMute, modifier = Modifier.padding(top = 6.dp))
        state.search?.let { r ->
            Spacer(Modifier.height(10.dp))
            Row(verticalAlignment = Alignment.CenterVertically) {
                if (!r.found) {
                    Text("그 번호로 가입한 사용자가 없어요.", fontSize = 14.sp, color = FocusMute)
                } else {
                    Text(r.displayName.orEmpty(), fontWeight = FontWeight.Black, color = FocusIndigo,
                        modifier = Modifier.weight(1f))
                    when (r.relation) {
                        "self" -> Pill("내 번호", FocusMute, FocusTrack)
                        "friends" -> Pill("이미 친구", FocusGreen, FocusGreenSoft)
                        "sent" -> Pill("요청 보냄", FocusMute, FocusTrack)
                        else -> Button(
                            onClick = {
                                val target = r.target ?: return@Button
                                scope.launch {
                                    state.act(api, { api.sendFriendRequest(target) }) { status ->
                                        state.search = null
                                        if (status == "accepted") "${r.displayName} 님과 친구가 되었어요."
                                        else "${r.displayName} 님에게 친구 요청을 보냈어요."
                                    }
                                }
                            },
                            enabled = !state.busy,
                            colors = ButtonDefaults.buttonColors(containerColor = FocusIndigo),
                        ) { Text(if (r.relation == "received") "요청 수락" else "친구 요청") }
                    }
                }
            }
        }
    }
}

@Composable
private fun InviteCard(api: FocusApi, state: FriendsState) {
    val scope = rememberCoroutineScope()
    val clipboard = LocalClipboardManager.current
    val context = LocalContext.current
    FocusCard {
        CardLabel("초대 링크")
        Text("받은 사람이 링크를 열고 로그인해서 수락하면 바로 친구가 돼요. 3일 뒤 만료, 한 번만 쓸 수 있어요.",
            fontSize = 13.sp, color = FocusMute, modifier = Modifier.padding(top = 4.dp, bottom = 8.dp))
        state.invite?.let { link ->
            Text(link.url, fontSize = 12.sp, color = FocusIndigo)
            Row(Modifier.padding(top = 6.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                OutlinedButton(onClick = {
                    clipboard.setText(AnnotatedString(link.url))
                    state.message = "초대 링크를 복사했어요."
                }) { Text("복사", color = FocusIndigo) }
                OutlinedButton(onClick = {
                    val send = Intent(Intent.ACTION_SEND).setType("text/plain")
                        .putExtra(Intent.EXTRA_TEXT, "Focus 순공타이머 친구 초대: ${link.url}")
                    context.startActivity(Intent.createChooser(send, "초대 링크 보내기"))
                }) { Text("보내기", color = FocusIndigo) }
            }
            Spacer(Modifier.height(6.dp))
        }
        OutlinedButton(
            onClick = { scope.launch { state.act(api, { api.createInvite() }) { link -> state.invite = link; null } } },
            enabled = !state.busy,
        ) { Text(if (state.invite == null) "초대 링크 만들기" else "새 링크 만들기", color = FocusIndigo) }
    }
}

@Composable
private fun RequestsCard(api: FocusApi, state: FriendsState, o: FriendsOverview) {
    val scope = rememberCoroutineScope()
    FocusCard {
        CardLabel("받은 요청 ${o.received.size}")
        if (o.received.isEmpty()) Text("받은 요청이 없어요.", fontSize = 13.sp, color = FocusMute, modifier = Modifier.padding(top = 6.dp))
        o.received.forEach { r ->
            PersonRow(r.displayName) {
                TextButton(onClick = { scope.launch { state.act(api, { api.acceptFriend(r.id) }) { "${r.displayName} 님과 친구가 되었어요." } } },
                    enabled = !state.busy) { Text("수락", color = FocusIndigo, fontWeight = FontWeight.Bold) }
                TextButton(onClick = { scope.launch { state.act(api, { api.rejectFriend(r.id) }) { "요청을 거절했어요." } } },
                    enabled = !state.busy) { Text("거절", color = FocusMute) }
            }
        }
        if (o.sent.isNotEmpty()) {
            Spacer(Modifier.height(10.dp))
            CardLabel("보낸 요청")
            o.sent.forEach { r ->
                PersonRow(r.displayName) {
                    Pill("수락 기다리는 중", FocusMute, FocusTrack)
                    TextButton(onClick = { scope.launch { state.act(api, { api.removeFriend(r.id) }) { "요청을 취소했어요." } } },
                        enabled = !state.busy) { Text("취소", color = FocusMute) }
                }
            }
        }
    }
}

@Composable
private fun FriendListCard(api: FocusApi, state: FriendsState, friends: List<FriendItem>) {
    val scope = rememberCoroutineScope()
    var confirm by remember { mutableStateOf<FriendItem?>(null) }
    FocusCard {
        CardLabel("친구 목록 (${friends.size}명)")
        if (friends.isEmpty()) {
            Text("아직 친구가 없어요. 전화번호로 찾거나 초대 링크를 보내 보세요.", fontSize = 13.sp, color = FocusMute,
                modifier = Modifier.padding(top = 6.dp))
        }
        friends.forEach { f ->
            PersonRow(f.displayName) {
                TextButton(onClick = { confirm = f }, enabled = !state.busy) { Text("삭제", color = FocusRed) }
            }
        }
    }
    confirm?.let { f ->
        AlertDialog(
            onDismissRequest = { confirm = null },
            title = { Text("친구 삭제") },
            text = { Text("${f.displayName} 님을 친구에서 삭제할까요?") },
            confirmButton = {
                TextButton(onClick = {
                    confirm = null
                    scope.launch { state.act(api, { api.removeFriend(f.id) }) { "${f.displayName} 님을 삭제했어요." } }
                }) { Text("삭제", color = FocusRed) }
            },
            dismissButton = { TextButton(onClick = { confirm = null }) { Text("취소") } },
        )
    }
}

@Composable
private fun MyPhoneCard(api: FocusApi, state: FriendsState, myPhone: String?) {
    val scope = rememberCoroutineScope()
    var phone by remember(myPhone) { mutableStateOf(myPhone.orEmpty()) }
    FocusCard {
        CardLabel("내 전화번호 (나만 보여요)")
        Spacer(Modifier.height(8.dp))
        Row(verticalAlignment = Alignment.CenterVertically) {
            OutlinedTextField(
                value = phone, onValueChange = { phone = it.take(20) }, singleLine = true,
                placeholder = { Text("010-1234-5678") }, modifier = Modifier.weight(1f),
                keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
            )
            Spacer(Modifier.width(8.dp))
            OutlinedButton(
                onClick = { scope.launch { state.act(api, { api.setMyPhone(phone) }) { "내 전화번호를 저장했어요." } } },
                enabled = phone.isNotBlank() && phone != myPhone && !state.busy,
            ) { Text(if (myPhone == null) "등록" else "변경", color = FocusIndigo) }
        }
        Text(if (myPhone == null) "번호를 등록하면 친구가 번호로 나를 찾을 수 있어요." else "다른 사람에게는 번호가 보이지 않아요.",
            fontSize = 11.sp, color = FocusMute, modifier = Modifier.padding(top = 6.dp))
    }
}

@Composable
private fun PersonRow(name: String, actions: @Composable () -> Unit) {
    Row(Modifier.fillMaxWidth().padding(top = 6.dp), verticalAlignment = Alignment.CenterVertically) {
        Column(Modifier.weight(1f)) { Text(name, fontSize = 15.sp, fontWeight = FontWeight.Bold) }
        actions()
    }
}
