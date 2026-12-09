package app.countersign.bank.ui

import android.app.Activity
import android.content.ContextWrapper
import androidx.compose.animation.animateContentSize
import androidx.compose.animation.core.Spring
import androidx.compose.animation.core.spring
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Shapes
import androidx.compose.material3.Text
import androidx.compose.material3.Typography
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.runtime.CompositionLocalProvider
import androidx.compose.runtime.Immutable
import androidx.compose.runtime.ReadOnlyComposable
import androidx.compose.runtime.SideEffect
import androidx.compose.runtime.staticCompositionLocalOf
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.Shape
import androidx.compose.ui.platform.LocalView
import androidx.compose.ui.text.TextStyle
import androidx.compose.ui.text.font.FontFamily
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.core.view.WindowCompat

/*
 * Countersign's look: ink on paper. The app itself has no brand colour. Colour only ever means something:
 * green = checked and safe, amber = be careful, red = scam. So when colour shows up, people notice it.
 *
 * Every text colour is at least 4.5:1 on the background it's used on (WCAG AA), in light and in dark.
 * The font is the phone's own (FontFamily.Default: Roboto, or whatever the maker ships), and light / dark
 * follows the phone's setting.
 */
@Immutable
data class CsPalette(
    val dark: Boolean,
    /** The page. */
    val paper: Color,
    /** Cards and sheets on the page. */
    val surface: Color,
    /** Quiet buttons, chips and wells: one step up from the page. */
    val raised: Color,
    val ink: Color,
    val muted: Color,
    val line: Color,
    val green: Color,
    val greenSoft: Color,
    val amber: Color,
    val amberSoft: Color,
    val red: Color,
    val redSoft: Color,
    val grey: Color,
    val greySoft: Color,
    /** Words and icons on a filled green, red or amber. */
    val onFill: Color,
)

val LightPalette = CsPalette(
    dark = false,
    paper = Color(0xFFF4F2ED),
    surface = Color(0xFFFFFFFF),
    raised = Color(0xFFECE9E2),
    ink = Color(0xFF17181B),
    muted = Color(0xFF5D6168),
    line = Color(0xFFE2DED5),
    green = Color(0xFF1B7445),
    greenSoft = Color(0xFFE3F0E7),
    amber = Color(0xFF8F5000),
    amberSoft = Color(0xFFFAEEDA),
    red = Color(0xFFB42A22),
    redSoft = Color(0xFFFAE3E0),
    grey = Color(0xFF555A61),
    greySoft = Color(0xFFECEAE5),
    onFill = Color(0xFFFFFFFF),
)

val DarkPalette = CsPalette(
    dark = true,
    paper = Color(0xFF0E0F11),
    surface = Color(0xFF18191C),
    raised = Color(0xFF242529),
    ink = Color(0xFFEDEBE5),
    muted = Color(0xFFA0A3AA),
    line = Color(0xFF2D2E33),
    green = Color(0xFF5CC98B),
    greenSoft = Color(0xFF14281C),
    amber = Color(0xFFF2B451),
    amberSoft = Color(0xFF2D2211),
    red = Color(0xFFFF7166),
    redSoft = Color(0xFF361716),
    grey = Color(0xFFA6A9AF),
    greySoft = Color(0xFF242529),
    onFill = Color(0xFF0E0F11),
)

val LocalCs = staticCompositionLocalOf { LightPalette }

// The names every screen already uses, now read from the light or dark palette.
val Paper: Color @Composable @ReadOnlyComposable get() = LocalCs.current.paper
val Surface: Color @Composable @ReadOnlyComposable get() = LocalCs.current.surface
val Raised: Color @Composable @ReadOnlyComposable get() = LocalCs.current.raised
val Ink: Color @Composable @ReadOnlyComposable get() = LocalCs.current.ink
val Muted: Color @Composable @ReadOnlyComposable get() = LocalCs.current.muted
val Line: Color @Composable @ReadOnlyComposable get() = LocalCs.current.line
val Green: Color @Composable @ReadOnlyComposable get() = LocalCs.current.green
val GreenSoft: Color @Composable @ReadOnlyComposable get() = LocalCs.current.greenSoft
val Amber: Color @Composable @ReadOnlyComposable get() = LocalCs.current.amber
val AmberSoft: Color @Composable @ReadOnlyComposable get() = LocalCs.current.amberSoft
val Red: Color @Composable @ReadOnlyComposable get() = LocalCs.current.red
val RedSoft: Color @Composable @ReadOnlyComposable get() = LocalCs.current.redSoft
val Grey: Color @Composable @ReadOnlyComposable get() = LocalCs.current.grey
val GreySoft: Color @Composable @ReadOnlyComposable get() = LocalCs.current.greySoft
val OnFill: Color @Composable @ReadOnlyComposable get() = LocalCs.current.onFill

/** The main action colour: ink. Main buttons are ink with paper words. */
val Brand: Color @Composable @ReadOnlyComposable get() = LocalCs.current.ink
val OnBrand: Color @Composable @ReadOnlyComposable get() = LocalCs.current.paper

/** Tap targets: every main button is at least this tall. */
val ButtonHeight = 56.dp

/** Text boxes: white (or the dark surface) on the page, an ink edge while typing. */
val FieldShape = RoundedCornerShape(16.dp)

@Composable
fun fieldColors() = androidx.compose.material3.OutlinedTextFieldDefaults.colors(
    focusedContainerColor = Surface, unfocusedContainerColor = Surface, errorContainerColor = Surface,
    focusedBorderColor = Ink, unfocusedBorderColor = Line, cursorColor = Ink,
    focusedLabelColor = Ink, unfocusedLabelColor = Muted,
)

/** Cards: soft, large corners. */
val CardShape = RoundedCornerShape(24.dp)

/** The springs everything moves on: no bounce for layout, a little for things you press. */
fun <T> calm() = spring<T>(dampingRatio = Spring.DampingRatioNoBouncy, stiffness = Spring.StiffnessMediumLow)
fun <T> lively() = spring<T>(dampingRatio = 0.72f, stiffness = Spring.StiffnessMedium)

// Large on purpose: the people we protect are often older and read without glasses.
// Body text is 18 sp or more and headings 26 sp or more. Headings are semibold and set a little tight, like print.
private val Sys = FontFamily.Default
private val Body = TextStyle(fontFamily = Sys, fontSize = 18.sp, lineHeight = 26.sp, letterSpacing = 0.1.sp)
private val Heading = TextStyle(fontFamily = Sys, fontWeight = FontWeight.SemiBold, letterSpacing = (-0.4).sp)
private val Label = TextStyle(fontFamily = Sys, fontWeight = FontWeight.SemiBold, letterSpacing = 0.sp)

val CsType = Typography(
    displayLarge = Heading.copy(fontSize = 40.sp, lineHeight = 46.sp, letterSpacing = (-1).sp),
    displayMedium = Heading.copy(fontSize = 36.sp, lineHeight = 42.sp, letterSpacing = (-0.9).sp),
    displaySmall = Heading.copy(fontSize = 32.sp, lineHeight = 38.sp, letterSpacing = (-0.7).sp),
    headlineLarge = Heading.copy(fontSize = 32.sp, lineHeight = 38.sp, letterSpacing = (-0.7).sp),
    headlineMedium = Heading.copy(fontSize = 28.sp, lineHeight = 34.sp, letterSpacing = (-0.5).sp),
    headlineSmall = Heading.copy(fontSize = 26.sp, lineHeight = 32.sp),
    titleLarge = Heading.copy(fontSize = 24.sp, lineHeight = 30.sp),
    titleMedium = Heading.copy(fontSize = 22.sp, lineHeight = 28.sp, letterSpacing = (-0.2).sp),
    titleSmall = Heading.copy(fontSize = 20.sp, lineHeight = 26.sp, letterSpacing = (-0.1).sp),
    bodyLarge = Body.copy(fontSize = 20.sp, lineHeight = 28.sp),
    bodyMedium = Body,
    bodySmall = Body,
    labelLarge = Label.copy(fontSize = 19.sp, lineHeight = 24.sp),
    labelMedium = Label.copy(fontSize = 18.sp, lineHeight = 24.sp),
    labelSmall = Label.copy(fontWeight = FontWeight.Medium, fontSize = 18.sp, lineHeight = 24.sp),
)

@Composable
fun CsTheme(dark: Boolean = isSystemInDarkTheme(), content: @Composable () -> Unit) {
    val p = if (dark) DarkPalette else LightPalette
    // status and navigation bar icons: dark on the light page, light on the dark one
    val view = LocalView.current
    if (!view.isInEditMode) {
        SideEffect {
            val window = generateSequence(view.context) { (it as? ContextWrapper)?.baseContext }.filterIsInstance<Activity>().firstOrNull()?.window
            if (window != null) {
                WindowCompat.getInsetsController(window, view).apply {
                    isAppearanceLightStatusBars = !dark
                    isAppearanceLightNavigationBars = !dark
                }
            }
        }
    }
    val scheme = if (dark) {
        darkColorScheme(
            primary = p.ink, onPrimary = p.paper, secondary = p.ink, onSecondary = p.paper,
            background = p.paper, onBackground = p.ink, surface = p.surface, onSurface = p.ink,
            surfaceVariant = p.raised, onSurfaceVariant = p.muted, surfaceContainerHigh = p.surface,
            surfaceContainerHighest = p.raised, surfaceContainer = p.surface, outline = p.line, outlineVariant = p.line,
            error = p.red, onError = p.onFill,
        )
    } else {
        lightColorScheme(
            primary = p.ink, onPrimary = p.paper, secondary = p.ink, onSecondary = p.paper,
            background = p.paper, onBackground = p.ink, surface = p.surface, onSurface = p.ink,
            surfaceVariant = p.raised, onSurfaceVariant = p.muted, surfaceContainerHigh = p.surface,
            surfaceContainerHighest = p.raised, surfaceContainer = p.surface, outline = p.line, outlineVariant = p.line,
            error = p.red, onError = p.onFill,
        )
    }
    CompositionLocalProvider(LocalCs provides p) {
        MaterialTheme(
            colorScheme = scheme,
            typography = CsType,
            shapes = Shapes(
                extraSmall = RoundedCornerShape(14.dp),
                small = RoundedCornerShape(12.dp),
                medium = RoundedCornerShape(16.dp),
                large = RoundedCornerShape(24.dp),
                extraLarge = RoundedCornerShape(28.dp),
            ),
            content = content,
        )
    }
}

enum class Tone { Info, Ok, Warn, Danger }

@Composable
@ReadOnlyComposable
fun Tone.bg() = when (this) {
    Tone.Info -> Raised
    Tone.Ok -> GreenSoft
    Tone.Warn -> AmberSoft
    Tone.Danger -> RedSoft
}

@Composable
@ReadOnlyComposable
fun Tone.fg() = when (this) {
    Tone.Info -> Ink
    Tone.Ok -> Green
    Tone.Warn -> Amber
    Tone.Danger -> Red
}

fun toneOf(s: String?) = when (s) {
    "ok" -> Tone.Ok
    "warn" -> Tone.Warn
    "danger" -> Tone.Danger
    else -> Tone.Info
}

/** A card on the page: the surface colour, large soft corners, and a hairline in dark mode where shadows don't show. */
@Composable
fun Modifier.panel(shape: Shape = CardShape, colour: Color = Surface): Modifier {
    val p = LocalCs.current
    val m = this.background(colour, shape)
    return if (p.dark && colour == p.surface) m.border(1.dp, p.line, shape) else m
}

/** A tinted box with one clear message: the main way the app tells people what's going on. */
@Composable
fun Banner(text: String, tone: Tone = Tone.Info, title: String? = null, modifier: Modifier = Modifier) {
    Row(
        modifier
            .fillMaxWidth()
            .background(tone.bg(), RoundedCornerShape(18.dp))
            .animateContentSize()
            .padding(16.dp),
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        // a small dot in the tone's colour: the words carry the meaning, the dot just marks it
        Box(Modifier.padding(top = 8.dp).size(8.dp).background(tone.fg(), CircleShape))
        Column(verticalArrangement = Arrangement.spacedBy(2.dp)) {
            if (title != null) Text(title, color = tone.fg(), style = MaterialTheme.typography.titleSmall)
            Text(text, color = if (title == null) tone.fg() else Ink, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

@Composable
fun Section(title: String, modifier: Modifier = Modifier, content: @Composable () -> Unit) {
    Column(modifier.fillMaxWidth().panel().padding(20.dp), verticalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(title, color = Ink, style = MaterialTheme.typography.titleSmall)
        content()
    }
}

/** A round face with initials, for family members. The bank screens' version; new screens use components.FaceCircle. */
@Composable
fun Face(label: String, size: Int = 44, color: Color = Brand) {
    Box(Modifier.size(size.dp).background(color.copy(alpha = 0.14f), CircleShape), contentAlignment = Alignment.Center) {
        Text(label.split(" ").mapNotNull { it.firstOrNull()?.uppercase() }.take(2).joinToString(""), color = color, fontWeight = FontWeight.SemiBold, fontSize = (size / 2.6).sp)
    }
}

@Composable
fun KeyValue(k: String, v: String) {
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
        Text(k, color = Muted)
        Text(v, fontWeight = FontWeight.SemiBold)
    }
}
