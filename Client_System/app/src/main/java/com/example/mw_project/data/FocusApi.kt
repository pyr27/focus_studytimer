package com.example.mw_project.data

import com.example.mw_project.BuildConfig
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.FormBody
import okhttp3.Interceptor
import okhttp3.MediaType.Companion.toMediaType
import okhttp3.RequestBody
import okhttp3.RequestBody.Companion.toRequestBody
import okhttp3.OkHttpClient
import okhttp3.Request
import okhttp3.Response
import org.json.JSONException
import org.json.JSONObject
import java.io.IOException
import java.util.concurrent.TimeUnit

/** 서버 주소 (app/build.gradle.kts 의 focusApiBaseUrl). 스터디 기록 화면도 같은 값을 쓴다. */
val API_BASE_URL: String = BuildConfig.API_BASE_URL

/** API 호출 실패 종류 → 화면 안내 문구. */
sealed class ApiError(val message: String) {
    /** 아이디 · 비밀번호 불일치 (또는 승인 전 계정) */
    object InvalidCredentials : ApiError("아이디 또는 비밀번호가 올바르지 않습니다.")
    /** 토큰 만료 · 무효 → 토큰 삭제 후 로그인 화면 */
    object Unauthorized : ApiError("로그인이 만료되었습니다. 다시 로그인해 주세요.")
    class Network(detail: String?) : ApiError("서버에 연결할 수 없습니다. 네트워크와 서버 주소($API_BASE_URL)를 확인해 주세요." +
        (detail?.let { "\n($it)" } ?: ""))
    class Http(code: Int) : ApiError("서버 오류가 발생했습니다 (HTTP $code). 잠시 후 다시 시도해 주세요.")
    object BadResponse : ApiError("서버 응답을 해석할 수 없습니다.")
    /** 서버가 보낸 안내 문구 ({"detail": "..."}) — 친구 · 랭킹 · 목표 화면 (sendJson) */
    class Detail(message: String, val code: Int) : ApiError(message)
}

sealed class ApiResult<out T> {
    data class Success<T>(val data: T) : ApiResult<T>()
    data class Failure(val error: ApiError) : ApiResult<Nothing>()
}

/**
 * Authorization: Token <token> 을 자동으로 붙이고, 토큰을 붙인 요청이 401 이면 토큰을 지운다
 * (TokenStore.session 이 null 이 되어 화면이 로그인으로 바뀐다).
 */
class AuthInterceptor(private val store: TokenStore) : Interceptor {
    override fun intercept(chain: Interceptor.Chain): Response {
        val token = store.token
        val original = chain.request()
        val request = if (token != null && original.header("Authorization") == null) {
            original.newBuilder().header("Authorization", "Token $token").build()
        } else original
        val response = chain.proceed(request)
        if (response.code == 401 && token != null && store.token == token) {
            store.expire(ApiError.Unauthorized.message)
        }
        return response
    }
}

class FocusApi(private val store: TokenStore, private val baseUrl: String = API_BASE_URL) {
    /** 앱 전체에서 공유하는 클라이언트 (토큰 자동 첨부). 스터디 기록 화면도 사용. */
    val http: OkHttpClient = OkHttpClient.Builder()
        .connectTimeout(10, TimeUnit.SECONDS)
        .readTimeout(15, TimeUnit.SECONDS)
        .addInterceptor(AuthInterceptor(store))
        .build()

    // 로그인 요청에는 이전 토큰을 붙이지 않는다
    private val plain: OkHttpClient = http.newBuilder().apply { interceptors().clear() }.build()

    /** POST /api-token-auth/ → 성공 시 TokenStore 에 저장. */
    suspend fun login(username: String, password: String): ApiResult<AuthSession> = withContext(Dispatchers.IO) {
        val body = FormBody.Builder().add("username", username).add("password", password).build()
        val request = Request.Builder().url("$baseUrl/api-token-auth/").post(body).build()
        try {
            plain.newCall(request).execute().use { res ->
                when {
                    res.code == 400 || res.code == 401 -> ApiResult.Failure(ApiError.InvalidCredentials)
                    !res.isSuccessful -> ApiResult.Failure(ApiError.Http(res.code))
                    else -> {
                        val token = JSONObject(res.body?.string().orEmpty()).getString("token")
                        store.save(token, username)
                        ApiResult.Success(AuthSession(token, username))
                    }
                }
            }
        } catch (e: IOException) {
            ApiResult.Failure(ApiError.Network(e.message))
        } catch (e: JSONException) {
            ApiResult.Failure(ApiError.BadResponse)
        }
    }

    fun logout() = store.clear()

    /** 인증 GET → JSON 문자열을 parse 로 변환. 401 이면 Unauthorized (토큰은 인터셉터가 이미 삭제). */
    internal suspend fun <T> get(path: String, parse: (String) -> T): ApiResult<T> =
        call(Request.Builder().url("$baseUrl$path").header("Accept", "application/json").build(), parse)

    /** 인증 PUT (JSON 본문). */
    internal suspend fun <T> putJson(path: String, json: String, parse: (String) -> T): ApiResult<T> =
        call(
            Request.Builder().url("$baseUrl$path").header("Accept", "application/json")
                .put(json.toRequestBody("application/json; charset=utf-8".toMediaType())).build(),
            parse,
        )

    /** 인증 요청 (POST/PATCH/DELETE 등, 본문 = multipart 등 임의). */
    internal suspend fun <T> send(
        method: String, path: String, body: RequestBody?, detailErrors: Boolean = false, parse: (String) -> T,
    ): ApiResult<T> =
        call(Request.Builder().url("$baseUrl$path").header("Accept", "application/json").method(method, body).build(),
            parse, detailErrors)

    /**
     * 인증 JSON 요청 (POST/PUT/DELETE, 본문 없으면 json = null). 실패 응답에 {"detail"} 이 있으면 그 문구를
     * ApiError.Detail 로 돌려준다 (예: 전화번호 찾기 횟수 제한 429, 만료된 초대 링크 410).
     */
    internal suspend fun <T> sendJson(method: String, path: String, json: String?, parse: (String) -> T): ApiResult<T> {
        val body = json?.toRequestBody("application/json; charset=utf-8".toMediaType())
            ?: if (method == "GET" || method == "DELETE") null else ByteArray(0).toRequestBody(null)
        return call(Request.Builder().url("$baseUrl$path").header("Accept", "application/json").method(method, body).build(),
            parse, detailErrors = true)
    }

    private suspend fun <T> call(request: Request, parse: (String) -> T, detailErrors: Boolean = false): ApiResult<T> = withContext(Dispatchers.IO) {
        try {
            http.newCall(request).execute().use { res ->
                when {
                    res.code == 401 -> ApiResult.Failure(ApiError.Unauthorized)
                    !res.isSuccessful && detailErrors -> ApiResult.Failure(detailError(res.code, res.body?.string().orEmpty()))
                    !res.isSuccessful -> ApiResult.Failure(ApiError.Http(res.code))
                    else -> ApiResult.Success(parse(res.body?.string().orEmpty()))
                }
            }
        } catch (e: IOException) {
            ApiResult.Failure(ApiError.Network(e.message))
        } catch (e: JSONException) {
            ApiResult.Failure(ApiError.BadResponse)
        }
    }
}

/** {"detail": "..."} → ApiError.Detail. detail 이 없으면 DRF 필드 오류 {"title": ["제목을 입력해 주세요."]} 의 첫 문구,
 *  그것도 없으면 ApiError.Http. */
internal fun detailError(code: Int, body: String): ApiError =
    try {
        val o = JSONObject(body)
        val detail = o.optString("detail").takeIf { it.isNotBlank() }
            ?: o.keys().asSequence().firstNotNullOfOrNull { k -> o.optJSONArray(k)?.optString(0)?.takeIf { it.isNotBlank() } }
        detail?.let { ApiError.Detail(it, code) } ?: ApiError.Http(code)
    } catch (e: JSONException) {
        ApiError.Http(code)
    }
