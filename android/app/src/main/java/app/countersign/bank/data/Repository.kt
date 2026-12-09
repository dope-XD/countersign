package app.countersign.bank.data

import androidx.activity.ComponentActivity
import androidx.fragment.app.FragmentActivity
import kotlinx.coroutines.flow.SharedFlow
import kotlinx.coroutines.flow.StateFlow

/*
 * The only way screens (agent B) reach data and phone features (agent C).
 * Contract file: only agent A edits it, through a contract-change issue.
 *
 * Suspend functions throw an Exception whose message can be shown to the user as is.
 */
interface Repository {
    val signedIn: StateFlow<Boolean>

    /** Null until the first load after sign-in. Kept fresh from the events socket. */
    val home: StateFlow<Home?>

    /** The call on this phone right now, or null. */
    val call: StateFlow<LiveCall?>
    val permissions: StateFlow<Permissions>
    val events: SharedFlow<AppEvent>

    // ---- account
    suspend fun signUp(name: String, mobile: String, lang: Lang): Me

    suspend fun refresh()

    suspend fun setPrefs(lang: Lang? = null, channel: CheckChannel? = null, shareCallStatus: Boolean? = null): Me

    fun signOut()

    // ---- family
    suspend fun invite(): Invite

    /** [label] is what I call the person who invited me. */
    suspend fun join(code: String, label: String, circle: Circle = Circle.FAMILY)

    /** [label] is what I call the person joining. */
    suspend fun confirmJoin(customerId: String, label: String)

    suspend fun declineJoin(customerId: String)

    suspend fun removeMember(memberId: String)

    // ---- calls
    /** "Says they're family? Check": the user picked who the caller claims to be. */
    suspend fun check(memberId: String): Check

    /** Ring the member: "Is it you on Mummy's call?". */
    suspend fun ring(checkId: String): Check

    /** Open the dialer with the member's saved number. */
    fun callMember(memberId: String)

    /** "I understand" on the pay guard. */
    suspend fun dismissScam()

    // ---- this phone's owner answering a ring; yes = fingerprint or screen lock first
    suspend fun answer(approvalId: String, yes: Boolean, activity: FragmentActivity): Approval

    // ---- permissions: opens the system prompt or settings page; [permissions] updates when the user comes back
    fun request(permission: Permission, activity: ComponentActivity)

    // ---- the call listener (CONTRACT.md, "Call listener"). Defaults keep older implementations building.

    /** The family alarm showing on this phone ("Mummy may be on a scam call"), or null. Set by family_alarm / family_alarm_cleared. */
    val alarm: StateFlow<FamilyAlarmUi?> get() = NO_ALARM

    /** OK on the alarm screen. */
    fun dismissAlarm() {}

    /** The model pack (speech-to-text + voice check). */
    val modelState: StateFlow<ModelState> get() = NO_MODEL_NEEDED

    /** Download the model pack once; [modelState] reports progress. */
    suspend fun downloadModels() {}

    /**
     * The optional smarter check (pack part `llm`, ~2.6 GB, Wi-Fi only): an on-phone language model that reads a call
     * once it's at warn and writes the plain reason on the card. NOT_NEEDED on phones too small to run it.
     */
    val smartCheck: StateFlow<ModelState> get() = NO_MODEL_NEEDED

    /** Download the smarter check; [smartCheck] reports progress. Throws (with a message to show) off Wi-Fi. */
    suspend fun downloadSmartCheck() {}

    suspend fun setListening(listenCalls: Boolean? = null, smsFallback: Boolean? = null): Me = error("Not built yet.")

    /** "Alert family" on the call card: treat this call as a scam now and alarm the family. */
    suspend fun alertFamily() {}

    /**
     * Alert the family by themselves as soon as a call turns red, without a tap. Off: nothing goes to the family until
     * the user taps "Alert family". Stored on this phone; on by default.
     */
    val autoAlert: StateFlow<Boolean> get() = AUTO_ALERT_ON

    fun setAutoAlert(on: Boolean) {}

    /** With [autoAlert] on: also alert on the yellow card. Off by default (yellow shows on some genuine calls too). */
    val autoAlertWarn: StateFlow<Boolean> get() = AUTO_ALERT_WARN_OFF

    fun setAutoAlertWarn(on: Boolean) {}

    /**
     * "Not a scam" / "I know this caller" on a warn or scam card. For this call: risk goes to none, the listener
     * stays quiet, the pay guard goes off, the family gets family_alarm_cleared if they were alarmed, and one
     * ids-only feedback record is kept for human review.
     */
    suspend fun notAScam(reason: FalseAlarmReason) {}

    /** "Check a recording": an audio file the user picked, through the same on-phone pipeline as a call. */
    suspend fun checkRecording(uri: android.net.Uri): Analysis = error("Not built yet.")

    /** "Check a message": pasted or typed text (an SMS, a WhatsApp message, what a caller said). */
    suspend fun checkText(text: String): Analysis = error("Not built yet.")

    /** Open SMS (or WhatsApp) to this member with the prefilled "cut that call" message. */
    fun messageMember(memberId: String) {}
}

private val NO_MODEL_NEEDED = kotlinx.coroutines.flow.MutableStateFlow(ModelState(ModelStatus.NOT_NEEDED))
private val AUTO_ALERT_ON = kotlinx.coroutines.flow.MutableStateFlow(true)
private val AUTO_ALERT_WARN_OFF = kotlinx.coroutines.flow.MutableStateFlow(false)
private val NO_ALARM = kotlinx.coroutines.flow.MutableStateFlow<FamilyAlarmUi?>(null)

/** Which repository the app uses. FakeRepository until C's RealRepository lands. */
object Repo {
    var instance: Repository = FakeRepository()
}
