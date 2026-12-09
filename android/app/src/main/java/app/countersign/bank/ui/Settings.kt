package app.countersign.bank.ui

import app.countersign.bank.Lab
import androidx.compose.animation.animateContentSize
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.material.icons.filled.Search
import androidx.compose.material3.OutlinedTextField
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.mutableIntStateOf
import androidx.compose.runtime.remember
import androidx.activity.ComponentActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.selection.selectable
import androidx.compose.foundation.selection.selectableGroup
import androidx.compose.foundation.selection.toggleable
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.CheckCircle
import androidx.compose.material3.AlertDialog
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.RadioButton
import androidx.compose.material3.RadioButtonDefaults
import androidx.compose.material3.Switch
import androidx.compose.material3.SwitchDefaults
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.Role
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import app.countersign.bank.R
import app.countersign.bank.data.CheckChannel
import app.countersign.bank.data.FakeRepository
import app.countersign.bank.data.Lang
import app.countersign.bank.data.Me
import androidx.compose.material3.LinearProgressIndicator
import app.countersign.bank.data.ModelStatus
import app.countersign.bank.data.ModelState
import app.countersign.bank.data.Permission
import app.countersign.bank.data.Permissions
import app.countersign.bank.data.Repository
import app.countersign.bank.data.Scenario
import app.countersign.bank.ui.components.BigButton
import app.countersign.bank.ui.components.ButtonKind
import app.countersign.bank.ui.components.LanguageSwitch
import app.countersign.bank.ui.components.SubScreen
import kotlinx.coroutines.MainScope
import kotlinx.coroutines.launch

// Saving a setting outlives the screen: picking a language recreates the activity straight away.
private val saving = MainScope()

/** Settings: language, how family checks reach me, sharing call status, permissions, sign out. */
@Composable
fun SettingsScreen(repo: Repository, onBack: () -> Unit) {
    val home by repo.home.collectAsState()
    val permissions by repo.permissions.collectAsState()
    val model by repo.modelState.collectAsState()
    val autoAlert by repo.autoAlert.collectAsState()
    val autoAlertWarn by repo.autoAlertWarn.collectAsState()
    val context = LocalContext.current
    val me = home?.me ?: return
    SettingsContent(
        me = me,
        permissions = permissions,
        model = model,
        onListen = { on -> saving.launch { runCatching { repo.setListening(listenCalls = on) } } },
        onSms = { on -> saving.launch { runCatching { repo.setListening(smsFallback = on) } } },
        autoAlert = autoAlert,
        onAutoAlert = repo::setAutoAlert,
        autoAlertWarn = autoAlertWarn,
        onAutoAlertWarn = repo::setAutoAlertWarn,
        onDownload = { saving.launch { runCatching { repo.downloadModels() } } },
        onLang = { lang -> saving.launch { runCatching { repo.setPrefs(lang = lang) } } },
        onChannel = { c -> saving.launch { runCatching { repo.setPrefs(channel = c) } } },
        onShare = { on -> saving.launch { runCatching { repo.setPrefs(shareCallStatus = on) } } },
        onAllow = { p -> (context as? ComponentActivity)?.let { repo.request(p, it) } },
        onSignOut = { repo.signOut() },
        onBack = onBack,
    )
}

@Composable
internal fun SettingsContent(
    me: Me,
    permissions: Permissions,
    model: ModelState = ModelState(ModelStatus.READY, 1f, 0),
    onListen: (Boolean) -> Unit = {},
    onSms: (Boolean) -> Unit = {},
    autoAlert: Boolean = true,
    onAutoAlert: (Boolean) -> Unit = {},
    autoAlertWarn: Boolean = false,
    onAutoAlertWarn: (Boolean) -> Unit = {},
    onDownload: () -> Unit = {},
    onLang: (Lang) -> Unit,
    onChannel: (CheckChannel) -> Unit,
    onShare: (Boolean) -> Unit,
    onAllow: (Permission) -> Unit,
    onSignOut: () -> Unit,
    onBack: () -> Unit,
) = SubScreen(stringResource(R.string.settings), onBack) {
    var confirmSignOut by rememberSaveable { mutableStateOf(false) }

    Group(stringResource(R.string.language_setting)) {
        LanguageSwitch(onPicked = onLang)
    }

    Group(stringResource(R.string.settings_channel)) {
        Column(Modifier.selectableGroup()) {
            Choice(stringResource(R.string.settings_channel_ring), me.channel == CheckChannel.RING) { onChannel(CheckChannel.RING) }
            Choice(stringResource(R.string.settings_channel_notify), me.channel == CheckChannel.NOTIFY) { onChannel(CheckChannel.NOTIFY) }
        }
    }

    Group(stringResource(R.string.settings_share)) {
        Row(
            Modifier.fillMaxWidth().heightIn(min = 56.dp)
                .toggleable(me.shareCallStatus, role = Role.Switch, onValueChange = onShare),
            verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(16.dp),
        ) {
            Text(stringResource(R.string.settings_share_why), Modifier.weight(1f), color = Ink, style = MaterialTheme.typography.bodyMedium)
            // the row is the toggle, so the switch itself takes no clicks
            Switch(me.shareCallStatus, null, colors = SwitchDefaults.colors(checkedTrackColor = Green))
        }
    }

    // the call listener (#47): on/off, texting family, and the one model pack it runs on
    Group(stringResource(R.string.settings_listen)) {
        Toggle(stringResource(R.string.settings_listen_why), me.listenCalls, onListen)
        Toggle(stringResource(R.string.settings_auto_alert_why), autoAlert, onAutoAlert)
        if (autoAlert) Toggle(stringResource(R.string.settings_auto_alert_warn_why), autoAlertWarn, onAutoAlertWarn)
        Toggle(stringResource(R.string.settings_sms_why), me.smsFallback, onSms)
        ModelRow(model, onDownload)
    }

    LabGroup()

    Group(stringResource(R.string.settings_permissions)) {
        val missing = permissions.missing
        if (missing.isEmpty()) {
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                Icon(Icons.Filled.CheckCircle, contentDescription = null, tint = Green, modifier = Modifier.size(28.dp))
                Text(stringResource(R.string.settings_all_allowed), color = Green, style = MaterialTheme.typography.bodyLarge)
            }
        } else {
            missing.forEach { p ->
                Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(stringResource(p.title()), Modifier.weight(1f), color = Ink, style = MaterialTheme.typography.bodyLarge)
                    TextButton({ onAllow(p) }, Modifier.heightIn(min = 48.dp)) {
                        Text(stringResource(R.string.action_allow), color = Brand, style = MaterialTheme.typography.labelLarge)
                    }
                }
            }
        }
    }

    BigButton(stringResource(R.string.settings_sign_out), { confirmSignOut = true }, kind = ButtonKind.Quiet)

    if (confirmSignOut) {
        AlertDialog(
            onDismissRequest = { confirmSignOut = false },
            title = { Text(stringResource(R.string.settings_sign_out_title), style = MaterialTheme.typography.headlineSmall) },
            text = { Text(stringResource(R.string.settings_sign_out_line), style = MaterialTheme.typography.bodyLarge) },
            confirmButton = {
                TextButton({ confirmSignOut = false; onSignOut() }, Modifier.heightIn(min = 48.dp)) {
                    Text(stringResource(R.string.settings_sign_out), color = Red, style = MaterialTheme.typography.labelLarge)
                }
            },
            dismissButton = {
                TextButton({ confirmSignOut = false }, Modifier.heightIn(min = 48.dp)) { Text(stringResource(R.string.action_cancel), style = MaterialTheme.typography.labelLarge) }
            },
        )
    }
}

/**
 * The laptop check (app.countersign.bank.Lab): pair by scanning the code the laptop shows, or by typing its link;
 * then it says whether the laptop answers and what it runs. Unpair stops sending calls to it.
 */
@Composable
private fun LabGroup() {
    val context = LocalContext.current
    var paired by remember { mutableStateOf(Lab.paired) }
    var health by remember { mutableStateOf<org.json.JSONObject?>(null) }
    var checking by remember { mutableStateOf(false) }
    var attempt by remember { mutableIntStateOf(0) }
    var typing by rememberSaveable { mutableStateOf(false) }
    var link by rememberSaveable { mutableStateOf("") }
    var bad by remember { mutableStateOf(false) }
    LaunchedEffect(paired, attempt) {
        health = null
        if (paired) {
            checking = true
            health = Lab.health()
            checking = false
        }
    }
    fun take(text: String) {
        val p = Lab.parse(text)
        bad = p == null
        if (p != null) {
            Lab.pair(p)
            typing = false
            paired = true
        }
    }
    Group(stringResource(R.string.lab_title)) {
        Text(stringResource(R.string.lab_why), color = Muted, style = MaterialTheme.typography.bodyMedium)
        if (paired) {
            val h = health
            val (dot, words) = when {
                checking -> Grey to stringResource(R.string.lab_checking)
                h != null -> Green to stringResource(
                    R.string.lab_connected,
                    h.optString("model").substringBefore("+").replace("df-arena-1b-v1", "DF-Arena 1B"),
                    if (h.optString("device") == "cuda") "GPU" else "CPU",
                )
                else -> Amber to stringResource(R.string.lab_unreachable)
            }
            Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(10.dp), modifier = Modifier.animateContentSize()) {
                Box(Modifier.padding(top = 9.dp).size(10.dp).background(dot, CircleShape))
                Text(words, color = Ink, style = MaterialTheme.typography.bodyMedium)
            }
            Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
                BigButton(stringResource(R.string.lab_check_again), { attempt++ }, Modifier.weight(1f), kind = ButtonKind.Quiet, enabled = !checking)
                BigButton(stringResource(R.string.lab_unpair), { Lab.unpair(); paired = false }, Modifier.weight(1f), kind = ButtonKind.Quiet)
            }
        } else {
            BigButton(stringResource(R.string.lab_scan), {
                val options = com.google.mlkit.vision.codescanner.GmsBarcodeScannerOptions.Builder()
                    .setBarcodeFormats(com.google.mlkit.vision.barcode.common.Barcode.FORMAT_QR_CODE).build()
                com.google.mlkit.vision.codescanner.GmsBarcodeScanning.getClient(context, options).startScan()
                    .addOnSuccessListener { b -> take(b.rawValue.orEmpty()) }
            }, icon = Icons.Filled.Search)
            if (typing) {
                OutlinedTextField(
                    link, { link = it; bad = false },
                    Modifier.fillMaxWidth(),
                    colors = fieldColors(),
                    shape = FieldShape,
                    placeholder = { Text("countersign-lab://…") },
                    singleLine = true,
                    textStyle = MaterialTheme.typography.bodyLarge,
                )
                BigButton(stringResource(R.string.action_save), { take(link) }, kind = ButtonKind.Quiet, enabled = link.isNotBlank())
            } else {
                TextButton({ typing = true }, Modifier.align(Alignment.CenterHorizontally).heightIn(min = 48.dp)) {
                    Text(stringResource(R.string.lab_type), color = Ink, style = MaterialTheme.typography.bodyLarge)
                }
            }
            if (bad) Text(stringResource(R.string.lab_bad_code), color = Red, style = MaterialTheme.typography.bodyMedium)
        }
    }
}

/** A whole-row switch: the row is the toggle, so the switch itself takes no clicks. */
@Composable
private fun Toggle(text: String, on: Boolean, onChange: (Boolean) -> Unit) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 56.dp).toggleable(on, role = Role.Switch, onValueChange = onChange),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(16.dp),
    ) {
        Text(text, Modifier.weight(1f), color = Ink, style = MaterialTheme.typography.bodyMedium)
        Switch(on, null, colors = SwitchDefaults.colors(checkedTrackColor = Green))
    }
}

/** The scam check's model pack: ready ✓, downloading with progress, or a Download button (one time, about 180 MB). */
@Composable
internal fun ModelRow(model: ModelState, onDownload: () -> Unit) {
    when (model.status) {
        ModelStatus.READY, ModelStatus.NOT_NEEDED -> Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            Icon(Icons.Filled.CheckCircle, contentDescription = null, tint = Green, modifier = Modifier.size(28.dp))
            Text(stringResource(R.string.models_ready), color = Green, style = MaterialTheme.typography.bodyLarge)
        }
        ModelStatus.DOWNLOADING -> Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(stringResource(R.string.models_downloading, (model.progress * 100).toInt()), color = Ink, style = MaterialTheme.typography.bodyLarge)
            LinearProgressIndicator({ model.progress }, Modifier.fillMaxWidth().height(8.dp), color = Brand)
        }
        ModelStatus.MISSING, ModelStatus.FAILED -> Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Text(stringResource(R.string.models_why), color = Ink, style = MaterialTheme.typography.bodyMedium)
            if (model.status == ModelStatus.FAILED) Text(stringResource(R.string.models_failed), color = Red, style = MaterialTheme.typography.bodyMedium)
            BigButton(stringResource(R.string.models_download, model.sizeMb.takeIf { it > 0 } ?: 380), onDownload)
        }
    }
}

/** A white card with a heading: one setting. */
@Composable
private fun Group(title: String, content: @Composable ColumnScope.() -> Unit) {
    Column(
        Modifier.fillMaxWidth().panel(RoundedCornerShape(24.dp)).padding(18.dp),
        verticalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        Text(title, Modifier.semantics { heading() }, color = Ink, style = MaterialTheme.typography.titleMedium)
        content()
    }
}

/** One of a set of choices: a radio button and its words, the whole row tappable. */
@Composable
private fun Choice(text: String, selected: Boolean, onClick: () -> Unit) {
    Row(
        Modifier.fillMaxWidth().heightIn(min = 56.dp).selectable(selected, role = Role.RadioButton, onClick = onClick),
        verticalAlignment = Alignment.CenterVertically,
        horizontalArrangement = Arrangement.spacedBy(12.dp),
    ) {
        RadioButton(selected, null, colors = RadioButtonDefaults.colors(selectedColor = Brand))
        Text(text, color = Ink, style = MaterialTheme.typography.bodyLarge)
    }
}

/* ---- previews ---- */

private fun me() = FakeRepository(Scenario.IDLE).home.value!!.me

@Preview(name = "English", locale = "en", widthDp = 360, heightDp = 1100)
@Preview(name = "Hindi", locale = "hi", widthDp = 360, heightDp = 1100)
@Preview(name = "English, large font", locale = "en", widthDp = 360, heightDp = 1400, fontScale = 1.5f)
@Composable
private fun SettingsPreview() = CsTheme {
    SettingsContent(
        me(), Permissions(Permission.entries.toSet() - Permission.OVERLAY - Permission.BATTERY),
        model = ModelState(ModelStatus.MISSING, 0f, 180),
        onLang = {}, onChannel = {}, onShare = {}, onAllow = {}, onSignOut = {}, onBack = {},
    )
}
