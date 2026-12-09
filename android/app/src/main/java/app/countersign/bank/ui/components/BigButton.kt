package app.countersign.bank.ui.components

import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.PaddingValues
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.defaultMinSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.width
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Call
import androidx.compose.material.icons.filled.Check
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.Button
import androidx.compose.material3.ButtonDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import app.countersign.bank.R
import app.countersign.bank.ui.Brand
import app.countersign.bank.ui.ButtonHeight
import app.countersign.bank.ui.Green
import app.countersign.bank.ui.Ink
import app.countersign.bank.ui.Line
import app.countersign.bank.ui.Red
import app.countersign.bank.ui.OnBrand
import app.countersign.bank.ui.OnFill
import app.countersign.bank.ui.Raised
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.runtime.remember

enum class ButtonKind { Primary, Yes, No, Quiet }

/**
 * The app's one button: full width, at least 56 dp tall, 19 sp words, and a small spring when pressed.
 * [ButtonKind.Primary] is ink with paper words; [ButtonKind.Yes] and [ButtonKind.No] are the green and red answers;
 * [ButtonKind.Quiet] sits one step up from the page with a hairline edge.
 */
@Composable
fun BigButton(
    text: String,
    onClick: () -> Unit,
    modifier: Modifier = Modifier,
    kind: ButtonKind = ButtonKind.Primary,
    icon: ImageVector? = null,
    enabled: Boolean = true,
) {
    val interaction = remember { MutableInteractionSource() }
    val m = modifier.pressScale(interaction).fillMaxWidth().defaultMinSize(minHeight = ButtonHeight)
    val shape = RoundedCornerShape(18.dp)
    // narrower than Material's 24 dp sides, so two buttons fit side by side at 360 dp
    val padding = PaddingValues(horizontal = 16.dp, vertical = 10.dp)
    val label: @Composable () -> Unit = {
        if (icon != null) {
            Icon(icon, contentDescription = null, Modifier.size(24.dp))
            Spacer(Modifier.width(10.dp))
        }
        Text(text, style = MaterialTheme.typography.labelLarge, textAlign = TextAlign.Center)
    }
    val (fill, words) = when (kind) {
        ButtonKind.Primary -> Brand to OnBrand
        ButtonKind.Yes -> Green to OnFill
        ButtonKind.No -> Red to OnFill
        ButtonKind.Quiet -> Raised to Ink
    }
    Button(
        onClick, m, enabled = enabled, shape = shape, contentPadding = padding, interactionSource = interaction,
        border = if (kind == ButtonKind.Quiet) BorderStroke(1.dp, Line) else null,
        elevation = null,
        colors = ButtonDefaults.buttonColors(
            containerColor = fill, contentColor = words,
            disabledContainerColor = fill.copy(alpha = 0.38f), disabledContentColor = words.copy(alpha = 0.7f),
        ),
    ) { label() }
}

@PreviewLanguages
@Composable
private fun BigButtonPreview() = PreviewBox {
    Column(verticalArrangement = Arrangement.spacedBy(12.dp)) {
        BigButton(stringResource(R.string.action_call), {}, icon = Icons.Filled.Call)
        BigButton(stringResource(R.string.action_yes_its_me), {}, kind = ButtonKind.Yes, icon = Icons.Filled.Check)
        BigButton(stringResource(R.string.action_no_not_me), {}, kind = ButtonKind.No, icon = Icons.Filled.Close)
        BigButton(stringResource(R.string.action_skip), {}, kind = ButtonKind.Quiet)
    }
}
