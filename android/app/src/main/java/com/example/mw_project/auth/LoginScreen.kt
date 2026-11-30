package com.example.mw_project.auth

import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.imePadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.CircularProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalFocusManager
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.input.PasswordVisualTransformation
import androidx.compose.ui.text.input.VisualTransformation
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.mw_project.data.API_BASE_URL
import com.example.mw_project.data.ApiResult
import com.example.mw_project.data.FocusApi
import com.example.mw_project.ui.theme.FocusBg
import com.example.mw_project.ui.theme.FocusIndigo
import com.example.mw_project.ui.theme.FocusMute
import com.example.mw_project.ui.theme.FocusRed
import com.example.mw_project.ui.theme.FocusRedSoft
import kotlinx.coroutines.launch

/** 로그인 화면: 아이디 · 비밀번호 → POST /api-token-auth/ → 토큰 저장 (성공하면 TokenStore 가 화면을 전환). */
@Composable
fun LoginScreen(api: FocusApi, notice: String? = null) {
    val scope = rememberCoroutineScope()
    val focus = LocalFocusManager.current
    var username by rememberSaveable { mutableStateOf("") }
    var password by rememberSaveable { mutableStateOf("") }
    var showPassword by rememberSaveable { mutableStateOf(false) }
    var loading by rememberSaveable { mutableStateOf(false) }
    var error by rememberSaveable { mutableStateOf(notice) }
    val canSubmit = username.isNotBlank() && password.isNotEmpty() && !loading

    fun submit() {
        if (!canSubmit) return
        focus.clearFocus()
        loading = true
        error = null
        scope.launch {
            when (val r = api.login(username.trim(), password)) {
                is ApiResult.Success -> Unit  // TokenStore.session 이 바뀌면 홈으로 이동
                is ApiResult.Failure -> error = r.error.message
            }
            loading = false
        }
    }

    Box(
        Modifier.fillMaxSize().background(FocusBg).imePadding().verticalScroll(rememberScrollState()),
        contentAlignment = Alignment.Center,
    ) {
        Column(Modifier.padding(24.dp).fillMaxWidth(), horizontalAlignment = Alignment.CenterHorizontally) {
            Box(
                Modifier.size(64.dp).background(FocusIndigo, RoundedCornerShape(20.dp)),
                contentAlignment = Alignment.Center,
            ) { Text("F", color = Color.White, fontSize = 32.sp, fontWeight = FontWeight.Black) }
            Spacer(Modifier.height(16.dp))
            Text("Focus", fontSize = 28.sp, fontWeight = FontWeight.Black)
            Text("정확한 순공부시간 측정", color = FocusMute, fontSize = 13.sp)
            Spacer(Modifier.height(28.dp))

            Card(
                shape = RoundedCornerShape(18.dp),
                colors = CardDefaults.cardColors(containerColor = Color.White),
                elevation = CardDefaults.cardElevation(defaultElevation = 2.dp),
                modifier = Modifier.fillMaxWidth(),
            ) {
                Column(Modifier.padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    OutlinedTextField(
                        value = username, onValueChange = { username = it; error = null },
                        label = { Text("아이디") }, singleLine = true, enabled = !loading,
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Ascii, imeAction = ImeAction.Next),
                        modifier = Modifier.fillMaxWidth(),
                    )
                    OutlinedTextField(
                        value = password, onValueChange = { password = it; error = null },
                        label = { Text("비밀번호") }, singleLine = true, enabled = !loading,
                        visualTransformation = if (showPassword) VisualTransformation.None else PasswordVisualTransformation(),
                        keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Password, imeAction = ImeAction.Done),
                        keyboardActions = KeyboardActions(onDone = { submit() }),
                        trailingIcon = {
                            TextButton(onClick = { showPassword = !showPassword }) {
                                Text(if (showPassword) "숨기기" else "보기", fontSize = 12.sp)
                            }
                        },
                        modifier = Modifier.fillMaxWidth(),
                    )
                    error?.let {
                        Text(
                            it, color = FocusRed, fontSize = 13.sp,
                            modifier = Modifier.fillMaxWidth()
                                .background(FocusRedSoft, RoundedCornerShape(10.dp))
                                .padding(horizontal = 12.dp, vertical = 10.dp)
                                .semantics { contentDescription = "오류: $it" },
                        )
                    }
                    Button(
                        onClick = { submit() }, enabled = canSubmit,
                        shape = RoundedCornerShape(10.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = FocusIndigo),
                        modifier = Modifier.fillMaxWidth().height(48.dp),
                    ) {
                        if (loading) CircularProgressIndicator(Modifier.size(20.dp), color = Color.White, strokeWidth = 2.dp)
                        else Text("로그인", fontWeight = FontWeight.Bold)
                    }
                }
            }
            Spacer(Modifier.height(16.dp))
            Text("서버: $API_BASE_URL", color = FocusMute, style = MaterialTheme.typography.bodySmall)
        }
    }
}
