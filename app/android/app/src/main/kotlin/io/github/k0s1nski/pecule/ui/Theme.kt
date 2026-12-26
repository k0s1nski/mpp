package io.github.k0s1nski.pecule.ui

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.text.ExperimentalTextApi
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.Font
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontVariation
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.em
import io.github.k0s1nski.pecule.R

@Immutable
data class Tint(val fill: Color, val ink: Color)

/** What Material has no name for. The values are those of app/frontend/src/theme/ocean.css. */
@Immutable
data class Ocean(
    val hero: Color, val heroSoft: Color, val heroAccent: Color, val muted: Color, val positive: Color,
    val negative: Color, val sand: Tint, val coral: Tint, val mint: Tint, val blue: Tint,
)

private val LightOcean = Ocean(
    hero = Color(0xFF0D2B3E), heroSoft = Color(0xFFA9C4D4), heroAccent = Color(0xFF7FE0D6), muted = Color(0xFF4A6070),
    positive = Color(0xFF0A7A52), negative = Color(0xFFB42318),
    sand = Tint(Color(0xFFFDE4C4), Color(0xFF3B2405)), coral = Tint(Color(0xFFFFD9D4), Color(0xFF4A120C)),
    mint = Tint(Color(0xFFC9EFE9), Color(0xFF08352F)), blue = Tint(Color(0xFFD5E5FB), Color(0xFF0F2A4D)),
)

private val DarkOcean = Ocean(
    hero = Color(0xFF0F3A52), heroSoft = Color(0xFFA9C9DA), heroAccent = Color(0xFF7FE0D6), muted = Color(0xFF93ABB9),
    positive = Color(0xFF5FE0A8), negative = Color(0xFFFF8A7A),
    sand = Tint(Color(0xFF3A2A14), Color(0xFFFFE3BD)), coral = Tint(Color(0xFF3D1A1A), Color(0xFFFFD3CC)),
    mint = Tint(Color(0xFF0F3A35), Color(0xFFC3F2EA)), blue = Tint(Color(0xFF16294A), Color(0xFFD6E5FF)),
)

private val LightColors = lightColorScheme(
    primary = Color(0xFF0B6E78), onPrimary = Color.White, background = Color(0xFFEEF3F6), onBackground = Color(0xFF0D2433),
    surface = Color.White, onSurface = Color(0xFF0D2433), onSurfaceVariant = Color(0xFF4A6070),
    surfaceContainer = Color.White, surfaceContainerHigh = Color.White, surfaceContainerHighest = Color(0xFFE4EDF2),
    secondaryContainer = Color(0xFF0D2B3E), onSecondaryContainer = Color.White, outline = Color(0xFF4A6070),
    outlineVariant = Color(0xFFD3E0E8), error = Color(0xFFB42318), onError = Color.White,
)

private val DarkColors = darkColorScheme(
    primary = Color(0xFF3CC7C0), onPrimary = Color(0xFF04211F), background = Color(0xFF071520),
    onBackground = Color(0xFFE6F1F6), surface = Color(0xFF0E2231), onSurface = Color(0xFFE6F1F6),
    onSurfaceVariant = Color(0xFF93ABB9), surfaceContainer = Color(0xFF0E2231), surfaceContainerHigh = Color(0xFF0E2231),
    surfaceContainerHighest = Color(0xFF15303F), secondaryContainer = Color(0xFFE6F1F6),
    onSecondaryContainer = Color(0xFF071520), outline = Color(0xFF93ABB9), outlineVariant = Color(0xFF1C3A4C),
    error = Color(0xFFFF8A7A), onError = Color(0xFF3D1A1A),
)

@OptIn(ExperimentalTextApi::class)
private fun bricolage(weight: FontWeight) = Font(R.font.bricolage_grotesque, weight,
    variationSettings = FontVariation.Settings(FontVariation.weight(weight.weight)))

private val Bricolage = FontFamily(listOf(FontWeight.Normal, FontWeight.Medium, FontWeight.SemiBold, FontWeight.ExtraBold)
    .map(::bricolage))

private val PeculeType = Typography().run {
    fun TextStyle.ocean() = copy(fontFamily = Bricolage)
    fun TextStyle.title() = copy(fontFamily = Bricolage, fontWeight = FontWeight.ExtraBold, letterSpacing = (-.03).em)
    Typography(
        displayLarge = displayLarge.title(), displayMedium = displayMedium.title(), displaySmall = displaySmall.title(),
        headlineLarge = headlineLarge.title(), headlineMedium = headlineMedium.title(), headlineSmall = headlineSmall.title(),
        titleLarge = titleLarge.title(), titleMedium = titleMedium.copy(fontFamily = Bricolage, fontWeight = FontWeight.SemiBold),
        titleSmall = titleSmall.ocean(), bodyLarge = bodyLarge.ocean(), bodyMedium = bodyMedium.ocean(),
        bodySmall = bodySmall.ocean(), labelLarge = labelLarge.ocean(), labelMedium = labelMedium.ocean(),
        labelSmall = labelSmall.ocean(),
    )
}

private val LocalOcean = staticCompositionLocalOf { LightOcean }

val ocean: Ocean @Composable get() = LocalOcean.current

@Composable
fun PeculeTheme(dark: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) {
    CompositionLocalProvider(LocalOcean provides if (dark) DarkOcean else LightOcean) {
        MaterialTheme(
            colorScheme = if (dark) DarkColors else LightColors, typography = PeculeType,
            shapes = Shapes(small = RoundedCornerShape(12.dp), medium = RoundedCornerShape(18.dp), large = RoundedCornerShape(28.dp)),
            content = content,
        )
    }
}
