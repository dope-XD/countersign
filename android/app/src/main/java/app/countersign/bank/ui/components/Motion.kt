package app.countersign.bank.ui.components

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.tween
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.remember
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.unit.dp
import kotlinx.coroutines.delay

/**
 * Rises into place the first time it shows: a short fade and a 16 dp lift, [index] × 55 ms after the screen opens,
 * so a page settles in from the top down instead of popping in all at once.
 */
@Composable
fun Modifier.rise(index: Int = 0): Modifier {
    val t = remember { Animatable(0f) }
    LaunchedEffect(Unit) {
        delay(index * 55L)
        t.animateTo(1f, tween(420, easing = FastOutSlowInEasing))
    }
    val lift = with(LocalDensity.current) { 16.dp.toPx() }
    return this.graphicsLayer {
        alpha = t.value
        translationY = lift * (1f - t.value)
    }
}
