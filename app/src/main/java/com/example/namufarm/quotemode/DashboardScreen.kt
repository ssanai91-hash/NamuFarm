package com.example.namufarm.quotemode

import androidx.compose.foundation.background
import androidx.compose.foundation.clickable
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.verticalScroll
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.example.namufarm.data.OrderEntity
import com.example.namufarm.data.OrderProtocol
import com.example.namufarm.quotation.AndroidQuoteWorkflowStore
import com.example.namufarm.quotation.QuoteWorkflowRecord
import com.example.namufarm.quotation.CONFIRMED_QUOTE_STATES
import com.example.namufarm.quotation.CLOSED_QUOTE_STATES
import com.example.namufarm.ui.theme.NamuColors
import com.example.namufarm.viewmodel.CustomerInquiryState
import com.example.namufarm.viewmodel.ManagementUiState
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.withContext
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale
import java.util.TimeZone

private fun dashboardFormat(pattern: String) = SimpleDateFormat(pattern, Locale.KOREA).apply {
    timeZone = TimeZone.getTimeZone("Asia/Seoul")
    isLenient = false
}
private fun dashboardDay(order: OrderEntity): String? {
    val day = order.orderDate.take(10)
    return day.takeIf { it.matches(Regex("[0-9]{4}-[0-9]{2}-[0-9]{2}")) &&
        runCatching { dashboardFormat("yyyy-MM-dd").parse(it) != null }.getOrDefault(false) }
}
private fun dashboardActiveOrder(order: OrderEntity) =
    runCatching { OrderProtocol.status(order.status) in setOf("입금확인", "배송완료") }.getOrDefault(false)

internal fun dashboardOrderInPeriod(order: OrderEntity, period: String): Boolean {
    if (period == "all") return true
    if (!dashboardActiveOrder(order)) return false
    val day = dashboardDay(order) ?: return false
    val today = dashboardFormat("yyyy-MM-dd").format(Date())
    return if (period == "today") day == today
    else period == "month" && day.startsWith(today.take(7)) && day <= today
}

@Composable
internal fun DashboardScreen(inbox: InitialQuoteUiState, inquiry: CustomerInquiryState,
                             management: ManagementUiState, isActive: Boolean,
                             onOpen: (String) -> Unit) {
    val context = LocalContext.current
    val store = remember(context) { AndroidQuoteWorkflowStore(context) }
    var records by remember { mutableStateOf<List<QuoteWorkflowRecord>?>(null) }
    LaunchedEffect(isActive, inbox.requests, inbox.busy) {
        if (!isActive) return@LaunchedEffect
        records = try { withContext(Dispatchers.IO) { store.records() } }
        catch (e: CancellationException) { throw e }
        catch (_: Exception) { null }
    }
    val recordList = records
    val confirmedIds = recordList.orEmpty().filter { it.confirmedAt > 0 || it.revision > 0 }
        .map { it.request.requestId }.toSet()
    val pending = recordList.orEmpty().filter { it.confirmationPending ||
        (it.sharedDelivery != null && it.confirmedAt <= 0 && it.revision == 0) }.map { it.request }
    val newCount = if (inbox.dashboardCacheReady && recordList != null)
        (pending + inbox.requests.filter { it.status == "신규" }).distinctBy { it.requestId }
            .count { it.requestId !in confirmedIds } else null
    val byId = inbox.requests.associateBy { it.requestId }
    // The confirmed web-quote list is the payment queue. A locally saved direct
    // estimate is not proof of delivery, so it is not silently added here.
    val quoteCount = if (inbox.dashboardCacheReady && recordList != null) {
        val paidIds = recordList.filter { it.sharedPayment?.confirmed == true }.map { it.request.requestId }.toSet()
        val localIds = recordList.filter { (it.confirmedAt > 0 || it.revision > 0) &&
            (byId[it.request.requestId]?.status ?: it.request.status) !in CLOSED_QUOTE_STATES &&
            it.request.requestId !in paidIds }.map { it.request.requestId }
        (localIds + inbox.requests.filter { it.status in CONFIRMED_QUOTE_STATES &&
            it.requestId !in paidIds }.map { it.requestId }).distinct().size
    } else null
    val orderReady = management.dashboardOrdersReady && management.orderReadError == null
    val orders = management.todayOrders
    val shippingCount = if (orderReady) orders.count {
        runCatching { OrderProtocol.status(it.status) == "입금확인" }.getOrDefault(false)
    } else null
    val activeOrders = orders.filter(::dashboardActiveOrder)
    val amountsReady = orderReady && activeOrders.all { dashboardDay(it) != null }
    val today = if (amountsReady) activeOrders.filter { dashboardOrderInPeriod(it, "today") }
        .sumOf { it.totalPrice.toLong() } else null
    val month = if (amountsReady) activeOrders.filter { dashboardOrderInPeriod(it, "month") }
        .sumOf { it.totalPrice.toLong() } else null
    val inquiryCount = if (inquiry.dashboardLocalReady) inquiry.rows.count { it.status == "open" } else null
    val syncStatus = when {
        inbox.busy || inquiry.busy || management.orderSyncBusy -> "동기화 진행 중"
        inbox.message?.isError == true || management.lastSyncError != null || management.orderReadError != null ->
            "자료 확인 필요"
        management.pendingSyncCount > 0 || inbox.deferredCount > 0 -> "전송·확인 대기 있음"
        !inbox.dashboardCacheReady || !inquiry.dashboardLocalReady || !orderReady || recordList == null -> "로컬 자료 확인 중"
        else -> "현재 로컬 자료 기준"
    }
    fun count(value: Int?) = value?.let { String.format(Locale.KOREA, "%,d", it) + " 건" } ?: "—"
    fun won(value: Long?) = value?.let { String.format(Locale.KOREA, "%,d", it) + "원" } ?: "—"
    fun syncTime(at: Long?) = at?.let { dashboardFormat("MM-dd HH:mm").format(Date(it)) } ?: "미확인"
    Column(Modifier.fillMaxSize().background(NamuColors.dashboardBackground)
        .verticalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 20.dp),
        verticalArrangement = Arrangement.spacedBy(14.dp)) {
        Row(verticalAlignment = Alignment.CenterVertically) {
            Text("NAMUFARM", color = NamuColors.dashboardGreen, fontWeight = FontWeight.Bold,
                fontSize = 25.sp, modifier = Modifier.weight(1f))
            Text("오늘의 업무", color = NamuColors.dashboardMuted, fontSize = 16.sp)
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            DashboardTile("신규 견적", count(newCount), NamuColors.dashboardBlue, Modifier.weight(1f)) { onOpen("requests") }
            DashboardTile("입금 대기", count(quoteCount), NamuColors.dashboardAmber, Modifier.weight(1f)) { onOpen("quotes") }
        }
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            DashboardTile("배송 대기", count(shippingCount), NamuColors.dashboardRed, Modifier.weight(1f)) { onOpen("shipping") }
            DashboardTile("고객 문의", count(inquiryCount), NamuColors.dashboardGreen, Modifier.weight(1f)) { onOpen("inquiries") }
        }
        HorizontalDivider(color = NamuColors.dashboardLine)
        DashboardAmount("오늘 입금액", won(today)) { onOpen("today") }
        DashboardAmount("이번 달 판매액", won(month)) { onOpen("month") }
        HorizontalDivider(color = NamuColors.dashboardLine)
        Text(syncStatus, color = NamuColors.dashboardGreen, fontSize = 15.sp, fontWeight = FontWeight.Medium)
        Text("최근 확인  견적 ${syncTime(inbox.lastSyncAt)} · 문의 ${syncTime(inquiry.lastSyncAt)}\n관리 ${syncTime(management.lastMasterSyncAt)}",
            color = NamuColors.dashboardMuted, fontSize = 12.sp)
        Text("입금 대기는 확정된 웹 견적 기준", color = NamuColors.dashboardMuted, fontSize = 12.sp)
    }
}

@Composable
private fun DashboardTile(title: String, value: String, color: Color, modifier: Modifier, onOpen: () -> Unit) {
    Surface(modifier.heightIn(min = 104.dp).clickable(onClick = onOpen),
        shape = RoundedCornerShape(14.dp), color = NamuColors.dashboardTile) {
        Column(Modifier.padding(horizontal = 14.dp, vertical = 15.dp),
            verticalArrangement = Arrangement.spacedBy(7.dp)) {
            Text(title, color = NamuColors.dashboardMuted, fontSize = 17.sp)
            Text(value, color = color, fontWeight = FontWeight.Bold, fontSize = 27.sp, maxLines = 2)
        }
    }
}

@Composable
private fun DashboardAmount(title: String, value: String, onOpen: () -> Unit) {
    Row(Modifier.fillMaxWidth().heightIn(min = 48.dp).clickable(onClick = onOpen).padding(vertical = 6.dp),
        verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(12.dp)) {
        Text(title, color = NamuColors.dashboardMuted, fontSize = 16.sp, modifier = Modifier.weight(1f))
        Text(value, fontWeight = FontWeight.Bold, color = NamuColors.dashboardText, fontSize = 21.sp)
    }
}
