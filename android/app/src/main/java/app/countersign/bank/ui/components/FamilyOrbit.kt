package app.countersign.bank.ui.components

import androidx.compose.animation.core.Animatable
import androidx.compose.animation.core.FastOutSlowInEasing
import androidx.compose.animation.core.LinearEasing
import androidx.compose.animation.core.RepeatMode
import androidx.compose.animation.core.animateFloat
import androidx.compose.animation.core.infiniteRepeatable
import androidx.compose.animation.core.rememberInfiniteTransition
import androidx.compose.animation.core.tween
import androidx.compose.animation.animateColorAsState
import androidx.compose.foundation.Canvas
import androidx.compose.foundation.ExperimentalFoundationApi
import androidx.compose.foundation.background
import androidx.compose.foundation.combinedClickable
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.offset
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Add
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.setValue
import androidx.compose.ui.layout.onSizeChanged
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.geometry.Offset
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.PathEffect
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.graphics.drawscope.Stroke
import androidx.compose.ui.graphics.graphicsLayer
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.semantics.role
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.IntOffset
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.min
import app.countersign.bank.R
import app.countersign.bank.data.Member
import app.countersign.bank.ui.Amber
import app.countersign.bank.ui.Green
import app.countersign.bank.ui.Ink
import app.countersign.bank.ui.Line
import app.countersign.bank.ui.Muted
import app.countersign.bank.ui.Paper
import app.countersign.bank.ui.lively
import kotlinx.coroutines.delay
import kotlin.math.cos
import kotlin.math.roundToInt
import kotlin.math.sin

/** More than this many around the ring and they'd crowd: Home falls back to rows of faces. */
const val ORBIT_MAX = 8

/**
 * The family circle: you in the middle, the people who'd confirm a call for you on a ring around you, and
 * "+ Add family" as the last place on it. They swing into place when Home opens. While Countersign is listening, a
 * soft wave goes out from you to them: green when everything is allowed, amber while something still needs an OK.
 * Someone online has a faint green halo.
 *
 * [onYouLongPress] is the debug builds' "next scenario".
 */
@OptIn(ExperimentalFoundationApi::class)
@Composable
fun FamilyOrbit(
    members: List<Member>,
    colours: Map<String, Color>,
    protected: Boolean,
    onMember: (String) -> Unit,
    onAdd: () -> Unit,
    modifier: Modifier = Modifier,
    onYouLongPress: (() -> Unit)? = null,
) {
    val face = 64.dp
    val nodeWidth = 96.dp
    val you = 88.dp
    BoxWithConstraints(modifier.fillMaxWidth(), contentAlignment = Alignment.TopCenter) {
        val side = min(maxWidth, 360.dp)
        val radius = side / 2 - 52.dp
        val density = LocalDensity.current
        val rPx = with(density) { radius.toPx() }
        val count = members.size + 1
        val wave = if (protected) Green else Amber
        val waveColour by animateColorAsState(wave, tween(600), label = "wave")
        val line = Line

        // the ring draws itself once, then the wave keeps going
        val ring = remember { Animatable(0f) }
        LaunchedEffect(Unit) { ring.animateTo(1f, tween(900, easing = FastOutSlowInEasing)) }
        val pulse = rememberInfiniteTransition(label = "pulse")
        val w = pulse.animateFloat(0f, 1f, infiniteRepeatable(tween(3200, easing = LinearEasing)), label = "w")
        val halo = pulse.animateFloat(0.25f, 0.7f, infiniteRepeatable(tween(1400, easing = FastOutSlowInEasing), RepeatMode.Reverse), label = "halo")
        val arrive = remember(count) { List(count) { Animatable(0f) } }
        arrive.forEachIndexed { i, a ->
            LaunchedEffect(a) {
                delay(180L + i * 70L)
                a.animateTo(1f, lively())
            }
        }

        fun angle(i: Int) = Math.toRadians(-90.0 + i * 360.0 / count)

        val bottomNode = (0 until count).any { sin(angle(it)) > 0.5 }
        // a name above the top face needs room over the ring
        val topName = (0 until count).any { sin(angle(it)) < -0.5 }
        Box(Modifier.padding(top = if (topName) 36.dp else 0.dp).width(side).height(if (bottomNode) side + 24.dp else side - 28.dp)) {
            Canvas(Modifier.size(side)) {
                val c = center
                val youR = with(density) { (you / 2).toPx() }
                // two waves, half a beat apart, fading as they reach the ring
                listOf(w.value, (w.value + 0.5f) % 1f).forEach { t ->
                    val r = youR + (rPx - youR) * t
                    drawCircle(waveColour.copy(alpha = 0.18f * (1f - t) * t.coerceAtMost(0.2f) * 5f), r, c, style = Stroke(with(density) { 1.5.dp.toPx() }))
                }
                drawArc(line, -90f, 360f * ring.value, false, Offset(c.x - rPx, c.y - rPx), androidx.compose.ui.geometry.Size(2 * rPx, 2 * rPx), style = Stroke(with(density) { 1.5.dp.toPx() }, cap = StrokeCap.Round))
                // a thin line from you to each of them
                arrive.forEachIndexed { i, a ->
                    val k = a.value.coerceIn(0f, 1f)
                    if (k <= 0f) return@forEachIndexed
                    val ang = angle(i)
                    val from = Offset(c.x + (youR + 6f) * cos(ang).toFloat(), c.y + (youR + 6f) * sin(ang).toFloat())
                    val end = rPx * k - with(density) { (face / 2 + 6.dp).toPx() }
                    if (end <= youR + 6f) return@forEachIndexed
                    val to = Offset(c.x + end * cos(ang).toFloat(), c.y + end * sin(ang).toFloat())
                    drawLine(line, from, to, with(density) { 1.5.dp.toPx() }, cap = StrokeCap.Round,
                        pathEffect = if (i == count - 1) PathEffect.dashPathEffect(floatArrayOf(8f, 10f)) else null)
                }
            }

            // you, in the middle
            val youLabel = stringResource(R.string.circle_you)
            val youPress = remember { MutableInteractionSource() }
            Box(
                Modifier
                    .offset { with(density) { IntOffset(((side - you) / 2).roundToPx(), ((side - you) / 2).roundToPx()) } }
                    .size(you)
                    .pressScale(youPress, 0.94f)
                    .background(Ink, CircleShape)
                    .combinedClickable(youPress, null, enabled = onYouLongPress != null, onClick = {}, onLongClick = onYouLongPress)
                    .clearAndSetSemantics { contentDescription = youLabel },
                contentAlignment = Alignment.Center,
            ) {
                Text(youLabel, color = Paper, style = MaterialTheme.typography.titleMedium, maxLines = 1)
            }

            // them, around the ring, and "+ Add family" last
            arrive.forEachIndexed { i, a ->
                val member = members.getOrNull(i)
                val interaction = remember { MutableInteractionSource() }
                val label = member?.label ?: stringResource(R.string.home_add_family)
                // names sit outside the ring: above the face in its top part, below it everywhere else
                val above = sin(angle(i)) < -0.5
                var height by remember { mutableIntStateOf(0) }
                val nameText: @Composable () -> Unit = {
                    Text(
                        label, color = if (member != null) Ink else Muted, style = MaterialTheme.typography.bodyMedium,
                        textAlign = TextAlign.Center, maxLines = 1, overflow = TextOverflow.Ellipsis,
                        modifier = if (member != null) Modifier.clearAndSetSemantics { } else Modifier,
                    )
                }
                Column(
                    Modifier
                        .onSizeChanged { height = it.height }
                        .offset {
                            val k = a.value
                            val ang = angle(i) - 0.35 * (1f - k)
                            val faceBox = (face + 12.dp).toPx()
                            val x = side.toPx() / 2 + rPx * k * cos(ang).toFloat() - nodeWidth.toPx() / 2
                            val y = side.toPx() / 2 + rPx * k * sin(ang).toFloat() - if (above) height - faceBox / 2 else faceBox / 2
                            IntOffset(x.roundToInt(), y.roundToInt())
                        }
                        .width(nodeWidth)
                        .graphicsLayer {
                            val k = a.value.coerceIn(0f, 1f)
                            alpha = k
                            scaleX = 0.6f + 0.4f * a.value
                            scaleY = 0.6f + 0.4f * a.value
                        }
                        .pressScale(interaction, 0.92f)
                        .combinedClickable(interaction, null, onClick = { if (member != null) onMember(member.id) else onAdd() })
                        .semantics(mergeDescendants = true) { role = Role.Button },
                    horizontalAlignment = Alignment.CenterHorizontally,
                    verticalArrangement = Arrangement.spacedBy(6.dp),
                ) {
                    if (above) nameText()
                    if (member != null) {
                        Box(Modifier.size(face + 12.dp), contentAlignment = Alignment.Center) {
                            if (member.online) {
                                val g = Green
                                Canvas(Modifier.size(face + 12.dp)) {
                                    drawCircle(g.copy(alpha = 0.35f * halo.value), size.minDimension / 2, style = Stroke(2.dp.toPx()))
                                }
                            }
                            FaceCircle(member.label, key = member.id, size = face, online = member.online, colour = colours[member.id] ?: faceColour(member.id))
                        }
                    } else {
                        Box(Modifier.size(face + 12.dp), contentAlignment = Alignment.Center) {
                            val ink = Ink
                            Canvas(Modifier.size(face)) {
                                drawCircle(ink.copy(alpha = 0.5f), size.minDimension / 2 - 1.dp.toPx(), style = Stroke(1.5.dp.toPx(), pathEffect = PathEffect.dashPathEffect(floatArrayOf(10f, 9f))))
                            }
                            Icon(Icons.Filled.Add, contentDescription = null, tint = Ink, modifier = Modifier.size(28.dp))
                        }
                    }
                    if (!above) nameText()
                }
            }
        }
    }
}
