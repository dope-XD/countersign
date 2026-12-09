package app.countersign.bank.spike

import android.os.Bundle
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.enableEdgeToEdge
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import app.countersign.bank.data.Scenario
import app.countersign.bank.ui.CsTheme
import app.countersign.bank.ui.overlay.CallCheckCard
import app.countersign.bank.ui.overlay.uiFor

/**
 * Debug builds only: the call card for one sample scenario over a dark stand-in for the dialer, to look at it
 * without a real call. `adb shell am start -n app.countersign.bank/.spike.CardPreview --es scenario LISTEN_SCAM`
 */
class CardPreview : ComponentActivity() {
    override fun onCreate(savedInstanceState: Bundle?) {
        enableEdgeToEdge()
        super.onCreate(savedInstanceState)
        val s = runCatching { Scenario.valueOf(intent.getStringExtra("scenario") ?: "") }.getOrDefault(Scenario.LISTEN_SCAM)
        setContent {
            CsTheme {
                Box(Modifier.fillMaxSize().background(Color(0xFF1F2A33)).statusBarsPadding()) {
                    CallCheckCard(uiFor(s), {}, {}, {}, {})
                }
            }
        }
    }
}
