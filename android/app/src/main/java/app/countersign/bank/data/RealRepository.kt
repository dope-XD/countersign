package app.countersign.bank.data

import android.Manifest
import android.app.Activity
import android.app.AppOpsManager
import android.app.Application
import android.app.NotificationManager
import android.app.role.RoleManager
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.os.Handler
import android.os.Looper
import android.os.PowerManager
import android.os.SystemClock
import android.provider.Settings
import android.util.Log
import androidx.activity.ComponentActivity
import androidx.fragment.app.FragmentActivity
import app.countersign.bank.Api
import app.countersign.bank.ApiError
import app.countersign.bank.data.listen.FamilyNames
import app.countersign.bank.AudioFile
import app.countersign.bank.Bus
import app.countersign.bank.CallRisk
import app.countersign.bank.CallWatchService
import app.countersign.bank.DeviceKey
import app.countersign.bank.ListenService
import app.countersign.bank.ListenStream
import app.countersign.bank.ModelPack
import app.countersign.bank.Notify
import app.countersign.bank.Prefs
import app.countersign.bank.R
import app.countersign.bank.Ringer
import app.countersign.bank.Speech
import app.countersign.bank.VoiceCheck
import app.countersign.bank.dbl
import app.countersign.bank.obj
import app.countersign.bank.objects
import app.countersign.bank.str
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.channels.Channel
import kotlinx.coroutines.delay
import kotlinx.coroutines.flow.MutableSharedFlow
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import okhttp3.Response
import okhttp3.WebSocket
import okhttp3.WebSocketListener
import org.json.JSONArray
import org.json.JSONObject
import java.util.UUID

/**
 * The app on the real engine (docs/agents/CONTRACT.md): the `/api/m` calls through [Api], and the
 * `/ws/events` socket that keeps [home] and [call] fresh. [CallWatchService] keeps the process
 * alive and opens the socket with [connect] while the phone is signed in.
 */
class RealRepository(private val app: Application) : Repository {
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main)
    private val main = Handler(Looper.getMainLooper())

    private val _signedIn = MutableStateFlow(Prefs.signedIn)
    private val _home = MutableStateFlow<Home?>(null)
    private val _call = MutableStateFlow<LiveCall?>(null)
    private val _permissions = MutableStateFlow(Permissions(emptySet()))
    private val _events = MutableSharedFlow<AppEvent>(extraBufferCapacity = 16)

    override val signedIn: StateFlow<Boolean> = _signedIn
    override val home: StateFlow<Home?> = _home
    override val call: StateFlow<LiveCall?> = _call
    override val permissions: StateFlow<Permissions> = _permissions
    override val events: SharedFlow<AppEvent> = _events

    init {
        checkPermissions()
        ModelPack.refresh(app)
        scope.launch { ListenStream.connected.collect { on -> _call.update { it?.copy(serverCheck = on) } } }
        // the user comes back from a system prompt or settings page: see what they granted
        app.registerActivityLifecycleCallbacks(object : Application.ActivityLifecycleCallbacks {
            override fun onActivityResumed(activity: Activity) = checkPermissions()
            override fun onActivityCreated(activity: Activity, savedInstanceState: Bundle?) {}
            override fun onActivityStarted(activity: Activity) {}
            override fun onActivityPaused(activity: Activity) {}
            override fun onActivityStopped(activity: Activity) {}
            override fun onActivitySaveInstanceState(activity: Activity, outState: Bundle) {}
            override fun onActivityDestroyed(activity: Activity) {}
        })
        if (Prefs.signedIn) scope.launch { runCatching { refresh() } }
        scope.launch { ListenService.onSpeaker.collect { refreshListen() } }
    }

    // ------------------------------------------------------------------ account
    override suspend fun signUp(name: String, mobile: String, lang: Lang): Me {
        if (!DeviceKey.screenLockSet(app)) {
            throw ApiError("Set a screen lock (PIN, pattern or fingerprint) on this phone first. Your answers are protected by it.", 0)
        }
        val key = try {
            DeviceKey.create()
        } catch (e: Exception) {
            throw ApiError("This phone couldn't make its key: ${e.message}", 0)
        }
        val r = Api.post(
            "/api/m/signup",
            JSONObject().put("name", name).put("mobile", mobile).put("lang", lang.code)
                .put("check_channel", CheckChannel.RING.wire).put("share_call_status", true)
                .put("public_key", key).put("device", "${Build.MANUFACTURER} ${Build.MODEL}"),
        )
        val me = parseMe(r.obj("me") ?: r.getJSONObject("account"))
        Prefs.token = r.getString("token")
        Prefs.customerId = me.id
        _signedIn.value = true
        _home.value = Home(me, emptyList(), emptyList(), emptyList(), emptyList(), null)
        // from the background (a test, or the app closed mid sign-up) Android refuses; MainActivity starts it again
        runCatching { CallWatchService.start(app) }.onFailure { Log.w(TAG, "watch not started: $it") }
        runCatching { refresh() }
        return me
    }

    override suspend fun refresh() {
        if (!Prefs.signedIn) return
        try {
            _home.value = parseHome(Api.get("/api/m/home"))
        } catch (e: ApiError) {
            // the relay doesn't know this phone any more (its account was lost): back to sign-up instead of an
            // endless Retry (#92). The downloaded model pack stays.
            if (e.code == 401) {
                Log.w(TAG, "account gone from the relay: signing out")
                signOut()
            }
            throw e
        }
    }

    override suspend fun setPrefs(lang: Lang?, channel: CheckChannel?, shareCallStatus: Boolean?): Me {
        val body = JSONObject()
        lang?.let { body.put("lang", it.code) }
        channel?.let { body.put("check_channel", it.wire) }
        shareCallStatus?.let { body.put("share_call_status", it) }
        val r = Api.post("/api/m/prefs", body)
        val me = parseMe(r.obj("me") ?: r.obj("account") ?: r)
        _home.update { it?.copy(me = me) }
        return me
    }

    override fun signOut() {
        disconnect()
        CallWatchService.stop(app)
        DeviceKey.delete()
        Prefs.signOut()
        _signedIn.value = false
        _home.value = null
        _call.value = null
    }

    // ------------------------------------------------------------------ family
    override suspend fun invite(): Invite {
        val r = Api.post("/api/m/family/invite")
        return Invite(r.getString("code"), System.currentTimeMillis() + r.optLong("expires_in", 600) * 1000, r.getString("qr"))
    }

    override suspend fun join(code: String, label: String, circle: Circle) {
        Api.post("/api/m/family/join", JSONObject().put("code", code).put("label", label).put("circle", circle.wire))
    }

    override suspend fun confirmJoin(customerId: String, label: String) {
        val r = Api.post("/api/m/family/confirm", JSONObject().put("customer_id", customerId).put("label", label))
        val family = r.getJSONArray("family").objects().map(::parseMember)
        _home.update { h -> h?.copy(family = family, joinRequests = h.joinRequests.filterNot { it.customerId == customerId }) }
    }

    override suspend fun declineJoin(customerId: String) {
        Api.post("/api/m/family/decline/$customerId")
        _home.update { h -> h?.copy(joinRequests = h.joinRequests.filterNot { it.customerId == customerId }) }
    }

    override suspend fun removeMember(memberId: String) {
        val r = Api.delete("/api/m/family/$memberId")
        val family = r.getJSONArray("family").objects().map(::parseMember)
        _home.update { it?.copy(family = family) }
    }

    // ------------------------------------------------------------------ calls
    override suspend fun check(memberId: String): Check {
        val callId = _call.value?.id ?: UUID.randomUUID().toString()
        val r = Api.post("/api/m/checks", JSONObject().put("call_id", callId).put("claimed", memberId).put("number_matched", false).put("via", "manual"))
        return parseCheck(r).also(::takeCheck)
    }

    override suspend fun ring(checkId: String): Check = parseCheck(Api.post("/api/m/checks/$checkId/ring")).also(::takeCheck)

    override fun callMember(memberId: String) {
        if (_alarm.value?.memberId == memberId) ack(memberId, "call")
        val m = _home.value?.family?.firstOrNull { it.id == memberId } ?: return
        app.startActivity(Intent(Intent.ACTION_DIAL, Uri.parse("tel:${m.mobile}")).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK))
    }

    override suspend fun dismissScam() {
        Api.post("/api/m/scam/dismiss")
        _home.update { it?.copy(scam = null) }
    }

    /** The phone's own call, from [CallWatchService]: null when it ends. */
    fun setCall(c: LiveCall?) {
        val same = _call.value?.takeIf { it.id == c?.id }
        _call.value = c?.copy(check = c.check ?: same?.check, risk = c.risk ?: same?.risk, cleared = c.cleared || same?.cleared == true)
        refreshListen()
    }

    /**
     * `POST /api/m/scam-alert` (ids only, no words, no audio): turns on the pay guard and alarms
     * the family. Returns the members to text from this phone (their app is offline). Throws when
     * the relay can't be reached, so the caller can text everyone instead.
     */
    suspend fun scamAlert(callId: String, risk: Risk): List<String> {
        // the relay's word for "alarm the family" is level scam: an automatic alert on the amber card sends that too
        val body = JSONObject().put("call_id", callId).put("level", "scam").put("type", risk.type.wire)
            .put("cues", JSONArray(risk.cues)).put("sources", JSONArray(risk.sources.map { it.wire }.sorted()))
        val r = Api.post("/api/m/scam-alert", body)
        r.obj("scam")?.let { s -> _home.update { it?.copy(scam = parseScam(s)) } }
        return r.optJSONArray("text_these")?.let { a -> (0 until a.length()).map { a.getString(it) } }.orEmpty()
    }

    private val _autoAlert = MutableStateFlow(Prefs.autoAlert)
    override val autoAlert: StateFlow<Boolean> get() = _autoAlert

    override fun setAutoAlert(on: Boolean) {
        Prefs.autoAlert = on
        _autoAlert.value = on
    }

    private val _autoAlertWarn = MutableStateFlow(Prefs.autoAlertWarn)
    override val autoAlertWarn: StateFlow<Boolean> get() = _autoAlertWarn

    override fun setAutoAlertWarn(on: Boolean) {
        Prefs.autoAlertWarn = on
        _autoAlertWarn.value = on
    }

    private var namedCall: String? = null

    /**
     * What the listener heard on this call. If the caller names someone in my family ("main Rahul ka dost",
     * "Mayur bol raha hoon") on a number that isn't theirs, ask at once whether that member's phone is on this call
     * (the same check as a family number ringing, CONTRACT.md "Calls and checks"). Once per call; never the words.
     */
    fun heard(text: String) {
        val c = _call.value ?: return
        if (c.caller != null || c.check != null || namedCall == c.id) return
        val m = FamilyNames.named(text, _home.value?.family.orEmpty()) ?: return
        namedCall = c.id
        Log.i(TAG, "caller named a family member: checking their phone")
        outbox.trySend {
            retrying("named check") {
                val body = JSONObject().put("call_id", c.id).put("claimed", m.id).put("number_matched", false).put("via", "auto")
                takeCheck(parseCheck(Api.post("/api/m/checks", body)))
            }
        }
    }

    /** "Alert family" on the call card: this call is a scam, now. [app.countersign.bank.ScamAlert] sends it. */
    override suspend fun alertFamily() {
        CallRisk.update { alertFamily() }
    }

    /**
     * "Not a scam" / "I know this caller": the listener goes quiet for this call at once (on the phone), then the
     * relay turns the pay guard off and tells the family. If the relay can't be reached the call still stays cleared.
     */
    override suspend fun notAScam(reason: FalseAlarmReason) {
        val c = _call.value ?: return
        val risk = c.risk
        CallRisk.update { clear() }
        _call.update { it?.copy(risk = null, cleared = true) }
        val body = JSONObject().put("call_id", c.id).put("reason", reason.wire).put("level", risk?.level?.wire ?: "warn")
            .put("type", risk?.type?.wire ?: "unknown").put("cues", JSONArray(risk?.cues.orEmpty().filter { Regex("[a-z_]{1,40}").matches(it) }))
            .put("sources", JSONArray(risk?.sources.orEmpty().filter { it != RiskSource.USER }.map { it.wire }.sorted()))
        val r = Api.post("/api/m/scam-alert/clear", body)
        _home.update { it?.copy(scam = r.obj("scam")?.let { s -> parseScam(s) }) }
    }

    /** Opens SMS to the member with "cut that call" filled in; WhatsApp if there's no SMS app. */
    override fun messageMember(memberId: String) {
        if (_alarm.value?.memberId == memberId) ack(memberId, "message")
        val m = _home.value?.family?.firstOrNull { it.id == memberId } ?: return
        val text = app.getString(R.string.alarm_message, m.label)
        val sms = Intent(Intent.ACTION_SENDTO, Uri.parse("smsto:${m.mobile}")).putExtra("sms_body", text).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)
        runCatching { app.startActivity(sms) }.onFailure {
            val wa = Intent(Intent.ACTION_VIEW, Uri.parse("https://wa.me/${m.mobile.filter(Char::isDigit)}?text=${Uri.encode(text)}"))
            runCatching { app.startActivity(wa.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK)) }
        }
    }

    /** From [CallRisk]: how much [callId] looks like a scam right now. */
    fun setRisk(callId: String, risk: Risk?, cleared: Boolean = false) {
        _call.update { c -> if (c?.id == callId) c.copy(risk = risk, cleared = cleared) else c }
    }

    // ---- "Check a recording or message": the same analyzer as a live call, all on the phone
    override suspend fun checkText(text: String): Analysis = withContext(Dispatchers.Default) {
        if (text.isBlank()) throw ApiError(app.getString(R.string.check_empty), 0)
        CallRisk.analyzer(app).text(text.trim())
    }

    override suspend fun checkRecording(uri: Uri): Analysis = withContext(Dispatchers.Default) {
        val audio = AudioFile.decode16k(app, uri)
        val heard = Speech.transcribe(app, audio) ?: throw ApiError(app.getString(R.string.check_need_models), 0)
        if (heard.isBlank()) throw ApiError(app.getString(R.string.check_no_speech), 0)
        val voice = VoiceCheck.score(app, audio)
        CallRisk.analyzer(app).text(heard, voiceClone = voice, seconds = audio.size / 16_000f, minWords = 12)
    }

    // ---- the family alarm on this phone
    private val _alarm = MutableStateFlow<FamilyAlarmUi?>(null)
    override val alarm: StateFlow<FamilyAlarmUi?> = _alarm

    override fun dismissAlarm() {
        _alarm.value?.let { ack(it.memberId, "ok") }
        _alarm.value = null
        Notify.cancelAlarm(app)
    }

    /** Tell the person on the scam call that we saw the alarm, so their phone stops escalating. */
    private fun ack(memberId: String, action: String) {
        Ringer.stop()
        scope.launch { runCatching { Api.post("/api/m/family-alarm/ack", JSONObject().put("member", memberId).put("action", action)) } }
    }

    /** Family members who acknowledged this phone's scam alarm (ScamAlert stops escalating). */
    val alarmAcks = MutableSharedFlow<String>(extraBufferCapacity = 8)

    /** True once the model pack is on the phone; until then the listener says NO_MODEL, not LISTENING. */
    @Volatile var analysisReady = false
        set(v) {
            field = v
            refreshListen()
        }

    /** [LiveCall.listen] and [LiveCall.onSpeaker], from the permissions, the user's setting and the speaker. */
    private fun refreshListen() {
        val speaker = ListenService.onSpeaker.value
        val p = _permissions.value.granted
        _call.update { c ->
            c?.copy(
                onSpeaker = speaker,
                listen = when {
                    _home.value?.me?.listenCalls == false -> ListenState.OFF
                    Permission.MICROPHONE !in p || Permission.ACCESSIBILITY !in p -> ListenState.NO_PERMISSION
                    !analysisReady && modelState.value.status != ModelStatus.READY -> ListenState.NO_MODEL
                    !speaker -> ListenState.NEED_SPEAKER
                    else -> ListenState.LISTENING
                },
            )
        }
    }

    override val modelState: StateFlow<ModelState> get() = ModelPack.state

    override suspend fun downloadModels() {
        ModelPack.download(app)
        analysisReady = Speech.ready(app)
    }

    override suspend fun setListening(listenCalls: Boolean?, smsFallback: Boolean?): Me {
        val body = JSONObject()
        listenCalls?.let { body.put("listen_calls", it) }
        smsFallback?.let { body.put("sms_fallback", it) }
        val me = parseMe(Api.post("/api/m/prefs", body).let { it.obj("me") ?: it })
        _home.update { it?.copy(me = me) }
        refreshListen()
        return me
    }

    // This phone's calls, from CallWatchService: sent one at a time, in order, each saying how long it waited.
    private val outbox = Channel<suspend () -> Unit>(Channel.UNLIMITED)

    init {
        scope.launch { for (send in outbox) send() }
    }

    /** [event]: ringing, outgoing, answered or ended. [peer]: the family member whose number it is, else null. */
    fun callEvent(callId: String, event: String, kind: String, peer: Member?) {
        val at = SystemClock.elapsedRealtime()
        outbox.trySend {
            retrying("call event $event") {
                val body = JSONObject().put("call_id", callId).put("event", event).put("kind", kind)
                    .put("peer", peer?.id ?: JSONObject.NULL).put("elapsed_ms", SystemClock.elapsedRealtime() - at)
                Api.post("/api/m/call-event", body)
            }
        }
    }

    /** A family member's number is ringing: ask at once whether it's really their phone. */
    fun autoCheck(callId: String, member: Member) {
        outbox.trySend {
            retrying("auto check") {
                val body = JSONObject().put("call_id", callId).put("claimed", member.id).put("number_matched", true).put("via", "auto")
                takeCheck(parseCheck(Api.post("/api/m/checks", body)))
            }
        }
    }

    private suspend fun retrying(what: String, send: suspend () -> Unit) {
        for (attempt in 0 until 3) {
            try {
                return send()
            } catch (e: ApiError) {
                Log.w(TAG, "$what not sent: ${e.message}")
                if (e.code in 400..499) return // the engine refused it: sending again won't help
                delay(1000L shl attempt)
            }
        }
    }

    private fun takeCheck(c: Check) {
        _call.update { lc -> if (lc != null && (lc.id == c.callId || lc.check?.id == c.id)) lc.copy(check = c) else lc }
        _home.update { h -> h?.copy(checks = (listOf(c) + h.checks.filterNot { it.id == c.id }).sortedByDescending { it.createdAt }.take(10)) }
    }

    // ------------------------------------------------------------------ answering a ring
    override suspend fun answer(approvalId: String, yes: Boolean, activity: FragmentActivity): Approval {
        val a = _home.value?.approvals?.firstOrNull { it.id == approvalId } ?: throw ApiError("This check has ended.", 0)
        val body = JSONObject().put("decision", if (yes) "approve" else "decline")
        if (yes) {
            val signature = try {
                DeviceKey.sign(activity, "approve:${a.id}:${a.challenge}", "Confirm it's you", a.question)
            } catch (e: DeviceKey.Cancelled) {
                throw ApiError("Not confirmed: ${e.message}", 0)
            }
            body.put("signature", signature)
        }
        val r = Api.post("/api/m/approvals/$approvalId/decide", body)
        Ringer.stop()
        Notify.cancel(app, approvalId)
        _home.update { h -> h?.copy(approvals = h.approvals.filterNot { it.id == approvalId }) }
        return runCatching { parseApproval(r) }.getOrElse { a.copy(status = if (yes) "approved" else "declined") }
    }

    // ------------------------------------------------------------------ permissions
    private fun has(p: String) = app.checkSelfPermission(p) == PackageManager.PERMISSION_GRANTED

    private fun role(name: String) = app.getSystemService(RoleManager::class.java).let { it.isRoleAvailable(name) && it.isRoleHeld(name) }

    @Suppress("DEPRECATION") // unsafeCheckOpNoThrow is still the way to read the usage-access grant
    fun checkPermissions() {
        val ops = app.getSystemService(AppOpsManager::class.java)
        val granted = buildSet {
            if (has(Manifest.permission.READ_PHONE_STATE)) add(Permission.PHONE)
            if (role(RoleManager.ROLE_CALL_SCREENING)) add(Permission.CALL_SCREENING)
            @Suppress("DEPRECATION")
            if (has(Manifest.permission.PROCESS_OUTGOING_CALLS)) add(Permission.OUTGOING_CALLS)
            if (has(Manifest.permission.RECORD_AUDIO)) add(Permission.MICROPHONE)
            if (ListenService.enabled(app)) add(Permission.ACCESSIBILITY)
            if (has(Manifest.permission.SEND_SMS)) add(Permission.SMS)
            if (has(Manifest.permission.CALL_PHONE)) add(Permission.CALL_PHONE)
            if (app.getSystemService(NotificationManager::class.java).isNotificationPolicyAccessGranted) add(Permission.DO_NOT_DISTURB)
            if (app.getSystemService(NotificationManager::class.java).areNotificationsEnabled()) add(Permission.NOTIFICATIONS)
            if (Settings.canDrawOverlays(app)) add(Permission.OVERLAY)
            if (ops.unsafeCheckOpNoThrow(AppOpsManager.OPSTR_GET_USAGE_STATS, android.os.Process.myUid(), app.packageName) == AppOpsManager.MODE_ALLOWED) {
                add(Permission.USAGE_ACCESS)
            }
            if (Notify.canRing(app)) add(Permission.FULL_SCREEN)
            if (app.getSystemService(PowerManager::class.java).isIgnoringBatteryOptimizations(app.packageName)) add(Permission.BATTERY)
        }
        _permissions.value = Permissions(granted)
        refreshListen()
    }

    @Suppress("DEPRECATION") // startActivityForResult: the result is read on resume, not from the callback
    override fun request(permission: Permission, activity: ComponentActivity) {
        val pkg = Uri.parse("package:${app.packageName}")
        fun open(action: String, data: Uri? = pkg) = runCatching { activity.startActivity(Intent(action, data)) }
            .recoverCatching { activity.startActivity(Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS, pkg)) }

        fun ask(p: String) {
            // asked before and the user ticked "don't ask again": only the settings page can change it now
            if (Prefs.asked(p) && !activity.shouldShowRequestPermissionRationale(p)) {
                open(Settings.ACTION_APPLICATION_DETAILS_SETTINGS)
            } else {
                Prefs.markAsked(p)
                activity.requestPermissions(arrayOf(p), permission.ordinal)
            }
        }

        fun askRole(name: String) {
            val rm = app.getSystemService(RoleManager::class.java)
            if (rm.isRoleAvailable(name) && !rm.isRoleHeld(name)) activity.startActivityForResult(rm.createRequestRoleIntent(name), permission.ordinal)
        }
        when (permission) {
            Permission.PHONE -> ask(Manifest.permission.READ_PHONE_STATE)
            Permission.CALL_SCREENING -> askRole(RoleManager.ROLE_CALL_SCREENING)
            // never asked for any more: a redirection app can cancel calls on a slow phone (#32)
            Permission.CALL_REDIRECTION -> {}
            @Suppress("DEPRECATION")
            Permission.OUTGOING_CALLS -> ask(Manifest.permission.PROCESS_OUTGOING_CALLS)
            Permission.NOTIFICATIONS ->
                if (Build.VERSION.SDK_INT >= 33 && !has(Manifest.permission.POST_NOTIFICATIONS)) {
                    ask(Manifest.permission.POST_NOTIFICATIONS)
                } else {
                    runCatching { activity.startActivity(Intent(Settings.ACTION_APP_NOTIFICATION_SETTINGS).putExtra(Settings.EXTRA_APP_PACKAGE, app.packageName)) }
                }
            Permission.OVERLAY -> open(Settings.ACTION_MANAGE_OVERLAY_PERMISSION)
            Permission.USAGE_ACCESS -> open(Settings.ACTION_USAGE_ACCESS_SETTINGS, null)
            Permission.FULL_SCREEN -> if (Build.VERSION.SDK_INT >= 34) open(Settings.ACTION_MANAGE_APP_USE_FULL_SCREEN_INTENT)
            Permission.BATTERY -> open(Settings.ACTION_REQUEST_IGNORE_BATTERY_OPTIMIZATIONS)
            Permission.MICROPHONE -> ask(Manifest.permission.RECORD_AUDIO)
            // Android 13+ greys the switch out for sideloaded apps until "Allow restricted settings" in App info (B shows the steps)
            Permission.ACCESSIBILITY -> open(Settings.ACTION_ACCESSIBILITY_SETTINGS, null)
            Permission.SMS -> ask(Manifest.permission.SEND_SMS)
            Permission.CALL_PHONE -> ask(Manifest.permission.CALL_PHONE)
            Permission.DO_NOT_DISTURB -> open(Settings.ACTION_NOTIFICATION_POLICY_ACCESS_SETTINGS, null)
        }
    }

    // ------------------------------------------------------------------ events socket
    private var socket: WebSocket? = null
    private var retries = 0
    private var wanted = false

    private val heartbeat = object : Runnable {
        override fun run() {
            socket?.send("hb") // tells the engine the app is alive: family see the green dot
            main.postDelayed(this, 20_000)
        }
    }

    /** Opens `/ws/events` for this account and keeps it open (with backoff) until [disconnect]. */
    fun connect() {
        wanted = true
        if (socket != null) return
        val cid = Prefs.customerId ?: return
        val url = Prefs.server.replaceFirst(Regex("^http"), "ws") + "/ws/events?topics=app:$cid"
        socket = Api.http.newWebSocket(Api.request("").url(url).build(), object : WebSocketListener() {
            override fun onOpen(webSocket: WebSocket, response: Response) {
                retries = 0
                scope.launch { runCatching { refresh() } } // catch up on anything missed while it was closed
            }

            override fun onMessage(webSocket: WebSocket, text: String) {
                main.post { onEvent(text) }
            }

            override fun onFailure(webSocket: WebSocket, t: Throwable, response: Response?) {
                Log.w(TAG, "events dropped: $t")
                main.post { reconnect(webSocket) }
            }

            override fun onClosed(webSocket: WebSocket, code: Int, reason: String) {
                main.post { reconnect(webSocket) }
            }
        })
        main.removeCallbacks(heartbeat)
        main.postDelayed(heartbeat, 20_000)
    }

    fun disconnect() {
        wanted = false
        main.removeCallbacks(heartbeat)
        socket?.close(1000, "bye")
        socket = null
    }

    private fun reconnect(dead: WebSocket) {
        if (socket !== dead) return
        socket = null
        if (!wanted || !Prefs.signedIn) return
        main.postDelayed({ if (wanted) connect() }, minOf(30_000L, 1000L shl minOf(retries++, 5)))
    }

    private fun onEvent(text: String) {
        val e = try {
            JSONObject(text)
        } catch (x: Exception) {
            return
        }
        Bus.events.tryEmit(e) // the old screens still listen here until B replaces them
        try {
            when (e.optString("type")) {
                "call_check" -> takeCheck(parseCheck(e.getJSONObject("check")))
                "approval" -> {
                    val raw = e.getJSONObject("approval")
                    val a = parseApproval(raw)
                    _home.update { h ->
                        h?.copy(approvals = h.approvals.filterNot { it.id == a.id } + listOfNotNull(a.takeIf { it.status == "pending" }))
                    }
                    if (a.status == "pending") Notify.approval(app, raw)
                }
                "spoof_alert" -> _events.tryEmit(AppEvent.SpoofAlert(e.optString("label").ifEmpty { e.optString("by") }, ms(e.optDouble("at"))))
                "scam" -> _home.update { it?.copy(scam = e.obj("scam")?.let { s -> parseScam(s) }) }
                "family_alarm" -> {
                    val a = FamilyAlarmUi(
                        e.optString("from"), e.optString("label"),
                        ScamType.entries.firstOrNull { it.wire == e.optString("scam_type") } ?: ScamType.UNKNOWN, ms(e.optDouble("at")),
                    )
                    _alarm.value = a
                    _events.tryEmit(AppEvent.FamilyAlarm(a.memberId, a.label, a.type, a.at))
                    Notify.familyAlarm(app, a)
                }
                "family_alarm_ack" -> alarmAcks.tryEmit(e.optString("by"))
                "family_alarm_cleared" -> {
                    val reason = FalseAlarmReason.entries.firstOrNull { it.wire == e.optString("reason") } ?: FalseAlarmReason.NOT_A_SCAM
                    val from = e.optString("from")
                    _alarm.update { a -> if (a?.memberId == from) a.copy(cleared = reason) else a }
                    _events.tryEmit(AppEvent.FamilyAlarmCleared(from, e.optString("label"), reason, ms(e.optDouble("at"))))
                    Notify.familyAlarmCleared(app, e.optString("label"))
                }
                "family_request" -> {
                    _events.tryEmit(AppEvent.FamilyRequest(e.optString("customer_id"), e.optString("name")))
                    Notify.news(app, "${e.optString("name")} wants to join your family", "Open the app to confirm. Only accept people you know in person.")
                    scope.launch { runCatching { refresh() } }
                }
                "family_joined" -> {
                    _events.tryEmit(AppEvent.FamilyJoined(e.optString("customer_id"), e.optString("name")))
                    Notify.news(app, "You're now family with ${e.optString("name")}", "You can check with each other when someone calls saying they're family.")
                    scope.launch { runCatching { refresh() } }
                }
                "online" -> {
                    val id = e.optString("member")
                    val online = e.optBoolean("online")
                    _home.update { h -> h?.copy(family = h.family.map { if (it.id == id) it.copy(online = online) else it }) }
                }
            }
        } catch (x: Exception) {
            Log.w(TAG, "bad ${e.optString("type")} event: $x")
        }
    }

    // ------------------------------------------------------------------ JSON → data/Models.kt
    private fun ms(seconds: Double): Long = (seconds * 1000).toLong()

    private fun parseMe(o: JSONObject) = Me(
        id = o.getString("id"),
        name = o.getString("name"),
        mobile = o.getString("mobile"),
        lang = Lang.entries.firstOrNull { it.code == o.optString("lang") } ?: Lang.EN,
        channel = CheckChannel.entries.firstOrNull { it.wire == o.optString("check_channel") } ?: CheckChannel.RING,
        shareCallStatus = o.optBoolean("share_call_status", true),
        listenCalls = o.optBoolean("listen_calls", true),
        smsFallback = o.optBoolean("sms_fallback", true),
    )

    private fun parseMember(o: JSONObject) = Member(
        id = o.getString("id"),
        label = o.getString("label"),
        name = o.getString("name"),
        mobile = o.getString("mobile"),
        since = ms(o.optDouble("since", 0.0)),
        online = o.optBoolean("online"),
        newLink = o.optBoolean("new_link"),
        circle = if (o.optString("circle") == "work") Circle.WORK else Circle.FAMILY,
    )

    private fun parseJoin(o: JSONObject) = JoinRequest(o.getString("customer_id"), o.getString("name"), o.optString("label"))

    private fun parseCheck(o: JSONObject) = Check(
        id = o.getString("id"),
        callId = o.optString("call_id"),
        memberId = o.optString("member"),
        label = o.optString("label"),
        verdict = Verdict.entries.firstOrNull { it.wire == o.optString("verdict") } ?: Verdict.CANT_REACH,
        numberMatched = o.optBoolean("number_matched"),
        spoofSuspected = o.optBoolean("spoof_suspected"),
        ring = RingState.entries.firstOrNull { it.wire == o.optString("ring") } ?: RingState.NONE,
        createdAt = ms(o.optDouble("created_at", 0.0)),
        decidedAt = o.dbl("decided_at")?.let(::ms),
    )

    private fun parseScam(o: JSONObject, checks: List<Check> = _home.value?.checks.orEmpty()): Scam {
        val checkId = o.optString("check_id")
        // older engines left out the member: take it from the check the scam came from
        val member = o.str("member") ?: (checks + listOfNotNull(_call.value?.check)).firstOrNull { it.id == checkId }?.memberId.orEmpty()
        return Scam(
            checkId = checkId,
            memberId = member,
            label = o.optString("label"),
            reason = o.optString("reason", Verdict.NOT_THEM.wire),
            until = ms(o.optDouble("until", 0.0)),
        )
    }

    private fun parseApproval(o: JSONObject): Approval {
        val s = o.obj("summary") // the engine's older shape kept the words in a summary
        fun text(name: String) = o.str(name) ?: s?.str(name).orEmpty()
        return Approval(
            id = o.getString("id"),
            kind = ApprovalKind.entries.firstOrNull { it.wire == o.optString("kind") } ?: ApprovalKind.BANK_CALL,
            from = text("from"),
            question = text("question"),
            detail = text("detail"),
            challenge = o.optString("challenge"),
            channel = CheckChannel.entries.firstOrNull { it.wire == o.optString("deliver") } ?: CheckChannel.NOTIFY,
            expiresAt = ms(o.optDouble("expires_at", 0.0)),
            status = o.optString("status", "pending"),
        )
    }

    private fun parseHome(o: JSONObject): Home {
        val checks = o.optJSONArray("checks")?.objects()?.map(::parseCheck).orEmpty()
        return Home(
            // until engine #2 lands, the dev server sends the old "account" instead of "me"
            me = parseMe(o.obj("me") ?: o.getJSONObject("account")),
            family = o.getJSONArray("family").objects().map(::parseMember),
            joinRequests = o.optJSONArray("join_requests")?.objects()?.map(::parseJoin).orEmpty(),
            approvals = o.optJSONArray("approvals")?.objects()?.map(::parseApproval).orEmpty(),
            checks = checks,
            scam = o.obj("scam")?.let { parseScam(it, checks) },
        )
    }

    companion object {
        private const val TAG = "RealRepository"
    }
}
