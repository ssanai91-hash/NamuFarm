package com.example.namufarm.quotemode

import android.content.Context
import com.example.namufarm.ui.theme.NamuMessage
import androidx.lifecycle.ViewModel
import androidx.lifecycle.ViewModelProvider
import androidx.lifecycle.viewModelScope
import com.example.namufarm.data.WebQuoteRequestEntity
import com.example.namufarm.quotation.AndroidQuoteWorkflowStore
import kotlinx.coroutines.CancellationException
import kotlinx.coroutines.Dispatchers
import kotlinx.coroutines.flow.MutableStateFlow
import kotlinx.coroutines.flow.asStateFlow
import kotlinx.coroutines.flow.collect
import kotlinx.coroutines.flow.update
import kotlinx.coroutines.launch

data class InitialDeleteFeedback(val phase: String, val requestId: String, val error: String? = null)
data class InitialQuoteUiState(
    val requests: List<WebQuoteRequestEntity> = emptyList(),
    val editingRequest: WebQuoteRequestEntity? = null,
    val lastSyncAt: Long? = null,
    val busy: Boolean = false, val message: NamuMessage? = null,
    val deferredCount: Int = 0, val deleteFeedback: InitialDeleteFeedback? = null,
    val dashboardCacheReady: Boolean = false
)

class InitialQuoteViewModel(
    val connection: InitialQuoteConnection, private val store: AndroidQuoteWorkflowStore
) : ViewModel() {
    private val mutable = MutableStateFlow(InitialQuoteUiState(busy = true))
    val uiState = mutable.asStateFlow()
    init {
        // A quote the seller deleted on another phone/PC also leaves this phone's confirmed list.
        connection.knownRequestIds = { store.records().map { it.request.requestId }.filter { com.example.namufarm.data.remote.WebQuoteValidator.validId(it) }.toSet() }
        connection.onServerDeleted = { ids -> ids.filterNot(store::serverDeleted).toSet() }
        connection.onReceiveProgress = { text -> mutable.update { it.copy(message = NamuMessage(text)) } }
        viewModelScope.launch(Dispatchers.IO) {
            var firstCache = true
            try {
                connection.observeCache().collect { cache ->
                    val initial = firstCache
                    firstCache = false
                    mutable.update { it.copy(requests = cache.requests, deferredCount = cache.deferredCount, dashboardCacheReady = true,
                        busy = if (initial) false else it.busy) }
                }
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) {
                mutable.update { it.copy(busy = false, dashboardCacheReady = false,
                    message = NamuMessage("저장된 견적 확인이 필요합니다: " + e.message, true)) }
            }
        }
    }
    fun refresh() {
        if (mutable.value.busy) return
        mutable.update { it.copy(busy = true, message = NamuMessage("견적 목록을 동기화하는 중…")) }
        viewModelScope.launch(Dispatchers.IO) {
            try {
                connection.refresh()
                val notice = heldDeleteNotice()
                mutable.update { it.copy(message = NamuMessage(listOfNotNull("견적 목록을 동기화했습니다.", notice).joinToString("\n"),
                    notice != null), lastSyncAt = System.currentTimeMillis()) }
            } catch (e: CancellationException) { throw e }
            catch (e: QuoteReceivePending) { mutable.update { it.copy(message = NamuMessage(e.message.orEmpty())) } }
            catch (e: Exception) {
                mutable.update { it.copy(message = NamuMessage(e.message ?: "기존 자료를 유지합니다. 다시 가져와주세요.", true)) }
            } finally { mutable.update { it.copy(busy = false) } }
        }
    }
    /** Deleted on another device, but this phone has not answered whether it was sent. Other quotes are unaffected. */
    private fun heldDeleteNotice(): String? {
        val ids = connection.heldDeletes()
        if (ids.isEmpty()) return null
        val name = store.records().firstOrNull { it.request.requestId in ids }?.request?.customerName.orEmpty().ifBlank { "이름 없음" }
        return "$name" + (if (ids.size > 1) " 외 ${ids.size - 1}건" else "") + " 견적은 다른 기기에서 삭제됐지만 이 휴대폰에 확인할 일이 남아 있어요. " +
            "견적을 열어 확인해주세요. 보내지 않았다면 ‘아직 안 보냈어요’를 누르면 정리됩니다."
    }
    fun read(id: String) {
        viewModelScope.launch(Dispatchers.IO) {
            try { connection.read(id) }
            catch (e: CancellationException) { throw e }
            catch (e: Exception) { mutable.update { it.copy(message = NamuMessage("읽음 표시를 저장하지 못했습니다: " + e.message, true)) } }
        }
    }
    fun close(id: String) {
        if (mutable.value.busy) return
        mutable.update { it.copy(busy = true, deleteFeedback = InitialDeleteFeedback("deleting", id)) }
        viewModelScope.launch(Dispatchers.IO) {
            try {
                val current = connection.latestRequest(id)
                check(current?.status == "신규") { "이미 처리된 요청입니다. 가져오기 후 다시 확인해주세요." }
                connection.close(id); store.remove(id)
                mutable.update { it.copy(editingRequest = null, deleteFeedback = InitialDeleteFeedback("success", id)) }
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) {
                mutable.update { it.copy(deleteFeedback = InitialDeleteFeedback("error", id, e.message)) }
            } finally { mutable.update { it.copy(busy = false) } }
        }
    }
    /**
     * Seller (admin) delete from the list's trash button. The server tombstone removes the quote on every
     * phone and PC. Paid/closed quotes stay with their sale. Never sends or resends a message.
     */
    fun adminDelete(id: String) {
        if (mutable.value.busy) return
        mutable.update { it.copy(busy = true, deleteFeedback = InitialDeleteFeedback("deleting", id)) }
        viewModelScope.launch(Dispatchers.IO) {
            try {
                val current = connection.latestRequest(id)
                check(current == null || current.status !in com.example.namufarm.quotation.CLOSED_QUOTE_STATES) {
                    "입금확인된 견적은 매매에서 관리하므로 여기서 삭제할 수 없어요."
                }
                // Already gone on the server (deleted elsewhere or expired): only this phone's record remains.
                connection.close(id, admin = true)
                check(store.serverDeleted(id)) {
                    "서버에서는 삭제했지만 이 휴대폰에 끝나지 않은 확인이 있어 기록을 보관했습니다. 견적을 열어 확인해주세요."
                }
                mutable.update { it.copy(editingRequest = null, deleteFeedback = InitialDeleteFeedback("success", id)) }
            } catch (e: CancellationException) { throw e }
            catch (e: Exception) {
                mutable.update { it.copy(deleteFeedback = InitialDeleteFeedback("error", id, e.message)) }
            } finally { mutable.update { it.copy(busy = false) } }
        }
    }
    /** Launch/resume: change counter only, then changed rows. Quiet when nothing changed or offline. */
    fun checkForChanges() {
        if (mutable.value.busy) return
        viewModelScope.launch(Dispatchers.IO) {
            try {
                val count = connection.syncIfChanged() ?: return@launch
                val notice = heldDeleteNotice()
                val text = listOfNotNull(if (count > 0) "바뀐 견적 ${count}건을 받았습니다." else null, notice).joinToString("\n")
                mutable.update { it.copy(lastSyncAt = System.currentTimeMillis(),
                    message = if (text.isNotEmpty()) NamuMessage(text, notice != null) else it.message) }
            } catch (e: CancellationException) { throw e }
            catch (_: Exception) { } // The sync button shows errors; a failed check keeps local data.
        }
    }
    fun useWebRequestForQuote(request: WebQuoteRequestEntity) {
        mutable.update { it.copy(editingRequest = request, deleteFeedback = null) }
    }
    fun dismissManualQuote() { mutable.update { it.copy(editingRequest = null) } }
    fun clearMessage() { mutable.update { it.copy(message = null) } }
}

class InitialQuoteViewModelFactory(
    private val connection: InitialQuoteConnection, context: Context
) : ViewModelProvider.Factory {
    private val store = AndroidQuoteWorkflowStore(context.applicationContext)
    @Suppress("UNCHECKED_CAST")
    override fun <T : ViewModel> create(modelClass: Class<T>): T =
        InitialQuoteViewModel(connection, store) as T
}
