plugins {
    alias(libs.plugins.android.application)
    alias(libs.plugins.kotlin.compose)
}

android {
    namespace = "com.example.mw_project"
    compileSdk {
        version = release(37)
    }

    defaultConfig {
        applicationId = "com.example.mw_project"
        minSdk = 24
        targetSdk = 37
        versionCode = 1
        versionName = "1.0"

        testInstrumentationRunner = "androidx.test.runner.AndroidJUnitRunner"

        // 서버 주소는 여기 한 곳에서 관리. 기본값 = 에뮬레이터에서 본 PC 의 localhost (runserver)
        // 바꾸려면: ./gradlew assembleDebug -PfocusApiBaseUrl=https://pyr.pythonanywhere.com
        //          또는 gradle.properties 에 focusApiBaseUrl=... 추가
        val apiBaseUrl = providers.gradleProperty("focusApiBaseUrl").getOrElse("http://10.0.2.2:8000")
        buildConfigField("String", "API_BASE_URL", "\"${apiBaseUrl.trimEnd('/')}\"")
    }

    buildTypes {
        release {
            optimization {
                enable = false
            }
        }
    }
    compileOptions {
        sourceCompatibility = JavaVersion.VERSION_11
        targetCompatibility = JavaVersion.VERSION_11
    }
    buildFeatures {
        compose = true
        buildConfig = true
    }
}

dependencies {
    implementation(platform(libs.androidx.compose.bom))
    implementation(libs.androidx.activity.compose)
    implementation(libs.androidx.compose.material3)
    implementation(libs.androidx.compose.material.icons.core)  // 하단 탭 아이콘 (버전은 compose-bom)
    implementation(libs.androidx.compose.ui)
    implementation(libs.androidx.compose.ui.graphics)
    implementation(libs.androidx.compose.ui.tooling.preview)
    implementation(libs.androidx.core.ktx)
    implementation(libs.androidx.lifecycle.runtime.ktx)
    testImplementation(libs.junit)
    androidTestImplementation(platform(libs.androidx.compose.bom))
    androidTestImplementation(libs.androidx.compose.ui.test.junit4)
    androidTestImplementation(libs.androidx.espresso.core)
    androidTestImplementation(libs.androidx.junit)
    debugImplementation(libs.androidx.compose.ui.test.manifest)
    debugImplementation(libs.androidx.compose.ui.tooling)
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("io.coil-kt:coil-compose:2.6.0")
    // On-device image labeling (ML Kit, bundled model) + Task.await()
    implementation("com.google.mlkit:image-labeling:17.0.9")
    implementation("org.jetbrains.kotlinx:kotlinx-coroutines-play-services:1.8.1")
    // C1: 토큰 암호화 보관 (EncryptedSharedPreferences)
    implementation("androidx.security:security-crypto:1.1.0")
    // 로컬 단위 테스트에서 org.json 실제 구현 사용 (Android 스텁 대신)
    testImplementation("org.json:json:20240303")
}
