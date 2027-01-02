package com.example.namufarm.phone

import android.Manifest
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.os.Build
import android.os.Bundle
import android.util.Base64
import androidx.activity.ComponentActivity
import androidx.activity.compose.setContent
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Modifier
import androidx.compose.ui.unit.dp
import androidx.core.content.FileProvider
import com.example.namufarm.ui.theme.NamuTheme
import org.json.JSONObject
import java.io.File

/** User review screen; background service owns network connections and durable receipts. */
class LanDeliveryActivity : ComponentActivity() {
    private val notificationPermission = registerForActivityResult(ActivityResultContracts.RequestPermission()) {
        // Even when denied, the explicitly enabled service can run; user must open this screen for requests.
        LanDeliveryService.setEnabled(this, true)
        if (!it) LanDeliveryHub.feedback("알림 권한이 없어 새 요청은 앱에서 직접 확인해야 합니다.")
    }

    override fun onCreate(savedInstanceState: Bundle?) {
        super.onCreate(savedInstanceState)
        window.addFlags(android.view.WindowManager.LayoutParams.FLAG_SECURE)
        LanDeliveryHub.initialize(this)
        LanDeliveryService.resumeIfEnabled(this)
        setContent {
            NamuTheme {
                val current by LanDeliveryHub.snapshots.collectAsState()
                var showKey by remember { mutableStateOf(false) }
                var answer by remember { mutableStateOf("") }
                var answerId by remember { mutableStateOf<String?>(null) }
                Surface(Modifier.fillMaxSize()) {
                    Column(Modifier.fillMaxSize().statusBarsPadding().navigationBarsPadding()
                        .verticalScroll(rememberScrollState()).padding(20.dp),
                        verticalArrangement = Arrangement.spacedBy(12.dp)) {
                        Text("PC 문자·메일 연결", style = MaterialTheme.typography.headlineSmall)
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.SpaceBetween) {
                            Text("자동 Wi-Fi 연결")
                            Switch(checked = current.enabled, onCheckedChange = { enabled ->
                                if (enabled && Build.VERSION.SDK_INT >= 33 &&
                                    checkSelfPermission(Manifest.permission.POST_NOTIFICATIONS) != PackageManager.PERMISSION_GRANTED)
                                    notificationPermission.launch(Manifest.permission.POST_NOTIFICATIONS)
                                else LanDeliveryService.setEnabled(this@LanDeliveryActivity, enabled)
                            })
                        }
                        Text(if (current.address.isEmpty()) "Wi-Fi 연결 대기" else "Wi-Fi 주소: ${current.address}")
                        Text(current.feedback)
                        if (current.enabled && !current.serviceReady) {
                            OutlinedButton(onClick = { LanDeliveryService.resumeIfEnabled(this@LanDeliveryActivity) }) {
                                Text("연결 다시 확인")
                            }
                        }
                        OutlinedButton(onClick = { showKey = !showKey }) {
                            Text(if (showKey) "연결키 숨기기" else "최초 연결키 보기")
                        }
                        if (showKey) {
                            androidx.compose.foundation.text.selection.SelectionContainer { Text(LanDeliveryHub.pairingKey()) }
                        }
                        Text("최초 한 번 나피에 주소와 연결키를 등록하세요. 이후 같은 Wi-Fi에서 자동으로 다시 연결합니다. 알림 권한이 필요하며 발송은 직접 확인합니다.")
                        val payload = current.request
                        if (current.activeId != null) {
                            HorizontalDivider()
                            Text("PC 발송 요청", style = MaterialTheme.typography.titleLarge)
                            if (payload != null) {
                                Text("받는 사람: " + payload.optString("recipient"))
                                if (payload.optString("channel") == "email") Text(payload.optString("subject"))
                                Text(payload.optString("body"))
                                if (payload.has("attachmentName")) Text("첨부: " + payload.optString("attachmentName"))
                            } else Text("이전 요청 내용은 저장하지 않았습니다. 실제 발송 내역을 확인해주세요.")
                            if (current.activeState == "waiting" && payload != null) {
                                Button(onClick = { openComposer(payload) }, modifier = Modifier.fillMaxWidth()) {
                                    Text(if (payload.optString("channel") == "sms") "문자 앱 열기" else "메일 앱 열기")
                                }
                            }
                            if (current.activeState == "opened") {
                                Button(onClick = { answerId = current.activeId; answer = "sent" }, modifier = Modifier.fillMaxWidth()) {
                                    Text("실제로 발송했어요")
                                }
                            }
                            OutlinedButton(onClick = { answerId = current.activeId; answer = "cancelled" }, modifier = Modifier.fillMaxWidth()) {
                                Text("아직 발송하지 않았어요 · 취소")
                            }
                        }
                        OutlinedButton(onClick = { finish() }, modifier = Modifier.fillMaxWidth()) { Text("닫기") }
                    }
                    if (answer.isNotEmpty()) AlertDialog(
                        onDismissRequest = { answer = ""; answerId = null },
                        title = { Text("실제 발송 여부 확인") },
                        text = { Text(if (answer == "sent") "문자/메일 앱에서 실제 전송을 완료했나요?" else
                            "아직 발송하지 않았고, 열린 문자/메일 작성 화면도 취소했나요?") },
                        confirmButton = { TextButton(onClick = {
                            val id = answerId
                            val value = answer
                            answer = ""; answerId = null
                            if (id != null) runCatching { LanDeliveryHub.resolve(id, value) }
                                .onFailure { LanDeliveryHub.feedback("결과 저장 실패 · 다시 확인해주세요.") }
                        }) { Text("확인") } },
                        dismissButton = { TextButton(onClick = { answer = ""; answerId = null }) { Text("돌아가기") } }
                    )
                }
            }
        }
    }

    private fun openComposer(value: JSONObject) {
        val id = LanDeliveryHub.snapshot.activeId ?: return
        if (value.getString("id") != id) return
        val fingerprint = value.getString("fingerprint")
        try {
            val intent = if (value.getString("channel") == "sms") {
                smsComposeIntent(value.getString("recipient"), value.getString("body")) ?: error("문자 번호 확인")
            } else if (value.has("attachmentBase64")) {
                val folder = File(cacheDir, "quote-documents").apply { mkdirs() }
                val file = File(folder, "napi-lan-$id.pdf")
                file.writeBytes(Base64.decode(value.getString("attachmentBase64"), Base64.DEFAULT))
                val uri = FileProvider.getUriForFile(this, "$packageName.quote-files", file)
                Intent(Intent.ACTION_SEND).apply {
                    type = "application/pdf"
                    putExtra(Intent.EXTRA_EMAIL, arrayOf(value.getString("recipient")))
                    putExtra(Intent.EXTRA_SUBJECT, value.getString("subject"))
                    putExtra(Intent.EXTRA_TEXT, value.getString("body"))
                    putExtra(Intent.EXTRA_STREAM, uri)
                    clipData = android.content.ClipData.newRawUri("견적서", uri)
                    addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION)
                }.let { mail ->
                    val packages = packageManager.queryIntentActivities(Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:")),
                        PackageManager.MATCH_DEFAULT_ONLY).map { it.activityInfo.packageName }.distinct()
                    check(packages.isNotEmpty()) { "이메일 앱을 확인해주세요." }
                    val intents = packages.map { Intent(mail).setPackage(it) }
                    Intent.createChooser(intents.first(), "견적서 이메일 작성").apply {
                        if (intents.size > 1) putExtra(Intent.EXTRA_INITIAL_INTENTS, intents.drop(1).toTypedArray())
                    }
                }
            } else Intent(Intent.ACTION_SENDTO, Uri.parse("mailto:" + Uri.encode(value.getString("recipient")) + "?subject=" + Uri.encode(value.getString("subject")) + "&body=" + Uri.encode(value.getString("body")))).apply {
                putExtra(Intent.EXTRA_SUBJECT, value.getString("subject"))
                putExtra(Intent.EXTRA_TEXT, value.getString("body"))
            }
            LanDeliveryHub.markOpened(id, fingerprint)
            startActivity(intent)
            LanDeliveryHub.feedback("실제 전송 후 돌아와 발송 여부를 확인해주세요.")
        } catch (_: Exception) { LanDeliveryHub.feedback("작성 앱을 확인해주세요. 실제 발송 여부를 확인한 뒤 취소할 수 있습니다.") }
    }

}
