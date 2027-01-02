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
import com.example.namufarm.data.WebQuoteRequestEntity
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
private fun dashboardDay(order: OrderEntity, paymentDays: Map<String, String>): String? {
    val day = paymentDays[order.orderNumber] ?: order.orderDate.take(10)
    return day.takeIf { it.matches(Regex("[0-9]{4}-[0-9]{2}-[0-9]{2}")) &&
        runCatching { dashboardFormat("yyyy-MM-dd").parse(it) != null }.getOrDefault(false) }
}
private fun dashboardActiveOrder(order: OrderEntity) =
    runCatching { OrderProtocol.status(order.status) in setOf("입금확인", "배송완료") }.getOrDefault(false)

private fun dashboardCompletedOrder(order: OrderEntity) =
    runCatching { OrderProtocol.status(order.status) == "배송완료" }.getOrDefault(false)

/** today = money received today (payment date). month = this month's sales (completed orders by delivery date). */
internal fun dashboardOrderInPeriod(order: OrderEntity, period: String,
                                    paymentDays: Map<String, String> = emptyMap(),
                                    deliveryDays: Map<String, String> = emptyMap()): Boolean {
    if (period == "all") return true
    val counted = if (period == "month") dashboardCompletedOrder(order) else dashboardActiveOrder(order)
    if (!counted) return false
    // Old completed orders without a delivery time fall back to the payment/order date, as in Napi.
    val day = (if (period == "month") deliveryDays[order.orderNumber] else null)
        ?: dashboardDay(order, paymentDays) ?: return false
    val today = dashboardFormat("yyyy-MM-dd").format(Date())
    return if (period == "today") day == today
    else period == "month" && day.startsWith(today.take(7)) && day <= today
}

/** One display-only selection for the home cards and quote list. No state changes. */
internal data class DashboardQuoteSelection(
    val confirmedIds: Set<String>, val pendingIds: Set<String>,
    val requests: List<WebQuoteRequestEntity>, val payableIds: Set<String>
)
internal fun dashboardQuotes(requests: List<WebQuoteRequestEntity>,
                             records: List<QuoteWorkflowRecord>): DashboardQuoteSelection {
    val confirmed = records.filter { it.confirmedAt > 0 || it.revision > 0 }
    val confirmedIds = confirmed.map { it.request.requestId }.toSet()
    val pending = records.filter { it.confirmationPending ||
        (it.sharedDelivery != null && it.confirmedAt <= 0 && it.revision == 0) }.map { it.request }
    val pendingIds = pending.map { it.requestId }.toSet()
    val paidIds = records.filter { it.sharedPayment?.confirmed == true }.map { it.request.requestId }.toSet()
    val byId = requests.associateBy { it.requestId }
    val localPayable = confirmed.filter {
        (byId[it.request.requestId]?.status ?: it.request.status) !in CLOSED_QUOTE_STATES
    }.map { it.request.requestId }
    val remotePayable = requests.filter { it.status in CONFIRMED_QUOTE_STATES &&
        it.requestId !in confirmedIds && it.requestId !in pendingIds }.map { it.requestId }
    return DashboardQuoteSelection(confirmedIds, pendingIds,
        (pending + requests.filter { it.status == "신규" }).distinctBy { it.requestId }
            .filter { it.requestId !in confirmedIds }.sortedByDescending { it.sequence },
        (localPayable + remotePayable).toSet() - paidIds)
}

/** Exact local rows only. Different local records linked to one server ID need review. */
internal fun dashboardOrderConflict(orders: List<OrderEntity>, labels: Map<String, String>): Boolean =
    orders.distinct().groupBy { labels[it.orderNumber]?.takeIf(String::isNotBlank) ?: it.orderNumber }
        .values.any { it.size > 1 }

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
    val quoteSelection = recordList?.let { dashboardQuotes(inbox.requests, it) }
    val newCount = if (inbox.dashboardCacheReady) quoteSelection?.requests?.size else null
    // Direct estimates that are only saved, not confirmed as sent, remain separate.
    val quoteCount = if (inbox.dashboardCacheReady) quoteSelection?.payableIds?.size else null
    val orders = management.todayOrders.distinct()
    val duplicates = dashboardOrderConflict(orders, management.orderLabels)
    val orderReady = management.dashboardOrdersReady && management.orderReadError == null && !duplicates
    val shippingCount = if (orderReady) orders.count {
        runCatching { OrderProtocol.status(it.status) == "입금확인" }.getOrDefault(false)
    } else null
    val activeOrders = orders.filter(::dashboardActiveOrder)
    val paymentDays = management.dashboardPaymentDays
    val amountsReady = orderReady && !management.dashboardPaymentReadError &&
        activeOrders.all { dashboardDay(it, paymentDays) != null }
    val today = if (amountsReady) activeOrders.filter { dashboardOrderInPeriod(it, "today", paymentDays) }
        .sumOf { it.totalPrice.toLong() } else null
    val month = if (amountsReady) activeOrders.filter { dashboardOrderInPeriod(it, "month", paymentDays, management.dashboardDeliveryDays) }
        .sumOf { it.totalPrice.toLong() } else null
    val inquiryCount = if (inquiry.dashboardLocalReady) inquiry.rows.count { it.status == "open" } else null
    val syncStatus = when {
        inbox.busy || inquiry.busy || management.orderSyncBusy -> "동기화 진행 중"
        duplicates -> "중복 주문 연결 확인 필요 · 집계 보류"
        management.dashboardPaymentReadError -> "입금일·배송완료일 기록 확인 필요 · 금액 집계 보류"
        inbox.message?.isError == true || management.lastSyncError != null || management.orderReadError != null ->
            "자료 확인 필요"
        management.pendingSyncCount > 0 || inbox.deferredCount > 0 || inquiry.operations.isNotEmpty() ->
            "전송 대기 ${management.pendingSyncCount}건 · 견적 확인 ${inbox.deferredCount}건 · 문의 확인 ${inquiry.operations.size}건"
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
        DashboardAmount("이번 달 매출", won(month)) { onOpen("month") }
        HorizontalDivider(color = NamuColors.dashboardLine)
        Text(syncStatus, color = if (duplicates || management.dashboardPaymentReadError || inbox.message?.isError == true || management.lastSyncError != null || management.orderReadError != null) NamuColors.dashboardRed else NamuColors.dashboardGreen, fontSize = 15.sp, fontWeight = FontWeight.Medium)
        Text("최근 확인  견적 ${syncTime(inbox.lastSyncAt)} · 문의 ${syncTime(inquiry.lastSyncAt)}\n관리 ${syncTime(management.lastMasterSyncAt)}",
            color = NamuColors.dashboardMuted, fontSize = 12.sp)
        Row(horizontalArrangement = Arrangement.spacedBy(10.dp)) {
            DashboardShortcut(if (management.estimateCart.isNotEmpty()) "견적 이어서" else "직접 견적",
                Modifier.weight(1f)) { onOpen("direct-quote") }
            DashboardShortcut("저장 견적", Modifier.weight(1f)) { onOpen("saved-quotes") }
        }
        DashboardShortcut("PC 문자·메일 연결", Modifier.fillMaxWidth()) {
            context.startActivity(android.content.Intent(context, com.example.namufarm.phone.LanDeliveryActivity::class.java))
        }
        Text("입금 대기는 확정된 웹 견적 기준 · 이번 달 매출은 배송완료일 기준", color = NamuColors.dashboardMuted, fontSize = 12.sp)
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

@Composable
private fun DashboardShortcut(title: String, modifier: Modifier, onOpen: () -> Unit) {
    Surface(modifier.heightIn(min = 48.dp).clickable(onClick = onOpen),
        shape = RoundedCornerShape(10.dp), color = NamuColors.dashboardTile,
        border = androidx.compose.foundation.BorderStroke(1.dp, NamuColors.dashboardLine)) {
        Box(Modifier.padding(horizontal = 8.dp, vertical = 12.dp), contentAlignment = Alignment.Center) {
            Text(title, color = NamuColors.dashboardGreen, fontWeight = FontWeight.SemiBold, fontSize = 15.sp)
        }
    }
}
