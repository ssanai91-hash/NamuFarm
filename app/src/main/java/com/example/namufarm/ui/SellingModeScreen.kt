package com.example.namufarm.ui

import com.example.namufarm.domain.order.freightTerms
import com.example.namufarm.quotemode.components.*
import com.example.namufarm.ui.theme.*
import android.content.Intent
import android.net.Uri
import android.widget.Toast
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.background
import androidx.compose.foundation.border
import androidx.compose.foundation.clickable
import androidx.compose.foundation.horizontalScroll
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.lazy.LazyColumn
import androidx.compose.foundation.lazy.items
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.outlined.*
import androidx.compose.material.icons.automirrored.filled.ArrowForward
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.filled.Close
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.platform.LocalContext
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import androidx.compose.ui.window.Dialog
import androidx.compose.ui.window.DialogProperties
import androidx.compose.runtime.saveable.rememberSaveable
import com.example.namufarm.ui.farm.SpecInputRow
import com.example.namufarm.ui.farm.SpecValue
import com.example.namufarm.ui.farm.SmallAdjust
import com.example.namufarm.ui.farm.SpecChoice
import com.example.namufarm.data.SellingDisplayRow
import com.example.namufarm.domain.order.ShippingCharge
import com.example.namufarm.viewmodel.ManagementViewModel
import androidx.compose.material.icons.filled.Delete
import com.example.namufarm.data.QuoteEntity
import com.example.namufarm.data.OrderEntity
import com.example.namufarm.data.OrderProtocol
import android.Manifest
import android.content.pm.PackageManager
import androidx.activity.compose.rememberLauncherForActivityResult
import androidx.activity.result.contract.ActivityResultContracts
import androidx.compose.material.icons.automirrored.filled.ArrowBack
import androidx.compose.material.icons.filled.ArrowBack
import androidx.core.content.ContextCompat
import androidx.lifecycle.viewmodel.compose.viewModel
import androidx.compose.ui.focus.FocusRequester
import androidx.compose.ui.focus.focusRequester
import com.example.namufarm.viewmodel.ManagementUiState
import com.example.namufarm.viewmodel.PendingSyncClearStep
import java.text.SimpleDateFormat
import java.util.Date
import java.util.Locale

data class ParsedSummaryItem(
    val species: String,
    val quality: String,
    val age: String,
    val size: String,
    val plantType: String,
    val qty: Int,
    val retailPrice: Int,
    val farmName: String,
    val wholesalePrice: Int
)

private fun orderStatusIs(order: OrderEntity, status: String): Boolean =
    runCatching { OrderProtocol.status(order.status) == status }.getOrDefault(false)

private fun saleListMatches(query: String, vararg fields: String): Boolean {
    val needle = query.trim().filterNot(Char::isWhitespace)
    if (needle.isEmpty()) return true
    return fields.any { field ->
        val normalized = field.filterNot(Char::isWhitespace)
        normalized.contains(needle, ignoreCase = true) ||
            (needle.replace("-", "").isNotEmpty() && normalized.replace("-", "").contains(needle.replace("-", ""), ignoreCase = true))
    }
}

@Composable
private fun SaleListSearch(query: String, onQuery: (String) -> Unit, hint: String) {
    OutlinedTextField(query, onQuery, modifier = Modifier.fillMaxWidth(), singleLine = true,
        placeholder = { Text(hint, fontSize = 14.sp) },
        trailingIcon = { if (query.isNotEmpty()) TextButton(onClick = { onQuery("") }) { Text("지우기") } },
        shape = RoundedCornerShape(12.dp))
}

@Composable
private fun PendingSyncDialog(
    state: ManagementUiState,
    onSync: () -> Unit,
    onClose: () -> Unit,
    onRequestClear: () -> Unit,
    onContinue: () -> Unit,
    onCancel: () -> Unit,
    onDelete: () -> Unit,
    onReviewOrder: (String) -> Unit
) {
    val step = state.pendingSyncClearStep
    if (step == PendingSyncClearStep.NONE) {
        AlertDialog(
            onDismissRequest = onClose,
            title = { Text("전송 대기") },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text("전송 대기 ${state.pendingSyncCount}건")
                    Text("농원·묘목 ${state.pendingMasterCount}건 / 재고 ${state.pendingInventoryCount}건 / 주문 ${state.pendingOrderCount}건", fontSize = 15.sp)
                    state.unlinkedOrders.take(20).forEach { number ->
                        TextButton(onClick = { onReviewOrder(number) }) { Text("기존 주문 연결 확인 · $number") }
                    }
                    state.blockedInventory.forEach { item ->
                        val name = item.species?.speciesName ?: "묘목 ${item.key.speciesId}"
                        val farm = item.farm?.farmName ?: "농원 ${item.key.farmId}"
                        Text("재고 · $name · $farm · ${item.pending.size}건\n" +
                            if (item.isUnlinked) "UNLINKED: 서버에 등록되지 않은 농원 또는 묘목" else "REJECTED: 서버가 받지 않았어요(숨긴 묘목·삭제된 농원 등)", fontSize = 15.sp)
                    }
                    val oldest = state.oldestPendingAt?.let {
                        SimpleDateFormat("yyyy-MM-dd HH:mm:ss", Locale.KOREA).format(Date(it))
                    } ?: "없음"
                    Text("가장 오래된 대기 시각: $oldest")
                    state.lastSyncError?.takeIf { it.isNotBlank() }?.let { Text("마지막 동기화 오류: $it", color = NamuColors.danger) }
                    state.orderReadError?.let { Text(it, color = NamuColors.danger) }
                }
            },
            confirmButton = {
                Column(horizontalAlignment = Alignment.End) {
                    Row(horizontalArrangement = Arrangement.spacedBy(8.dp), verticalAlignment = Alignment.CenterVertically) {
                        TextButton(onClick = onClose) { Text("닫기") }
                        Button(onClick = onSync, enabled = !state.orderSyncBusy && !state.isClearingPendingSync) { Text(if (state.orderSyncBusy) "동기화 중" else "다시 동기화") }
                    }
                    TextButton(onClick = onRequestClear, enabled = state.pendingSyncCount > 0 && !state.orderSyncBusy && !state.isClearingPendingSync) {
                        Text("문제 해결: 전송 대기 비우기", color = namuTone(0xFF888888), fontSize = 15.sp)
                    }
                }
            }
        )
    } else {
        val cancelFocus = remember { FocusRequester() }
        val first = step == PendingSyncClearStep.FIRST_CONFIRMATION
        val count = state.pendingSyncDeleteCount
        AlertDialog(
            onDismissRequest = { if (!state.isClearingPendingSync) onCancel() },
            title = { Text(if (first) "전송 대기 비우기" else "전송 대기 최종 확인") },
            text = {
                Text(if (first)
                    "아직 서버에 올라가지 않은 변경 ${count}건이 영구히 삭제됩니다.\n먼저 [다시 동기화]를 시도해 보세요."
                else "전송 대기 ${count}건을 백업한 뒤 영구히 삭제합니다. 계속하시겠습니까?")
            },
            confirmButton = {
                if (first) {
                    TextButton(onClick = onContinue, enabled = !state.orderSyncBusy) { Text("계속") }
                } else {
                    Button(
                        onClick = onDelete,
                        enabled = !state.isClearingPendingSync && !state.orderSyncBusy,
                        colors = ButtonDefaults.buttonColors(containerColor = MaterialTheme.colorScheme.error)
                    ) { Text("${count}건 삭제") }
                }
            },
            dismissButton = {
                TextButton(onClick = onCancel, enabled = !state.isClearingPendingSync,
                    modifier = Modifier.focusRequester(cancelFocus)) { Text("취소") }
                LaunchedEffect(step) { cancelFocus.requestFocus() }
            }
        )
    }
}

fun parseSummaryLine(line: String): ParsedSummaryItem? {
    val parts = line.split("|")

    return when {
        parts.size >= 9 -> {
            ParsedSummaryItem(
                species = parts[0],
                quality = parts[1],
                age = parts[2],
                size = parts[3],
                plantType = parts[4],
                qty = parts[5].toIntOrNull() ?: 0,
                retailPrice = parts[6].toIntOrNull() ?: 0,
                farmName = parts[7],
                wholesalePrice = parts[8].toIntOrNull() ?: 0
            )
        }
        parts.size >= 7 -> {
            // 예전 저장 포맷 호환
            ParsedSummaryItem(
                species = parts[0],
                quality = parts[1],
                age = parts[2],
                size = "",
                plantType = "",
                qty = parts[3].toIntOrNull() ?: 0,
                retailPrice = parts[4].toIntOrNull() ?: 0,
                farmName = parts[5],
                wholesalePrice = parts[6].toIntOrNull() ?: 0
            )
        }
        else -> null
    }
}

private fun isSellingItemInChosung(
    name: String,
    dbChosung: String?,
    target: String
): Boolean {
    if (!dbChosung.isNullOrBlank() && dbChosung == target) return true

    val firstChar = name.firstOrNull() ?: return false
    val charCode = firstChar.code

    if (charCode in 0xAC00..0xD7A3) {
        val chosungIndex = (charCode - 0xAC00) / (21 * 28)
        val chosungArray = arrayOf(
            "ㄱ", "ㄲ", "ㄴ", "ㄷ", "ㄸ", "ㄹ", "ㅁ", "ㅂ", "ㅃ",
            "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅉ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"
        )

        val calc = chosungArray.getOrNull(chosungIndex) ?: return false
        val normalized = when (calc) {
            "ㄲ" -> "ㄱ"
            "ㄸ" -> "ㄷ"
            "ㅃ" -> "ㅂ"
            "ㅆ" -> "ㅅ"
            "ㅉ" -> "ㅈ"
            else -> calc
        }

        return normalized == target
    }

    return false
}

private fun hasSellingItemsForChosung(
    allItems: List<SellingDisplayRow>,
    chosung: String
): Boolean {
    return allItems.any { item ->
        isSellingItemInChosung(
            name = item.speciesName,
            dbChosung = item.chosung,
            target = chosung
        )
    }
}

private fun shouldShowAge(age: String): Boolean {
    val normalized = age
        .trim()
        .replace("년생", "")
        .trim()

    val value = normalized.toFloatOrNull()
    return value == null || value > 0f
}

private fun shouldShowSize(size: String): Boolean {
    val normalized = size
        .trim()
        .replace("m", "")
        .trim()

    val value = normalized.toFloatOrNull()
    return value == null || value > 0f
}

private fun buildSpecText(
    quality: String? = null,
    age: String = "",
    size: String = "",
    plantType: String = "",
    separator: String = " / "
): String {
    val parts = mutableListOf<String>()

    if (!quality.isNullOrBlank()) parts.add(quality)
    if (age.isNotBlank() && shouldShowAge(age)) parts.add(age)
    if (size.isNotBlank() && shouldShowSize(size)) parts.add(size)
    if (plantType.isNotBlank()) parts.add(plantType)

    return parts.joinToString(separator)
}

@OptIn(ExperimentalMaterial3Api::class)
@Composable
fun SellingModeScreen(viewModel: ManagementViewModel, onNavigateToManagement: () -> Unit, isActive: Boolean = true,
                      dashboardTarget: String? = null, onDashboardOpened: () -> Unit = {}) {
    val uiState by viewModel.uiState.collectAsState()
    var showAllStock by rememberSaveable { mutableStateOf(true) }
    var stockSearch by rememberSaveable { mutableStateOf("") }
    val displayedStock = (if (showAllStock) uiState.allSellingInventory else uiState.filteredSellingInventory)
        .filter { namuSearchMatches(it.speciesName, stockSearch, it.farmName) }

    val context = LocalContext.current

    var showAddressSearch by remember { mutableStateOf(false) }
    var showPendingSyncDialog by remember { mutableStateOf(false) }

    //  1. 상태 변수들을 [무조건] 먼저 선언해야 해! (여기가 핵심)
    var showCartDialog by remember { mutableStateOf(false) }
    var showCallLogDialog by remember { mutableStateOf(false) } //  런처보다 무조건 위에 있어야 함!

    var shippingCharge by remember { mutableStateOf(ShippingCharge()) }
    val shippingFee = shippingCharge.fee
    val isPrepaid = shippingCharge.isPrepaid

    var showTodayQuotesDialog by remember { mutableStateOf(false) }
    var showTodayOrdersDialog by remember { mutableStateOf(false) }
    var savedQuoteSearch by rememberSaveable { mutableStateOf("") }
    var orderSearch by rememberSaveable { mutableStateOf("") }
    var orderFilter by rememberSaveable { mutableIntStateOf(0) }
    var dashboardPeriod by rememberSaveable { mutableStateOf("all") }
    var trackingTarget by remember { mutableStateOf<OrderEntity?>(null) }
    var trackingInput by rememberSaveable { mutableStateOf("") }
    var deliveryTarget by remember { mutableStateOf<OrderEntity?>(null) }
    var quoteToConfirmPayment by remember { mutableStateOf<QuoteEntity?>(null) }
    var convertingQuote by remember { mutableStateOf<String?>(null) }
    val activeNow by rememberUpdatedState(isActive)
    var showQuoteDetailDialog by remember { mutableStateOf(false) }
    var showQuickQuoteDialog by remember { mutableStateOf(false) }

    var showOrderDetailDialog by remember { mutableStateOf(false) }
    var showClearCartConfirm by remember { mutableStateOf(false) }

    var selectedQuote by remember { mutableStateOf<QuoteEntity?>(null) }
    var selectedOrder by remember { mutableStateOf<OrderEntity?>(null) }

    var showDeleteQuoteConfirm by remember { mutableStateOf(false) }
    var showDeleteOrderConfirm by remember { mutableStateOf(false) }
    var quoteToDelete by remember { mutableStateOf<QuoteEntity?>(null) }
    var orderToDelete by remember { mutableStateOf<OrderEntity?>(null) }
    var showRealDeleteOrderConfirm by remember { mutableStateOf(false) }


    //  2. 변수들이 다 만들어진 [그 다음에] 런처를 달아야 에러가 안 나!
    val callLogPermissionLauncher = rememberLauncherForActivityResult(
        ActivityResultContracts.RequestPermission()
    ) { isGranted: Boolean ->
        if (isGranted) {
            viewModel.fetchRecentCallLogs(context)
            showCallLogDialog = true // 위에서 이미 선언했으니 이제 완벽하게 인식함!
        } else {
            Toast.makeText(context, "통화 기록 권한을 허용해야 불러올 수 있습니다.", Toast.LENGTH_SHORT).show()
        }
    }

    //  3. 이제 원래 있던 LaunchedEffect들이 이어지면 됨
    LaunchedEffect(uiState.message, isActive) {
        if (isActive) uiState.message?.let {
            Toast.makeText(context, NamuMessage.fromLegacy(it).text, Toast.LENGTH_SHORT).show()
            viewModel.clearMessage()
        }
    }


    LaunchedEffect(dashboardTarget, isActive) {
        if (isActive && dashboardTarget == "direct-quote") {
            // An existing cart is resumed on the selling screen, never reset.
            if (uiState.estimateCart.isEmpty()) { viewModel.resetInput(); showQuickQuoteDialog = true }
            onDashboardOpened()
        } else if (isActive && dashboardTarget == "saved-quotes") {
            savedQuoteSearch = ""
            viewModel.loadTodayData()
            showTodayQuotesDialog = true
            onDashboardOpened()
        } else if (isActive && dashboardTarget in listOf("shipping", "today", "month")) {
            orderSearch = ""
            orderFilter = if (dashboardTarget == "shipping") 1 else 0
            dashboardPeriod = if (dashboardTarget == "shipping") "all" else dashboardTarget.orEmpty()
            showTodayOrdersDialog = true
            viewModel.loadTodayData()
            onDashboardOpened()
        }
    }
    Scaffold(
        topBar = {
            NamuTopBar("매매", if (uiState.orderSyncBusy) "동기화 중…" else masterSyncLabel(uiState.lastMasterSyncAt), onSync = { viewModel.syncDataWithGoogleSheet() }, concept = NamuConcept.SALE) {
                NamuTopBarButton("전화 안내", onClick = {
                    context.startActivity(Intent(context, com.example.namufarm.phone.WebsiteCallSettingsActivity::class.java))
                }, icon = Icons.Outlined.Phone)
                if (uiState.pendingSyncCount > 0 || uiState.lastSyncError != null || uiState.orderReadError != null) TextButton(onClick = { showPendingSyncDialog = true }) {
                    Text(if (uiState.pendingSyncCount > 0) "전송 대기 ${uiState.pendingSyncCount}건" else "동기화 확인", fontSize = 15.sp)
                }
            }
        },
        bottomBar = {
            if (uiState.estimateCart.isNotEmpty()) {
                val totalRetail = uiState.estimateCart.sumOf { it.item.retailPrice.toLong() * it.orderQuantity }
                Surface(Modifier.fillMaxWidth().padding(horizontal = 10.dp, vertical = 8.dp),
                    color = NamuColors.dark, shape = RoundedCornerShape(16.dp), shadowElevation = 10.dp) {
                    Row(Modifier.padding(12.dp), verticalAlignment = Alignment.CenterVertically,
                        horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                        Column(Modifier.weight(1f)) {
                            Text("장바구니 ${uiState.estimateCart.size}종 · ${String.format("%,d", uiState.estimateCart.sumOf { it.orderQuantity.toLong() })}주",
                                fontSize = 15.sp, color = Color(0xFFDCEFE2))
                            Text("${String.format("%,d", totalRetail)}원", fontSize = 19.sp, fontWeight = FontWeight.Bold, color = Color.White)
                        }
                        Button(onClick = { shippingCharge = ShippingCharge(); showCartDialog = true },
                            modifier = Modifier.heightIn(min = 48.dp), shape = RoundedCornerShape(12.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = NamuColors.accent, contentColor = NamuColors.onAccent)) {
                            Text("견적 보내기", fontSize = 15.sp, fontWeight = FontWeight.Bold)
                            Icon(Icons.AutoMirrored.Filled.ArrowForward, null, Modifier.size(20.dp))
                        }
                    }
                }
            }
        },
        contentWindowInsets = WindowInsets(0, 0, 0, 0), containerColor = NamuColors.background
    ) { padding ->
        Column(Modifier.fillMaxSize().padding(padding)) {
            if (uiState.orderSyncBusy) LinearProgressIndicator(Modifier.fillMaxWidth())
            Surface(color = NamuColors.surface) {
                Column(Modifier.padding(horizontal = 16.dp, vertical = 10.dp), verticalArrangement = Arrangement.spacedBy(10.dp)) {
                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                        listOf("저장 견적\n${uiState.todayQuotes.size}건" to {
                            viewModel.loadTodayData(); showTodayQuotesDialog = true
                        }, "신규 견적" to { viewModel.resetInput(); showQuickQuoteDialog = true },
                            "주문 내역\n${uiState.todayOrders.size}건" to {
                            dashboardPeriod = "all"; viewModel.loadTodayData(); showTodayOrdersDialog = true
                        }).forEach { (label, action) ->
                            OutlinedButton(onClick = action, modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                                shape = RoundedCornerShape(12.dp), contentPadding = PaddingValues(horizontal = 4.dp, vertical = 6.dp)) {
                                Text(label, fontSize = 15.sp, textAlign = TextAlign.Center)
                            }
                        }
                    }
                    TextField(value = stockSearch, onValueChange = { stockSearch = it }, singleLine = true,
                        placeholder = { Text("묘목 이름 · 초성 · 농원", fontSize = 16.sp) },
                        leadingIcon = { Icon(Icons.Outlined.Search, null, Modifier.size(20.dp)) },
                        colors = TextFieldDefaults.colors(focusedContainerColor = namuTone(0xFFF1F4F2), unfocusedContainerColor = namuTone(0xFFF1F4F2),
                            focusedIndicatorColor = Color.Transparent, unfocusedIndicatorColor = Color.Transparent),
                        shape = RoundedCornerShape(12.dp), modifier = Modifier.fillMaxWidth().heightIn(min = 48.dp))
                    NamuChosungRow(if (showAllStock) "전체" else uiState.selectedChosung, uiState.allSellingInventory.size,
                        onSelect = { initial ->
                            showAllStock = initial == "전체"
                            if (!showAllStock) viewModel.selectChosung(initial)
                        }, available = { hasSellingItemsForChosung(uiState.allSellingInventory, it) })
                }
            }
            LazyColumn(Modifier.weight(1f), contentPadding = PaddingValues(horizontal = 16.dp, vertical = 12.dp),
                verticalArrangement = Arrangement.spacedBy(8.dp)) {
                if (displayedStock.isEmpty()) item { NamuEmptyState("조건에 맞는 재고가 없어요") }
                items(displayedStock) { item ->
                    val cart = uiState.estimateCart.firstOrNull { it.item.farmId == item.farmId && it.item.speciesId == item.speciesId &&
                        it.item.age == item.age && it.item.quality == item.quality && it.item.size == item.size && it.item.plantType == item.plantType }
                    SellingItemRow(item, cart?.orderQuantity ?: 0) { quantity ->
                        if (uiState.estimateCart.isEmpty() && quantity > 0) viewModel.updateCustomerPhone("")
                        viewModel.updateCartQuantity(item, quantity)
                    }
                }
            }
        }
    }

    if (showPendingSyncDialog) {
        PendingSyncDialog(
            state = uiState,
            onSync = { viewModel.syncDataWithGoogleSheet() },
            onClose = { viewModel.cancelPendingSyncClear(); showPendingSyncDialog = false },
            onRequestClear = { viewModel.requestPendingSyncClear() },
            onContinue = { viewModel.continuePendingSyncClear() },
            onCancel = { viewModel.cancelPendingSyncClear() },
            onDelete = { viewModel.backupAndClearConfirmedPendingSync(context) },
            onReviewOrder = { number -> showPendingSyncDialog = false; viewModel.reviewOrderConnection(number) }
        )
    }

    //  1. 견적서 다이얼로그 (문자 전송 및 전화번호 입력 포함)
    if (showCartDialog) {
        Dialog(
            onDismissRequest = { showCartDialog = false },
            properties = DialogProperties(usePlatformDefaultWidth = false) // 화면 꽉 차게
        ) {
            Surface(
                modifier = Modifier.fillMaxSize().padding(16.dp),
                shape = RoundedCornerShape(16.dp),
                color = NamuColors.surface
            ) {
                Column(modifier = Modifier.fillMaxSize()) {
                    // 상단 헤더
                    Row(
                        modifier = Modifier.fillMaxWidth().background(namuTone(0xFFE8F5E9))
                            .padding(16.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(
                            " 나무팜 견적서",
                            fontSize = 20.sp,
                            fontWeight = FontWeight.ExtraBold,
                            color = NamuColors.primary
                        )
                        TextButton(onClick = { showClearCartConfirm = true }) { Text("비우기", color = NamuColors.danger) }
                        IconButton(onClick = { showCartDialog = false }) {
                            Icon(
                                Icons.Default.Close,
                                contentDescription = "닫기",
                                tint = namuTone(0xFF000000)
                            )
                        }
                    }

                    // 장바구니 리스트 (스크롤 구역)
                    Column(
                        modifier = Modifier.weight(1f).verticalScroll(rememberScrollState())
                            .padding(16.dp)
                    ) {
                        uiState.estimateCart.forEachIndexed { index, cartItem ->
                            val itemPrice = cartItem.item.retailPrice * cartItem.orderQuantity

                            val showAge = shouldShowAge(cartItem.item.age)
                            val showSize = shouldShowSize(cartItem.item.size)

                            Card(
                                modifier = Modifier.fillMaxWidth().padding(bottom = 12.dp),
                                colors = CardDefaults.cardColors(NamuColors.surface),
                                border = BorderStroke(0.5.dp, namuTone(0xFFEEEEEE))
                            ) {
                                Column(
                                    modifier = Modifier.fillMaxWidth().padding(14.dp)
                                ) {
                                    //  1줄: [묘목명] [품종뱃지] [년생뱃지] [주문량]
                                    Row(
                                        verticalAlignment = Alignment.CenterVertically,
                                        modifier = Modifier.fillMaxWidth()
                                    ) {
                                        Text(
                                            text = " ${cartItem.item.speciesName}",
                                            fontWeight = FontWeight.ExtraBold,
                                            fontSize = 16.sp,
                                            color = namuTone(0xFF000000)
                                        )
                                        Spacer(modifier = Modifier.width(8.dp))

                                        // 품종 뱃지 (년생과 동일한 14sp 적용)
                                        Text(
                                            text = cartItem.item.quality,
                                            fontSize = 15.sp,
                                            color = NamuColors.primary,
                                            fontWeight = FontWeight.Bold,
                                            modifier = Modifier
                                                .background(namuTone(0xFFFFF3E0), RoundedCornerShape(4.dp))
                                                .padding(horizontal = 6.dp, vertical = 2.dp)
                                        )

                                        if (showAge) {
                                            Spacer(modifier = Modifier.width(6.dp))
                                            Text(
                                                text = cartItem.item.age,
                                                fontSize = 15.sp,
                                                color = NamuColors.primary,
                                                fontWeight = FontWeight.Bold,
                                                modifier = Modifier
                                                    .background(namuTone(0xFFE8F5E9), RoundedCornerShape(4.dp))
                                                    .padding(horizontal = 6.dp, vertical = 2.dp)
                                            )
                                        }

                                        if (showSize) {
                                            Spacer(modifier = Modifier.width(6.dp))
                                            Text(
                                                text = cartItem.item.size,
                                                fontSize = 15.sp,
                                                color = NamuColors.primary,
                                                fontWeight = FontWeight.Bold,
                                                modifier = Modifier
                                                    .background(namuTone(0xFFE3F2FD), RoundedCornerShape(4.dp))
                                                    .padding(horizontal = 6.dp, vertical = 2.dp)
                                            )
                                        }

                                        Spacer(modifier = Modifier.width(6.dp))

                                        Text(
                                            text = cartItem.item.plantType,
                                            fontSize = 15.sp,
                                            color = NamuColors.primary,
                                            fontWeight = FontWeight.Bold,
                                            modifier = Modifier
                                                .background(namuTone(0xFFF3E5F5), RoundedCornerShape(4.dp))
                                                .padding(horizontal = 6.dp, vertical = 2.dp)
                                        )

                                        Spacer(modifier = Modifier.weight(1f))

                                        // 주문 수량
                                        Text(
                                            text = "${cartItem.orderQuantity}주",
                                            color = NamuColors.primary,
                                            fontWeight = FontWeight.ExtraBold,
                                            fontSize = 17.sp
                                        )
                                    }

                                    Spacer(modifier = Modifier.height(10.dp))

                                    //  2줄: [농원명 블루뱃지] 단가: 00원
                                    Row(
                                        verticalAlignment = Alignment.CenterVertically,
                                        modifier = Modifier.fillMaxWidth()
                                    ) {
                                        Text(
                                            text = cartItem.item.farmName,
                                            fontSize = 15.sp,
                                            color = NamuColors.onPrimary,
                                            fontWeight = FontWeight.Bold,
                                            modifier = Modifier
                                                .background(
                                                    NamuColors.primary,
                                                    RoundedCornerShape(4.dp)
                                                )
                                                .padding(horizontal = 6.dp, vertical = 2.dp)
                                        )
                                        Spacer(modifier = Modifier.width(10.dp))
                                        Text(
                                            text = "단가: ${
                                                String.format(
                                                    "%,d",
                                                    cartItem.item.retailPrice
                                                )
                                            }원",
                                            fontSize = 15.sp,
                                            color = namuTone(0xFF444444),
                                            fontWeight = FontWeight.Medium
                                        )
                                    }

                                    Spacer(modifier = Modifier.height(12.dp))

                                    //  3줄: 금액: 000원 (왼쪽)  ---------------->  [휴지통 버튼] (오른쪽)
                                    Row(
                                        verticalAlignment = Alignment.CenterVertically,
                                        modifier = Modifier.fillMaxWidth()
                                    ) {
                                        Text(
                                            text = "금액: ${String.format("%,d", itemPrice)}원",
                                            fontWeight = FontWeight.ExtraBold,
                                            color = namuTone(0xFF000000),
                                            fontSize = 18.sp
                                        )

                                        Spacer(modifier = Modifier.weight(1f))

                                        // 버튼 스타일 휴지통 아이콘
                                        Surface(
                                            modifier = Modifier
                                                .size(40.dp)
                                                .clickable { viewModel.removeCartItem(index) },
                                            color = namuTone(0xFFFFEBEE),
                                            shape = RoundedCornerShape(10.dp),
                                            border = BorderStroke(1.dp, namuTone(0xFFFFCDD2))
                                        ) {
                                            Box(contentAlignment = Alignment.Center) {
                                                Icon(
                                                    Icons.Default.Delete,
                                                    contentDescription = "삭제",
                                                    tint = NamuColors.danger,
                                                    modifier = Modifier.size(22.dp)
                                                )
                                            }
                                        }
                                    }
                                }
                            }
                        }
                    }

                    // 하단 컨트롤 (택배비, 전화번호, 검색버튼, 전송버튼)
                    Column(
                        modifier = Modifier
                            .background(namuTone(0xFFFAFAFA))
                            .padding(16.dp)
                    ) {
                        ShippingFeeRow(
                            charge = shippingCharge,
                            onChange = { shippingCharge = it },
                            modifier = Modifier.padding(bottom = 12.dp)
                        )

                        //  [수정] 선불일 때만 총 견적 금액에 택배비 합산!
                        val finalRetail = uiState.estimateCart.sumOf { it.item.retailPrice * it.orderQuantity } + (if(isPrepaid) shippingFee else 0)

                        // 파란 박스: 총액 + 전화번호 입력칸
                        Surface(
                            modifier = Modifier.fillMaxWidth(),
                            color = namuTone(0xFFE3F2FD),
                            shape = RoundedCornerShape(14.dp)
                        ) {
                            Column(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .padding(14.dp)
                            ) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    horizontalArrangement = Arrangement.End,
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    Text(
                                        text = "총 견적 금액: ${String.format("%,d", finalRetail)}원",
                                        fontSize = 24.sp,
                                        fontWeight = FontWeight.ExtraBold,
                                        color = namuTone(0xFF000000),
                                        textAlign = TextAlign.End
                                    )
                                }

                                Spacer(modifier = Modifier.height(12.dp))

                                OutlinedTextField(
                                    value = uiState.customerPhone,
                                    onValueChange = { viewModel.updateCustomerPhone(it) },
                                    keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Phone),
                                    modifier = Modifier
                                        .fillMaxWidth()
                                        .height(60.dp),
                                    singleLine = true,
                                    shape = RoundedCornerShape(12.dp),
                                    textStyle = androidx.compose.ui.text.TextStyle(
                                        fontSize = 20.sp,
                                        fontWeight = FontWeight.ExtraBold,
                                        color = namuTone(0xFF000000),
                                        textAlign = TextAlign.Center
                                    ),
                                    placeholder = {
                                        Text(
                                            text = "수신자 전화번호 입력",
                                            modifier = Modifier.fillMaxWidth(),
                                            textAlign = TextAlign.Center,
                                            fontSize = 16.sp,
                                            fontWeight = FontWeight.Bold,
                                            color = namuTone(0xFF888888)
                                        )
                                    },
                                    colors = OutlinedTextFieldDefaults.colors(
                                        focusedBorderColor = namuTone(0xFF90CAF9),
                                        unfocusedBorderColor = namuTone(0xFF90CAF9),
                                        focusedContainerColor = NamuColors.surface,
                                        unfocusedContainerColor = NamuColors.surface,
                                        cursorColor = namuTone(0xFF000000)
                                    )
                                )
                            }
                        }

                        Spacer(modifier = Modifier.height(14.dp))

                        // 버튼 2개를 가로 한 줄
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.spacedBy(10.dp)
                        ) {
                            //  1. 견적서 문자발송 버튼 (스마트 분기 처리)
                            Button(
                                onClick = {
                                    val phoneNum = uiState.customerPhone

                                    if (phoneNum.isNotBlank()) {
                                        //  괄호 안에 택배비 상태 변수를 쏙 넣어줘!!!
                                        val smsText = viewModel.generateQuoteText(isPrepaid, shippingFee)

                                        val smsIntent = Intent(Intent.ACTION_SENDTO).apply {
                                            data = Uri.parse("smsto:$phoneNum")
                                            putExtra("sms_body", smsText)
                                        }
                                        try {
                                            context.startActivity(smsIntent)
                                        } catch (e: Exception) {
                                            Toast.makeText(
                                                context,
                                                "문자 앱을 찾을 수 없습니다.",
                                                Toast.LENGTH_SHORT
                                            ).show()
                                        }
                                    }
                                    // 번호가 비어있다면? -> 통화기록 목록 띄우기! (권한 체크 필수)
                                    else {
                                        val permission = Manifest.permission.READ_CALL_LOG
                                        if (ContextCompat.checkSelfPermission(
                                                context,
                                                permission
                                            ) == PackageManager.PERMISSION_GRANTED
                                        ) {
                                            viewModel.fetchRecentCallLogs(context)
                                            showCallLogDialog = true
                                        } else {
                                            callLogPermissionLauncher.launch(permission)
                                        }
                                    }
                                },
                                modifier = Modifier.weight(1f).height(56.dp),
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = namuTone(0xFF4CAF50)
                                ),
                                shape = RoundedCornerShape(12.dp)
                            ) {
                                Text(
                                    "견적서 문자발송",
                                    fontSize = 17.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = NamuColors.onPrimary
                                )
                            }

                            //  2. 견적서 저장 버튼 (번호 필수 검증)
                            Button(
                                onClick = {
                                    val phoneNum = uiState.customerPhone

                                    // 번호가 있어야만 저장 통과!
                                    if (phoneNum.isNotBlank()) {
                                        viewModel.saveCurrentQuote(isPrepaid, shippingFee)
                                        showCartDialog = false
                                    }
                                    // 번호가 없으면 경고 메시지 띄우고 빠꾸!
                                    else {
                                        viewModel.showMessage(" 견적서를 저장하려면 전화번호를 입력해주세요.")
                                    }
                                },
                                modifier = Modifier.weight(1f).height(56.dp),
                                colors = ButtonDefaults.buttonColors(
                                    containerColor = namuTone(0xFF1976D2)
                                ),
                                shape = RoundedCornerShape(12.dp)
                            ) {
                                Text(
                                    "견적서 저장",
                                    fontSize = 17.sp,
                                    fontWeight = FontWeight.Bold,
                                    color = NamuColors.onPrimary
                                )
                            }
                        }
                    }
                }
            }
        }
    }

    //  2. 최근 20개 전화번호 목록 선택 다이얼로그 (이름 + 번호 UI 적용!)
    if (showCallLogDialog && uiState.recentCallList.isNotEmpty()) {
        Dialog(onDismissRequest = { showCallLogDialog = false }) {
            Surface(
                shape = RoundedCornerShape(12.dp),
                color = NamuColors.surface,
                modifier = Modifier.fillMaxWidth().heightIn(max = 500.dp)
            ) {
                Column(modifier = Modifier.padding(16.dp)) {
                    Text(
                        "최근 통화 기록",
                        fontWeight = FontWeight.ExtraBold,
                        fontSize = 18.sp,
                        color = NamuColors.primary
                    )
                    Divider(
                        modifier = Modifier.padding(vertical = 12.dp),
                        color = namuTone(0xFFEEEEEE)
                    )

                    androidx.compose.foundation.lazy.LazyColumn {
                        items(uiState.recentCallList) { callItem ->
                            Column(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clickable {
                                        viewModel.updateCustomerPhone(callItem.number) // 선택 시 번호만 꽂아줌
                                        showCallLogDialog = false
                                    }
                                    .padding(vertical = 12.dp, horizontal = 8.dp)
                            ) {
                                //  폰에 이름이 저장되어 있는 경우
                                if (!callItem.name.isNullOrBlank()) {
                                    Text(
                                        text = callItem.name,
                                        fontSize = 18.sp,
                                        fontWeight = FontWeight.ExtraBold,
                                        color = namuTone(0xFF000000)
                                    )
                                    Spacer(modifier = Modifier.height(2.dp))
                                    Text(
                                        text = callItem.number,
                                        fontSize = 15.sp,
                                        color = namuTone(0xFF444444)
                                    )
                                }
                                //  저장되지 않은 모르는 번호인 경우
                                else {
                                    Text(
                                        text = callItem.number,
                                        fontSize = 18.sp,
                                        fontWeight = FontWeight.Bold,
                                        color = namuTone(0xFF000000)
                                    )
                                    Spacer(modifier = Modifier.height(2.dp))
                                    Text(
                                        text = "저장되지 않은 번호",
                                        fontSize = 15.sp,
                                        color = namuTone(0xFF9E9E9E)
                                    )
                                }
                            }
                            Divider(color = namuTone(0xFFF5F5F5))
                        }
                    }
                    Spacer(modifier = Modifier.height(8.dp))
                    TextButton(
                        onClick = { showCallLogDialog = false },
                        modifier = Modifier.align(Alignment.End)
                    ) {
                        Text("닫기", color = namuTone(0xFF888888), fontWeight = FontWeight.Bold)
                    }
                }
            }
        }
    }

    //  [수정] 오늘 저장된 견적서 목록 팝업 (초경량 1줄 리스트)
    if (showTodayQuotesDialog) {
        val visibleQuotes = uiState.todayQuotes.filter { saleListMatches(savedQuoteSearch, it.quoteNumber, it.customerPhone, it.saveDate) }

        Dialog(
            onDismissRequest = { showTodayQuotesDialog = false },
            properties = DialogProperties(usePlatformDefaultWidth = false)
        ) {
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = NamuColors.surface,
                modifier = Modifier.fillMaxWidth(0.95f).heightIn(max = 700.dp)
            ) {
                Column(modifier = Modifier.padding(16.dp)) {
                    Text(
                        text = "저장 견적 · ${visibleQuotes.size}건",
                        fontSize = 18.sp,
                        fontWeight = FontWeight.ExtraBold,
                        color = NamuColors.primary,
                        modifier = Modifier.fillMaxWidth(),
                        textAlign = TextAlign.Center
                    )
                    SaleListSearch(savedQuoteSearch, { savedQuoteSearch = it }, "견적번호 · 전화번호 · 날짜")
                    Spacer(modifier = Modifier.height(8.dp))
                    LazyColumn(
                        modifier = Modifier.weight(1f),
                        verticalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        if (visibleQuotes.isEmpty()) item { NamuEmptyState(if (savedQuoteSearch.isBlank()) "저장 견적이 없습니다." else "검색 결과가 없습니다.") }
                        items(visibleQuotes) { quote ->
                            Card(
                                modifier = Modifier.fillMaxWidth().clickable {
                                    selectedQuote = quote
                                    //  상세창 열기 전에 기존 저장된 번호를 ViewModel에 동기화!
                                    viewModel.updateCustomerPhone(quote.customerPhone)
                                    showQuoteDetailDialog = true
                                }
                            ) {
                                Column(modifier = Modifier.padding(14.dp)) {
                                    //  1열: 견적서 번호 (구역 구분용 배경)
                                    Surface(
                                        color = namuTone(0xFFF5F5F5),
                                        shape = RoundedCornerShape(4.dp),
                                        modifier = Modifier.fillMaxWidth()
                                    ) {
                                        Text(
                                            text = "견적번호 : ${quote.quoteNumber}",
                                            fontSize = 15.sp,
                                            color = namuTone(0xFF000000),
                                            fontWeight = FontWeight.ExtraBold,
                                            modifier = Modifier.padding(
                                                horizontal = 8.dp,
                                                vertical = 6.dp
                                            )
                                        )
                                    }

                                    Spacer(modifier = Modifier.height(8.dp))

                                    //  2열: 전화번호 (있을 때만 렌더링)
                                    if (quote.customerPhone.isNotBlank()) {
                                        Text(
                                            text = " ${quote.customerPhone}",
                                            fontSize = 15.sp,
                                            fontWeight = FontWeight.Bold,
                                            color = namuTone(0xFF444444)
                                        )
                                        Spacer(modifier = Modifier.height(6.dp))
                                    }

                                    //  3열: 묘목명 + 수량 (1줄씩 심플하게 쫙!)
                                    val summaryLines =
                                        quote.itemSummary.split("\n").filter { it.isNotBlank() }
                                    Column(modifier = Modifier.fillMaxWidth()) {
                                        summaryLines.forEach { line ->
                                            if (line.contains("|")) {
                                                val item = parseSummaryLine(line) ?: return@forEach

                                                Row(
                                                    modifier = Modifier
                                                        .fillMaxWidth()
                                                        .padding(vertical = 2.dp),
                                                    horizontalArrangement = Arrangement.SpaceBetween,
                                                    verticalAlignment = Alignment.CenterVertically
                                                ) {
                                                    Column(modifier = Modifier.weight(1f)) {
                                                        Text(
                                                            text = " ${item.species}",
                                                            fontSize = 15.sp,
                                                            fontWeight = FontWeight.Bold,
                                                            color = namuTone(0xFF000000)
                                                        )
                                                        Text(
                                                            text = buildSpecText(
                                                                quality = item.quality,
                                                                age = item.age,
                                                                size = item.size,
                                                                plantType = item.plantType
                                                            ),
                                                            fontSize = 15.sp,
                                                            color = namuTone(0xFF888888)
                                                        )
                                                    }

                                                    Text(
                                                        text = "${item.qty}주",
                                                        fontSize = 15.sp,
                                                        fontWeight = FontWeight.ExtraBold,
                                                        color = NamuColors.primary
                                                    )
                                                }
                                            }
                                        }
                                    }

                                    Divider(
                                        modifier = Modifier.padding(vertical = 8.dp),
                                        color = namuTone(0xFFF5F5F5)
                                    )

                                    //  4열: 배송비 & 최종 합계 (한 줄에 나란히 배치)
                                    Row(
                                        modifier = Modifier.fillMaxWidth(),
                                        horizontalArrangement = Arrangement.SpaceBetween,
                                        verticalAlignment = Alignment.Bottom // 글자 바닥선 맞춤
                                    ) {
                                        // 배송비 텍스트 로직
                                        val shippingText = if (quote.isPrepaid) {
                                            freightTerms(true, quote.shippingFee.toLong())
                                        } else {
                                            "후불(착불)"
                                        }
                                        val shippingColor = if (quote.isPrepaid) NamuColors.primary else NamuColors.danger

                                        Column {
                                            Text(
                                                text = "배송비",
                                                fontSize = 15.sp,
                                                color = namuTone(0xFF888888),
                                                fontWeight = FontWeight.Bold
                                            )
                                            Text(
                                                text = shippingText,
                                                fontSize = 15.sp,
                                                color = shippingColor,
                                                fontWeight = FontWeight.ExtraBold
                                            )
                                        }

                                        Text(
                                            text = "최종 합계: ${String.format("%,d", quote.totalPrice)}원",
                                            fontSize = 16.sp,
                                            fontWeight = FontWeight.ExtraBold,
                                            color = namuTone(0xFF000000)
                                        )
                                    }
                                }
                            }
                        }
                    }
                    Spacer(modifier = Modifier.height(16.dp))
                    Button(
                        onClick = { showTodayQuotesDialog = false },
                        modifier = Modifier.fillMaxWidth().height(50.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = namuTone(0xFF455A64)),
                        shape = RoundedCornerShape(8.dp)
                    ) { Text("닫기", color = NamuColors.onPrimary, fontWeight = FontWeight.Bold) }
                }
            }
        }
    }

    //  [수정] 오늘 확정된 주문내역 목록 팝업 (1줄 압축 버전)
    if (showTodayOrdersDialog) {
        val orderRows = uiState.todayOrders.distinct()
        val orderConflict = com.example.namufarm.quotemode.dashboardOrderConflict(orderRows, uiState.orderLabels)
        val periodOrders = orderRows.filter { com.example.namufarm.quotemode.dashboardOrderInPeriod(it, dashboardPeriod,
            uiState.dashboardPaymentDays, uiState.dashboardDeliveryDays) }
        val paidCount = periodOrders.count { orderStatusIs(it, "입금확인") }
        val deliveredCount = periodOrders.count { orderStatusIs(it, "배송완료") }
        val visibleOrders = periodOrders.filter { order ->
            (orderFilter == 0 || (orderFilter == 1 && orderStatusIs(order, "입금확인")) ||
                (orderFilter == 2 && orderStatusIs(order, "배송완료"))) &&
                saleListMatches(orderSearch, order.orderNumber, uiState.orderLabels[order.orderNumber].orEmpty(),
                    order.customerPhone, order.receiverName, order.orderDate, OrderProtocol.trackingNumber(order.note).orEmpty())
        }

        Dialog(
            onDismissRequest = { showTodayOrdersDialog = false },
            properties = DialogProperties(usePlatformDefaultWidth = false)
        ) {
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = NamuColors.surface,
                modifier = Modifier.fillMaxWidth(0.95f).heightIn(max = 700.dp)
            ) {
                Column(modifier = Modifier.padding(16.dp)) {
                    Text(
                        text = "주문 내역 · ${visibleOrders.size}건",
                        fontSize = 18.sp,
                        fontWeight = FontWeight.ExtraBold,
                        color = NamuColors.primary,
                        modifier = Modifier.fillMaxWidth(),
                        textAlign = TextAlign.Center
                    )
                    NamuSegmented(listOf(NamuSegment("전체", periodOrders.size), NamuSegment("미배송", paidCount),
                        NamuSegment("배송완료", deliveredCount)), orderFilter, { orderFilter = it })
                    if (orderConflict) Text("같은 서버 주문에 연결된 자료가 여러 건입니다. 매매 동기화에서 연결을 확인하세요.", color = NamuColors.danger, fontSize = 14.sp)
                    if (dashboardPeriod != "all" && uiState.dashboardPaymentReadError) Text("입금일·배송완료일 기록 확인 필요 · 기존 주문일로 표시 중", color = NamuColors.danger, fontSize = 14.sp)
                    if (dashboardPeriod != "all") Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(if (dashboardPeriod == "today") "오늘 입금·완료 주문" else "이번 달 매출 · 배송완료일 기준",
                            Modifier.weight(1f), fontSize = 14.sp, color = NamuColors.muted)
                        TextButton(onClick = { dashboardPeriod = "all" }) { Text("전체 기간") }
                    }
                    SaleListSearch(orderSearch, { orderSearch = it }, "주문번호 · 전화번호 · 송장번호")
                    Spacer(modifier = Modifier.height(8.dp))
                    LazyColumn(
                        modifier = Modifier.weight(1f),
                        verticalArrangement = Arrangement.spacedBy(10.dp)
                    ) {
                        if (uiState.orderReadError != null) item { Text(uiState.orderReadError.orEmpty(), color = NamuColors.danger, fontSize = 15.sp) }
                        else if (visibleOrders.isEmpty()) item { NamuEmptyState(if (orderSearch.isNotBlank()) "검색 결과가 없습니다." else "해당 상태의 주문이 없습니다.") }
                        items(visibleOrders) { order ->
                            Card(
                                border = BorderStroke(1.dp, namuTone(0xFFE0E0E0)),
                                colors = CardDefaults.cardColors(NamuColors.surface),
                                modifier = Modifier.fillMaxWidth().clickable {
                                    selectedOrder = order
                                    showOrderDetailDialog = true
                                }
                            ) {
                                Column(modifier = Modifier.padding(14.dp)) {
                                    // 1열: 주문번호
                                    Surface(
                                        color = namuTone(0xFFE8F5E9),
                                        shape = RoundedCornerShape(4.dp),
                                        modifier = Modifier.fillMaxWidth()
                                    ) {
                                        Row(
                                            modifier = Modifier
                                                .fillMaxWidth()
                                                .padding(horizontal = 8.dp, vertical = 4.dp),
                                            verticalAlignment = Alignment.CenterVertically
                                        ) {
                                            Column(Modifier.weight(1f)) {
                                                Text("주문번호 : ${uiState.orderLabels[order.orderNumber] ?: order.orderNumber}",
                                                    fontSize = 15.sp, color = namuTone(0xFF000000), fontWeight = FontWeight.Bold)
                                                Text(uiState.orderServerLabels[order.orderNumber].orEmpty(), fontSize = 13.sp, color = namuTone(0xFF888888))
                                            }

                                            val statusText = when (order.status) {
                                                "주문취소", "구매취소" -> "구매취소"
                                                "배송완료" -> "배송완료"
                                                else -> "입금확인"
                                            }

                                            Text(
                                                text = statusText,
                                                fontSize = 15.sp,
                                                color = if (order.status == "주문취소") NamuColors.danger else NamuColors.primary,
                                                fontWeight = FontWeight.Bold
                                            )
                                        }
                                    }

                                    Spacer(modifier = Modifier.height(8.dp))

                                    // 2열: 전화번호 및 주소 (추가됨)
                                    Column {
                                        Text(
                                            text = " ${order.customerPhone}",
                                            fontSize = 15.sp,
                                            fontWeight = FontWeight.Bold,
                                            color = namuTone(0xFF444444)
                                        )
                                        //  주소 필드 (추후 DB 연동 대비 UI 배치)
                                        Text(
                                            text = if (order.receiverName.isBlank()) {
                                                " 받는사람: 미입력"
                                            } else {
                                                " 받는사람: ${order.receiverName}"
                                            },
                                            fontSize = 15.sp,
                                            color = namuTone(0xFF444444)
                                        )
                                    }

                                    Spacer(modifier = Modifier.height(8.dp))

                                    OrderProtocol.trackingNumber(order.note)?.let { Text("로젠 $it", fontSize = 14.sp, color = NamuColors.primary) }
                                    // 3열: 묘목 정보 (한 줄로 압축!)
                                    val summaryLines =
                                        order.itemSummary.split("\n").filter { it.isNotBlank() }
                                    Column(modifier = Modifier.fillMaxWidth()) {
                                        summaryLines.forEach { line ->
                                            val item = parseSummaryLine(line) ?: return@forEach
                                            Row(
                                                modifier = Modifier.fillMaxWidth()
                                                    .padding(vertical = 2.dp),
                                                verticalAlignment = Alignment.CenterVertically
                                            ) {
                                                Text(
                                                    text = " ${item.species}",
                                                    fontSize = 15.sp,
                                                    fontWeight = FontWeight.Bold,
                                                    color = namuTone(0xFF000000)
                                                )
                                                Spacer(modifier = Modifier.width(6.dp))
                                                // 상세 정보를 묘목명 바로 옆에 작게 배치
                                                Text(
                                                    text = buildSpecText(
                                                        quality = item.quality,
                                                        age = item.age,
                                                        size = item.size,
                                                        plantType = item.plantType,
                                                        separator = " / "
                                                    ),
                                                    fontSize = 15.sp,
                                                    color = namuTone(0xFF888888)
                                                )
                                                Spacer(modifier = Modifier.weight(1f))
                                                Text(
                                                    text = "${item.qty}주",
                                                    fontSize = 16.sp,
                                                    fontWeight = FontWeight.ExtraBold,
                                                    color = NamuColors.primary
                                                )
                                            }
                                        }
                                    }

                                    Divider(
                                        modifier = Modifier.padding(vertical = 8.dp),
                                        color = namuTone(0xFFF5F5F5)
                                    )

                                    Text(
                                        text = "합계: ${String.format("%,d", order.totalPrice)}원",
                                        fontSize = 15.sp,
                                        fontWeight = FontWeight.ExtraBold,
                                        color = namuTone(0xFF000000),
                                        modifier = Modifier.fillMaxWidth(),
                                        textAlign = TextAlign.End
                                    )
                                }
                            }
                        }
                    }
                    Spacer(modifier = Modifier.height(16.dp))
                    Button(
                        onClick = { showTodayOrdersDialog = false },
                        modifier = Modifier.fillMaxWidth().height(50.dp),
                        colors = ButtonDefaults.buttonColors(containerColor = NamuColors.primary),
                        shape = RoundedCornerShape(8.dp)
                    ) { Text("닫기", color = NamuColors.onPrimary, fontWeight = FontWeight.Bold) }
                }
            }
        }
    }

    //  [수정] 견적서 상세 다이얼로그 (문자전송 사령실 삭제 & UI 다이어트 완료!)
    //  [수정] 견적서 상세 다이얼로그 (배송비 표시 추가)
    if (showQuoteDetailDialog && selectedQuote != null) {
        val quote = selectedQuote!!

        Dialog(
            onDismissRequest = { showQuoteDetailDialog = false },
            properties = DialogProperties(usePlatformDefaultWidth = false)
        ) {
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = NamuColors.surface,
                modifier = Modifier
                    .fillMaxWidth(0.95f)
                    .heightIn(max = 880.dp)
            ) {
                Column(
                    modifier = Modifier
                        .padding(16.dp)
                        .verticalScroll(rememberScrollState())
                ) {
                    Box(
                        modifier = Modifier
                            .fillMaxWidth()
                            .background(namuTone(0xFFE8F5E9))
                            .padding(12.dp),
                        contentAlignment = Alignment.Center
                    ) {
                        Text(
                            " 견적서 상세",
                            fontSize = 18.sp,
                            fontWeight = FontWeight.ExtraBold,
                            color = NamuColors.primary
                        )
                    }

                    Spacer(modifier = Modifier.height(8.dp))

                    Text(
                        text = "견적번호 : ${quote.quoteNumber}",
                        modifier = Modifier.fillMaxWidth(),
                        textAlign = TextAlign.Start,
                        fontSize = 15.sp,
                        color = namuTone(0xFF888888),
                        fontWeight = FontWeight.Bold
                    )

                    Spacer(modifier = Modifier.height(12.dp))

                    Column(modifier = Modifier.padding(horizontal = 4.dp)) {
                        Text(
                            " 전화번호: ${quote.customerPhone}",
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Bold,
                            color = namuTone(0xFF444444)
                        )

                        Spacer(modifier = Modifier.height(12.dp))

                        Column(modifier = Modifier.fillMaxWidth()) {
                            val summaryLines =
                                quote.itemSummary.split("\n").filter { it.isNotBlank() }

                            summaryLines.forEach { line ->
                                if (line.contains("|")) {
                                    val item = parseSummaryLine(line) ?: return@forEach

                                    QuoteOrderItemCard(
                                        species = item.species,
                                        quality = item.quality,
                                        specText = buildSpecText(
                                            age = item.age,
                                            size = item.size,
                                            plantType = item.plantType
                                        ),
                                        qty = item.qty,
                                        retailPrice = item.retailPrice,
                                        farmName = item.farmName,
                                        wholesalePrice = item.wholesalePrice,
                                        qtyColor = NamuColors.primary,
                                        retailColor = NamuColors.primary
                                    )
                                }
                            }
                        }

                        //  [추가] 배송비 표시 구역
                        Divider(color = namuTone(0xFFEEEEEE), modifier = Modifier.padding(vertical = 12.dp))
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(" 배송비", fontSize = 15.sp, color = namuTone(0xFF444444), fontWeight = FontWeight.Bold)
                            // (주의: 데이터베이스 엔티티에 isPrepaid, shippingFee 변수가 있어야 에러가 안 나!)
                            if (quote.isPrepaid) {
                                Text(
                                    text = freightTerms(true, quote.shippingFee.toLong()),
                                    fontSize = 16.sp,
                                    fontWeight = FontWeight.ExtraBold,
                                    color = NamuColors.primary
                                )
                            } else {
                                Text(
                                    text = "후불(착불)",
                                    fontSize = 16.sp,
                                    fontWeight = FontWeight.ExtraBold,
                                    color = NamuColors.danger
                                )
                            }
                        }
                        Divider(color = namuTone(0xFFEEEEEE), modifier = Modifier.padding(vertical = 12.dp))

                        Column(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalAlignment = Alignment.End
                        ) {
                            Text(
                                "최종 합계: ${String.format("%,d", quote.totalPrice)}원",
                                fontSize = 22.sp,
                                fontWeight = FontWeight.ExtraBold,
                                color = namuTone(0xFF000000)
                            )
                            Text(
                                "저장일시: ${quote.saveDate}",
                                fontSize = 15.sp,
                                color = namuTone(0xFF888888)
                            )
                        }
                    }

                    Spacer(modifier = Modifier.height(24.dp))

                    // 하단 3버튼 (입금확인, 견적삭제, 닫기)
                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp),
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Button(
                            enabled = convertingQuote == null,
                            onClick = {
                                quoteToConfirmPayment = quote
                            },
                            modifier = Modifier.weight(1f).height(46.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = NamuColors.primary),
                            shape = RoundedCornerShape(8.dp)
                        ) {
                            Text(if (convertingQuote == quote.quoteNumber) "저장 중…" else "입금확인", fontSize = 15.sp, fontWeight = FontWeight.Bold)
                        }

                        Button(
                            enabled = convertingQuote == null,
                            onClick = {
                                quoteToDelete = quote
                                showDeleteQuoteConfirm = true
                            },
                            modifier = Modifier.weight(1f).height(46.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = NamuColors.danger),
                            shape = RoundedCornerShape(8.dp)
                        ) {
                            Text("견적삭제", fontSize = 15.sp, fontWeight = FontWeight.Bold)
                        }

                        Button(
                            onClick = { showQuoteDetailDialog = false },
                            modifier = Modifier.weight(0.7f).height(46.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = namuTone(0xFF757575)),
                            shape = RoundedCornerShape(8.dp)
                        ) {
                            Text("닫기", fontSize = 15.sp)
                        }
                    }
                }
            }
        }
    }

    uiState.orderLinkReview?.let { review ->
        var confirmNew by remember(review.localNumber) { mutableStateOf(false) }
        AlertDialog(onDismissRequest = { viewModel.dismissOrderReview() },
            title = { Text("주문 연결 확인") },
            text = {
                Column(Modifier.verticalScroll(rememberScrollState()), verticalArrangement = Arrangement.spacedBy(12.dp)) {
                    Text(review.localNumber, fontWeight = FontWeight.Bold)
                    Text(review.message)
                    review.choices.forEach { choice ->
                        Text("${choice.number} · ${choice.date}\n${choice.phone} · ${String.format("%,d", choice.amount)}원 · ${choice.status}\n${choice.summary}")
                        OutlinedButton(enabled = !uiState.orderReviewBusy, onClick = { viewModel.useServerOrder(review.localNumber, choice.number) }) {
                            Text("이 서버 주문 사용 · 기기 기록 보관")
                        }
                    }
                    if (review.choices.isEmpty()) Text("일치 여부를 확인할 서버 주문 후보가 없습니다.")
                    if (review.allowNew) {
                        if (confirmNew) {
                            Text("서버에 같은 주문이 없는 수기 주문임을 확인했나요? 기존 번호는 보관하고 서버 판매번호를 예약합니다.")
                            Button(enabled = !uiState.orderReviewBusy, onClick = { viewModel.registerManualOrder(review.localNumber) }) { Text("확인 · 수기 주문 등록 대기") }
                        } else OutlinedButton(enabled = !uiState.orderReviewBusy, onClick = { confirmNew = true }) { Text("서버에 없는 수기 주문 등록") }
                    } else Text("웹 입금 기록이나 과거 배송·취소 시각을 추측해 신규 등록하지 않습니다.")
                }
            }, confirmButton = { TextButton(enabled = !uiState.orderReviewBusy, onClick = { viewModel.dismissOrderReview() }) { Text("닫기 · 로컬 보관") } })
    }

    //  [수정] 주문서 상세 다이얼로그 (배송비 표시 추가)
    if (showOrderDetailDialog && selectedOrder != null) {
        val order = uiState.todayOrders.firstOrNull { it.orderNumber == selectedOrder!!.orderNumber } ?: selectedOrder!!
        val tracking = OrderProtocol.trackingNumber(order.note)
        val invalidTracking = tracking == null && OrderProtocol.trackingMarkers(order.note).isNotEmpty()
        val canDispatch = orderStatusIs(order, "입금확인") && uiState.orderServerLabels[order.orderNumber] == "서버 반영 확인" && !uiState.orderSyncBusy && uiState.orderReadError == null
        Dialog(
            onDismissRequest = { showOrderDetailDialog = false },
            properties = DialogProperties(usePlatformDefaultWidth = false)
        ) {
            Surface(
                shape = RoundedCornerShape(16.dp),
                color = NamuColors.surface,
                modifier = Modifier.fillMaxWidth(0.95f).heightIn(max = 880.dp)
            ) {
                Column(modifier = Modifier.padding(16.dp).verticalScroll(rememberScrollState())) {
                    TextButton(onClick = { showOrderDetailDialog = false; viewModel.reviewOrderConnection(order.orderNumber) }) {
                        Text("주문 연결 확인 · 서버/기기 자료 보관")
                    }
                    Box(
                        modifier = Modifier.fillMaxWidth().background(namuTone(0xFFE3F2FD))
                            .padding(12.dp), contentAlignment = Alignment.Center
                    ) {
                        //  [수정] 주문 상세 상단 타이틀 (높이 축소 & 휴지통 디자인 개선)
                        Row(
                            modifier = Modifier
                                .fillMaxWidth()
                                .background(namuTone(0xFFE3F2FD), RoundedCornerShape(8.dp)) // 둥근 모서리 추가
                                .padding(horizontal = 14.dp, vertical = 8.dp), //  위아래 여백을 8.dp로 확 줄임!
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(
                                text = " 주문내역 상세",
                                fontSize = 17.sp, // 글자 크기도 살짝 컴팩트하게
                                fontWeight = FontWeight.ExtraBold,
                                color = NamuColors.primary
                            )

                            //  예쁘게 단장한 휴지통 버튼 (배경 + 테두리 추가)
                            Surface(
                                modifier = Modifier
                                    .size(34.dp) // 아담한 사이즈
                                    .clickable {
                                        orderToDelete = order
                                        showRealDeleteOrderConfirm = true
                                    },
                                color = namuTone(0xFFFFF1F0), // 아주 연한 빨간색 배경
                                shape = RoundedCornerShape(8.dp), // 둥근 버튼
                                border = BorderStroke(1.dp, namuTone(0xFFFFCDD2)) // 얇은 빨간 테두리
                            ) {
                                Box(contentAlignment = Alignment.Center) {
                                    Icon(
                                        Icons.Default.Delete,
                                        contentDescription = "주문 영구 삭제",
                                        tint = NamuColors.danger,
                                        modifier = Modifier.size(18.dp) // 아이콘 크기도 박스에 맞게 축소
                                    )
                                }
                            }
                        }
                    }

                    Spacer(modifier = Modifier.height(12.dp))

                    Column(modifier = Modifier.padding(horizontal = 4.dp)) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            verticalAlignment = Alignment.CenterVertically,
                            horizontalArrangement = Arrangement.SpaceBetween
                        ) {
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                verticalAlignment = Alignment.CenterVertically
                            ) {
                                Row(
                                    modifier = Modifier.fillMaxWidth(),
                                    verticalAlignment = Alignment.CenterVertically
                                ) {
                                    Column(Modifier.weight(1f)) {
                                        Text("주문번호 : ${uiState.orderLabels[order.orderNumber] ?: order.orderNumber}",
                                            fontSize = 15.sp, color = namuTone(0xFF888888), fontWeight = FontWeight.Bold)
                                        Text(uiState.orderServerLabels[order.orderNumber].orEmpty(), fontSize = 13.sp, color = namuTone(0xFF888888))
                                    }

                                    val statusText = when (order.status) {
                                        "주문취소", "구매취소" -> "구매취소"
                                        "배송완료" -> "배송완료"
                                        else -> "입금확인"
                                    }

                                    Text(
                                        text = statusText,
                                        fontSize = 15.sp,
                                        color = if (order.status == "주문취소") NamuColors.danger else NamuColors.primary,
                                        fontWeight = FontWeight.Bold
                                    )
                                }
                            }
                        }

                        Spacer(modifier = Modifier.height(8.dp))

                        Text(
                            text = " 고객번호: ${order.customerPhone}",
                            fontSize = 15.sp,
                            fontWeight = FontWeight.Bold
                        )
                        Text(
                            text = if (order.receiverName.isBlank()) {
                                " 받는사람: 미입력"
                            } else {
                                " 받는사람: ${order.receiverName}"
                            },
                            fontSize = 15.sp,
                            color = namuTone(0xFF444444),
                            fontWeight = FontWeight.Bold
                        )

                        Text(
                            text = if (order.roadAddress.isBlank()) {
                                " 배송주소: 미입력"
                            } else {
                                " 배송주소: [${order.zipNo}] ${order.roadAddress} ${order.detailAddress}".trim()
                            },
                            fontSize = 15.sp,
                            color = if (order.roadAddress.isBlank()) NamuColors.danger else namuTone(0xFF000000),
                            fontWeight = FontWeight.Medium
                        )

                        Spacer(modifier = Modifier.height(16.dp))

                        Column(modifier = Modifier.fillMaxWidth()) {
                            val summaryLines =
                                order.itemSummary.split("\n").filter { it.isNotBlank() }
                            summaryLines.forEach { line ->
                                val item = parseSummaryLine(line) ?: return@forEach

                                Card(
                                    modifier = Modifier.fillMaxWidth().padding(bottom = 8.dp),
                                    colors = CardDefaults.cardColors(namuTone(0xFFF8F9FA)),
                                    border = BorderStroke(0.5.dp, namuTone(0xFFEEEEEE))
                                ) {
                                    Row(
                                        modifier = Modifier.fillMaxWidth().padding(12.dp),
                                        verticalAlignment = Alignment.CenterVertically
                                    ) {
                                        Column(modifier = Modifier.weight(1f)) {
                                            Row(verticalAlignment = Alignment.CenterVertically) {
                                                Text(
                                                    " ${item.species}",
                                                    fontWeight = FontWeight.ExtraBold,
                                                    fontSize = 15.sp
                                                )
                                                Spacer(modifier = Modifier.width(8.dp))
                                                Text(
                                                    text = buildSpecText(
                                                        quality = item.quality,
                                                        age = item.age,
                                                        size = item.size,
                                                        plantType = item.plantType,
                                                        separator = " | "
                                                    ),
                                                    fontSize = 15.sp,
                                                    color = namuTone(0xFF888888)
                                                )
                                            }
                                            Text(
                                                text = "농원: ${item.farmName}",
                                                fontSize = 15.sp,
                                                color = NamuColors.primary,
                                                fontWeight = FontWeight.Bold
                                            )
                                        }

                                        Column(horizontalAlignment = Alignment.End) {
                                            Text(
                                                "${item.qty}주",
                                                fontSize = 18.sp,
                                                fontWeight = FontWeight.ExtraBold,
                                                color = NamuColors.primary
                                            )
                                            Text(
                                                "${String.format("%,d", item.retailPrice)}원",
                                                fontSize = 15.sp,
                                                color = namuTone(0xFF888888)
                                            )
                                        }
                                    }
                                }
                            }
                        }

                        //  [추가] 배송비 표시 구역
                        Divider(color = namuTone(0xFFEEEEEE), modifier = Modifier.padding(vertical = 12.dp))
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically
                        ) {
                            Text(" 배송비", fontSize = 15.sp, color = namuTone(0xFF444444), fontWeight = FontWeight.Bold)
                            // (주의: 데이터베이스 엔티티에 isPrepaid, shippingFee 변수가 있어야 에러가 안 나!)
                            if (order.isPrepaid) {
                                Text(
                                    text = freightTerms(true, order.shippingFee.toLong()),
                                    fontSize = 16.sp,
                                    fontWeight = FontWeight.ExtraBold,
                                    color = NamuColors.primary
                                )
                            } else {
                                Text(
                                    text = "후불(착불)",
                                    fontSize = 16.sp,
                                    fontWeight = FontWeight.ExtraBold,
                                    color = NamuColors.danger
                                )
                            }
                        }
                        Divider(color = namuTone(0xFFEEEEEE), modifier = Modifier.padding(vertical = 12.dp))

                        Column(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalAlignment = Alignment.End
                        ) {
                            Text(
                                "총 수량: ${order.totalQty}주",
                                fontSize = 15.sp,
                                color = NamuColors.primary,
                                fontWeight = FontWeight.Bold
                            )
                            Text(
                                "최종 합계: ${String.format("%,d", order.totalPrice)}원",
                                fontSize = 22.sp,
                                fontWeight = FontWeight.ExtraBold,
                                color = NamuColors.danger
                            )
                        }
                    }

                    Spacer(modifier = Modifier.height(12.dp))
                    Text(if (invalidTracking) "송장 기록 확인 필요" else "로젠 송장: ${tracking ?: "미등록"}",
                        fontSize = 16.sp, fontWeight = FontWeight.Bold,
                        color = if (invalidTracking) NamuColors.danger else NamuColors.text)
                    if (orderStatusIs(order, "입금확인")) {
                        if (!canDispatch) Text("서버 반영 확인 후 송장 등록·배송완료가 가능합니다.", fontSize = 14.sp, color = NamuColors.muted)
                        Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                            NamuSecondaryButton(if (tracking == null) "송장 등록" else "송장 수정", {
                                trackingInput = tracking.orEmpty(); trackingTarget = order
                            }, Modifier.weight(1f), canDispatch && !invalidTracking)
                            NamuPrimaryButton("배송완료", { deliveryTarget = order }, Modifier.weight(1f), canDispatch && !invalidTracking)
                        }
                    }
                    Spacer(modifier = Modifier.height(12.dp))

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        Button(
                            onClick = {
                                selectedOrder = order
                                viewModel.clearJusoResults()
                                showAddressSearch = true
                            },
                            modifier = Modifier.weight(1f).height(50.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = NamuColors.primary),
                            shape = RoundedCornerShape(8.dp)
                        ) {
                            Text("주소입력", fontSize = 15.sp, fontWeight = FontWeight.Bold)
                        }

                        Button(
                            onClick = { orderToDelete = order; showDeleteOrderConfirm = true },
                            modifier = Modifier.weight(1f).height(50.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = NamuColors.danger),
                            shape = RoundedCornerShape(8.dp)
                        ) { Text("주문취소", fontSize = 15.sp, fontWeight = FontWeight.Bold) }

                        Button(
                            onClick = { showOrderDetailDialog = false },
                            modifier = Modifier.weight(0.7f).height(50.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = namuTone(0xFF757575)),
                            shape = RoundedCornerShape(8.dp)
                        ) { Text("닫기", fontSize = 15.sp) }
                    }
                }
            }
        }
    }

    trackingTarget?.let { order ->
        val number = trackingInput.filterNot { it == '-' || it.isWhitespace() }
        AlertDialog(onDismissRequest = { trackingTarget = null }, title = { Text("로젠 송장번호") },
            text = { OutlinedTextField(trackingInput, { trackingInput = it }, singleLine = true,
                label = { Text("숫자 11자리") }, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number)) },
            confirmButton = { TextButton(enabled = number.matches(Regex("[0-9]{11}")), onClick = {
                viewModel.registerOrderTracking(order, number); trackingTarget = null
            }) { Text("기기에 저장") } },
            dismissButton = { TextButton(onClick = { trackingTarget = null }) { Text("취소") } })
    }
    deliveryTarget?.let { order ->
        AlertDialog(onDismissRequest = { deliveryTarget = null }, title = { Text("배송완료 확인") },
            text = { Text(if (OrderProtocol.trackingNumber(order.note) == null)
                "송장이 등록되지 않았습니다. 직접 전달 등 실제 배송완료를 확인했나요?"
                else "실제 배송완료를 확인했나요? 완료하면 매출에 포함됩니다. 기기에 저장한 뒤 매매 동기화가 필요합니다.") },
            confirmButton = { TextButton(onClick = {
                viewModel.updateOrderStatus(order, "배송완료"); deliveryTarget = null
            }) { Text("배송완료") } },
            dismissButton = { TextButton(onClick = { deliveryTarget = null }) { Text("취소") } })
    }

    quoteToConfirmPayment?.let { quote ->
        AlertDialog(onDismissRequest = { quoteToConfirmPayment = null },
            title = { Text("입금확인") },
            text = { Text("실제 입금된 금액 ${String.format("%,d", quote.totalPrice)}원을 확인했나요?\n확인하면 이 견적을 주문으로 전환합니다.") },
            confirmButton = { TextButton(enabled = convertingQuote == null, onClick = {
                quoteToConfirmPayment = null
                convertingQuote = quote.quoteNumber
                viewModel.convertQuoteToOrder(quote, context) { savedNumber ->
                    convertingQuote = null
                    // Stay on the quote when the local transaction failed. If the user
                    // left this dialog, do not unexpectedly open another screen.
                    if (savedNumber != null && activeNow && showQuoteDetailDialog &&
                        selectedQuote?.quoteNumber == quote.quoteNumber) {
                        showQuoteDetailDialog = false
                        showTodayQuotesDialog = false
                        orderSearch = savedNumber
                        orderFilter = 0
                        dashboardPeriod = "all"
                        showTodayOrdersDialog = true
                        selectedOrder = viewModel.uiState.value.todayOrders.singleOrNull { it.orderNumber == savedNumber }
                        showOrderDetailDialog = selectedOrder != null
                    }
                }
            }) { Text("입금확인") } },
            dismissButton = { TextButton(onClick = { quoteToConfirmPayment = null }) { Text("취소") } })
    }

    if (showDeleteQuoteConfirm && quoteToDelete != null) {
        AlertDialog(
            onDismissRequest = { showDeleteQuoteConfirm = false },
            title = { Text(" 견적서 삭제", fontWeight = FontWeight.Bold) },
            text = {
                Column {
                    Text("다음 견적서를 삭제하시겠습니까?")
                    Spacer(modifier = Modifier.height(8.dp))

                    val summaryLines =
                        quoteToDelete!!.itemSummary.split("\n").filter { it.isNotBlank() }
                    summaryLines.forEach { line ->
                        if (line.contains("|")) {
                            val parts = line.split("|")

                            //  여기도 직관적인 배열 체크로 교체!
                            val species = if (parts.isNotEmpty()) parts[0] else ""
                            val qty = if (parts.size > 3) parts[3] else "0"

                            Text(
                                " $species (${qty}주)",
                                fontWeight = FontWeight.Bold,
                                fontSize = 15.sp,
                                color = namuTone(0xFF000000)
                            )
                        } else {
                            Text(
                                line,
                                fontWeight = FontWeight.Bold,
                                fontSize = 15.sp,
                                color = namuTone(0xFF000000)
                            )
                        }
                    }

                    Spacer(modifier = Modifier.height(8.dp))
                    Text(
                        "${quoteToDelete!!.customerPhone} | 최종 합계: ${
                            String.format("%,d", quoteToDelete!!.totalPrice)
                        }원",
                        fontSize = 15.sp, color = namuTone(0xFF888888)
                    )
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        quoteToDelete?.let { quote ->
                            //  견적서는 브로 말대로 영구 삭제가 맞음!
                            viewModel.deleteQuote(quote)
                        }

                        showDeleteQuoteConfirm = false
                        showQuoteDetailDialog = false
                        selectedQuote = null
                        quoteToDelete = null
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = NamuColors.danger)
                ) { Text("삭제", color = NamuColors.onPrimary, fontWeight = FontWeight.Bold) }
            },
            dismissButton = {
                OutlinedButton(onClick = {
                    showDeleteQuoteConfirm = false
                    quoteToDelete = null
                }) { Text("취소") }
            }
        )
    }

    if (showDeleteOrderConfirm && orderToDelete != null) {
        AlertDialog(
            onDismissRequest = { showDeleteOrderConfirm = false },
            title = { Text(" 주문 취소", fontWeight = FontWeight.Bold) },
            text = {
                Column {
                    Text("다음 주문을 취소 상태로 변경하시겠습니까?")
                    Spacer(modifier = Modifier.height(8.dp))

                    val summaryLines =
                        orderToDelete!!.itemSummary.split("\n").filter { it.isNotBlank() }
                    summaryLines.forEach { line ->
                        if (line.contains("|")) {
                            val parts = line.split("|")

                            //  [핵심 해결] 확장함수 다 빼고 직관적인 if문으로 컴파일러 뇌정지 원천 차단!
                            val species = if (parts.isNotEmpty()) parts[0] else ""
                            val qty = if (parts.size > 3) parts[3] else "0"

                            Text(
                                " $species (${qty}주)",
                                fontWeight = FontWeight.Bold,
                                fontSize = 15.sp,
                                color = namuTone(0xFF000000)
                            )
                        } else {
                            Text(
                                line,
                                fontWeight = FontWeight.Bold,
                                fontSize = 15.sp,
                                color = namuTone(0xFF000000)
                            )
                        }
                    }

                    Spacer(modifier = Modifier.height(8.dp))
                    Text(
                        "${orderToDelete!!.customerPhone} | 최종 합계: ${
                            String.format("%,d", orderToDelete!!.totalPrice)
                        }원",
                        fontSize = 15.sp, color = namuTone(0xFF888888)
                    )
                }
            },
            confirmButton = {
                Button(
                    onClick = {
                        orderToDelete?.let { order ->
                            //  [핵심 변경] 삭제(deleteOrder) 대신 상태변경(updateOrderStatus) 호출!
                            viewModel.updateOrderStatus(order, "주문취소")
                        }

                        showDeleteOrderConfirm = false
                        showOrderDetailDialog = false
                        selectedOrder = null
                        orderToDelete = null
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = NamuColors.danger)
                ) { Text("주문취소", color = NamuColors.onPrimary, fontWeight = FontWeight.Bold) }
            },
            dismissButton = {
                OutlinedButton(onClick = {
                    showDeleteOrderConfirm = false
                    orderToDelete = null
                }) { Text("닫기") }
            }
        )
    }

    //  [추가] 진짜 영구 삭제용 확인 팝업
    if (showRealDeleteOrderConfirm && orderToDelete != null) {
        AlertDialog(
            onDismissRequest = { showRealDeleteOrderConfirm = false },
            title = { Text(" 주문 영구 삭제", fontWeight = FontWeight.Bold, color = NamuColors.danger) },
            text = {
                Text(
                    "이 작업은 되돌릴 수 없으며,\n서버와 이 앱에서 주문(${orderToDelete!!.orderNumber})을 삭제합니다. 나피와 다른 기기는 동기화 시 반영됩니다.\n정말 삭제하시겠습니까?",
                    fontWeight = FontWeight.Bold
                )
            },
            confirmButton = {
                Button(
                    onClick = {
                        orderToDelete?.let { order ->
                            //  뷰모델에 아까 만든 영구삭제 함수 호출!
                            viewModel.deleteOrder(order)
                        }
                        showRealDeleteOrderConfirm = false
                        showOrderDetailDialog = false
                        selectedOrder = null
                        orderToDelete = null
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = NamuColors.danger)
                ) { Text("영구 삭제", color = NamuColors.onPrimary, fontWeight = FontWeight.Bold) }
            },
            dismissButton = {
                OutlinedButton(onClick = {
                    showRealDeleteOrderConfirm = false
                    orderToDelete = null
                }) { Text("취소") }
            }
        )
    }

    if (showClearCartConfirm) {
        AlertDialog(
            onDismissRequest = { showClearCartConfirm = false },
            title = {
                Text(
                    text = "견적서 초기화",
                    fontWeight = FontWeight.ExtraBold
                )
            },
            text = {
                Text("현재 장바구니를 비우고 새로 시작할까요?")
            },
            confirmButton = {
                Button(
                    onClick = {
                        viewModel.clearCart()
                        viewModel.updateCustomerPhone("")
                        showClearCartConfirm = false
                        showCartDialog = false
                    },
                    colors = ButtonDefaults.buttonColors(containerColor = NamuColors.danger)
                ) {
                    Text("비우기", color = NamuColors.onPrimary, fontWeight = FontWeight.Bold)
                }
            },
            dismissButton = {
                OutlinedButton(
                    onClick = { showClearCartConfirm = false }
                ) {
                    Text("취소", fontWeight = FontWeight.Bold)
                }
            }
        )
    }

    if (showAddressSearch && selectedOrder != null) {
        AddressSearchDialog(
            mViewModel = viewModel,
            targetOrder = selectedOrder!!,
            onSaveDelivery = { receiverName, zipNo, roadAddr, detailAddr, note ->
                val currentOrder = selectedOrder ?: return@AddressSearchDialog

                viewModel.updateOrderDeliveryInfo(
                    order = currentOrder,
                    receiverName = receiverName,
                    zipNo = zipNo,
                    roadAddress = roadAddr,
                    detailAddress = detailAddr,
                    note = note
                )

                // Do not display unconfirmed changes as saved; the refreshed Room row supplies the detail.
                viewModel.clearJusoResults()
                showAddressSearch = false
            },
            onDismiss = {
                viewModel.clearJusoResults()
                showAddressSearch = false
            }
        )
    }

    //  3. 수기 견적(빠른 견적) 다이얼로그 추가!
    if (showQuickQuoteDialog) {
        val chosungRows = listOf(
            listOf("ㄱ", "ㄴ", "ㄷ", "ㄹ", "ㅁ", "ㅂ", "ㅅ"),
            listOf("ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ")
        )
        val qualityOptions = listOf("", "특묘", "상묘", "중묘", "하묘")
        val plantTypes = listOf("", "실생", "접목", "삽목", "근삽")
        val currentAgeInt = uiState.inputAge.replace(Regex("[^0-9]"), "").toIntOrNull() ?: 0

        Dialog(
            onDismissRequest = { showQuickQuoteDialog = false },
            properties = DialogProperties(usePlatformDefaultWidth = false) // 꽉 찬 화면
        ) {
            Surface(
                modifier = Modifier.fillMaxSize().navigationBarsPadding().imePadding().padding(12.dp),
                shape = RoundedCornerShape(16.dp),
                color = NamuColors.background
            ) {
                Column(modifier = Modifier.fillMaxSize()) {
                    // 상단 헤더
                    Row(
                        modifier = Modifier.fillMaxWidth().background(NamuColors.primary).padding(16.dp),
                        horizontalArrangement = Arrangement.SpaceBetween,
                        verticalAlignment = Alignment.CenterVertically
                    ) {
                        Text(" 수기 견적 작성 (문자발송용)", color = NamuColors.onPrimary, fontWeight = FontWeight.ExtraBold, fontSize = 18.sp)
                        IconButton(onClick = { showQuickQuoteDialog = false }) {
                            Icon(Icons.Default.Close, "닫기", tint = NamuColors.onPrimary)
                        }
                    }

                    Column(modifier = Modifier.weight(1f).padding(12.dp).verticalScroll(rememberScrollState())) {

                        // [1] 초성 및 묘목 선택
                        Card(colors = CardDefaults.cardColors(NamuColors.surface), shape = RoundedCornerShape(12.dp)) {
                            Column(modifier = Modifier.padding(14.dp)) {
                                Text("1. 묘목 선택", color = NamuColors.primary, fontWeight = FontWeight.ExtraBold, fontSize = 15.sp)
                                Spacer(modifier = Modifier.height(10.dp))

                                // 초성 버튼들
                                Column(
                                    modifier = Modifier.fillMaxWidth()
                                        .border(1.dp, NamuColors.border, RoundedCornerShape(12.dp))
                                        .padding(4.dp),
                                    verticalArrangement = Arrangement.spacedBy(6.dp)
                                ) {
                                    chosungRows.flatten().chunked(5).forEach { rowItems ->
                                        Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                                            rowItems.forEach { chosung ->
                                                val isSelected = uiState.selectedChosung == chosung
                                                Button(
                                                    onClick = { viewModel.selectChosung(chosung) },
                                                    modifier = Modifier.weight(1f).heightIn(min = 48.dp),
                                                    colors = ButtonDefaults.buttonColors(
                                                        containerColor = if (isSelected) NamuColors.primary else NamuColors.soft
                                                    ),
                                                    border = BorderStroke(
                                                        if (isSelected) 2.dp else 1.dp,
                                                        if (isSelected) NamuColors.primary else NamuColors.input
                                                    ),
                                                    contentPadding = PaddingValues(0.dp)
                                                ) { Text(chosung, color = if (isSelected) NamuColors.onPrimary else NamuColors.primary, fontWeight = FontWeight.Bold) }
                                            }
                                        }
                                    }
                                }

                                Spacer(modifier = Modifier.height(12.dp))

                                //  [수기 견적창 안쪽 묘목 리스트 버튼 부분 교체]
                                val speciesColumns = if (LocalDensity.current.fontScale > 1.15f) 1 else 2
                                val speciesRows = uiState.speciesList.chunked(speciesColumns)
                                speciesRows.forEach { rowItems ->
                                    Row(modifier = Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                        rowItems.forEach { species ->
                                            val isSelected = uiState.selectedSpecies?.speciesId == species.speciesId
                                            val speciesName = species.speciesName

                                            OutlinedButton(
                                                onClick = { viewModel.selectSpecies(species) },
                                                modifier = Modifier.weight(1f).heightIn(min = 52.dp),
                                                colors = ButtonDefaults.outlinedButtonColors(containerColor = if (isSelected) NamuColors.soft else NamuColors.surface),
                                                border = BorderStroke(1.dp, if (isSelected) NamuColors.primary else NamuColors.border),
                                                contentPadding = PaddingValues(0.dp)
                                            ) {
                                                Text(
                                                    text = speciesName,
                                                    fontSize = 15.sp,
                                                    maxLines = 2,
                                                    softWrap = true,
                                                    color = if (isSelected) NamuColors.primary else NamuColors.text,
                                                    fontWeight = if (isSelected) FontWeight.ExtraBold else FontWeight.Normal
                                                )
                                            }
                                        }
                                        if (rowItems.size < speciesColumns) {
                                            repeat(speciesColumns - rowItems.size) { Spacer(modifier = Modifier.weight(1f)) }
                                        }
                                    }
                                    Spacer(modifier = Modifier.height(6.dp))
                                }
                            }
                        }

                        // [2] 묘목이 선택되었을 때만 열리는 스펙/가격 입력창
                        if (uiState.selectedSpecies != null) {
                            Spacer(modifier = Modifier.height(12.dp))

                            Card(colors = CardDefaults.cardColors(NamuColors.surface), shape = RoundedCornerShape(12.dp), modifier = Modifier.fillMaxWidth()) {
                                Column(modifier = Modifier.padding(14.dp)) {
                                    Text("2. 규격 및 단가 입력", color = NamuColors.primary, fontWeight = FontWeight.Bold, fontSize = 16.sp)
                                    Spacer(Modifier.height(12.dp))
                                    SpecInputRow("년생") {
                                        SmallAdjust("없음", { viewModel.updateAge("") }, selected = uiState.inputAge.isBlank())
                                        SpecValue(uiState.inputAge, Modifier.weight(1f), empty = uiState.inputAge.isBlank())
                                        SmallAdjust("+", { viewModel.updateAge("${currentAgeInt + 1}년생") }, circle = true)
                                    }
                                    Spacer(Modifier.height(8.dp))
                                    SpecInputRow("크기") {
                                        SpecValue(String.format("%.1fm", uiState.inputSizeMeters), Modifier.weight(1f), empty = uiState.inputSizeMeters == 0f)
                                    }
                                    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                                        NamuSecondaryButton("없음", { viewModel.updateSize(0f) }, Modifier.weight(1f))
                                        NamuSecondaryButton("+10cm", { viewModel.updateSize(uiState.inputSizeMeters + 0.1f) }, Modifier.weight(1f))
                                        NamuSecondaryButton("+1m", { viewModel.updateSize(uiState.inputSizeMeters + 1.0f) }, Modifier.weight(1f))
                                    }
                                    SpecChoice("타입", plantTypes, uiState.inputPlantType, viewModel::updatePlantType)
                                    SpecChoice("품질", qualityOptions, uiState.inputQuality, viewModel::updateQuality)
                                    HorizontalDivider(Modifier.padding(vertical = 12.dp), color = NamuColors.border)
                                    QuickQuoteNumber("수량 (주)", String.format("%,d", uiState.inputQuantity),
                                        { viewModel.resetQuantityToSoldOut() }, "+1", { viewModel.addQuantity(1) }, "+10", { viewModel.addQuantity(10) })
                                    Spacer(Modifier.height(10.dp))
                                    QuickQuoteNumber("단가 (원)", String.format("%,d", uiState.inputRetail),
                                        { viewModel.resetRetail() }, "+100", { viewModel.addRetail(100) }, "+1,000", { viewModel.addRetail(1000) })
                                }
                            }

                            Spacer(modifier = Modifier.height(16.dp))

                            //  하단 2버튼 (담기 계속하기 / 장바구니 확인)
                            Row(
                                modifier = Modifier.fillMaxWidth(),
                                horizontalArrangement = Arrangement.spacedBy(8.dp)
                            ) {
                                // [담기] 버튼 (왼쪽)
                                Button(
                                    onClick = {
                                        if (uiState.inputQuantity > 0 && uiState.inputRetail > 0) {
                                            val dummyItem = SellingDisplayRow(
                                                farmId = -1,
                                                speciesId = uiState.selectedSpecies!!.speciesId ?: -1,
                                                farmName = "수기견적",
                                                speciesName = uiState.selectedSpecies!!.speciesName,
                                                quality = uiState.inputQuality,
                                                age = uiState.inputAge,
                                                size = if (uiState.inputSizeMeters > 0) "${String.format("%.1f", uiState.inputSizeMeters)}m" else "",
                                                plantType = uiState.inputPlantType,
                                                quantity = 999999,
                                                wholesalePrice = 0,
                                                retailPrice = uiState.inputRetail,
                                                chosung = uiState.selectedSpecies!!.chosung
                                            )

                                            if (uiState.estimateCart.isEmpty()) viewModel.updateCustomerPhone("")
                                            viewModel.addToCart(dummyItem, uiState.inputQuantity)

                                            //  입력창 싹 초기화 (창은 안 닫히고 다음 묘목 고를 수 있음!)
                                            viewModel.resetInput()
                                            viewModel.updateAge("")
                                            viewModel.updateSize(0f)
                                            viewModel.updatePlantType("")
                                            viewModel.updateQuality("")
                                            viewModel.showMessage(" 담기 완료! 다른 묘목을 선택하세요.")
                                        } else {
                                            viewModel.showMessage(" 수량과 단가를 입력해주세요.")
                                        }
                                    },
                                    modifier = Modifier.weight(1f).height(56.dp),
                                    colors = ButtonDefaults.buttonColors(NamuColors.primary),
                                    shape = RoundedCornerShape(12.dp)
                                ) {
                                    Text(" 담기", fontSize = 16.sp, fontWeight = FontWeight.ExtraBold, color = NamuColors.onPrimary)
                                }

                                // [장바구니 확인] 버튼 (오른쪽)
                                Button(
                                    onClick = {
                                        showQuickQuoteDialog = false // 수기 창 닫고
                                        showCartDialog = true  // 메인 장바구니 창 띄우기
                                    },
                                    modifier = Modifier.weight(1f).height(56.dp),
                                    colors = ButtonDefaults.buttonColors(NamuColors.primary),
                                    shape = RoundedCornerShape(12.dp)
                                ) {
                                    Text(" 장바구니 확인", fontSize = 15.sp, fontWeight = FontWeight.ExtraBold, color = NamuColors.onPrimary)
                                }
                            }
                        }
                    }
                }
            }
        }
    }

}

//  개별 묘목 전시 UI & 커스텀 수량 입력 다이얼로그 (브로의 확정 레이아웃 적용!)
@Composable
private fun QuickQuoteNumber(label: String, value: String, onReset: () -> Unit,
    firstLabel: String, onFirst: () -> Unit, secondLabel: String, onSecond: () -> Unit) {
    Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically) {
        Text(label, Modifier.weight(1f), fontSize = 15.sp, color = NamuColors.muted)
        Text(value, fontSize = 18.sp, fontWeight = FontWeight.Bold, color = NamuColors.text)
    }
    Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        NamuSecondaryButton("지우기", onReset, Modifier.weight(1f))
        NamuSecondaryButton(firstLabel, onFirst, Modifier.weight(1f))
        NamuSecondaryButton(secondLabel, onSecond, Modifier.weight(1f))
    }
}

@Composable
fun SellingItemRow(item: SellingDisplayRow, quantity: Int, onQuantity: (Int) -> Unit) {
    var editingQuantity by remember(item) { mutableStateOf(false) }
    var quantityDigits by remember(item) { mutableStateOf("") }
    val chosen = quantity > 0
    val low = item.quantity <= NamuColors.LOW_STOCK
    Surface(Modifier.fillMaxWidth(), shape = RoundedCornerShape(14.dp),
        color = if (chosen) NamuColors.soft else NamuColors.surface,
        border = BorderStroke(if (chosen) 2.dp else 1.dp, if (chosen) NamuColors.primary else NamuColors.border)) {
        Column(Modifier.padding(14.dp), verticalArrangement = Arrangement.spacedBy(7.dp)) {
            Row(verticalAlignment = Alignment.Top, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Text(item.speciesName, Modifier.weight(1f), fontSize = 17.sp, fontWeight = FontWeight.Bold)
                Text(item.farmName, fontSize = 15.sp, color = NamuColors.muted)
            }
            Text(buildSpecText(item.quality, item.age, item.size, item.plantType), fontSize = 15.sp, color = NamuColors.muted)
            Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                Column(Modifier.weight(1f)) {
                    Text("재고 ${String.format("%,d", item.quantity)}주" + if (low) " 남음" else "",
                        fontSize = 15.sp, color = if (low) NamuColors.danger else NamuColors.muted,
                        fontWeight = if (low) FontWeight.Bold else FontWeight.Normal)
                    Text("단가 ${String.format("%,d", item.retailPrice)}원", fontSize = 15.sp, fontWeight = FontWeight.Bold)
                }
                if (!chosen) OutlinedButton(onClick = { onQuantity(1) }, enabled = item.quantity > 0,
                    modifier = Modifier.heightIn(min = 44.dp), shape = RoundedCornerShape(22.dp)) { Text("담기") }
            }
            if (chosen) Row(Modifier.fillMaxWidth(), verticalAlignment = Alignment.CenterVertically,
                horizontalArrangement = Arrangement.spacedBy(6.dp)) {
                OutlinedIconButton(onClick = { onQuantity(quantity - 1) }, modifier = Modifier.size(44.dp)) {
                    Icon(Icons.Outlined.Remove, "수량 줄이기")
                }
                Surface(onClick = { quantityDigits = quantity.toString(); editingQuantity = true },
                    modifier = Modifier.weight(1f).heightIn(min = 48.dp), shape = RoundedCornerShape(10.dp),
                    color = NamuColors.surface, border = BorderStroke(1.dp, NamuColors.input)) {
                    Text(String.format("%,d", quantity), Modifier.padding(8.dp), textAlign = TextAlign.Center,
                        fontSize = 18.sp, fontWeight = FontWeight.Bold)
                }
                OutlinedIconButton(onClick = { onQuantity((quantity.toLong() + 1).coerceAtMost(item.quantity.toLong()).toInt()) },
                    enabled = quantity < item.quantity, modifier = Modifier.size(44.dp)) { Icon(Icons.Outlined.Add, "수량 늘리기") }
            }
            if (chosen) Row(Modifier.fillMaxWidth(), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                listOf(10, 100).forEach { delta ->
                    OutlinedButton(onClick = { onQuantity((quantity.toLong() + delta).coerceAtMost(item.quantity.toLong()).toInt()) },
                        enabled = quantity < item.quantity, contentPadding = PaddingValues(horizontal = 8.dp), modifier = Modifier.weight(1f).heightIn(min = 48.dp)) {
                        Text("+$delta", fontSize = 15.sp)
                    }
                }
            }
        }
    }
    if (editingQuantity) AlertDialog(onDismissRequest = { editingQuantity = false },
        title = { Text("수량 입력") },
        text = {
            OutlinedTextField(quantityDigits,
                { if (it.length <= 10 && it.all { digit -> digit in '0'..'9' }) quantityDigits = it },
                singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
                supportingText = { Text("재고 ${String.format("%,d", item.quantity)}주 이내 · 0은 담기 취소", fontSize = 15.sp) })
        },
        confirmButton = { TextButton(enabled = quantityDigits.toLongOrNull() != null, onClick = {
            val entered = quantityDigits.toLongOrNull() ?: return@TextButton
            onQuantity(entered.coerceIn(0L, item.quantity.coerceAtLeast(0).toLong()).toInt())
            editingQuantity = false
        }) { Text("확인", fontSize = 15.sp) } },
        dismissButton = { TextButton(onClick = { editingQuantity = false }) { Text("취소", fontSize = 15.sp) } })
}

@Composable
fun QuoteOrderItemCard(
    species: String,
    quality: String,
    specText: String,
    qty: Int,
    retailPrice: Int,
    farmName: String,
    wholesalePrice: Int,
    qtyColor: Color,
    retailColor: Color
) {
    val itemTotal = qty * retailPrice

    Card(
        modifier = Modifier
            .fillMaxWidth()
            .padding(bottom = 10.dp),
        colors = CardDefaults.cardColors(namuTone(0xFFFAFAFA)),
        border = BorderStroke(1.dp, namuTone(0xFFE0E0E0)),
        shape = RoundedCornerShape(10.dp)
    ) {
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .padding(12.dp)
        ) {
            // 1~2행 통합: 왼쪽 정보 / 오른쪽 주문수량
            Row(
                modifier = Modifier.fillMaxWidth(),
                verticalAlignment = Alignment.Top
            ) {
                Column(modifier = Modifier.weight(1f)) {
                    // 1행
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            text = " $species",
                            fontWeight = FontWeight.ExtraBold,
                            fontSize = 15.sp,
                            color = namuTone(0xFF000000)
                        )
                        Spacer(modifier = Modifier.width(6.dp))
                        Text(
                            text = quality,
                            fontSize = 15.sp,
                            color = NamuColors.primary,
                            fontWeight = FontWeight.ExtraBold,
                            modifier = Modifier
                                .background(namuTone(0xFFFFF3E0), RoundedCornerShape(4.dp))
                                .padding(horizontal = 5.dp, vertical = 2.dp)
                        )
                        if (specText.isNotBlank()) {
                            Spacer(modifier = Modifier.width(4.dp))
                            Text(
                                text = specText,
                                fontSize = 15.sp,
                                color = namuTone(0xFF455A64),
                                fontWeight = FontWeight.ExtraBold,
                                modifier = Modifier
                                    .background(namuTone(0xFFCFD8DC), RoundedCornerShape(4.dp))
                                    .padding(horizontal = 5.dp, vertical = 2.dp)
                            )
                        }
                    }

                    Spacer(modifier = Modifier.height(8.dp))

                    // 2행
                    Row(verticalAlignment = Alignment.CenterVertically) {
                        Text(
                            text = farmName,
                            fontSize = 15.sp,
                            color = NamuColors.onPrimary,
                            fontWeight = FontWeight.Bold,
                            modifier = Modifier
                                .background(NamuColors.primary, RoundedCornerShape(4.dp))
                                .padding(horizontal = 6.dp, vertical = 2.dp)
                        )

                        Spacer(modifier = Modifier.width(8.dp))

                        Text(
                            text = "도매가: ${String.format("%,d", wholesalePrice)}원",
                            fontSize = 15.sp,
                            color = namuTone(0xFF888888),
                            fontWeight = FontWeight.Medium
                        )
                    }
                }

                Column(horizontalAlignment = Alignment.End) {
                    Text(
                        text = "주문수량",
                        fontSize = 15.sp,
                        color = namuTone(0xFF888888)
                    )
                    Text(
                        text = "${qty}주",
                        fontSize = 22.sp,
                        fontWeight = FontWeight.ExtraBold,
                        color = qtyColor
                    )
                }
            }

            Spacer(modifier = Modifier.height(6.dp))

            // 3행: 판매가 오른쪽 정렬
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.End,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = "판매가: ${String.format("%,d", retailPrice)}원",
                    fontSize = 15.sp,
                    color = retailColor,
                    fontWeight = FontWeight.ExtraBold
                )
            }

            Spacer(modifier = Modifier.height(4.dp))

            // 4행: 합계 오른쪽 정렬
            Row(
                modifier = Modifier.fillMaxWidth(),
                horizontalArrangement = Arrangement.End,
                verticalAlignment = Alignment.CenterVertically
            ) {
                Text(
                    text = "합계: ${String.format("%,d", itemTotal)}원",
                    fontSize = 15.sp,
                    fontWeight = FontWeight.ExtraBold,
                    color = namuTone(0xFF000000)
                )
            }
        }
    }
}

@Composable
fun AddressSearchDialog(
    mViewModel: ManagementViewModel,
    targetOrder: OrderEntity,
    onSaveDelivery: (String, String, String, String, String) -> Unit,
    onDismiss: () -> Unit
) {
    val uiState by mViewModel.uiState.collectAsState()

    var keyword by remember { mutableStateOf("") }
    var selectedJuso by remember { mutableStateOf<com.example.namufarm.data.remote.JusoItem?>(null) }

    var detailAddress by remember { mutableStateOf("") }
    var receiverName by remember { mutableStateOf("") }
    var note by remember { mutableStateOf("") }

    LaunchedEffect(targetOrder.orderNumber) {
        keyword = ""
        selectedJuso = null
        detailAddress = targetOrder.detailAddress
        receiverName = targetOrder.receiverName
        note = OrderProtocol.deliveryMemo(targetOrder.note)
        mViewModel.clearJusoResults()
    }

    Dialog(
        onDismissRequest = onDismiss,
        properties = DialogProperties(usePlatformDefaultWidth = false)
    ) {
        Surface(modifier = Modifier.fillMaxSize(), color = NamuColors.surface) {
            Column(modifier = Modifier.padding(16.dp)) {

                Row(verticalAlignment = Alignment.CenterVertically) {
                    IconButton(onClick = onDismiss) {
                        Icon(Icons.Default.ArrowBack, contentDescription = "뒤로")
                    }
                    Text(
                        text = "배송정보 입력",
                        fontSize = 18.sp,
                        fontWeight = FontWeight.ExtraBold,
                        color = NamuColors.primary
                    )
                }

                Spacer(modifier = Modifier.height(16.dp))

                if (selectedJuso == null) {
                    OutlinedTextField(
                        value = keyword,
                        onValueChange = {
                            keyword = it
                            mViewModel.searchAddress(it)
                        },
                        modifier = Modifier.fillMaxWidth(),
                        placeholder = { Text("도로명 또는 지번 입력") },
                        singleLine = true,
                        shape = RoundedCornerShape(12.dp)
                    )

                    Spacer(modifier = Modifier.height(16.dp))

                    LazyColumn(verticalArrangement = Arrangement.spacedBy(8.dp)) {
                        items(uiState.jusoResults) { juso ->
                            Card(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .clickable { selectedJuso = juso },
                                colors = CardDefaults.cardColors(namuTone(0xFFF8F9FA))
                            ) {
                                Column(modifier = Modifier.padding(12.dp)) {
                                    Text(
                                        text = "[${juso.zipNo}]",
                                        fontSize = 15.sp,
                                        color = NamuColors.primary,
                                        fontWeight = FontWeight.Bold
                                    )
                                    Text(
                                        text = juso.roadAddr,
                                        fontSize = 15.sp,
                                        fontWeight = FontWeight.Bold
                                    )
                                    Text(
                                        text = "지번: ${juso.jibunAddr}",
                                        fontSize = 15.sp,
                                        color = namuTone(0xFF888888)
                                    )
                                }
                            }
                        }
                    }
                } else {
                    Surface(
                        modifier = Modifier.fillMaxWidth(),
                        shape = RoundedCornerShape(12.dp),
                        color = namuTone(0xFFF5F5F5)
                    ) {
                        Column(modifier = Modifier.padding(12.dp)) {
                            Text(
                                text = "[${selectedJuso!!.zipNo}]",
                                fontSize = 15.sp,
                                color = NamuColors.primary,
                                fontWeight = FontWeight.Bold
                            )
                            Text(
                                text = selectedJuso!!.roadAddr,
                                fontSize = 15.sp,
                                fontWeight = FontWeight.ExtraBold,
                                color = namuTone(0xFF000000)
                            )
                            Text(
                                text = selectedJuso!!.jibunAddr,
                                fontSize = 15.sp,
                                color = namuTone(0xFF888888)
                            )
                        }
                    }

                    Spacer(modifier = Modifier.height(16.dp))

                    OutlinedTextField(
                        value = detailAddress,
                        onValueChange = { detailAddress = it },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                        label = { Text("상세주소") },
                        placeholder = { Text("예: 101동 1203호") },
                        shape = RoundedCornerShape(12.dp)
                    )

                    Spacer(modifier = Modifier.height(12.dp))

                    OutlinedTextField(
                        value = receiverName,
                        onValueChange = { receiverName = it },
                        modifier = Modifier.fillMaxWidth(),
                        singleLine = true,
                        label = { Text("받는사람 이름") },
                        shape = RoundedCornerShape(12.dp)
                    )

                    Spacer(modifier = Modifier.height(12.dp))

                    //  비고란 2줄
                    OutlinedTextField(
                        value = note,
                        onValueChange = { note = it },
                        modifier = Modifier.fillMaxWidth(),
                        label = { Text("비고 / 요청사항") },
                        placeholder = { Text("예: 경비실 보관, 오전 배송 요청") },
                        minLines = 2,
                        maxLines = 2,
                        shape = RoundedCornerShape(12.dp)
                    )

                    Spacer(modifier = Modifier.height(20.dp))

                    Row(
                        modifier = Modifier.fillMaxWidth(),
                        horizontalArrangement = Arrangement.spacedBy(8.dp)
                    ) {
                        OutlinedButton(
                            onClick = {
                                selectedJuso = null
                                keyword = ""
                                mViewModel.clearJusoResults()
                            },
                            modifier = Modifier.weight(1f).height(50.dp)
                        ) {
                            Text("주소 다시검색")
                        }

                        Button(
                            onClick = {
                                onSaveDelivery(
                                    receiverName.trim(),
                                    selectedJuso!!.zipNo,
                                    selectedJuso!!.roadAddr,
                                    detailAddress.trim(),
                                    note.trim()
                                )
                            },
                            modifier = Modifier.weight(1f).height(50.dp),
                            colors = ButtonDefaults.buttonColors(containerColor = NamuColors.primary)
                        ) {
                            Text("저장", color = NamuColors.onPrimary, fontWeight = FontWeight.Bold)
                        }
                    }
                }
            }
        }
    }
}

