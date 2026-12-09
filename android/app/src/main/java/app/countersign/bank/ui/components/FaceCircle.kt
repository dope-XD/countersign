package app.countersign.bank.ui.components

import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.clearAndSetSemantics
import androidx.compose.ui.semantics.contentDescription
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.style.TextOverflow
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import app.countersign.bank.R
import app.countersign.bank.data.Member
import app.countersign.bank.ui.Green
import app.countersign.bank.ui.Grey
import app.countersign.bank.ui.Ink
import app.countersign.bank.ui.LocalCs
import app.countersign.bank.ui.Paper
import androidx.compose.ui.graphics.lerp

// Initials in the colour on a soft tint of it: at least 5:1 for each. No greens or reds, so a face never looks like a verdict.
private val FaceColours = listOf(
    Color(0xFF3D5F8F), // denim
    Color(0xFF6F4E8A), // plum
    Color(0xFF8A4A63), // mulberry
    Color(0xFF75602F), // bronze
    Color(0xFF2E6A70), // deep teal
    Color(0xFF4D5896), // slate indigo
)

/**
 * A colour from a stable id (member id, or the name), for a face shown without the rest of the family.
 * With 6 colours two people will often share one, so where the family list is at hand use [familyColours].
 */
fun faceColour(key: String): Color = FaceColours[Math.floorMod(key.hashCode(), FaceColours.size)]

/**
 * A different colour for each member, so a family of up to 6 never repeats one. Each keeps its own [faceColour]
 * unless someone who joined earlier already has it; then it takes the next free one. So removing someone only
 * moves the few who had clashed with them, and most faces match the ones shown without the family.
 */
fun familyColours(family: List<Member>): Map<String, Color> {
    val taken = mutableSetOf<Int>()
    return family.sortedWith(compareBy({ it.since }, { it.id })).associate { m ->
        var i = Math.floorMod(m.id.hashCode(), FaceColours.size)
        if (taken.size < FaceColours.size) while (i in taken) i = (i + 1) % FaceColours.size
        taken += i
        m.id to FaceColours[i]
    }
}

/** "Rahul Sharma" → "RS", "Mummy" → "M", "राहुल" → "र". */
fun initials(name: String): String =
    name.trim().split(Regex("\\s+")).filter { it.isNotEmpty() }.take(2)
        .joinToString("") { word -> String(Character.toChars(word.codePointAt(0))).uppercase() }

/**
 * A round face with initials on a soft per-person colour.
 * [online] adds a dot (green when online, grey when not); leave it null to show no dot.
 */
@Composable
fun FaceCircle(name: String, modifier: Modifier = Modifier, key: String = name, size: Dp = 64.dp, online: Boolean? = null, colour: Color = faceColour(key)) {
    val status = when (online) {
        true -> stringResource(R.string.face_online)
        false -> stringResource(R.string.face_offline)
        null -> null
    }
    Box(modifier.size(size).clearAndSetSemantics { contentDescription = listOfNotNull(name, status).joinToString(", ") }) {
        // on the dark page the same hue, lifted, so the initials stay readable
        val tint = if (LocalCs.current.dark) lerp(colour, Color.White, 0.55f) else colour
        Box(Modifier.size(size).background(tint.copy(alpha = if (LocalCs.current.dark) 0.18f else 0.13f), CircleShape), contentAlignment = Alignment.Center) {
            // sized to the circle, not the font setting, so large fonts don't spill out of it
            val letters = with(LocalDensity.current) { (size * 0.4f).toSp() }
            Text(initials(name), color = tint, fontWeight = FontWeight.SemiBold, fontSize = letters)
        }
        if (online != null) {
            Box(
                Modifier
                    .align(Alignment.BottomEnd)
                    .size(size * 0.28f)
                    .border(3.dp, Paper, CircleShape)
                    .background(if (online) Green else Grey, CircleShape),
            )
        }
    }
}

/** A family member as Home shows them: the face with its online dot, and what I call them underneath. */
@Composable
fun MemberFace(member: Member, modifier: Modifier = Modifier, size: Dp = 72.dp, colour: Color = faceColour(member.id)) {
    Column(modifier.width(size + 24.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(6.dp)) {
        FaceCircle(member.label, key = member.id, size = size, online = member.online, colour = colour)
        Text(
            member.label,
            color = Ink,
            style = MaterialTheme.typography.bodyMedium,
            textAlign = TextAlign.Center,
            maxLines = 2,
            overflow = TextOverflow.Ellipsis,
            modifier = Modifier.clearAndSetSemantics { },
        )
    }
}

@PreviewLanguages
@Composable
private fun FaceCirclePreview() = PreviewBox {
    Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
        MemberFace(Member("c_rahul", "Rahul", "Rahul Sharma", "", 0, online = true, newLink = false))
        MemberFace(Member("c_mom", "Mummy", "Sunita Sharma", "", 0, online = false, newLink = false))
        MemberFace(Member("c_priya", "प्रिया", "Priya", "", 0, online = true, newLink = false))
    }
}
