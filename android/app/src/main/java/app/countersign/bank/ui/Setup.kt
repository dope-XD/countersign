package app.countersign.bank.ui

import androidx.activity.ComponentActivity
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.ColumnScope
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.safeDrawingPadding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardActions
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.AccountBox
import androidx.compose.material.icons.filled.Call
import androidx.compose.material.icons.filled.Email
import androidx.compose.material.icons.filled.Face
import androidx.compose.material.icons.filled.Info
import androidx.compose.material.icons.filled.Lock
import androidx.compose.material.icons.filled.Notifications
import androidx.compose.material.icons.filled.Person
import androidx.compose.material.icons.filled.Phone
import androidx.compose.material.icons.filled.Settings
import androidx.compose.material3.Card
import androidx.compose.material3.CardDefaults
import androidx.compose.material3.Icon
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.OutlinedTextField
import androidx.compose.material3.Text
import androidx.compose.material3.TextButton
import androidx.compose.runtime.Composable
import androidx.compose.runtime.LaunchedEffect
import androidx.compose.runtime.collectAsState
import androidx.compose.runtime.getValue
import androidx.compose.runtime.mutableStateOf
import androidx.compose.runtime.remember
import androidx.compose.runtime.rememberCoroutineScope
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.runtime.setValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.vector.ImageVector
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.res.stringResource
import androidx.compose.ui.semantics.heading
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.input.ImeAction
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.tooling.preview.Preview
import androidx.compose.ui.unit.dp
import app.countersign.bank.R
import app.countersign.bank.data.FakeRepository
import app.countersign.bank.data.Permission
import app.countersign.bank.data.Repository
import app.countersign.bank.data.Scenario
import app.countersign.bank.ui.components.BigButton
import app.countersign.bank.ui.components.LanguageSwitch
import app.countersign.bank.ui.components.CircleMark
import app.countersign.bank.ui.components.rise
import androidx.compose.animation.AnimatedContent
import androidx.compose.animation.fadeIn
import androidx.compose.animation.fadeOut
import androidx.compose.animation.slideInHorizontally
import androidx.compose.animation.slideOutHorizontally
import androidx.compose.animation.togetherWith
import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.layout.height
import kotlinx.coroutines.launch

/**
 * First run: language → about you → one permission card at a time → [onDone].
 *
 * Each step is worked out from what's already saved (language picked, signed in, permissions granted), not from a
 * counter, so it picks up in the right place after the language switch recreates the activity, or after a restart.
 */
@Composable
fun SetupFlow(repo: Repository, onDone: () -> Unit) {
    val context = LocalContext.current
    val signedIn by repo.signedIn.collectAsState()
    val permissions by repo.permissions.collectAsState()
    // plain remember, not saveable: after the language switch recreates the activity, this re-reads the saved choice
    var languagePicked by remember { mutableStateOf(Language.chosen(context)) }
    var skipped by rememberSaveable { mutableStateOf(listOf<String>()) }
    val nextPermission = permissions.missing.firstOrNull { it.name !in skipped }

    // each step slides in from the right as the last one leaves to the left
    val key = when {
        !languagePicked -> "language"
        !signedIn -> "about"
        nextPermission != null -> "perm:${nextPermission.name}"
        else -> "done"
    }
    AnimatedContent(
        key,
        Modifier.fillMaxSize().background(Paper),
        transitionSpec = {
            (slideInHorizontally(calm()) { it / 3 } + fadeIn(tween(280, delayMillis = 60)))
                .togetherWith(slideOutHorizontally(calm()) { -it / 6 } + fadeOut(tween(160)))
        },
        label = "setup",
    ) { k ->
        when {
            k == "language" -> LanguageStep { languagePicked = true }
            k == "about" -> AboutYouStep(repo)
            k.startsWith("perm:") && nextPermission != null -> PermissionStep(
                permission = nextPermission,
                number = Permission.entries.size - permissions.missing.size + skipped.size + 1,
                of = Permission.entries.size,
                onAllow = { (context as? ComponentActivity)?.let { repo.request(nextPermission, it) } },
                onSkip = { skipped = skipped + nextPermission.name },
            )
            k == "done" -> LaunchedEffect(Unit) { onDone() }
        }
    }
}

/** A screen of setup: scrolls at large font sizes, one heading, then the step's own content. */
@Composable
private fun Step(title: String, top: (@Composable ColumnScope.() -> Unit)? = null, content: @Composable ColumnScope.() -> Unit) {
    Column(
        Modifier.fillMaxSize().safeDrawingPadding().verticalScroll(rememberScrollState()).padding(horizontal = 24.dp, vertical = 28.dp),
        verticalArrangement = Arrangement.spacedBy(20.dp),
    ) {
        top?.invoke(this)
        Text(title, Modifier.semantics { heading() }.rise(1), color = Ink, style = MaterialTheme.typography.headlineLarge)
        Column(Modifier.rise(2), verticalArrangement = Arrangement.spacedBy(20.dp)) { content() }
    }
}

/** The first screen anyone sees: the mark draws itself, the name and what it's for, then the language. */
@Composable
internal fun LanguageStep(onPicked: () -> Unit) = Step(
    stringResource(R.string.language_title),
    top = {
        Column(Modifier.fillMaxWidth().padding(top = 24.dp, bottom = 28.dp), horizontalAlignment = Alignment.CenterHorizontally, verticalArrangement = Arrangement.spacedBy(14.dp)) {
            CircleMark(size = 112.dp, drawIn = true)
            Text(stringResource(R.string.brand_name), Modifier.rise(3), color = Ink, style = MaterialTheme.typography.displaySmall)
            Text(stringResource(R.string.brand_tagline), Modifier.rise(4), color = Muted, style = MaterialTheme.typography.bodyLarge, textAlign = TextAlign.Center)
        }
    },
) {
    LanguageSwitch(onPicked = { onPicked() })
}

@Composable
internal fun AboutYouStep(repo: Repository) {
    val context = LocalContext.current
    val scope = rememberCoroutineScope()
    var name by rememberSaveable { mutableStateOf("") }
    var mobile by rememberSaveable { mutableStateOf("") }
    var nameError by rememberSaveable { mutableStateOf(false) }
    var error by rememberSaveable { mutableStateOf<String?>(null) }
    var busy by remember { mutableStateOf(false) }

    fun submit() {
        if (busy) return
        if (name.isBlank()) {
            nameError = true
            return
        }
        busy = true
        error = null
        scope.launch {
            // the repository's messages are written to be shown as they are
            try {
                repo.signUp(name.trim(), mobile.trim(), Language.current(context))
            } catch (e: Exception) {
                error = e.message
            }
            busy = false
        }
    }

    Step(stringResource(R.string.about_title)) {
        OutlinedTextField(
            name, { name = it; nameError = false },
            Modifier.fillMaxWidth(),
            colors = fieldColors(),
            shape = FieldShape,
            label = { Text(stringResource(R.string.about_name)) },
            singleLine = true,
            textStyle = MaterialTheme.typography.bodyLarge,
            isError = nameError,
            supportingText = if (nameError) {
                { Text(stringResource(R.string.about_name_missing), color = Red, style = MaterialTheme.typography.bodyMedium) }
            } else {
                null
            },
            keyboardOptions = KeyboardOptions(imeAction = ImeAction.Next),
        )
        OutlinedTextField(
            mobile, { v -> mobile = v.filter { it.isDigit() || it == '+' || it == ' ' }; error = null },
            Modifier.fillMaxWidth(),
            colors = fieldColors(),
            shape = FieldShape,
            label = { Text(stringResource(R.string.about_mobile)) },
            singleLine = true,
            textStyle = MaterialTheme.typography.bodyLarge,
            isError = error != null,
            supportingText = error?.let { { Text(it, color = Red, style = MaterialTheme.typography.bodyMedium) } },
            keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone, imeAction = ImeAction.Done),
            keyboardActions = KeyboardActions(onDone = { submit() }),
        )
        BigButton(stringResource(if (busy) R.string.about_wait else R.string.action_continue), { submit() }, enabled = !busy)
    }
}

private class PermissionCopy(val icon: ImageVector, val title: Int, val why: Int)

private fun Permission.copy() = when (this) {
    Permission.PHONE -> PermissionCopy(Icons.Filled.Phone, R.string.perm_phone, R.string.perm_phone_why)
    Permission.CALL_SCREENING -> PermissionCopy(Icons.Filled.Face, R.string.perm_screening, R.string.perm_screening_why)
    // OUTGOING_CALLS replaces CALL_REDIRECTION; both mean "the number this phone dials"
    Permission.CALL_REDIRECTION, Permission.OUTGOING_CALLS -> PermissionCopy(Icons.Filled.Call, R.string.perm_redirection, R.string.perm_redirection_why)
    Permission.MICROPHONE -> PermissionCopy(Icons.Filled.Phone, R.string.perm_microphone, R.string.perm_microphone_why)
    Permission.ACCESSIBILITY -> PermissionCopy(Icons.Filled.Info, R.string.perm_accessibility, R.string.perm_accessibility_why)
    Permission.SMS -> PermissionCopy(Icons.Filled.Email, R.string.perm_sms, R.string.perm_sms_why)
    Permission.CALL_PHONE -> PermissionCopy(Icons.Filled.Call, R.string.perm_call_phone, R.string.perm_call_phone_why)
    Permission.DO_NOT_DISTURB -> PermissionCopy(Icons.Filled.Notifications, R.string.perm_dnd, R.string.perm_dnd_why)
    Permission.NOTIFICATIONS -> PermissionCopy(Icons.Filled.Notifications, R.string.perm_notifications, R.string.perm_notifications_why)
    Permission.OVERLAY -> PermissionCopy(Icons.Filled.AccountBox, R.string.perm_overlay, R.string.perm_overlay_why)
    Permission.USAGE_ACCESS -> PermissionCopy(Icons.Filled.Lock, R.string.perm_usage, R.string.perm_usage_why)
    Permission.FULL_SCREEN -> PermissionCopy(Icons.Filled.Person, R.string.perm_full_screen, R.string.perm_full_screen_why)
    Permission.BATTERY -> PermissionCopy(Icons.Filled.Settings, R.string.perm_battery, R.string.perm_battery_why)
}

/** What a permission is called on screen: "Show over other apps". */
internal fun Permission.title(): Int = copy().title

/** One permission: an icon, what it is, one line why, "Allow", and a small "Skip". The card moves on when it's granted. */
@Composable
internal fun PermissionStep(permission: Permission, number: Int, of: Int, onAllow: () -> Unit, onSkip: () -> Unit) {
    val copy = permission.copy()
    Step(stringResource(R.string.perm_heading), top = {
        // how far along: a thin bar that fills as each one is allowed
        val done by animateFloatAsState(number.coerceAtMost(of) / of.toFloat(), calm(), label = "progress")
        Column(verticalArrangement = Arrangement.spacedBy(8.dp)) {
            Box(Modifier.fillMaxWidth().height(6.dp).background(Raised, CircleShape)) {
                Box(Modifier.fillMaxWidth(done).height(6.dp).background(Ink, CircleShape))
            }
            Text(stringResource(R.string.perm_progress, number.coerceAtMost(of), of), color = Muted, style = MaterialTheme.typography.bodyMedium)
        }
    }) {
        Column(Modifier.fillMaxWidth().panel().padding(24.dp)) {
            Column(verticalArrangement = Arrangement.spacedBy(14.dp), horizontalAlignment = Alignment.CenterHorizontally) {
                Box(Modifier.size(76.dp).background(Raised, CircleShape), contentAlignment = Alignment.Center) {
                    // the title below says what it is
                    Icon(copy.icon, contentDescription = null, tint = Ink, modifier = Modifier.size(36.dp))
                }
                Text(stringResource(copy.title), color = Ink, style = MaterialTheme.typography.titleLarge, textAlign = TextAlign.Center)
                Text(stringResource(copy.why), color = Ink, style = MaterialTheme.typography.bodyLarge, textAlign = TextAlign.Center)
                Spacer(Modifier.heightIn(min = 4.dp))
                BigButton(stringResource(R.string.action_allow), onAllow)
            }
        }
        TextButton(onSkip, Modifier.align(Alignment.CenterHorizontally).heightIn(min = 48.dp)) {
            Text(stringResource(R.string.action_skip), color = Muted, style = MaterialTheme.typography.bodyLarge)
        }
    }
}

/* ---- previews: each step on FakeRepository's NEW_USER ---- */

private fun newUser() = FakeRepository(Scenario.NEW_USER)

@Preview(name = "English", locale = "en", widthDp = 360, heightDp = 800)
@Preview(name = "Hindi", locale = "hi", widthDp = 360, heightDp = 800)
@Preview(name = "English, large font", locale = "en", widthDp = 360, heightDp = 800, fontScale = 1.5f)
@Composable
private fun LanguageStepPreview() = CsTheme { Box(Modifier.background(Paper)) { LanguageStep {} } }

@Preview(name = "English", locale = "en", widthDp = 360, heightDp = 800)
@Preview(name = "Hindi", locale = "hi", widthDp = 360, heightDp = 800)
@Preview(name = "English, large font", locale = "en", widthDp = 360, heightDp = 800, fontScale = 1.5f)
@Composable
private fun AboutYouPreview() = CsTheme { Box(Modifier.background(Paper)) { AboutYouStep(newUser()) } }

@Preview(name = "English", locale = "en", widthDp = 360, heightDp = 800)
@Preview(name = "Hindi", locale = "hi", widthDp = 360, heightDp = 800)
@Preview(name = "English, large font", locale = "en", widthDp = 360, heightDp = 800, fontScale = 1.5f)
@Composable
private fun PermissionPreview() = CsTheme { Box(Modifier.background(Paper)) { PermissionStep(Permission.OVERLAY, 5, 8, {}, {}) } }
