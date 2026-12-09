package app.countersign.bank.ui.components

import android.graphics.Bitmap
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material3.Icon
import androidx.compose.material3.IconButton
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.remember
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.asImageBitmap
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.dp
import app.countersign.bank.R
import app.countersign.bank.ui.Ink
import app.countersign.bank.ui.Paper
import app.countersign.bank.ui.Raised
import androidx.compose.foundation.interaction.MutableInteractionSource
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.ui.graphics.graphicsLayer
import com.google.zxing.BarcodeFormat
import com.google.zxing.EncodeHintType
import com.google.zxing.qrcode.QRCodeWriter

/**
 * A screen one step down from Home: a round back button, a large title under it, then [content], scrolling at large
 * font sizes. The title shrinks a little as the page scrolls under it.
 */
@Composable
fun SubScreen(title: String?, onBack: () -> Unit, content: @Composable ColumnScope.() -> Unit) {
    val scroll = rememberScrollState()
    Column(Modifier.fillMaxSize().background(Paper).safeDrawingPadding()) {
        val back = remember { MutableInteractionSource() }
        Row(Modifier.padding(start = 12.dp, top = 8.dp, end = 20.dp), verticalAlignment = Alignment.CenterVertically) {
            IconButton(
                onBack,
                Modifier.pressScale(back, 0.9f).size(48.dp).background(Raised, CircleShape),
                interactionSource = back,
            ) {
                Icon(Icons.AutoMirrored.Filled.ArrowBack, contentDescription = stringResource(R.string.action_back), tint = Ink, modifier = Modifier.size(24.dp))
            }
        }
        // a large title that settles into the page as it scrolls
        val lift = (scroll.value / 240f).coerceIn(0f, 1f)
        if (title != null) Text(
            title,
            Modifier
                .padding(start = 24.dp, end = 24.dp, top = 14.dp, bottom = 4.dp)
                .graphicsLayer { alpha = 1f - 0.35f * lift; translationY = -8f * lift }
                .semantics { heading() },
            color = Ink,
            style = MaterialTheme.typography.headlineLarge,
        )
        Column(
            Modifier.verticalScroll(scroll).padding(horizontal = 20.dp, vertical = 16.dp),
            verticalArrangement = Arrangement.spacedBy(16.dp),
            content = content,
        )
    }
}

/** A QR code for [text], black on white, [size] square. [description] is what TalkBack reads. */
@Composable
fun QrCode(text: String, description: String, size: Dp = 240.dp) {
    val bitmap = remember(text) {
        val m = QRCodeWriter().encode(text, BarcodeFormat.QR_CODE, 512, 512, mapOf(EncodeHintType.MARGIN to 1))
        val pixels = IntArray(m.width * m.height) { i -> if (m[i % m.width, i / m.width]) android.graphics.Color.BLACK else android.graphics.Color.WHITE }
        Bitmap.createBitmap(pixels, m.width, m.height, Bitmap.Config.RGB_565).asImageBitmap()
    }
    Image(bitmap, description, Modifier.size(size))
}
