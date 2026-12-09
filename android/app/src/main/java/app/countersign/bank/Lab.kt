package app.countersign.bank

import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import okhttp3.Request
import org.json.JSONObject

/**
 * The laptop check (engine/lab.py): a laptop on the same Wi-Fi running a much larger AI-voice model (DF-Arena 1B on
 * its GPU) and speech-to-text. Once this phone is paired with it, every call's audio goes to the laptop from the first
 * second (ListenStream), not only after the phone's own check turns amber, because a calm, cloned voice that hasn't
 * said anything scammy yet is exactly what it is there to catch.
 *
 * Pairing: the laptop shows `countersign-lab://<address>:<port>?key=<key>` as a QR code; the key goes in `X-Lab-Key`.
 */
object Lab {
    data class Pairing(val server: String, val key: String)

    /** The pairing link from the laptop's QR code, or null if it isn't one. */
    fun parse(link: String): Pairing? {
        val u = runCatching { java.net.URI(link.trim()) }.getOrNull() ?: return null
        if (u.scheme != "countersign-lab" || u.host.isNullOrBlank()) return null
        val key = u.rawQuery.orEmpty().split("&").firstNotNullOfOrNull { it.split("=", limit = 2).takeIf { kv -> kv[0] == "key" }?.getOrNull(1) }
            ?.takeIf { it.length >= 16 && it.all { c -> c.isLetterOrDigit() || c == '-' || c == '_' } } ?: return null
        val port = if (u.port > 0) u.port else 8800
        return Pairing("http://${u.host}:$port", key)
    }

    val paired: Boolean get() = Prefs.labServer != null && Prefs.labKey != null

    fun pair(p: Pairing) {
        Prefs.labServer = p.server
        Prefs.labKey = p.key
    }

    fun unpair() {
        Prefs.labServer = null
        Prefs.labKey = null
    }

    /** A request to the paired laptop, with its key. */
    fun request(path: String): Request.Builder? {
        val s = Prefs.labServer ?: return null
        val k = Prefs.labKey ?: return null
        return Request.Builder().url(s + path).header("X-Lab-Key", k)
    }

    /** What the laptop says about itself: model and GPU, or null if it can't be reached / doesn't know this phone. */
    suspend fun health(): JSONObject? = withContext(Dispatchers.IO) {
        val r = request("/health")?.get()?.build() ?: return@withContext null
        runCatching {
            Api.http.newCall(r).execute().use { res -> if (res.isSuccessful) JSONObject(res.body!!.string()) else null }
        }.getOrNull()?.takeIf { it.optBoolean("ok") && it.has("model") }
    }
}
