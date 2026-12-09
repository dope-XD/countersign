package app.countersign.bank

import android.Manifest
import android.content.Context
import android.content.Intent
import android.net.Uri
import android.content.pm.PackageManager
import android.telephony.SmsManager
import android.media.AudioAttributes
import android.os.VibrationEffect
import android.os.VibratorManager
import android.util.Log
import app.countersign.bank.data.RealRepository
import app.countersign.bank.data.Repo
import app.countersign.bank.data.Risk
import app.countersign.bank.data.RiskLevel
import app.countersign.bank.data.RiskSource
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.Job
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.combine
import kotlinx.coroutines.flow.distinctUntilChanged
import kotlinx.coroutines.flow.first
import kotlinx.coroutines.flow.map
import kotlinx.coroutines.launch

/**
 * When a call first turns red with "Alert my family automatically" on (also yellow, if chosen), or the user presses "Alert family":
 * `POST /api/m/scam-alert` once, which turns on the pay guard and alarms the family's apps, then
 * texts from this phone's SIM the members whose app is offline (`text_these`), or every member if
 * the alert couldn't be sent. Each member is texted at most once per call, and only with
 * "Text family" (`sms_fallback`) on and the SMS permission granted.
 */
object ScamAlert {
    private const val TAG = "ScamAlert"
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private var watching: Job? = null
    private var alertedCall: String? = null
    private val texted = mutableSetOf<String>()

    fun start(c: Context) {
        if (watching != null) return
        val app = c.applicationContext
        val repo = Repo.instance as? RealRepository ?: return
        // red: buzz once per call; when a red call ends: offer to report it (1930, Chakshu, cybercrime.gov.in)
        scope.launch {
            var redCall: String? = null
            repo.call.collect { call ->
                when {
                    call != null && call.risk?.level == RiskLevel.SCAM && !call.cleared && call.id != redCall -> {
                        redCall = call.id
                        buzz(app)
                    }
                    call != null && call.cleared && call.id == redCall -> {
                        stopBuzz(app)
                        redCall = null // "not a scam": nothing to report
                    }
                    call?.id != redCall && redCall != null -> {
                        stopBuzz(app)
                        Notify.reportScam(app)
                        redCall = call?.takeIf { it.risk?.level == RiskLevel.SCAM }?.id
                    }
                }
            }
        }
        watching = scope.launch {
            combine(repo.call, repo.autoAlert, repo.autoAlertWarn) { call, auto, atWarn -> call?.takeIf { wanted(it.risk, auto, atWarn) } }
                .distinctUntilChanged { a, b -> a?.id == b?.id }
                .collect { call -> if (call != null && call.id != alertedCall) alert(app, repo, call.id) }
        }
    }

    /** Which call the family was alerted about (the card says "Family alerted ✓" for it). */
    private val _alerted = MutableStateFlow<String?>(null)
    val alerted: StateFlow<String?> = _alerted

    /**
     * Automatic (on by default): as soon as the card is red, and also on yellow if the user chose that. Off: only once
     * the user taps "Alert family" (source `user`).
     */
    private fun wanted(risk: Risk?, auto: Boolean, atWarn: Boolean): Boolean {
        if (risk == null) return false
        if (RiskSource.USER in risk.sources) return true
        return auto && (risk.level == RiskLevel.SCAM || (atWarn && risk.level == RiskLevel.WARN))
    }

    /**
     * Red: a long, repeating buzz, because with the phone held to the ear the screen is off and nobody sees the card.
     * About 12 s, at alarm strength; stops early if the call ends or the user says it's not a scam.
     */
    private fun buzz(app: Context) {
        val v = app.getSystemService(VibratorManager::class.java)?.defaultVibrator ?: return
        if (!v.hasVibrator()) return
        val pattern = LongArray(17) { i -> if (i == 0) 0L else if (i % 2 == 1) 700L else 350L } // 8 long pulses
        @Suppress("DEPRECATION") // VibrationAttributes needs Android 13; this works from 12 and is honoured during a call
        v.vibrate(VibrationEffect.createWaveform(pattern, -1), AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_ALARM).build())
        Log.i(TAG, "red: buzzing")
    }

    private fun stopBuzz(app: Context) {
        app.getSystemService(VibratorManager::class.java)?.defaultVibrator?.cancel()
    }

    fun stop() {
        watching?.cancel()
        watching = null
    }

    private suspend fun alert(app: Context, repo: RealRepository, callId: String) {
        alertedCall = callId
        _alerted.value = callId
        texted.clear()
        val risk = repo.call.value?.takeIf { it.id == callId }?.risk ?: return
        Log.i(TAG, "scam call: alerting family (${risk.type}, ${risk.sources})")
        val family = repo.home.value?.family.orEmpty()
        val toText = try {
            val ids = repo.scamAlert(callId, risk).toSet()
            Log.i(TAG, "alert sent; ${ids.size} to text, ${family.size} in the family")
            family.filter { it.id in ids }
        } catch (e: Exception) {
            Log.w(TAG, "alert not sent (${e.message}): texting everyone")
            family
        }
        text(app, repo, toText.map { it.id to it.mobile })
        escalate(app, repo, callId)
    }

    /**
     * Nobody may miss this: if no family member acts on the alarm (Call / Message / OK) within [ACK_WAIT_MS], text all of
     * them, and call the first one from this phone, so a real person comes on the line. Stops the moment one acts.
     */
    private fun escalate(app: Context, repo: RealRepository, callId: String) {
        escalation?.cancel()
        escalation = scope.launch {
            val acked = kotlinx.coroutines.withTimeoutOrNull(ACK_WAIT_MS) { repo.alarmAcks.first() }
            if (acked != null || alertedCall != callId || repo.call.value?.cleared == true) {
                Log.i(TAG, "family acknowledged the alarm")
                return@launch
            }
            val family = repo.home.value?.family.orEmpty()
            Log.w(TAG, "nobody acknowledged the alarm in ${ACK_WAIT_MS / 1000} s: texting and calling")
            text(app, repo, family.map { it.id to it.mobile })
            val first = family.firstOrNull { it.online } ?: family.firstOrNull() ?: return@launch
            if (app.checkSelfPermission(Manifest.permission.CALL_PHONE) != PackageManager.PERMISSION_GRANTED) {
                Log.w(TAG, "no call permission: can't call family")
                return@launch
            }
            Notify.news(app, app.getString(R.string.sms_scam_alarm_unanswered, first.label), "")
            runCatching {
                app.startActivity(Intent(Intent.ACTION_CALL, Uri.parse("tel:${first.mobile}")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
            }.onFailure { Log.w(TAG, "call not placed: $it") }
        }
    }

    private const val ACK_WAIT_MS = 60_000L
    private var escalation: Job? = null

    private fun text(app: Context, repo: RealRepository, members: List<Pair<String, String>>) {
        if (members.isEmpty()) {
            Log.i(TAG, "nobody to text")
            return
        }
        val me = repo.home.value?.me
        if (me?.smsFallback == false) {
            Log.i(TAG, "\"text family\" is off: ${members.size} not texted")
            return
        }
        if (app.checkSelfPermission(Manifest.permission.SEND_SMS) != PackageManager.PERMISSION_GRANTED) {
            Log.w(TAG, "no SMS permission: family not texted")
            return
        }
        val body = app.getString(R.string.sms_scam_alert, me?.name?.substringBefore(' ').orEmpty())
        val sms = app.getSystemService(SmsManager::class.java)
        for ((id, mobile) in members) {
            if (!texted.add(id)) continue
            runCatching { sms.sendMultipartTextMessage(mobile, null, sms.divideMessage(body), null, null) }
                .onSuccess { Log.i(TAG, "texted a family member") } // never log the number
                .onFailure { Log.w(TAG, "text not sent: $it") }
        }
    }
}
