package com.example.namufarm.ui

import androidx.activity.compose.BackHandler
import androidx.compose.foundation.layout.*
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.runtime.saveable.rememberSaveable
import androidx.compose.ui.Modifier
import androidx.compose.ui.Alignment
import com.example.namufarm.data.InventoryDisplayRow
import com.example.namufarm.quotemode.components.*
import com.example.namufarm.ui.farm.*
import androidx.compose.ui.graphics.Color
import com.example.namufarm.ui.theme.*
import com.example.namufarm.viewmodel.ManagementViewModel
import com.google.gson.Gson

/** Farm navigation owns its filters; it never changes the selling tab's initial filter. */
@Composable
fun ManagementModeScreen(viewModel: ManagementViewModel, onBack: () -> Unit,
    onBottomBarVisibleChange: (Boolean) -> Unit = {}, isActive: Boolean = true, backupController: com.example.namufarm.data.DataBackupController? = null) {
    val state by viewModel.uiState.collectAsState()
    val inventoryReview by viewModel.inventoryReview.collectAsState()
    var showInventoryReview by remember { mutableStateOf(false) }
    var showBlockedInventory by remember { mutableStateOf(false) }
    LaunchedEffect(state.blockedInventory.isEmpty()) {
        if (state.blockedInventory.isEmpty()) showBlockedInventory = false
    }
    val snackbar = remember { SnackbarHostState() }
    var feedbackError by remember { mutableStateOf(false) }
    LaunchedEffect(state.message, isActive) {
        if (isActive) state.feedback?.let {
            feedbackError = it.isError
            snackbar.showSnackbar(it.text, actionLabel = "닫기")
            viewModel.clearMessage()
        }
    }
    var view by rememberSaveable { mutableIntStateOf(0) }
    var page by rememberSaveable { mutableStateOf("list") }
    var search by rememberSaveable { mutableStateOf("") }
    var initial by rememberSaveable { mutableStateOf("전체") }
    var speciesPurpose by rememberSaveable { mutableStateOf("") }
    // 재고 탭: 농원별·묘목별 보기와 초성(기본 ㄱ). Separate from the 묘목 tab's own search/initial.
    var stockMode by rememberSaveable { mutableStateOf(STOCK_BY_FARM) }
    var stockInitial by rememberSaveable { mutableStateOf("ㄱ") }
    var stockSpeciesId by rememberSaveable { mutableStateOf<Int?>(null) }
    var specReturn by rememberSaveable { mutableStateOf("list") }
    var originalRowJson by rememberSaveable { mutableStateOf<String?>(null) }
    var baseline by rememberSaveable { mutableStateOf("") }
    var showLeaveConfirm by remember { mutableStateOf(false) }
    val originalRow = remember(originalRowJson) {
        originalRowJson?.let { Gson().fromJson(it, InventoryDisplayRow::class.java) }
    }
    fun leaveInput() {
        viewModel.resetInput()
        state.selectedSpecies?.let(viewModel::selectSpecies)
        page = "spec"
    }
    fun back() {
        when (page) {
            "input" -> if (stockInputKey(state) != baseline) showLeaveConfirm = true else leaveInput()
            "spec" -> page = specReturn
            "farmStock", "speciesFarms" -> page = "list"
            else -> onBack()
        }
    }
    BackHandler(enabled = isActive && page != "list") { back() }
    DisposableEffect(page, isActive) {
        if (isActive) onBottomBarVisibleChange(page != "input")
        onDispose { if (isActive) onBottomBarVisibleChange(true) }
    }
    Box(Modifier.fillMaxSize()) {
        Column(Modifier.fillMaxSize()) {
            if (page == "list" && state.blockedInventory.isNotEmpty()) {
                FarmInfo("보낼 수 없는 재고 ${state.blockedInventory.sumOf { it.pending.size }}건이 있어요.", warning = true)
                TextButton(onClick = { showBlockedInventory = true }) { Text("확인하기") }
            }
            if (inventoryReview.differences.isNotEmpty() || state.inventoryConflictPending) {
                FarmInfo(if (inventoryReview.firstLink) "휴대폰과 서버의 재고를 먼저 맞춰주세요." else "다른 기기(PC)와 재고 수정이 겹쳤어요.", warning = !inventoryReview.firstLink)
                TextButton(onClick = { if (inventoryReview.differences.isEmpty()) viewModel.syncInventoryWithMasters() else showInventoryReview = true }) { Text("확인하기") }
            }
            when (page) {
                "input" -> StockEditor(viewModel, originalRow, onBack = ::back, onSaved = ::leaveInput)
                "spec" -> StockSpecificationList(state, onBack = ::back, onEdit = { row ->
                    originalRowJson = Gson().toJson(row)
                    viewModel.loadExistingRowToInput(row, state.allSpeciesList)
                    baseline = stockInputKey(viewModel.uiState.value)
                    page = "input"
                }, onNew = {
                    originalRowJson = null
                    viewModel.activateNewInput()
                    baseline = stockInputKey(viewModel.uiState.value)
                    page = "input"
                })
                "farmStock" -> StockFarmPage(state, onBack = ::back) { species ->
                    viewModel.selectSpecies(species); specReturn = "farmStock"; page = "spec"
                }
                "speciesFarms" -> {
                    val species = state.allSpeciesList.firstOrNull { it.speciesId == stockSpeciesId }
                    if (species != null) StockSpeciesFarmsPage(state, species, onBack = ::back) { farm ->
                        viewModel.selectFarmForStock(farm); viewModel.selectSpecies(species)
                        specReturn = "speciesFarms"; page = "spec"
                    } else LaunchedEffect(Unit) { page = "list" } // The species was removed by a sync.
                }
                else -> {
                    NamuTopBar("농원·묘목", masterSyncLabel(state.lastMasterSyncAt), onSync = {
                        viewModel.syncInventoryWithMasters()
                    }, concept = NamuConcept.SPECIES, actions = { backupController?.let { BackupMenu(it) } })
                    FarmTopArea(state, view, onView = { view = it }) {
                        if (view == 0) {
                            StockModeToggle(stockMode) { stockMode = it }
                            val stockedFarmIds = state.allSellingInventory.map { it.farmId }.toSet()
                            val stockedSpeciesIds = state.allSellingInventory.map { it.speciesId }.toSet()
                            StockChosungGrid(stockInitial, available = { ch ->
                                if (stockMode == STOCK_BY_FARM) state.farmList.any { stockInitialOf(it.farmName) == ch }
                                else state.allSpeciesList.any { (it.isActive ?: 1) == 1 && stockInitialOf(it.speciesName, it.chosung) == ch }
                            }, stocked = { ch ->
                                if (stockMode == STOCK_BY_FARM) state.farmList.any { it.farmId in stockedFarmIds && stockInitialOf(it.farmName) == ch }
                                else state.allSpeciesList.any { it.speciesId in stockedSpeciesIds && stockInitialOf(it.speciesName, it.chosung) == ch }
                            }) { stockInitial = it }
                        }
                        if (view == 2) {
                            FarmSearch(search, onChange = { search = it })
                            SpeciesPurposeFilter(speciesPurpose) { speciesPurpose = it }
                            NamuChosungRow(initial, state.allSpeciesList.size, onSelect = { initial = it }, available = { ch ->
                                state.allSpeciesList.any { namuMatchesInitial(it.speciesName, it.chosung, ch) }
                            })
                        }
                    }
                    when (view) {
                        0 -> if (stockMode == STOCK_BY_FARM) StockFarmList(state, stockInitial) { farm ->
                            viewModel.selectFarmForStock(farm); page = "farmStock"
                        } else StockSpeciesOverview(state, stockInitial) { species ->
                            stockSpeciesId = species.speciesId; page = "speciesFarms"
                        }
                        1 -> FarmList(viewModel)
                        2 -> SpeciesList(viewModel, initial, search, speciesPurpose)
                    }
                }
            }
        }
        SnackbarHost(snackbar, Modifier.align(Alignment.BottomCenter)) { data ->
            Snackbar(data, containerColor = if (feedbackError) NamuColors.danger else NamuColors.dark,
                contentColor = if (feedbackError) NamuColors.onPrimary else Color.White)
        }
    }
    if (showInventoryReview && inventoryReview.differences.isNotEmpty()) InventoryReviewSheet(inventoryReview, state,
        onClose = { showInventoryReview = false }, onResolve = viewModel::resolveInventoryReview)
    if (showBlockedInventory && state.blockedInventory.isNotEmpty()) BlockedInventorySheet(state.blockedInventory,
        onClose = { showBlockedInventory = false }, onSaveFarm = viewModel::resaveBlockedFarm,
        onSaveSpecies = viewModel::resaveBlockedSpecies, onRetry = viewModel::retryRejectedInventory,
        onUseServer = viewModel::useServerForRejectedInventory)
    if (showLeaveConfirm) AlertDialog(onDismissRequest = { showLeaveConfirm = false },
        title = { Text("입력 취소") }, text = { Text("입력 중인 내용이 사라집니다. 나갈까요?") },
        confirmButton = { TextButton(onClick = { showLeaveConfirm = false; leaveInput() }) { Text("나가기") } },
        dismissButton = { TextButton(onClick = { showLeaveConfirm = false }) { Text("계속 입력") } })
}

// Shared by the legacy name and the farm tab's search/initial display.
fun getChosungFromText(text: String): String = namuInitials(text).firstOrNull()?.toString() ?: "ㄱ"
