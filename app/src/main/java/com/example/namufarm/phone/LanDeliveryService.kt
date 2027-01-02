package com.example.namufarm.phone

import android.app.Notification
import android.app.NotificationChannel
import android.app.NotificationManager
import android.app.PendingIntent
import android.app.Service
import android.content.BroadcastReceiver
import android.content.Context
import android.content.Intent
import android.content.pm.ServiceInfo
import android.net.ConnectivityManager
import android.net.Network
import android.net.NetworkCapabilities
import android.net.NetworkRequest
import android.os.Build
import android.os.Handler
import android.os.IBinder
import android.os.Looper
import androidx.core.app.NotificationCompat
import androidx.core.content.ContextCompat
import kotlinx.coroutines.CoroutineScope
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.SupervisorJob
import kotlinx.coroutines.cancel
import kotlinx.coroutines.launch
import kotlinx.coroutines.flow.collect
import org.json.JSONObject
import java.io.DataInputStream
import java.io.DataOutputStream
import java.net.DatagramPacket
import java.net.DatagramSocket
import java.net.InetSocketAddress
import java.net.ServerSocket
import java.net.Socket
import java.util.concurrent.atomic.AtomicBoolean

/** User-enabled connected-device session: follows Wi-Fi changes, no automatic composer or send. */
class LanDeliveryService : Service() {
    private val main = Handler(Looper.getMainLooper())
    private val scope = CoroutineScope(SupervisorJob() + Dispatchers.Main.immediate)
    private val networkManager by lazy { getSystemService(Context.CONNECTIVITY_SERVICE) as ConnectivityManager }
    private var binding: Binding? = null
    private var registered = false
    private var started = false
    private var lastAlert: String? = null
    private val callback = object : ConnectivityManager.NetworkCallback() {
        override fun onAvailable(network: Network) { main.post { reconcile() } }
        override fun onLost(network: Network) { main.post { reconcile() } }
        override fun onLinkPropertiesChanged(network: Network, properties: android.net.LinkProperties) { main.post { reconcile() } }
    }
    private val retry = object : Runnable {
        override fun run() {
            if (!started) return
            reconcile()
            main.postDelayed(this, 10_000)
        }
    }

    override fun onBind(intent: Intent?): IBinder? = null
    override fun onStartCommand(intent: Intent?, flags: Int, startId: Int): Int {
        if (intent?.action == STOP) {
            runCatching { LanDeliveryHub.initialize(this); LanDeliveryHub.setEnabled(false) }
            stopSelf()
            return START_NOT_STICKY
        }
        if (!LanDeliveryHub.isEnabled(this)) { stopSelf(); return START_NOT_STICKY }
        if (started) return START_STICKY
        try {
            channels()
            val notification = ongoing("Wi-Fi 연결 대기 중")
            if (Build.VERSION.SDK_INT >= 34)
                startForeground(ONGOING_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_CONNECTED_DEVICE)
            else startForeground(ONGOING_ID, notification)
            LanDeliveryHub.initialize(this)
            started = true
            networkManager.registerNetworkCallback(NetworkRequest.Builder()
                .addTransportType(NetworkCapabilities.TRANSPORT_WIFI).build(), callback)
            registered = true
            scope.launch {
                LanDeliveryHub.snapshots.collect { state ->
                    runCatching { notificationManager().notify(ONGOING_ID, ongoing(
                        if (state.serviceReady) "Wi-Fi 수신 대기 중" else "Wi-Fi 연결 대기 중")) }
                    val id = state.activeId
                    if (id == null) {
                        lastAlert = null
                        notificationManager().cancel(REQUEST_ID)
                    } else if (id != lastAlert) {
                        lastAlert = id
                        runCatching { notificationManager().notify(REQUEST_ID, NotificationCompat.Builder(this@LanDeliveryService, REQUEST_CHANNEL)
                            .setSmallIcon(android.R.drawable.ic_dialog_email)
                            .setContentTitle("나무팜 PC 발송 요청")
                            .setContentText("눌러 문자 또는 메일 내용을 확인해주세요.")
                            .setContentIntent(openScreen()).setAutoCancel(true)
                            .setVisibility(NotificationCompat.VISIBILITY_SECRET).build()) }
                    }
                }
            }
            retry.run()
            return START_STICKY
        } catch (_: Exception) {
            if (started) LanDeliveryHub.connection("", false, "연결 서비스를 시작하지 못했습니다.")
            stopSelf()
            return START_NOT_STICKY
        }
    }

    private fun reconcile() {
        if (!started) return
        val wifi = runCatching { lanWifi(this) }.getOrNull()
        val old = binding
        if (old != null && old.wifi == wifi && old.alive.get()) return
        old?.close()
        binding = null
        if (wifi == null) {
            LanDeliveryHub.connection("", false, "Wi-Fi 연결 대기 중 · 연결되면 자동으로 시작합니다.")
            return
        }
        try {
            val fresh = Binding(wifi)
            binding = fresh
            LanDeliveryHub.connection(wifi.ip.hostAddress.orEmpty(), true, "PC 자동 검색 및 연결 대기 중")
            fresh.start()
        } catch (_: Exception) {
            LanDeliveryHub.connection(wifi.ip.hostAddress.orEmpty(), false, "연결 준비 실패 · 자동 확인 중")
        }
    }

    private inner class Binding(val wifi: LanWifi) {
        val alive = AtomicBoolean(true)
        private val tcp = ServerSocket()
        private val udp = DatagramSocket(null)
        @Volatile private var accepted: Socket? = null
        init {
            try {
                tcp.reuseAddress = true
                tcp.bind(InetSocketAddress(wifi.ip, LAN_PORT))
                // Broadcast discovery and TCP use distinct transport sockets. No customer data in UDP.
                udp.reuseAddress = false
                udp.bind(InetSocketAddress(LAN_PORT))
            } catch (error: Exception) { close(); throw error }
        }

        fun start() {
            Thread({ tcpLoop() }, "NapiLanTcp").apply { isDaemon = true; start() }
            Thread({ discoveryLoop() }, "NapiLanDiscovery").apply { isDaemon = true; start() }
        }

        private fun tcpLoop() {
            try {
                while (alive.get()) {
                    tcp.accept().use { socket ->
                        accepted = socket
                        try {
                            if (!alive.get() || !wifi.contains(socket.inetAddress)) return@use
                            socket.soTimeout = 2000
                            val input = DataInputStream(socket.getInputStream())
                            val size = input.readInt()
                            require(size in 28..LAN_MAX_FRAME)
                            socket.soTimeout = 6000
                            val bytes = ByteArray(size).also(input::readFully)
                            val incoming = JSONObject(String(LanDeliveryHub.crypt(false, bytes, "request"), Charsets.UTF_8))
                            require(alive.get() && lanWifi(this@LanDeliveryService) == wifi)
                            val response = LanDeliveryHub.handle(incoming).put("challenge", incoming.getString("challenge"))
                            val wire = LanDeliveryHub.crypt(true, response.toString().toByteArray(Charsets.UTF_8), "response")
                            val output = DataOutputStream(socket.getOutputStream())
                            output.writeInt(wire.size); output.write(wire); output.flush()
                        } catch (_: Exception) { /* malformed or disconnected client, never send a message */ }
                        finally { accepted = null }
                    }
                }
            } catch (_: Exception) { /* binding changed */ }
            finally { close() }
        }

        private fun discoveryLoop() {
            try {
                val buffer = ByteArray(1024)
                while (alive.get()) {
                    val packet = DatagramPacket(buffer, buffer.size)
                    udp.receive(packet)
                    runCatching {
                        require(alive.get() && wifi.contains(packet.address) && packet.length >= 28 &&
                            lanWifi(this@LanDeliveryService) == wifi && LanDeliveryHub.snapshot.serviceReady)
                        val decoded = LanDeliveryHub.crypt(false, packet.data.copyOfRange(packet.offset, packet.offset + packet.length), "discover-request")
                        val query = JSONObject(String(decoded, Charsets.UTF_8))
                        require(query.getString("op") == "discover")
                        val challenge = query.getString("challenge")
                        require(challenge.matches(Regex("[0-9a-f]{32}")))
                        val answer = JSONObject().put("state", "ready").put("challenge", challenge).put("host", wifi.ip.hostAddress)
                        val encrypted = LanDeliveryHub.crypt(true, answer.toString().toByteArray(Charsets.UTF_8), "discover-response")
                        udp.send(DatagramPacket(encrypted, encrypted.size, packet.address, packet.port))
                    }
                }
            } catch (_: Exception) { /* binding changed */ }
            finally { close() }
        }

        fun close() {
            if (!alive.getAndSet(false)) return
            runCatching { accepted?.close() }
            runCatching { tcp.close() }
            runCatching { udp.close() }
        }
    }

    private fun notificationManager() = getSystemService(NotificationManager::class.java)
    private fun channels() {
        if (Build.VERSION.SDK_INT >= 26) {
            notificationManager().createNotificationChannel(NotificationChannel(CHANNEL, "나피 Wi-Fi 연결", NotificationManager.IMPORTANCE_LOW))
            notificationManager().createNotificationChannel(NotificationChannel(REQUEST_CHANNEL, "나피 발송 요청", NotificationManager.IMPORTANCE_HIGH))
        }
    }
    private fun openScreen(): PendingIntent = PendingIntent.getActivity(this, 38761,
        Intent(this, LanDeliveryActivity::class.java).addFlags(Intent.FLAG_ACTIVITY_NEW_TASK),
        PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)
    private fun ongoing(text: String): Notification = NotificationCompat.Builder(this, CHANNEL)
        .setContentTitle("나무팜 PC 연결 유지").setContentText(text)
        .setSmallIcon(android.R.drawable.stat_notify_sync).setOnlyAlertOnce(true).setOngoing(true)
        .setContentIntent(openScreen()).setVisibility(NotificationCompat.VISIBILITY_PRIVATE)
        .addAction(0, "연결 끄기", PendingIntent.getService(this, 38762,
            Intent(this, LanDeliveryService::class.java).setAction(STOP),
            PendingIntent.FLAG_UPDATE_CURRENT or PendingIntent.FLAG_IMMUTABLE)).build()

    override fun onDestroy() {
        started = false
        main.removeCallbacksAndMessages(null)
        if (registered) runCatching { networkManager.unregisterNetworkCallback(callback) }
        binding?.close()
        scope.cancel()
        runCatching { LanDeliveryHub.connection("", false, "PC 연결 중지") }
        notificationManager().cancel(REQUEST_ID)
        stopForeground(STOP_FOREGROUND_REMOVE)
        super.onDestroy()
    }

    companion object {
        private const val STOP = "com.example.namufarm.LAN_STOP"
        private const val CHANNEL = "napi_lan_connection"
        private const val REQUEST_CHANNEL = "napi_lan_requests"
        private const val ONGOING_ID = 38761
        private const val REQUEST_ID = 38762

        fun resumeIfEnabled(context: Context) {
            if (!LanDeliveryHub.isEnabled(context)) return
            runCatching { ContextCompat.startForegroundService(context, Intent(context, LanDeliveryService::class.java)) }
        }

        fun setEnabled(context: Context, enabled: Boolean) {
            if (runCatching { LanDeliveryHub.initialize(context); LanDeliveryHub.setEnabled(enabled) }.isFailure) {
                LanDeliveryHub.feedback("연결 설정 저장 실패 · 다시 시도해주세요.")
                return
            }
            if (enabled) {
                if (runCatching { ContextCompat.startForegroundService(context, Intent(context, LanDeliveryService::class.java)) }.isFailure)
                    LanDeliveryHub.feedback("연결 서비스를 시작하지 못했습니다. 앱을 열고 다시 시도해주세요.")
            } else context.stopService(Intent(context, LanDeliveryService::class.java))
        }
    }
}

class LanDeliveryRestartReceiver : BroadcastReceiver() {
    override fun onReceive(context: Context, intent: Intent) {
        if (intent.action == Intent.ACTION_BOOT_COMPLETED || intent.action == Intent.ACTION_MY_PACKAGE_REPLACED)
            LanDeliveryService.resumeIfEnabled(context)
    }
}
