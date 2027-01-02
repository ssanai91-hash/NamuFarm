package com.example.namufarm.viewmodel

import com.example.namufarm.domain.order.SELLER_FREIGHT
import android.content.Context
import com.example.namufarm.ui.theme.NamuMessage
import androidx.room.withTransaction
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.example.namufarm.data.*
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.StateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.update // 🚨 핵심 방패 추가!
import kotlinx.coroutines.launch
import kotlinx.coroutines.withContext
import com.example.namufarm.data.SyncManager
import com.example.namufarm.data.remote.JusoItem
import com.example.namufarm.data.remote.RetrofitClient
import java.io.File
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Job
import java.util.concurrent.atomic.AtomicBoolean

enum class PendingSyncClearStep { NONE, FIRST_CONFIRMATION, FINAL_CONFIRMATION }

data class CartItem(val item: SellingDisplayRow, val orderQuantity: Int)
data class CallLogItem(val name: String?, val number: String)

data class ManagementUiState(
    val allSpeciesList: List<SpeciesEntity> = emptyList(),
    val speciesList: List<SpeciesEntity> = emptyList(),
    val selectedChosung: String = "ㄱ",
    val message: String? = null,
    val pendingSyncCount: Int = 0,
    val pendingMasterCount: Int = 0,
    val pendingInventoryCount: Int = 0,
    val pendingOrderCount: Int = 0,
    val inventoryConflictPending: Boolean = false,
    val blockedInventory: List<BlockedInventoryWork> = emptyList(),
    val oldestPendingAt: Long? = null,
    val lastMasterSyncAt: Long? = null,
    val lastSyncError: String? = null,
    val pendingSyncClearStep: PendingSyncClearStep = PendingSyncClearStep.NONE,
    val pendingSyncDeleteCount: Int = 0,
    val isClearingPendingSync: Boolean = false,

    val jusoResults: List<JusoItem> = emptyList(),
    val allSellingInventory: List<SellingDisplayRow> = emptyList(),
    val filteredSellingInventory: List<SellingDisplayRow> = emptyList(),
    val estimateCart: List<CartItem> = emptyList(),

    val customerPhone: String = "",
    val recentCallList: List<CallLogItem> = emptyList(),
    val todayQuotes: List<QuoteEntity> = emptyList(),
    val todayOrders: List<OrderEntity> = emptyList(),
    val orderLabels: Map<String, String> = emptyMap(),
    val orderServerLabels: Map<String, String> = emptyMap(),
    val unlinkedOrders: List<String> = emptyList(),
    val orderLinkReview: OrderLinkReview? = null,
    val orderSyncBusy: Boolean = false,
    val orderReadError: String? = null,
    val orderReviewBusy: Boolean = false,

    val farmList: List<FarmEntity> = emptyList(),
    val selectedFarm: FarmEntity? = null,
    val selectedSpecies: SpeciesEntity? = null,
    val inventoryList: List<InventoryDisplayRow> = emptyList(),
    val isSpeciesEnabled: Boolean = false,
    val isInputEnabled: Boolean = false,
    val isInputActive: Boolean = false,

    // 🚨 V2 규격: 묘목 크기와 재배 타입 상태 추가!
    val inputAge: String = "1년생",
    val inputSizeMeters: Float = 0f,
    val inputSizeRaw: String? = null,
    val inputAgeReadOnly: Boolean = false,     // 🚨 추가
    val inputPlantType: String = "실생",  // 🚨 추가

    val inputQuality: String = "상묘",
    val inputQuantity: Int = 0,
    val inputWholesale: Int = 0,
    val inputRetail: Int = 0,
    val dashboardOrdersReady: Boolean = false,
    val dashboardPaymentDays: Map<String, String> = emptyMap(),
    val dashboardDeliveryDays: Map<String, String> = emptyMap(),
    val dashboardPaymentReadError: Boolean = false
) {
    // Adapt legacy feedback at the presentation boundary without changing save/sync outcomes.
    val feedback: NamuMessage? get() = message?.let {
        val feedback = NamuMessage.fromLegacy(it)
        feedback.copy(isError = feedback.isError || it == lastSyncError)
    }
}

class ManagementViewModel(
    private val dao: ManagementDao,
    private val syncManager: SyncManager,
    private val writePendingSyncBackup: (Context, List<PendingSyncEntity>) -> File = { context, rows ->
        PendingSyncBackup.write(context.filesDir, rows)
    }
) : ViewModel()
{
    private val _uiState = MutableStateFlow(ManagementUiState())
    val uiState: StateFlow<ManagementUiState> = _uiState.asStateFlow()
    private var confirmedPendingSync: List<PendingSyncEntity> = emptyList()
    val inventoryReview = syncManager.inventory.review
    fun resolveInventoryReview(useServer: Boolean) {
        viewModelScope.launch(Dispatchers.IO) {
            val result = if (syncManager.inventory.review.value.firstLink) syncManager.inventory.resolveInitialReview(useServer)
                else syncManager.inventory.resolveConflict(useServer)
            refreshLocalState()
            recordInventoryOutcome(result, refreshMasters = true)
        }
    }
    fun retryRejectedInventory(item: BlockedInventoryWork) {
        viewModelScope.launch(Dispatchers.IO) {
            val result = syncManager.inventory.retryRejected(item)
            refreshLocalState()
            recordInventoryOutcome(result, refreshMasters = true)
        }
    }
    fun useServerForRejectedInventory(item: BlockedInventoryWork) {
        viewModelScope.launch(Dispatchers.IO) {
            val result = syncManager.inventory.useServerForRejected(item)
            refreshLocalState()
            recordInventoryOutcome(result, refreshMasters = false)
        }
    }
    fun resaveBlockedFarm(item: BlockedInventoryWork) {
        viewModelScope.launch(Dispatchers.IO) {
            val farm = dao.getAllFarms().firstOrNull { it.farmId == item.key.farmId }
            if (farm == null) _uiState.update { it.copy(message = "휴대폰에 없는 농원입니다. 재고와 대기는 그대로 보관합니다.") }
            else saveFarm(farm.farmId, farm.farmName, farm.address.orEmpty(), farm.phone.orEmpty(), farm.memo.orEmpty())
        }
    }
    fun resaveBlockedSpecies(item: BlockedInventoryWork) {
        viewModelScope.launch(Dispatchers.IO) {
            val species = dao.getSpeciesById(item.key.speciesId)
            if (species == null) _uiState.update { it.copy(message = "휴대폰에 없는 묘목입니다. 재고와 대기는 그대로 보관합니다.") }
            else saveSpecies(species.speciesId, species.speciesName, species.nameFarm.orEmpty(), species.chosung.orEmpty(),
                species.category.orEmpty(), species.memo.orEmpty(), species.isActive ?: 1)
        }
    }
    private val clearingPendingSync = AtomicBoolean(false)
    private val syncingOrders = AtomicBoolean(false)
    private val syncClearGate = Any()
    private val reviewingOrder = AtomicBoolean(false)
    internal val pendingSyncObserver: Job

    init {
        pendingSyncObserver = viewModelScope.launch(Dispatchers.IO) {
            dao.observePendingSync().collect { pending ->
                val blocked = syncManager.inventory.blockedInventoryWork()
                _uiState.update { state -> state.copy(
                    blockedInventory = blocked,
                    pendingSyncCount = pending.size,
                    pendingMasterCount = pending.count { OperationsMasterSync.kind(it.syncType) != null },
                    pendingInventoryCount = pending.count { it.syncType in setOf(PendingSyncType.INVENTORY_SAVE, PendingSyncType.INVENTORY) },
                    pendingOrderCount = pending.count { OperationsMasterSync.kind(it.syncType) == null && it.syncType !in setOf(PendingSyncType.INVENTORY_SAVE, PendingSyncType.INVENTORY) },
                    inventoryConflictPending = pending.any { it.syncType == PendingSyncType.INVENTORY_SAVE && it.lastError.startsWith("CONFLICT:") },
                    oldestPendingAt = pending.minOfOrNull { it.createdAt },
                    lastSyncError = pending.asReversed().firstOrNull { it.lastError.isNotBlank() }
                        ?.lastError ?: state.lastSyncError
                ) }
            }
        }
        loadInitialData()
        loadTodayData()
    }

    private fun loadInitialData() {
        viewModelScope.launch(Dispatchers.IO) {
            var allSpecies = dao.getAllSpecies()
            var farms = dao.getAllFarms()
            var allInventory = dao.getAllSellingInventory()

            // 🚨 [핵심 추가] 폰 DB가 완전 텅 비어있다면? (최초 설치 or DB 파괴 직후)
            // 구글 시트에서 전체 농원/묘목 마스터 데이터를 최초 1회 자동으로 싹 긁어온다!
            if ((farms.isEmpty() || allSpecies.isEmpty()) && !syncManager.masters.initialized) {
                _uiState.update { it.copy(message = "🔄 최초 실행: 전체 농원/묘목 마스터 데이터 가져오는 중...") }

                // 마스터 데이터 강제 1회 다운로드
                val initialSync = syncManager.masters.sync()
                recordSyncOutcome(initialSync)

                // 다운로드 끝났으니 DB에서 다시 읽어오기
                allSpecies = dao.getAllSpecies()
                farms = dao.getAllFarms()
                allInventory = dao.getAllSellingInventory()

                _uiState.update { it.copy(message = initialSync.message) }
            }

            android.util.Log.d("NamuFarm", "farms.size = ${farms.size}")
            android.util.Log.d("NamuFarm", "species.size = ${allSpecies.size}")
            android.util.Log.d("NamuFarm", "inventory.size = ${allInventory.size}")

            val firstChosung = findFirstAvailableSellingChosung(allInventory)

            _uiState.update {
                it.copy(
                    farmList = farms,
                    allSpeciesList = allSpecies,
                    allSellingInventory = allInventory
                )
            }

            selectChosung(firstChosung)
            val stockResult = syncManager.inventory.sync(refreshMasters = false)
            refreshLocalState()
            recordInventoryOutcome(stockResult, refreshMasters = false)
        }
    }

    private data class LocalOrderLine(
        val speciesName: String,
        val quality: String,
        val age: String,
        val size: String,
        val plantType: String,
        val orderQty: Int,
        val retailPrice: Int,
        val farmName: String,
        val wholesalePrice: Int
    )

    private fun parseLocalOrderLine(line: String): LocalOrderLine? {
        val parts = line.split("|")

        return when {
            parts.size >= 9 -> {
                LocalOrderLine(
                    speciesName = parts[0],
                    quality = parts[1],
                    age = parts[2],
                    size = parts[3],
                    plantType = parts[4],
                    orderQty = parts[5].toIntOrNull() ?: 0,
                    retailPrice = parts[6].toIntOrNull() ?: 0,
                    farmName = parts[7],
                    wholesalePrice = parts[8].toIntOrNull() ?: 0
                )
            }
            else -> null
        }
    }

    private fun refreshLocalState() {
        val farms = dao.getAllFarms()
        val allSpecies = dao.getAllSpecies()
        val allInventory = dao.getAllSellingInventory()
        val quotes = dao.getTodayQuotes()
        val allOrders = dao.getTodayOrders()
        val visibleResult = runCatching { syncManager.orders?.visible(allOrders) ?: allOrders }
        // A corrupt link must not resurrect locally hidden/deleted orders as active orders.
        val orders = visibleResult.getOrDefault(emptyList())
        val paymentDays = runCatching { syncManager.orders?.dashboardPaymentDays(orders).orEmpty() }
        val deliveryDays = runCatching { syncManager.orders?.dashboardDeliveryDays(orders).orEmpty() }
        val blocked = syncManager.inventory.blockedInventoryWork()

        _uiState.update { current ->
            current.copy(
                blockedInventory = blocked,
                farmList = farms,
                allSpeciesList = allSpecies,
                allSellingInventory = allInventory,
                filteredSellingInventory = allInventory.filter {
                    checkChosung(it.speciesName, it.chosung, current.selectedChosung)
                },
                todayQuotes = quotes,
                todayOrders = orders,
                dashboardOrdersReady = visibleResult.isSuccess,
                dashboardPaymentDays = paymentDays.getOrDefault(emptyMap()),
                dashboardDeliveryDays = deliveryDays.getOrDefault(emptyMap()),
                dashboardPaymentReadError = paymentDays.isFailure || deliveryDays.isFailure,
                orderReadError = visibleResult.exceptionOrNull()?.let { "주문 연결 기록 확인 필요 · 기기 원본은 보관됩니다." },
                orderLabels = allOrders.associate { it.orderNumber to (syncManager.orders?.displayNumber(it.orderNumber) ?: it.orderNumber) },
                orderServerLabels = runCatching { syncManager.orders?.feedback(allOrders).orEmpty() }
                    .getOrElse { allOrders.associate { order -> order.orderNumber to "연결 기록 확인 필요" } },
                unlinkedOrders = runCatching { syncManager.orders?.unresolvedNumbers().orEmpty() }.getOrDefault(emptyList())
            )
        }
    }

    private fun buildFilteredSellingInventory(
        allSellingInventory: List<SellingDisplayRow>,
        chosung: String
    ): List<SellingDisplayRow> {
        return allSellingInventory.filter { item ->
            checkChosung(item.speciesName, item.chosung, chosung)
        }
    }

    private suspend fun deductLocalInventoryFromSummary(summary: String): List<String> {
        val lines = summary.split("\n").filter { it.isNotBlank() }
        val skipped = linkedSetOf<String>()

        lines.forEach { line ->
            val item = parseLocalOrderLine(line) ?: return@forEach

            val farm = dao.getFarmByName(item.farmName.trim())
            val species = dao.getSpeciesByName(item.speciesName.trim())
            if (farm?.farmId == null || species?.speciesId == null || species.isActive != 1) {
                skipped += item.speciesName.trim()
                return@forEach
            }

            val farmId = farm.farmId ?: return@forEach
            val speciesId = species.speciesId ?: return@forEach

            val current = dao.getInventoryEntity(
                farmId = farmId,
                speciesId = speciesId,
                quality = item.quality,
                age = item.age,
                size = item.size,
                plantType = item.plantType
            ) ?: return@forEach

            val newQty = current.quantity - item.orderQty

            syncManager.inventory.recordInventoryChange(current, newQty.coerceAtLeast(0))
        }
        return skipped.toList()
    }

    fun selectChosung(chosung: String) {
        _uiState.update { currentState ->
            val allSpecies = currentState.allSpeciesList
            val allSelling = currentState.allSellingInventory

            val filteredSpecies = allSpecies.filter { species -> checkChosung(species.speciesName, species.chosung, chosung) }
            val filteredSelling = allSelling.filter { item -> checkChosung(item.speciesName, item.chosung, chosung) }

            currentState.copy(
                selectedChosung = chosung,
                speciesList = filteredSpecies,
                filteredSellingInventory = filteredSelling,
                selectedSpecies = null,
                inventoryList = emptyList(),
                isInputEnabled = false,
                isInputActive = false,
                inputQuantity = 0,
                inputWholesale = 0,
                inputRetail = 0
            )
        }
    }

    private fun checkChosung(name: String, dbChosung: String?, target: String): Boolean {
        if (!dbChosung.isNullOrBlank() && dbChosung == target) return true
        val firstChar = name.firstOrNull() ?: return false
        val charCode = firstChar.code

        if (charCode in 0xAC00..0xD7A3) {
            val chosungIndex = (charCode - 0xAC00) / (21 * 28)
            val chosungArray = arrayOf("ㄱ", "ㄲ", "ㄴ", "ㄷ", "ㄸ", "ㄹ", "ㅁ", "ㅂ", "ㅃ", "ㅅ", "ㅆ", "ㅇ", "ㅈ", "ㅉ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ")
            val calc = chosungArray.getOrNull(chosungIndex) ?: ""
            val norm = when (calc) {
                "ㄲ" -> "ㄱ"
                "ㄸ" -> "ㄷ"
                "ㅃ" -> "ㅂ"
                "ㅆ" -> "ㅅ"
                "ㅉ" -> "ㅈ"
                else -> calc
            }
            return norm == target
        }
        return false
    }

    private fun hasSellingItemsForChosung(
        allSelling: List<SellingDisplayRow>,
        chosung: String
    ): Boolean {
        return allSelling.any { item ->
            checkChosung(item.speciesName, item.chosung, chosung)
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

    private fun findFirstAvailableSellingChosung(
        allSelling: List<SellingDisplayRow>
    ): String {
        val orderedChosung = listOf(
            "ㄱ", "ㄴ", "ㄷ", "ㄹ", "ㅁ", "ㅂ", "ㅅ",
            "ㅇ", "ㅈ", "ㅊ", "ㅋ", "ㅌ", "ㅍ", "ㅎ"
        )

        return orderedChosung.firstOrNull { chosung ->
            hasSellingItemsForChosung(allSelling, chosung)
        } ?: "ㄱ"
    }

    // --- 🛒 [매매 모드 & 통화기록 로직] ---
    fun addToCart(item: SellingDisplayRow, qty: Int) {
        _uiState.update { currentState ->
            val currentCart = currentState.estimateCart.toMutableList()
            val existingIndex = currentCart.indexOfFirst {
                it.item.farmId == item.farmId &&
                        it.item.speciesId == item.speciesId &&
                        it.item.age == item.age &&
                        it.item.quality == item.quality &&
                        it.item.size == item.size &&
                        it.item.plantType == item.plantType}

            if (existingIndex != -1) {
                val newQty = currentCart[existingIndex].orderQuantity + qty
                if (newQty <= item.quantity) {
                    currentCart[existingIndex] = currentCart[existingIndex].copy(orderQuantity = newQty)
                    currentState.copy(estimateCart = currentCart, message = "✅ 장바구니 담김")
                } else {
                    currentState.copy(message = "⚠️ 재고 수량(${item.quantity}주)을 초과할 수 없습니다.")
                }
            } else {
                currentCart.add(CartItem(item, qty))
                currentState.copy(estimateCart = currentCart, message = "✅ 장바구니 담김")
            }
        }
    }

    /** Absolute inline-card quantity; preserve the original cart identity and stock bound. */
    fun updateCartQuantity(item: SellingDisplayRow, qty: Int) {
        _uiState.update { state ->
            if (qty < 0 || qty > item.quantity) return@update state.copy(message = "재고 수량(${item.quantity}주)을 초과할 수 없습니다.")
            val cart = state.estimateCart.toMutableList()
            val index = cart.indexOfFirst {
                it.item.farmId == item.farmId && it.item.speciesId == item.speciesId &&
                    it.item.age == item.age && it.item.quality == item.quality &&
                    it.item.size == item.size && it.item.plantType == item.plantType
            }
            if (qty == 0) { if (index >= 0) cart.removeAt(index) }
            else if (index >= 0) cart[index] = cart[index].copy(orderQuantity = qty)
            else cart.add(CartItem(item, qty))
            state.copy(estimateCart = cart)
        }
    }

    fun removeCartItem(index: Int) {
        _uiState.update { currentState ->
            val currentCart = currentState.estimateCart.toMutableList()
            if (index in currentCart.indices) currentCart.removeAt(index)
            currentState.copy(estimateCart = currentCart)
        }
    }

    fun clearCart() { _uiState.update { it.copy(estimateCart = emptyList()) } }
    fun clearMessage() { _uiState.update { it.copy(message = null) } }
    fun updateCustomerPhone(phone: String) { _uiState.update { it.copy(customerPhone = phone) } }

    fun fetchRecentCallLogs(context: android.content.Context) {
        viewModelScope.launch(Dispatchers.IO) {
            try {
                val cursor = context.contentResolver.query(
                    android.provider.CallLog.Calls.CONTENT_URI,
                    arrayOf(android.provider.CallLog.Calls.NUMBER, android.provider.CallLog.Calls.CACHED_NAME),
                    null, null, "${android.provider.CallLog.Calls.DATE} DESC"
                )

                val callLogs = mutableListOf<CallLogItem>()
                val seenNumbers = mutableSetOf<String>()

                cursor?.use {
                    val numberIndex = it.getColumnIndex(android.provider.CallLog.Calls.NUMBER)
                    val nameIndex = it.getColumnIndex(android.provider.CallLog.Calls.CACHED_NAME)

                    if (numberIndex != -1) {
                        while (it.moveToNext() && callLogs.size < 20) {
                            val num = it.getString(numberIndex) ?: ""
                            val name = if (nameIndex != -1) it.getString(nameIndex) else null
                            if (num.isNotBlank() && !seenNumbers.contains(num)) {
                                seenNumbers.add(num)
                                callLogs.add(CallLogItem(name, num))
                            }
                        }
                    }
                }

                if (callLogs.isNotEmpty()) _uiState.update { it.copy(recentCallList = callLogs) }
                else _uiState.update { it.copy(message = "⚠️ 통화 기록이 없습니다.") }
            } catch (e: SecurityException) {
                _uiState.update { it.copy(message = "🚫 통화 기록 권한이 거부되었습니다.") }
            } catch (e: Exception) {
                _uiState.update { it.copy(message = "❌ 오류: ${e.message}") }
            }
        }
    }

    // 🚨 1. 견적서 저장 함수 수정 (파라미터 추가 및 총액 합산 로직)
    fun saveCurrentQuote(isPrepaid: Boolean = false, shippingFee: Int = 0) {
        val state = _uiState.value
        if (state.estimateCart.isEmpty()) return

        val now = java.util.Date()
        val datePart = java.text.SimpleDateFormat("yyyyMMdd", java.util.Locale.KOREA).format(now)
        val displayDate = java.text.SimpleDateFormat("yyyy-MM-dd HH:mm", java.util.Locale.KOREA).format(now)

        viewModelScope.launch(Dispatchers.IO) {
            val lastId = dao.getLastQuoteId() ?: 0
            val quoteNumber = "QUOTE_${datePart}_${String.format("%03d", lastId + 1)}"

            val detailSummary = state.estimateCart.joinToString(separator = "\n") { cartItem ->
                "${cartItem.item.speciesName}|" +
                        "${cartItem.item.quality}|" +
                        "${cartItem.item.age}|" +
                        "${cartItem.item.size}|" +
                        "${cartItem.item.plantType}|" +
                        "${cartItem.orderQuantity}|" +
                        "${cartItem.item.retailPrice}|" +
                        "${cartItem.item.farmName}|" +
                        "${cartItem.item.wholesalePrice}"
            }

            // 🚨 카트 총액에 선불 택배비를 합산!
            val cartTotal = state.estimateCart.sumOf { it.item.retailPrice * it.orderQuantity }
            val finalTotalPrice = cartTotal + if (isPrepaid) shippingFee else 0

            dao.insertQuote(
                QuoteEntity(
                    quoteNumber = quoteNumber,
                    saveDate = displayDate,
                    customerPhone = state.customerPhone,
                    totalQty = state.estimateCart.sumOf { it.orderQuantity },
                    totalPrice = finalTotalPrice, // 🚨 수정됨: 택배비 포함된 총액
                    itemSummary = detailSummary,
                    isPrepaid = isPrepaid,        // 🚨 추가됨: 선불 여부 (DB Entity에 이 변수가 있어야 함!)
                    shippingFee = shippingFee     // 🚨 추가됨: 택배비 금액 (DB Entity에 이 변수가 있어야 함!)
                )
            )

            loadTodayData()
            clearCart()
            _uiState.update { it.copy(message = "💾 견적 저장완료: $quoteNumber") }
        }
    }

    // 🚨 중복 방지용 전역 카운터 함수 추가! (ViewModel 클래스 안에 넣어줘)
    private fun getNextOrderSequence(context: android.content.Context): Int {
        val pref = context.getSharedPreferences("NamuFarmPrefs", android.content.Context.MODE_PRIVATE)
        val today = OrderProtocol.day(System.currentTimeMillis())
        val lastDate = pref.getString("last_order_date", "")

        var currentSeq = pref.getInt("last_order_seq", 0)

        // 날짜가 바뀌었으면 카운터 리셋, 같으면 계속 증가
        if (today != lastDate) {
            currentSeq = 1
        } else {
            currentSeq += 1
        }

        // 변경된 값 저장
        check(currentSeq > 0) { "기기 주문번호 순번을 확인해주세요." }
        check(pref.edit().apply {
            putString("last_order_date", today)
            putInt("last_order_seq", currentSeq)
        }.commit()) { "주문번호를 기기에 저장하지 못했습니다." }

        return currentSeq
    }

    suspend fun reserveWebOrderNumber(requestId: String): String = checkNotNull(syncManager.orders).reserveWebNumber(requestId)

    /** Same confirmed number, one local order/queue transaction, no web stock deduction. */
    suspend fun createPaidWebOrder(orderNumber: String, record: com.example.namufarm.quotation.QuoteWorkflowRecord) =
        withContext(Dispatchers.IO) {
            val engine = checkNotNull(syncManager.orders)
            val payment = checkNotNull(record.sharedPayment)
            check(payment.confirmed && payment.orderNumber == orderNumber && payment.confirmedAt > 0)
            val draft = record.draft
            val lines = draft.validate(com.example.namufarm.quotation.QuoteDelivery.COMPLETE)
            val amount = com.example.namufarm.quotation.sharedAmount(draft)
            check(amount <= Int.MAX_VALUE && amount == payment.amount)
            val number = record.request.receiptNumber.ifBlank { record.request.requestId }
            val candidate = OrderEntity(orderNumber = orderNumber, orderDate = OrderProtocol.orderDate(payment.confirmedAt),
                customerPhone = draft.phone.filter(Char::isDigit), totalQty = lines.sumOf { it.orderQty },
                totalPrice = amount.toInt(), itemSummary = com.example.namufarm.domain.order.OrderSummaryCodec.encode(lines),
                receiverName = draft.recipient.recipientName.ifBlank { draft.recipient.customerName },
                note = "웹 견적 $number · 서버 입금확인", status = "입금확인", isPrepaid = draft.prepaid,
                shippingFee = draft.fee.trim().toIntOrNull()?.coerceAtLeast(0) ?: 0)
            engine.localChange {
                engine.checkWebCreation(orderNumber)
                val existing = dao.findOrdersByNumber(orderNumber)
                check(existing.size <= 1) { "기기 주문번호가 중복돼 있습니다. 기존 자료를 유지합니다." }
                check(!payment.orderCreated || existing.isNotEmpty()) {
                    "이미 생성했던 웹 주문이 기기에 없습니다. 새 주문을 만들지 않고 매매 동기화에서 기존 주문을 먼저 확인해주세요."
                }
                val order = existing.singleOrNull()?.copy(shippingFee = candidate.shippingFee) ?: candidate.also { dao.insertOrder(it) }
                check(order.customerPhone.filter(Char::isDigit) == candidate.customerPhone &&
                    order.totalPrice == candidate.totalPrice && order.totalQty == candidate.totalQty) {
                    "기존 주문과 입금확인 내용이 다릅니다. 주문 연결을 확인해주세요."
                }
                engine.ensureWebUpload(order, System.currentTimeMillis(), record)
                if (order.orderId != null) dao.updateOrder(order)
            }
            refreshLocalState()
            _uiState.update { it.copy(message = "입금확인 주문 기기 저장 · $orderNumber · 매매 동기화로 서버 반영을 확인해주세요.") }
        }

    fun convertQuoteToOrder(quote: QuoteEntity, context: Context, onLocalResult: (String?) -> Unit = {}) {
        viewModelScope.launch(Dispatchers.IO) {
            var savedNumber: String? = null
            try {
                val engine = checkNotNull(syncManager.orders)
                var skipped: List<String> = emptyList()
                val order = engine.localChange {
                    check(dao.findQuotesByNumber(quote.quoteNumber).singleOrNull() == quote) {
                        "이미 주문으로 전환했거나 견적이 바뀌었습니다. 기존 주문을 확인해주세요."
                    }
                    val at = System.currentTimeMillis()
                    val number = "ORDER_${OrderProtocol.day(at)}_${getNextOrderSequence(context).toString().padStart(3, '0')}"
                    check(dao.findOrdersByNumber(number).isEmpty()) { "기기 주문번호가 겹칩니다. 다시 확인해주세요." }
                    val order = OrderEntity(orderNumber = number, orderDate = OrderProtocol.orderDate(at),
                        customerPhone = quote.customerPhone, totalQty = quote.totalQty, totalPrice = quote.totalPrice,
                        itemSummary = quote.itemSummary, status = "입금확인", isPrepaid = quote.isPrepaid, shippingFee = quote.shippingFee)
                    engine.enqueueNew(order, at)
                    dao.insertOrder(order); dao.deleteQuote(quote)
                    skipped = deductLocalInventoryFromSummary(quote.itemSummary)
                    order
                }
                val notice = if (skipped.isEmpty()) "" else "\n재고 차감을 건너뛴 품목: ${skipped.joinToString(", ")}"
                attemptInventorySync(notice)
                refreshLocalState()
                _uiState.update { it.copy(message = "기기 주문 저장 · ${order.orderNumber}\n주문 서버 반영 대기 · 매매 동기화로 확인해주세요.$notice") }
                savedNumber = order.orderNumber
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { _uiState.update { it.copy(message = e.message ?: "주문과 전송 대기를 보관합니다.") } }
            // UI notification after the existing transaction and local list refresh only.
            withContext(Dispatchers.Main) { onLocalResult(savedNumber) }
        }
    }

    fun loadTodayData() {
        viewModelScope.launch(Dispatchers.IO) {
            refreshLocalState()
        }
    }

    fun deleteQuote(quote: QuoteEntity) {
        viewModelScope.launch(Dispatchers.IO) {
            dao.deleteQuote(quote)
            refreshLocalState()
            _uiState.update { it.copy(message = "🗑️ 견적서가 삭제되었습니다.") }
        }
    }

    fun updateOrderStatus(order: OrderEntity, newStatus: String) {
        viewModelScope.launch(Dispatchers.IO) {
            try {
                val engine = checkNotNull(syncManager.orders)
                engine.localChange {
                    val current = dao.findOrdersByNumber(order.orderNumber).singleOrNull() ?: error("현재 주문을 다시 확인해주세요.")
                    val targetStatus = OrderProtocol.status(newStatus)
                    if (targetStatus == "배송완료") {
                        check(current == order && OrderProtocol.status(current.status) == "입금확인") { "주문이 바뀌었습니다. 다시 확인해주세요." }
                        check(engine.feedback(listOf(current))[current.orderNumber] == "서버 반영 확인") { "먼저 매매 동기화에서 서버 반영을 확인해주세요." }
                    }
                    val next = current.copy(status = targetStatus)
                    if (current != next) {
                        engine.enqueueChange(current, next, "status", System.currentTimeMillis())
                        dao.updateOrder(next)
                    }
                }
                refreshLocalState()
                _uiState.update { it.copy(message = "기기 상태 저장 · 서버 반영 대기. 매매 동기화로 확인해주세요.") }
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { _uiState.update { it.copy(message = e.message ?: "주문 상태와 대기를 보관합니다.") } }
        }
    }

    fun deleteOrder(order: OrderEntity) {
        viewModelScope.launch(Dispatchers.IO) {
            try {
                val engine = checkNotNull(syncManager.orders)
                engine.localChange {
                    val current = dao.findOrdersByNumber(order.orderNumber).singleOrNull() ?: error("현재 주문을 다시 확인해주세요.")
                    engine.enqueueChange(current, current, "delete", System.currentTimeMillis())
                }
                _uiState.update { it.copy(message = "삭제 요청 저장 · 매매 동기화에서 서버 삭제를 확인한 뒤 기기에서도 삭제합니다.") }
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { _uiState.update { it.copy(message = e.message ?: "기존 주문을 보관합니다.") } }
        }
    }

    fun selectFarmForStock(farm: FarmEntity) {
        _uiState.update { it.copy(selectedFarm = farm, selectedSpecies = null, inventoryList = emptyList(),
            isInputActive = false, isInputEnabled = false) }
    }
    fun setQuantity(value: Int) { _uiState.update { it.copy(inputQuantity = value.coerceAtLeast(0)) } }
    fun setWholesale(value: Int) { _uiState.update { it.copy(inputWholesale = value.coerceAtLeast(0)) } }
    fun setRetail(value: Int) { _uiState.update { it.copy(inputRetail = value.coerceAtLeast(0)) } }

    // A new farm starts with an unselected seedling in the first initial group.
    fun selectFarm(farm: FarmEntity) {
        _uiState.update { it.copy(selectedFarm = farm, selectedSpecies = null,
            isInputEnabled = false, isInputActive = false, inventoryList = emptyList()) }
        selectChosung("ㄱ")
    }

    // 🚨 2. 묘목 선택 시, 농원이 없어도 무조건 선택되도록 제한(return) 해제!
    fun selectSpecies(species: SpeciesEntity) {
        _uiState.update { it.copy(selectedSpecies = species, isInputEnabled = true,
            isInputActive = false, inventoryList = emptyList()) }

        val farmId = _uiState.value.selectedFarm?.farmId
        val specId = species.speciesId

        // 농원과 묘목이 모두 선택되었을 때만 재고 리스트를 불러옴
        if (farmId != null && specId != null) {
            loadInventory(farmId, specId)
        } else {
            _uiState.update { it.copy(inventoryList = emptyList()) }
        }
    }

    private fun loadInventory(farmId: Int, speciesId: Int) {
        viewModelScope.launch(Dispatchers.IO) {
            val rows = dao.getInventoryRows(farmId, speciesId)
            _uiState.update { current ->
                if (current.selectedFarm?.farmId == farmId && current.selectedSpecies?.speciesId == speciesId)
                    current.copy(inventoryList = rows)
                else current
            }
        }
    }

    fun activateNewInput() {
        _uiState.update {
            if (it.selectedSpecies == null || !it.isInputEnabled) it
            else it.copy(inputQuantity = 0, inputWholesale = 0, inputRetail = 0, isInputActive = true, inputSizeRaw = null, inputAgeReadOnly = false)
        }
    }

    // 🚨 새로 추가된 크기 및 타입 업데이트 함수
    fun updateSize(meters: Float) { _uiState.update { it.copy(inputSizeMeters = meters) } }
    fun updatePlantType(type: String) { _uiState.update { it.copy(inputPlantType = type) } }

    fun updateAge(age: String) { _uiState.update { it.copy(inputAge = age) } }
    fun updateQuality(q: String) { _uiState.update { it.copy(inputQuality = q) } }
    fun addQuantity(amount: Int) { _uiState.update { it.copy(inputQuantity = it.inputQuantity + amount) } }
    fun addWholesale(amount: Int) { _uiState.update { it.copy(inputWholesale = it.inputWholesale + amount) } }
    fun addRetail(amount: Int) { _uiState.update { it.copy(inputRetail = it.inputRetail + amount) } }
    fun resetInput() { _uiState.update { it.copy(inputQuantity = 0, inputWholesale = 0, inputRetail = 0) } }
    fun resetQuantityToSoldOut() { _uiState.update { it.copy(inputQuantity = 0, inputWholesale = 0, inputRetail = 0) } }
    fun resetWholesale() { _uiState.update { it.copy(inputWholesale = 0) } }
    fun resetRetail() { _uiState.update { it.copy(inputRetail = 0) } }

    fun showMessage(msg: String) {
        _uiState.update { it.copy(message = msg) }
    }

    // 🚨 1. 수정됨: V2 규격에 맞춰 size와 plantType 로드 기능 추가
    fun loadExistingRowToInput(row: InventoryDisplayRow, allSpecies: List<SpeciesEntity>) {
        val spec = allSpecies.find { it.speciesId == row.speciesId }

        // "1.5m" -> 1.5f 로 변환 (에러 대비 0f 기본값)
        val sizeVal = row.size.replace("m", "").toFloatOrNull() ?: 0f

        _uiState.update { it.copy(
            selectedSpecies = spec,
            inputAge = row.age,
            inputSizeRaw = row.size.takeUnless { Regex("^\\d+(\\.\\d)?m$").matches(it) },
            inputAgeReadOnly = row.age.isNotEmpty() && !Regex("^\\d+년생$").matches(row.age),
            inputSizeMeters = sizeVal,      // 🚨 추가
            inputPlantType = row.plantType, // 🚨 추가
            inputQuality = row.quality,
            inputQuantity = row.quantity,
            inputWholesale = row.wholesalePrice,
            inputRetail = row.retailPrice,
            isInputActive = true
        ) }
    }

    private fun attemptInventorySync(completionNotice: String = "") {
        viewModelScope.launch(Dispatchers.IO) {
            val result = syncManager.inventory.sync(refreshMasters = false)
            refreshLocalState()
            recordInventoryOutcome(result.copy(message = result.message + completionNotice), refreshMasters = false)
        }
    }

    fun saveInventory(onLocalSaved: (() -> Unit)? = null) {
        val state = _uiState.value
        val farmId = state.selectedFarm?.farmId ?: return
        val speciesId = state.selectedSpecies?.speciesId ?: return
        viewModelScope.launch(Dispatchers.IO) {
            try {
                val size = state.inputSizeRaw ?: "${String.format(java.util.Locale.KOREA, "%.1f", state.inputSizeMeters)}m"
                val target = FarmInventoryEntity(farmId, speciesId, state.inputQuality, state.inputAge, size,
                    state.inputPlantType, state.inputQuantity.coerceAtLeast(0), state.inputWholesale, state.inputRetail)
                syncManager.inventory.recordInventoryChange(target, target.quantity)
                val rows = dao.getInventoryRows(farmId, speciesId)
                refreshLocalState()
                _uiState.update { it.copy(inputQuantity = 0, inputWholesale = 0, inputRetail = 0,
                    inventoryList = rows, message = "휴대폰 저장 완료 · 서버 반영 대기 ${syncManager.inventory.pendingCount()}건") }
                withContext(Dispatchers.Main) { onLocalSaved?.invoke() }
                val result = syncManager.inventory.sync(refreshMasters = false)
                refreshLocalState()
                recordInventoryOutcome(result.copy(message = if (result.success) "휴대폰 저장 완료 · 서버 반영 완료"
                    else "휴대폰 저장 완료 · 서버 반영 대기 ${syncManager.inventory.pendingCount()}건 · ${result.message}"), refreshMasters = false)
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { _uiState.update { it.copy(message = "재고 처리 확인이 필요합니다. 기존 자료와 대기를 유지합니다: ${e.message}") } }
        }
    }

    fun syncDataWithGoogleSheet() = syncInventoryWithMasters()
    fun syncInventoryWithMasters() {
        val accepted = synchronized(syncClearGate) {
            !clearingPendingSync.get() && syncingOrders.compareAndSet(false, true)
        }
        if (!accepted) {
            if (clearingPendingSync.get()) _uiState.update { it.copy(message = "전송 대기 정리 중입니다. 완료 후 동기화해주세요.") }
            return
        }
        viewModelScope.launch(Dispatchers.IO) {
            _uiState.update { it.copy(orderSyncBusy = true, message = "농원·묘목·재고·주문을 동기화하는 중입니다.") }
            try {
                val stock = syncManager.inventory.sync(refreshMasters = true)
                val orders = syncManager.orders?.sync() ?: OrderSyncOutcome(false, "주문 연결이 준비되지 않았습니다.")
                refreshLocalState()
                val readError = _uiState.value.orderReadError
                val complete = stock.success && orders.success && readError == null
                val feedback = listOfNotNull(stock.message, orders.message, readError).joinToString("\n")
                _uiState.update { it.copy(message = feedback,
                    lastSyncError = if (complete) null else feedback,
                    lastMasterSyncAt = if (complete) System.currentTimeMillis() else it.lastMasterSyncAt) }
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) {
                val error = e.message ?: "동기화를 완료하지 못했습니다. 자료와 전송 대기를 보관합니다."
                _uiState.update { it.copy(message = error, lastSyncError = error) }
            }
            finally { synchronized(syncClearGate) {
                _uiState.update { it.copy(orderSyncBusy = false) }; syncingOrders.set(false)
            } }
        }
    }

    fun reviewOrderConnection(number: String) {
        if (!reviewingOrder.compareAndSet(false, true)) return
        _uiState.update { it.copy(orderReviewBusy = true) }
        viewModelScope.launch(Dispatchers.IO) {
            try { val review = checkNotNull(syncManager.orders).review(number)
                _uiState.update { it.copy(orderLinkReview = review) }
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { _uiState.update { it.copy(message = e.message ?: "서버 주문을 확인하지 못했습니다.") } }
            finally { reviewingOrder.set(false); _uiState.update { it.copy(orderReviewBusy = false) } }
        }
    }
    fun dismissOrderReview() { if (!reviewingOrder.get()) _uiState.update { it.copy(orderLinkReview = null) } }
    fun useServerOrder(local: String, server: String) = resolveOrderReview {
        checkNotNull(syncManager.orders).useServer(local, server)
    }
    fun registerManualOrder(local: String) = resolveOrderReview {
        checkNotNull(syncManager.orders).registerManual(local)
    }
    private fun resolveOrderReview(action: suspend () -> Unit) {
        if (!reviewingOrder.compareAndSet(false, true)) return
        _uiState.update { it.copy(orderReviewBusy = true) }
        viewModelScope.launch(Dispatchers.IO) {
            try {
                action(); refreshLocalState()
                _uiState.update { it.copy(orderLinkReview = null, message = "주문 연결을 저장했습니다. 매매 동기화로 서버 반영을 확인해주세요.") }
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { _uiState.update { it.copy(message = e.message ?: "기존 주문과 대기를 유지합니다.") } }
            finally { reviewingOrder.set(false); _uiState.update { it.copy(orderReviewBusy = false) } }
        }
    }
    private fun recordInventoryOutcome(result: InventoryOutcome, refreshMasters: Boolean) {
        _uiState.update { it.copy(message = result.message,
            lastSyncError = if (result.success) null else result.message,
            lastMasterSyncAt = if (refreshMasters && result.success) System.currentTimeMillis() else it.lastMasterSyncAt) }
    }
    fun syncFarmMasterFromGoogleSheet() = syncMasterDirectory(OperationsMasterSync.FARM)
    fun syncSpeciesMasterFromGoogleSheet() = syncMasterDirectory(OperationsMasterSync.SPECIES)

    private fun syncMasterDirectory(kind: String?) {
        viewModelScope.launch(Dispatchers.IO) {
            _uiState.update { it.copy(message = "🔄 농원·묘목 운영 시트 동기화 중...") }
            val result = syncManager.masters.sync(kind)
            recordSyncOutcome(result)
            refreshLocalState()
            _uiState.update { it.copy(message = result.message) }
        }
    }

    fun resetEstimateSession() {
        _uiState.update {
            it.copy(
                estimateCart = emptyList(),
                customerPhone = "",
                message = null
            )
        }
    }

    private fun buildDetailedItemSummary(cart: List<CartItem>): String {
        return cart.joinToString(separator = "\n") { cartItem ->
            "${cartItem.item.speciesName} ${cartItem.item.age} ${cartItem.item.quality} ${cartItem.orderQuantity}주"
        }
    }

    // 🚨 [수정] 빈칸인 스펙은 문자에서 아예 지워지도록 스마트 문자열(buildSpecText) 적용!
    fun generateQuoteText(isPrepaid: Boolean = true, shippingFee: Int = 0): String {
        val cart = _uiState.value.estimateCart
        if (cart.isEmpty()) return ""

        val sb = StringBuilder()
        sb.append("[나무팜 견적서]\n\n")
        var totalRetail = 0
        cart.forEach { cartItem ->
            val price = cartItem.item.retailPrice * cartItem.orderQuantity
            totalRetail += price

            // 🚨 바로 여기! 무식한 슬래시(/) 조합을 빼고, 비어있는 값은 알아서 날려주는 buildSpecText 적용!
            val specText = buildSpecText(
                quality = cartItem.item.quality,
                age = cartItem.item.age,
                size = cartItem.item.size,
                plantType = cartItem.item.plantType,
                separator = " / "
            )

            sb.append("🌱 ${cartItem.item.speciesName} ($specText)\n")
            sb.append(" - 수량: ${String.format("%,d", cartItem.orderQuantity)}주\n")
            sb.append(" - 단가: ${String.format("%,d", cartItem.item.retailPrice)}원\n")
            sb.append(" - 금액: ${String.format("%,d", price)}원\n\n")
        }
        sb.append("================\n")

        // 택배비 선불/후불 분기 처리
        if (isPrepaid) {
            sb.append("상품 합계: ${String.format("%,d", totalRetail)}원\n")
            sb.append(if (shippingFee == 0) "배송비: $SELLER_FREIGHT\n" else "배송비(선불): ${String.format("%,d", shippingFee)}원\n")
            sb.append("총 견적 금액: ${String.format("%,d", totalRetail + shippingFee)}원\n\n")
        } else {
            sb.append("배송비: 후불(착불)\n")
            sb.append("총 견적 금액: ${String.format("%,d", totalRetail)}원\n\n")
        }

        sb.append("[입금 계좌]\n")
        sb.append("농협 328-12-035671 오진웅\n\n")
        sb.append("입금하시고 주소와 성함 문자주세요.\n\n")
        sb.append("감사합니다. ^^")

        return sb.toString()
    }

    // 🚨 [수정] DB에 저장된 QuoteEntity를 읽어서 문자 보낼 때도 택배비 내역 추가!
    fun generateQuoteTextFromEntity(quote: QuoteEntity): String {
        val sb = StringBuilder()
        sb.append("[나무팜 견적서]\n\n")

        val lines = quote.itemSummary.split("\n").filter { it.isNotBlank() }
        lines.forEach { line ->
            val parts = line.split("|")

            if (parts.size >= 9) {
                val species = parts[0]
                val quality = parts[1]
                val age = parts[2]
                val size = parts[3]
                val plantType = parts[4]
                val qty = parts[5].toIntOrNull() ?: 0
                val price = parts[6].toIntOrNull() ?: 0

                sb.append("🌱 $species ($quality / $age / $size / $plantType)\n")
                sb.append(" - 수량: ${String.format("%,d", qty)}주\n")
                sb.append(" - 단가: ${String.format("%,d", price)}원\n")
                sb.append(" - 금액: ${String.format("%,d", qty * price)}원\n\n")
            } else if (parts.size >= 7) {
                // 예전 저장 포맷도 호환
                val species = parts[0]
                val quality = parts[1]
                val age = parts[2]
                val qty = parts[3].toIntOrNull() ?: 0
                val price = parts[4].toIntOrNull() ?: 0

                sb.append("🌱 $species ($quality / $age)\n")
                sb.append(" - 수량: ${String.format("%,d", qty)}주\n")
                sb.append(" - 단가: ${String.format("%,d", price)}원\n")
                sb.append(" - 금액: ${String.format("%,d", qty * price)}원\n\n")
            }
        }

        sb.append("================\n")

        // 🚨 택배비 선불/후불 분기 처리
        if (quote.isPrepaid) {
            val itemTotal = quote.totalPrice - quote.shippingFee
            sb.append("상품 합계: ${String.format("%,d", itemTotal)}원\n")
            sb.append(if (quote.shippingFee == 0) "배송비: $SELLER_FREIGHT\n" else "배송비(선불): ${String.format("%,d", quote.shippingFee)}원\n")
        } else {
            sb.append("배송비: 후불(착불)\n")
        }

        sb.append("총 견적 금액: ${String.format("%,d", quote.totalPrice)}원\n\n")
        sb.append("[입금 계좌]\n")
        sb.append("농협 328-12-035671 오진웅\n\n")
        sb.append("감사합니다. ^^")

        return sb.toString()
    }

    // 🚨 브로가 발급받은 승인키 (상수로 정의)
    private val JUSO_API_KEY = ""

    fun clearJusoResults() {
        _uiState.update { it.copy(jusoResults = emptyList()) }
    }

    fun searchAddress(keyword: String) {
        if (keyword.length < 2) {
            _uiState.update { it.copy(jusoResults = emptyList()) }
            return
        }

        viewModelScope.launch(Dispatchers.IO) {
            try {
                val response = RetrofitClient.jusoApi.searchAddress(JUSO_API_KEY, keyword)
                val common = response.results.common

                if (common.errorCode == "0") {
                    _uiState.update {
                        it.copy(
                            jusoResults = response.results.juso ?: emptyList()
                        )
                    }
                } else {
                    _uiState.update {
                        it.copy(
                            jusoResults = emptyList()
                        )
                    }
                }
            } catch (e: Exception) {
                android.util.Log.e("Juso", "주소 검색 실패", e)
                _uiState.update {
                    it.copy(
                        jusoResults = emptyList(),
                        message = "주소 검색 오류: ${e.message}"
                    )
                }
            }
        }
    }
    fun updateOrderDeliveryInfo(order: OrderEntity, receiverName: String, zipNo: String,
        roadAddress: String, detailAddress: String, note: String) {
        viewModelScope.launch(Dispatchers.IO) {
            try {
                check(receiverName.isNotBlank() && roadAddress.isNotBlank()) { "받는사람과 기본 주소를 입력해주세요." }
                val engine = checkNotNull(syncManager.orders)
                engine.localChange {
                    val current = dao.findOrdersByNumber(order.orderNumber).singleOrNull() ?: error("현재 주문을 다시 확인해주세요.")
                    check(current == order) { "배송정보가 바뀌었습니다. 주문을 다시 열어주세요." }
                    val next = current.copy(receiverName = receiverName, zipNo = zipNo, roadAddress = roadAddress,
                        detailAddress = detailAddress, note = OrderProtocol.memoPreservingTracking(note, current.note))
                    if (current != next) {
                        engine.enqueueChange(current, next, "delivery", System.currentTimeMillis())
                        dao.updateOrder(next)
                    }
                }
                refreshLocalState()
                _uiState.update { it.copy(message = "기기 배송정보 저장 · 서버 반영 대기. 매매 동기화로 확인해주세요.") }
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { _uiState.update { it.copy(message = e.message ?: "배송정보와 전송 대기를 보관합니다.") } }
        }
    }

    fun registerOrderTracking(order: OrderEntity, number: String) {
        viewModelScope.launch(Dispatchers.IO) {
            try {
                val engine = checkNotNull(syncManager.orders)
                engine.localChange {
                    val current = dao.findOrdersByNumber(order.orderNumber).singleOrNull() ?: error("현재 주문을 다시 확인해주세요.")
                    check(current == order && OrderProtocol.status(current.status) == "입금확인") { "입금확인 주문을 다시 확인해주세요." }
                    check(engine.feedback(listOf(current))[current.orderNumber] == "서버 반영 확인") { "먼저 매매 동기화에서 서버 반영을 확인해주세요." }
                    check(dao.getTodayOrders().none { it.orderNumber != current.orderNumber && number in OrderProtocol.trackingMarkers(it.note) }) {
                        "기기 내 다른 주문에 이미 등록된 송장번호입니다."
                    }
                    val next = current.copy(note = OrderProtocol.noteWithTracking(current.note, number))
                    if (current != next) {
                        engine.enqueueChange(current, next, "delivery", System.currentTimeMillis())
                        dao.updateOrder(next)
                    }
                }
                refreshLocalState()
                _uiState.update { it.copy(message = "기기 송장 저장 · 매매 동기화로 서버 반영을 확인해주세요.") }
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) { _uiState.update { it.copy(message = e.message ?: "송장과 전송 대기를 보관합니다.") } }
        }
    }

    fun saveFarm(farmId: Int?, farmName: String, address: String, phone: String, memo: String) {
        viewModelScope.launch(Dispatchers.IO) {
            val result = syncManager.masters.saveFarm(FarmEntity(farmId, farmName.trim(),
                address.trim(), phone.trim(), memo.trim()))
            recordSyncOutcome(result)
            refreshLocalState()
            _uiState.update { state -> state.copy(
                selectedFarm = state.farmList.find { it.farmId == result.localId },
                message = result.message) }
        }
    }

    fun deleteFarm(farmId: Int) {
        viewModelScope.launch(Dispatchers.IO) {
            val result = syncManager.masters.deleteFarm(farmId)
            recordSyncOutcome(result)
            refreshLocalState()
            _uiState.update { it.copy(selectedFarm = null, selectedSpecies = null,
                inventoryList = emptyList(), speciesList = emptyList(),
                isSpeciesEnabled = false, isInputEnabled = false, isInputActive = false,
                message = result.message) }
        }
    }

    fun saveSpecies(speciesId: Int?, speciesName: String, nameFarm: String,
                    chosung: String, category: String, memo: String, isActive: Int = 1) {
        viewModelScope.launch(Dispatchers.IO) {
            val result = syncManager.masters.saveSpecies(SpeciesEntity(speciesId, speciesName.trim(),
                nameFarm.trim(), chosung.trim(), category.trim(), memo.trim(), isActive))
            recordSyncOutcome(result)
            refreshLocalState()
            _uiState.update { it.copy(message = result.message) }
        }
    }

    fun deleteSpecies(speciesId: Int) {
        viewModelScope.launch(Dispatchers.IO) {
            if (syncManager.inventory.hasStockOrPending(speciesId)) {
                _uiState.update { it.copy(message = "이 묘목의 재고를 먼저 삭제하고 동기화해주세요.") }
                return@launch
            }
            val result = syncManager.masters.deleteSpecies(speciesId)
            recordSyncOutcome(result)
            refreshLocalState()
            _uiState.update { it.copy(message = result.message) }
        }
    }
    private fun recordSyncOutcome(result: MasterSyncOutcome) {
        val pending = dao.getAllPendingSync()
        _uiState.update { it.copy(
            pendingSyncCount = pending.size,
            oldestPendingAt = pending.minOfOrNull { row -> row.createdAt },
            lastSyncError = if (result.success) pending.asReversed()
                .firstOrNull { row -> row.lastError.isNotBlank() }?.lastError else result.message
        ) }
    }

    fun requestPendingSyncClear() {
        if (clearingPendingSync.get() || syncingOrders.get()) {
            _uiState.update { it.copy(message = "동기화 또는 정리 중에는 전송 대기를 비울 수 없습니다.") }
            return
        }
        viewModelScope.launch(Dispatchers.IO) {
            confirmedPendingSync = dao.getAllPendingSync()
            if (syncManager.orders?.canClear(confirmedPendingSync) == false) {
                _uiState.update { it.copy(message = "제출한 주문 대기는 일괄 삭제하지 않습니다. 같은 작업을 동기화하거나 주문 연결 확인에서 정리해주세요.") }
                return@launch
            }
            if (confirmedPendingSync.isEmpty()) {
                _uiState.update { it.copy(message = "전송 대기가 없습니다.") }
                return@launch
            }
            _uiState.update { it.copy(
                pendingSyncClearStep = PendingSyncClearStep.FIRST_CONFIRMATION,
                pendingSyncDeleteCount = confirmedPendingSync.size
            ) }
        }
    }

    fun continuePendingSyncClear() {
        if (syncingOrders.get()) return
        _uiState.update {
            if (it.pendingSyncClearStep == PendingSyncClearStep.FIRST_CONFIRMATION)
                it.copy(pendingSyncClearStep = PendingSyncClearStep.FINAL_CONFIRMATION) else it
        }
    }

    fun cancelPendingSyncClear() {
        if (clearingPendingSync.get()) return
        confirmedPendingSync = emptyList()
        _uiState.update { it.copy(pendingSyncClearStep = PendingSyncClearStep.NONE, pendingSyncDeleteCount = 0) }
    }

    fun backupAndClearConfirmedPendingSync(context: Context) {
        if (_uiState.value.pendingSyncClearStep != PendingSyncClearStep.FINAL_CONFIRMATION) return
        val accepted = synchronized(syncClearGate) {
            !syncingOrders.get() && clearingPendingSync.compareAndSet(false, true)
        }
        if (!accepted) {
            _uiState.update { it.copy(message = "동기화 또는 정리 중입니다. 전송 대기를 보존합니다.") }
            return
        }
        val confirmed = confirmedPendingSync.toList()
        _uiState.update { it.copy(isClearingPendingSync = true) }
        viewModelScope.launch(Dispatchers.IO) {
            var backup: File? = null
            try {
                val deleted = syncManager.masters.database.withTransaction {
                    val rows = dao.getAllPendingSync()
                    when {
                        rows != confirmed -> null // The changed queue needs two new confirmations.
                        syncManager.orders?.canClear(rows) == false -> error("제출한 주문의 결과가 불명확해 전송 대기를 보존합니다.")
                        rows.isEmpty() -> 0
                        else -> {
                            backup = writePendingSyncBackup(context.applicationContext, rows)
                            syncManager.orders?.clearUnsubmittedLinks(rows)
                            dao.clearAllPendingSync() // Backup failure rolls back and never reaches DELETE.
                        }
                    }
                }
                _uiState.update { it.copy(message = when {
                    deleted == null -> "전송 대기 내용이 변경되어 삭제하지 않았습니다. 다시 확인해주세요."
                    deleted == 0 -> "전송 대기가 없습니다."
                    else -> "전송 대기 ${deleted}건 삭제 · 백업: ${backup!!.name}"
                }) }
            } catch (e: CancellationException) {
                throw e
            } catch (e: Exception) {
                _uiState.update { it.copy(message = if (backup == null)
                    "백업 저장에 실패해 삭제하지 않았습니다"
                else "전송 대기 삭제에 실패했습니다 · 백업: ${backup!!.name}") }
            } finally {
                confirmedPendingSync = emptyList()
                _uiState.update { it.copy(
                    pendingSyncClearStep = PendingSyncClearStep.NONE,
                    pendingSyncDeleteCount = 0,
                    isClearingPendingSync = false
                ) }
                synchronized(syncClearGate) { clearingPendingSync.set(false) }
            }
        }
    }
}

// 🚨 3. 수정됨: Factory 클래스에도 SyncManager 파라미터 추가
class ManagementViewModelFactory(
    private val dao: ManagementDao,
    private val syncManager: SyncManager // 👈 공장에도 엔진 부품 공급
) : ViewModelProvider.Factory {
    override fun <T : ViewModel> create(modelClass: Class<T>): T {
        @Suppress("UNCHECKED_CAST")
        return ManagementViewModel(dao, syncManager) as T // 👈 조립 완료
    }
}
