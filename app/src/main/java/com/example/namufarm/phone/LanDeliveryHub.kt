package com.example.namufarm.phone

import android.content.Context
import android.net.ConnectivityManager
import android.net.NetworkCapabilities
import android.util.AtomicFile
import android.util.Base64
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import org.json.JSONObject
import java.io.File
import java.net.Inet4Address
import java.security.SecureRandom
import javax.crypto.Cipher
import javax.crypto.spec.GCMParameterSpec
import javax.crypto.spec.SecretKeySpec

internal const val LAN_PORT = 38761
internal const val LAN_MAX_FRAME = 3_100_000
private val idPattern = Regex("[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}")
private val fingerprintPattern = Regex("[0-9a-f]{64}")

internal data class LanWifi(val ip: Inet4Address, val prefix: Int) {
    fun contains(other: java.net.InetAddress): Boolean {
        if (other !is Inet4Address || prefix !in 1..32) return false
        val mask = (0xffffffffL shl (32 - prefix)) and 0xffffffffL
        fun number(a: Inet4Address) = a.address.fold(0L) { n, b -> (n shl 8) or (b.toLong() and 255L) }
        return (number(ip) and mask) == (number(other) and mask)
    }
}

internal fun lanWifi(context: Context): LanWifi? {
    val manager = context.getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager
    return manager.allNetworks.firstNotNullOfOrNull { network ->
        if (manager.getNetworkCapabilities(network)?.hasTransport(NetworkCapabilities.TRANSPORT_WIFI) != true) null
        else manager.getLinkProperties(network)?.linkAddresses?.firstNotNullOfOrNull { link ->
            (link.address as? Inet4Address)?.takeIf { it.isSiteLocalAddress && !it.isLoopbackAddress }
                ?.let { LanWifi(it, link.prefixLength) }
        }
    }
}

internal data class LanSnapshot(
    val activeId: String? = null, val activeState: String = "", val request: JSONObject? = null,
    val address: String = "", val feedback: String = "연결 대기", val enabled: Boolean = false,
    val serviceReady: Boolean = false
)

/** Single process owner for receipts and transient customer data. No UI is launched by a network packet. */
internal object LanDeliveryHub {
    private val random = SecureRandom()
    private lateinit var context: Context
    private lateinit var key: ByteArray
    private lateinit var journal: File
    private var initialized = false
    private val mutable = MutableStateFlow(LanSnapshot())
    val snapshots = mutable.asStateFlow()
    val snapshot get() = mutable.value

    @Synchronized fun initialize(ctx: Context) {
        if (initialized) return
        context = ctx.applicationContext
        journal = File(context.noBackupFilesDir, "napi_lan_receipts").apply { mkdirs() }
        key = loadKey()
        val old = journal.listFiles()?.asSequence()?.filter { idPattern.matches(it.name) }
            ?.mapNotNull { readReceipt(it.name) }
            ?.firstOrNull { it.optString("state") in setOf("waiting", "opened") }
        mutable.value = LanSnapshot(activeId = old?.optString("id"), activeState = old?.optString("state").orEmpty(),
            enabled = isEnabled(context),
            feedback = if (old != null) "이전 발송 요청 결과를 확인해주세요." else "연결 대기")
        File(context.cacheDir, "quote-documents").listFiles()?.forEach { file ->
            val id = file.name.removePrefix("napi-lan-").removeSuffix(".pdf")
            if (file.name.startsWith("napi-lan-") && file.name.endsWith(".pdf") && idPattern.matches(id) &&
                System.currentTimeMillis() - file.lastModified() > 86_400_000L &&
                readReceipt(id)?.optString("state") in setOf("sent", "cancelled")) file.delete()
        }
        initialized = true
    }

    fun isEnabled(ctx: Context): Boolean = File(ctx.noBackupFilesDir, "napi_lan_enabled").isFile

    @Synchronized fun setEnabled(enabled: Boolean) {
        val marker = File(context.noBackupFilesDir, "napi_lan_enabled")
        if (enabled) {
            if (!marker.exists()) check(marker.createNewFile())
        } else if (marker.exists()) check(marker.delete())
        mutable.value = snapshot.copy(enabled = enabled)
    }

    @Synchronized fun connection(address: String, ready: Boolean, message: String) {
        mutable.value = snapshot.copy(address = address, serviceReady = ready, feedback = message)
    }

    @Synchronized fun feedback(message: String) { mutable.value = snapshot.copy(feedback = message) }

    fun pairingKey(): String = key.joinToString("") { "%02x".format(it.toInt() and 255) }

    private fun loadKey(): ByteArray {
        val file = AtomicFile(File(context.noBackupFilesDir, "napi_lan_key"))
        if (file.baseFile.exists()) return file.readFully().also { require(it.size == 32) }
        val value = ByteArray(32).also(random::nextBytes)
        val stream = file.startWrite()
        try { stream.write(value); file.finishWrite(stream) }
        catch (error: Exception) { file.failWrite(stream); throw error }
        return value
    }

    fun crypt(encrypt: Boolean, input: ByteArray, direction: String): ByteArray {
        val nonce = if (encrypt) ByteArray(12).also(random::nextBytes) else input.copyOfRange(0, 12)
        val cipher = Cipher.getInstance("AES/GCM/NoPadding")
        cipher.init(if (encrypt) Cipher.ENCRYPT_MODE else Cipher.DECRYPT_MODE,
            SecretKeySpec(key, "AES"), GCMParameterSpec(128, nonce))
        cipher.updateAAD("NAPI-LAN-v1/$direction".toByteArray(Charsets.US_ASCII))
        return if (encrypt) nonce + cipher.doFinal(input) else cipher.doFinal(input, 12, input.size - 12)
    }

    private fun readReceipt(id: String): JSONObject? {
        val file = AtomicFile(File(journal, id))
        if (!file.baseFile.exists() && !File(journal, "$id.bak").exists()) return null
        return JSONObject(String(file.readFully(), Charsets.UTF_8))
    }

    private fun writeReceipt(id: String, fingerprint: String, state: String): JSONObject {
        val row = JSONObject().put("id", id).put("fingerprint", fingerprint).put("state", state)
        val file = AtomicFile(File(journal, id))
        val stream = file.startWrite()
        try { stream.write(row.toString().toByteArray(Charsets.UTF_8)); file.finishWrite(stream) }
        catch (error: Exception) { file.failWrite(stream); throw error }
        return row
    }

    @Synchronized fun handle(value: JSONObject): JSONObject {
        check(snapshot.enabled && snapshot.serviceReady)
        val op = value.getString("op")
        if (op == "ping") return JSONObject().put("state", "ready")
        require(op in setOf("send", "status", "cancel"))
        val id = value.getString("id").also { require(idPattern.matches(it)) }
        val fingerprint = value.getString("fingerprint").also { require(fingerprintPattern.matches(it)) }
        val prior = readReceipt(id)
        if (prior != null) {
            require(prior.getString("fingerprint") == fingerprint)
            // The PC may withdraw a request only before its composer was opened.
            if (op != "cancel" || prior.getString("state") != "waiting") return prior
            val withdrawn = writeReceipt(id, fingerprint, "cancelled")
            if (snapshot.activeId == id) mutable.value = snapshot.copy(activeId = null, activeState = "", request = null,
                feedback = "PC에서 취소한 발송 요청입니다. 보내지 않았습니다.")
            return withdrawn
        }
        // An authenticated absence check creates an irrevocable tombstone; delayed sends cannot reopen it.
        if (op != "send") return writeReceipt(id, fingerprint, "cancelled")
        val channel = value.getString("channel")
        val recipient = value.getString("recipient")
        val body = value.getString("body")
        require(channel in setOf("sms", "email") && body.isNotBlank())
        if (channel == "sms") require(normalizePhoneNumber(recipient) == recipient && body.length <= 1000)
        else {
            require(android.util.Patterns.EMAIL_ADDRESS.matcher(recipient).matches() && recipient.length <= 254 &&
                body.length <= 12000 && value.getString("subject").length in 1..160)
            if (value.has("attachmentBase64")) {
                val bytes = Base64.decode(value.getString("attachmentBase64"), Base64.DEFAULT)
                require(bytes.size in 5..(2 * 1024 * 1024) && String(bytes, 0, 5, Charsets.US_ASCII) == "%PDF-")
            }
        }
        // Durable receipt is the guard; never replace a previous unresolved request.
        if (snapshot.activeId != null) return JSONObject().put("id", id).put("state", "busy")
        val row = writeReceipt(id, fingerprint, "waiting")
        mutable.value = snapshot.copy(activeId = id, activeState = "waiting", request = value,
            feedback = "PC에서 발송 요청이 도착했습니다.")
        return row
    }

    @Synchronized fun markOpened(id: String, fingerprint: String) {
        check(snapshot.activeId == id && readReceipt(id)?.optString("state") == "waiting")
        writeReceipt(id, fingerprint, "opened")
        mutable.value = snapshot.copy(activeState = "opened", feedback = "실제 전송 후 돌아와 발송 여부를 확인해주세요.")
    }

    @Synchronized fun resolve(id: String, state: String) {
        check(snapshot.activeId == id && state in setOf("sent", "cancelled"))
        val previous = checkNotNull(readReceipt(id))
        val current = previous.getString("state")
        check(current == "opened" || (current == "waiting" && state == "cancelled"))
        writeReceipt(id, previous.getString("fingerprint"), state)
        mutable.value = snapshot.copy(activeId = null, activeState = "", request = null,
            feedback = if (state == "sent") "발송 확인 완료 · 나피에 결과 반영" else "취소 완료 · 나피에 결과 반영")
    }
}
