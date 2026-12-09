package app.countersign.bank.ui.components

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.animation.core.spring
import androidx.compose.ui.graphics.Path
import androidx.compose.ui.graphics.drawscope.withTransform
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.interaction.collectIsPressedAsState
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.size
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import app.countersign.bank.R
import app.countersign.bank.ui.Green
import app.countersign.bank.ui.Ink
import app.countersign.bank.ui.Paper
import kotlin.math.cos
import kotlin.math.sin

/**
 * Countersign's mark: a wax seal (the old sign that a document is genuine), with a C for Countersign whose gap is
 * closed by a dot, the family member who confirms. It's the app icon too, drawn flat here. [drawIn] stamps it once
 * when it first shows: the seal presses down, then the C draws itself and the dot lands.
 * [accent] is the wax, [cutout] the mark pressed into it; [ink] is unused and kept for older callers.
 */
@Suppress("UNUSED_PARAMETER")
@Composable
fun CircleMark(modifier: Modifier = Modifier, size: Dp = 28.dp, ink: Color = Ink, cutout: Color = Paper, accent: Color = Green, drawIn: Boolean = false) {
    val press = remember { Animatable(if (drawIn) 0f else 1f) }
    val pen = remember { Animatable(if (drawIn) 0f else 1f) }
    LaunchedEffect(Unit) {
        if (drawIn) {
            press.animateTo(1f, spring(dampingRatio = 0.55f, stiffness = 380f))
            pen.animateTo(1f, tween(650, easing = FastOutSlowInEasing))
        }
    }
    val wax = remember { sealPath() }
    Canvas(modifier.size(size).clearAndSetSemantics { }) {
        val p = press.value
        // the stamp comes down larger, then settles; the seal (about 66 across on the icon's 108 grid) fills the canvas
        val f = this.size.minDimension / 66f * (1.35f - 0.35f * p)
        val c = center
        withTransform({ translate(c.x, c.y); scale(f, f, Offset.Zero); translate(-54f, -54f) }) {
            drawPath(wax, accent.copy(alpha = p.coerceIn(0f, 1f)))
            drawCircle(cutout.copy(alpha = 0.22f * p.coerceIn(0f, 1f)), 22f, Offset(54f, 54f), style = Stroke(1.6f))
            val t = pen.value
            if (t > 0f) {
                drawArc(cutout, 40f, 280f * t, false, Offset(54f - 12.5f, 54f - 12.5f), androidx.compose.ui.geometry.Size(25f, 25f), style = Stroke(5.5f, cap = StrokeCap.Round))
                val d = ((t - 0.7f) / 0.3f).coerceIn(0f, 1f)
                if (d > 0f) drawCircle(cutout, 3.6f * d, Offset(54f + 12.5f + 1f, 54f))
            }
        }
    }
}

/** The seal's wavy edge, on the icon's 108 grid (the same curve as res/drawable/ic_launcher_foreground.xml). */
private fun sealPath(): Path = Path().apply {
    for (i in 0 until 360 step 3) {
        val a = Math.toRadians(i.toDouble())
        val r = 30.5 + 1.5 * sin(7 * a + 0.6) + 1.0 * sin(11 * a + 2.1) + 0.6 * sin(17 * a)
        val x = (54 + r * cos(a)).toFloat()
        val y = (54 + r * sin(a)).toFloat()
        if (i == 0) moveTo(x, y) else lineTo(x, y)
    }
    close()
}

/** The mark and the name side by side: the top of Home and of the call card. */
@Composable
fun Wordmark(modifier: Modifier = Modifier, markSize: Dp = 32.dp, cutout: Color = Paper) {
    Row(modifier, verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
        CircleMark(size = markSize, cutout = cutout)
        Text(stringResource(R.string.brand_name), color = Ink, style = MaterialTheme.typography.titleSmall)
    }
}

/** Shrinks a little while pressed and springs back: how every button and tile in the app answers a touch. */
@Composable
fun Modifier.pressScale(interaction: MutableInteractionSource, pressed: Float = 0.97f): Modifier {
    val down by interaction.collectIsPressedAsState()
    val scale by animateFloatAsState(if (down) pressed else 1f, app.countersign.bank.ui.lively(), label = "press")
    return this.graphicsLayer { scaleX = scale; scaleY = scale }
}
