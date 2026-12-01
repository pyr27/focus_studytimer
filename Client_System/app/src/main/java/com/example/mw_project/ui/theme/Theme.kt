package com.example.mw_project.ui.theme

import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

// 목업 색을 그대로 쓰기 위해 Android 12+ 동적 색상(배경화면 색)은 사용하지 않는다.
private val FocusColorScheme = lightColorScheme(
    primary = FocusIndigo,
    onPrimary = Color.White,
    primaryContainer = FocusIndigoSoft,
    onPrimaryContainer = FocusIndigo,
    secondary = FocusGreen,
    onSecondary = Color.White,
    secondaryContainer = FocusGreenSoft,
    onSecondaryContainer = FocusGreen,
    tertiary = FocusOrange,
    onTertiary = Color.White,
    error = FocusRed,
    errorContainer = FocusRedSoft,
    onErrorContainer = FocusRed,
    background = FocusBg,
    onBackground = FocusInk,
    surface = Color.White,
    onSurface = FocusInk,
    surfaceVariant = FocusBg,
    onSurfaceVariant = FocusMute,
    outline = FocusTrack,
    outlineVariant = FocusDivider,
)

@Composable
fun Mw_projectTheme(content: @Composable () -> Unit) {
    MaterialTheme(colorScheme = FocusColorScheme, typography = Typography, content = content)
}
