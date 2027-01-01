package com.example.namufarm.ui.theme

import android.app.Activity
import android.content.Context
import android.graphics.drawable.ColorDrawable
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.toArgb
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.sp
import androidx.core.view.WindowCompat

/**
 * Shared Android palette. Every colour follows the seller's 밝은 화면/어두운 화면 choice; light values are unchanged.
 * isDark is Compose state, so open screens and dialogs repaint without restarting or losing input.
 */
object NamuColors {
    var isDark by mutableStateOf(false)
        private set
    private const val PREFS = "namufarm_display"

    fun load(context: Context) {
        isDark = context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).getBoolean("dark", false)
    }
    fun choose(context: Context, dark: Boolean) {
        isDark = dark
        context.getSharedPreferences(PREFS, Context.MODE_PRIVATE).edit().putBoolean("dark", dark).apply()
    }
    private fun pick(light: Long, dark: Long) = Color(if (isDark) dark else light)

    val primary get() = pick(0xFF2D6A4F, 0xFFB7E58C)
    /** Text and icons on a filled button, chip or badge. */
    val onPrimary get() = pick(0xFFFFFFFF, 0xFF10200F)
    /** Filled area that keeps white text in both modes. */
    val dark get() = pick(0xFF193C32, 0xFF2A3F30)
    /** Emphasised text such as totals. */
    val strong get() = pick(0xFF193C32, 0xFFDCF2C8)
    val navPill get() = pick(0xFFDCEFE2, 0xFF24362B)
    val accent get() = pick(0xFFC7EFAD, 0xFFB7E58C)
    val onAccent get() = pick(0xFF193C32, 0xFF10200F)
    val danger get() = pick(0xFFB3261E, 0xFFFF9B8C)
    val text get() = pick(0xFF1F2A26, 0xFFEEF4F0)
    val muted get() = pick(0xFF5B6B63, 0xFFA9BAB1)
    val border get() = pick(0xFFDFE5E2, 0xFF2C3932)
    val input get() = pick(0xFFB9C7C0, 0xFF5C7066)
    val background get() = pick(0xFFF4F6F5, 0xFF0A0E0C)
    val surface get() = pick(0xFFFFFFFF, 0xFF141B17)
    /** Selected tab on a tinted track. */
    val raised get() = pick(0xFFFFFFFF, 0xFF33453B)
    val soft get() = pick(0xFFEEF5F0, 0xFF1D2A1F)
    // The V2 work-summary panel has its own dark palette, independent of the saved app theme.
    val dashboardBackground = Color(0xFF1B1B1B)
    val dashboardTile = Color(0xFF24282D)
    val dashboardText = Color(0xFFF2F4F3)
    val dashboardMuted = Color(0xFFBDC5C7)
    val dashboardGreen = Color(0xFF89C79B)
    val dashboardBlue = Color(0xFF81B6FF)
    val dashboardAmber = Color(0xFFF3C377)
    val dashboardRed = Color(0xFFF49797)
    val dashboardLine = Color(0xFF39414A)
    const val LOW_STOCK = 20
}

/** A light-mode colour with its dark counterpart. Unlisted values stay as they are in both modes. */
fun namuTone(light: Long): Color = Color(if (NamuColors.isDark) darkTone(light) else light)

private fun darkTone(light: Long): Long = when (light) {
    0xFF000000, 0xFF17212B, 0xFF1F2A26 -> 0xFFEEF4F0
    0xFF33423A, 0xFF3F4F47, 0xFF444444 -> 0xFFD3DED7
    0xFF4A5A52, 0xFF46545C, 0xFF455A64, 0xFF6B7280, 0xFF888888, 0xFF9E9E9E -> 0xFFB4C3BB
    0xFF7B8A83, 0xFF9AA59F, 0xFFA8B3AD -> 0xFF8C9C93
    0xFFB3BCB7 -> 0xFF5F6E66
    0xFF1F573B, 0xFF2F6B2F, 0xFF1E6B3F, 0xFF2E7D32, 0xFF388E3C, 0xFF4D7C0F -> 0xFFA5E39B
    0xFF5E8B68 -> 0xFF9DC79A
    0xFF1E6B4A, 0xFF0B5F56 -> 0xFF79DABF
    0xFF1D4F91, 0xFF0969C1, 0xFF0969CE, 0xFF1565C0, 0xFF1976D2 -> 0xFF9CC7FF
    0xFF5B3C9E -> 0xFFC9B3FF
    0xFF9D174D, 0xFFBE185D -> 0xFFFF9CC4
    0xFFC2410C -> 0xFFFFA876
    0xFFB45309, 0xFF8A5300, 0xFFA85900, 0xFFB46B00, 0xFF9A5C00, 0xFF6B4300 -> 0xFFFFC06B
    0xFF9A2A22 -> 0xFFFF9B8C
    0xFF757575 -> 0xFF9DB0A5
    0xFF4CAF50 -> 0xFFB7E58C
    0xFFCFE6D7 -> 0xFF24331F
    0xFF6FA184 -> 0xFF5C8A6C
    0xFFC9D4CE, 0xFFBDBDBD, 0xFFCDD6D1 -> 0xFF3A4A41
    0xFFE0E0E0, 0xFFE2E6ED, 0xFFEEEEEE, 0xFFEDF1EE, 0xFFE3E8E5 -> 0xFF2C3932
    0xFFFFCDD2, 0xFFE2B4AE, 0xFFECC9C4, 0xFFE7B4AE -> 0xFF5A3430
    0xFF90CAF9 -> 0xFF3F6186
    0xFFEEF2EF, 0xFFF1F4F2, 0xFFF5F5F5, 0xFFECEFF1, 0xFFEEF1EE, 0xFFF3F5F8, 0xFFCFD8DC -> 0xFF1B241F
    0xFFF6F7F6, 0xFFFAFAFA, 0xFFFAFBFA, 0xFFF8F9FA, 0xFFF9FCF9 -> 0xFF111814
    0xFFE8F5E9, 0xFFEEF5F0, 0xFFEEF6F0, 0xFFE3F2E8, 0xFFE1F2E4, 0xFFEAF3EB, 0xFFE1EFDD, 0xFFE6F2DF -> 0xFF1B2A20
    0xFFECF3D5 -> 0xFF242F18
    0xFFDDEDE4, 0xFFDDF0EE, 0xFFDFF1EF -> 0xFF17322C
    0xFFE3F2FD, 0xFFE0EDF9, 0xFFE1ECF5, 0xFFE7F0FB, 0xFFEEF6FF, 0xFFEFF6FF -> 0xFF1B2B40
    0xFFEFE9FB, 0xFFEDE7F8, 0xFFF3E5F5 -> 0xFF2D2542
    0xFFFBE3EB, 0xFFF7E1EC -> 0xFF3A1C2A
    0xFFFBE5D8 -> 0xFF3A2318
    0xFFFDE7D6, 0xFFFDF1D2, 0xFFFDF1DC, 0xFFFFF2DF, 0xFFFFF3E0, 0xFFFFF4D9, 0xFFFFF7E6, 0xFFFFF8DB -> 0xFF3A2A14
    0xFFFBE9E7, 0xFFFDECEC, 0xFFFFEBEE, 0xFFFFF1F0 -> 0xFF3B1D1A
    else -> light
}

/** Display feedback separately from error classification; legacy prefixes never reach the screen. */
data class NamuMessage(val text: String, val isError: Boolean = false) {
    companion object {
        fun fromLegacy(value: String): NamuMessage = NamuMessage(
            namuPlainText(value), value.trimStart().let {
                it.startsWith("❌") || it.startsWith("⚠") || it.startsWith("🚫") ||
                    it.contains("실패") || it.contains("오류")
            }
        )
    }
}

fun namuPlainText(value: String): String = value
    .replace(Regex("[\\x{1F000}-\\x{1FAFF}\\x{2600}-\\x{27BF}\\x{FE0F}\\x{200D}]"), "")
    .trim()

/** Window behind Compose and status bar icons, so opening the app never flashes the other mode. */
@Suppress("DEPRECATION")
fun applyNamuWindow(activity: Activity) {
    val window = activity.window
    window.setBackgroundDrawable(ColorDrawable(NamuColors.background.toArgb()))
    window.statusBarColor = NamuColors.surface.toArgb()
    WindowCompat.getInsetsController(window, window.decorView).isAppearanceLightStatusBars = !NamuColors.isDark
}

/** Re-applies [applyNamuWindow] when the seller switches the display mode. */
@Composable
fun NamuSystemBars() {
    val activity = LocalContext.current as? Activity
    val dark = NamuColors.isDark
    SideEffect { if (activity != null && dark == NamuColors.isDark) applyNamuWindow(activity) }
}

private fun namuLightScheme() = lightColorScheme(
    primary = NamuColors.primary, onPrimary = NamuColors.onPrimary,
    primaryContainer = NamuColors.navPill, onPrimaryContainer = NamuColors.strong,
    secondary = NamuColors.primary, tertiary = NamuColors.primary,
    secondaryContainer = NamuColors.soft, onSecondaryContainer = NamuColors.strong,
    tertiaryContainer = NamuColors.soft, onTertiaryContainer = NamuColors.strong,
    background = NamuColors.background, surface = NamuColors.surface,
    onBackground = NamuColors.text, onSurface = NamuColors.text,
    onSurfaceVariant = NamuColors.muted, outline = NamuColors.input,
    outlineVariant = NamuColors.border, error = NamuColors.danger
)

private fun namuDarkScheme() = darkColorScheme(
    primary = NamuColors.primary, onPrimary = NamuColors.onPrimary,
    primaryContainer = NamuColors.navPill, onPrimaryContainer = NamuColors.strong,
    secondary = NamuColors.primary, onSecondary = NamuColors.onPrimary,
    tertiary = NamuColors.primary, onTertiary = NamuColors.onPrimary,
    secondaryContainer = NamuColors.navPill, onSecondaryContainer = NamuColors.strong,
    tertiaryContainer = NamuColors.soft, onTertiaryContainer = NamuColors.strong,
    background = NamuColors.background, surface = NamuColors.surface,
    onBackground = NamuColors.text, onSurface = NamuColors.text,
    surfaceVariant = Color(0xFF1F2A24), onSurfaceVariant = NamuColors.muted, surfaceTint = NamuColors.primary,
    surfaceContainerLowest = NamuColors.background, surfaceContainerLow = NamuColors.surface,
    surfaceContainer = Color(0xFF19221D), surfaceContainerHigh = Color(0xFF1B241F),
    surfaceContainerHighest = Color(0xFF1F2A24),
    outline = NamuColors.input, outlineVariant = NamuColors.border,
    error = NamuColors.danger, onError = NamuColors.onPrimary
)

@Composable
fun NamuTheme(content: @Composable () -> Unit) {
    MaterialTheme(
        colorScheme = if (NamuColors.isDark) namuDarkScheme() else namuLightScheme(),
        typography = Typography(
            headlineSmall = TextStyle(fontSize = 22.sp, lineHeight = 28.sp, fontWeight = FontWeight.Bold),
            titleLarge = TextStyle(fontSize = 22.sp, lineHeight = 28.sp, fontWeight = FontWeight.Bold),
            titleMedium = TextStyle(fontSize = 18.sp, lineHeight = 24.sp, fontWeight = FontWeight.Bold),
            titleSmall = TextStyle(fontSize = 17.sp, lineHeight = 23.sp, fontWeight = FontWeight.Bold),
            bodyLarge = TextStyle(fontSize = 16.sp, lineHeight = 23.sp),
            bodyMedium = TextStyle(fontSize = 15.sp, lineHeight = 22.sp),
            bodySmall = TextStyle(fontSize = 14.sp, lineHeight = 20.sp),
            labelLarge = TextStyle(fontSize = 15.sp, lineHeight = 21.sp, fontWeight = FontWeight.Bold),
            labelMedium = TextStyle(fontSize = 14.sp, lineHeight = 20.sp),
            labelSmall = TextStyle(fontSize = 14.sp, lineHeight = 20.sp)
        ), content = content
    )
}
