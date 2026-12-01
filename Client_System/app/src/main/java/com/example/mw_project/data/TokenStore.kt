package com.example.mw_project.data

import android.content.Context
import android.content.SharedPreferences
import android.util.Log
import androidx.security.crypto.EncryptedSharedPreferences
import androidx.security.crypto.MasterKey
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow

/** 로그인 상태: 토큰 + 사용자명. 토큰이 있으면 앱 재실행 시 자동 로그인. */
data class AuthSession(val token: String, val username: String)

/**
 * 토큰을 EncryptedSharedPreferences 에 보관한다 (키는 Android Keystore 의 AES256 마스터 키).
 * 키셋이 깨진 경우(백업 복원 · 기기 이전 등) 저장소를 지우고 새로 만든다 → 다시 로그인하면 된다.
 */
class TokenStore(context: Context) {
    private val prefs: SharedPreferences = open(context.applicationContext)
    private val _session = MutableStateFlow(read())

    /** 로그인 상태 스트림. null 이면 로그인 화면. */
    val session: StateFlow<AuthSession?> = _session.asStateFlow()

    val token: String? get() = _session.value?.token

    private val _notice = MutableStateFlow<String?>(null)

    /** 로그인 화면에 띄울 안내 (토큰 만료 시). */
    val notice: StateFlow<String?> = _notice.asStateFlow()

    fun save(token: String, username: String) {
        prefs.edit().putString(KEY_TOKEN, token).putString(KEY_USER, username).apply()
        _notice.value = null
        _session.value = AuthSession(token, username)
    }

    /** 로그아웃 버튼. */
    fun clear() {
        prefs.edit().clear().apply()
        _notice.value = null
        _session.value = null
    }

    /** 서버가 401 을 돌려준 경우: 토큰 삭제 + 로그인 화면에 만료 안내. */
    fun expire(message: String) {
        clear()
        _notice.value = message
    }

    private fun read(): AuthSession? {
        val token = prefs.getString(KEY_TOKEN, null) ?: return null
        return AuthSession(token, prefs.getString(KEY_USER, "") ?: "")
    }

    companion object {
        const val FILE = "focus_secure_prefs"  // backup_rules.xml 에서 백업 제외
        private const val KEY_TOKEN = "token"
        private const val KEY_USER = "username"
        private const val TAG = "TokenStore"

        private fun create(context: Context): SharedPreferences {
            val key = MasterKey.Builder(context).setKeyScheme(MasterKey.KeyScheme.AES256_GCM).build()
            return EncryptedSharedPreferences.create(
                context, FILE, key,
                EncryptedSharedPreferences.PrefKeyEncryptionScheme.AES256_SIV,
                EncryptedSharedPreferences.PrefValueEncryptionScheme.AES256_GCM,
            )
        }

        private fun open(context: Context): SharedPreferences = try {
            create(context)
        } catch (e: Exception) {
            Log.w(TAG, "암호화 저장소 열기 실패 → 초기화 후 재생성", e)
            context.deleteSharedPreferences(FILE)
            create(context)
        }
    }
}
