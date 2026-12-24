package com.example.namufarm.ui.farm

import com.example.namufarm.ui.theme.namuTone
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.layout.*
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.CircleShape
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.text.KeyboardOptions
import androidx.compose.foundation.verticalScroll
import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.outlined.DeleteOutline
import androidx.compose.material.icons.outlined.WarningAmber
import androidx.compose.material3.*
import androidx.compose.runtime.*
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.platform.LocalDensity
import androidx.compose.ui.semantics.selected
import androidx.compose.ui.semantics.semantics
import androidx.compose.ui.text.SpanStyle
import androidx.compose.ui.text.buildAnnotatedString
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.input.KeyboardType
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.text.withStyle
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.Dp
import androidx.compose.ui.unit.sp
import com.example.namufarm.data.InventoryDisplayRow
import com.example.namufarm.quotemode.components.*
import com.example.namufarm.ui.theme.NamuColors
import com.example.namufarm.viewmodel.ManagementUiState
import com.example.namufarm.viewmodel.ManagementViewModel
import java.util.Locale

@OptIn(ExperimentalMaterial3Api::class)
@Composable
internal fun StockEditor(viewModel: ManagementViewModel, original: InventoryDisplayRow?, onBack: () -> Unit, onSaved: () -> Unit) {
    val state by viewModel.uiState.collectAsState()
    var priceWarning by remember { mutableStateOf(false) }
    var farmWarning by remember { mutableStateOf(false) }
    var confirmSave by remember { mutableStateOf(false) }
    var beforeDelete by remember { mutableStateOf<ManagementUiState?>(null) }
    var numberField by remember { mutableStateOf<String?>(null) }
    var digits by remember { mutableStateOf("") }
    fun openNumber(field: String, value: Int) { numberField = field; digits = if (value == 0) "" else value.toString() }
    fun cancelSave() {
        beforeDelete?.let {
            viewModel.updateAge(it.inputAge); viewModel.updateSize(it.inputSizeMeters)
            viewModel.updatePlantType(it.inputPlantType); viewModel.updateQuality(it.inputQuality)
            viewModel.setQuantity(it.inputQuantity); viewModel.setWholesale(it.inputWholesale); viewModel.setRetail(it.inputRetail)
        }
        beforeDelete = null; confirmSave = false
    }
    fun changeSize(delta: Float) {
        viewModel.updateSize(Math.round((state.inputSizeMeters + delta).coerceAtLeast(0f) * 10) / 10f)
    }
    val age = state.inputAge.filter(Char::isDigit).toIntOrNull() ?: 0
    Column(Modifier.fillMaxSize().navigationBarsPadding().imePadding()) {
        FarmSubHeader(if (original == null) "새 재고 입력" else "재고 수정",
            "${state.selectedSpecies?.speciesName.orEmpty()} · ${state.selectedFarm?.farmName.orEmpty()}", onBack)
        Column(Modifier.weight(1f).verticalScroll(rememberScrollState()).padding(horizontal = 16.dp, vertical = 8.dp),
            verticalArrangement = Arrangement.spacedBy(8.dp)) {
            if (original != null) Surface(color = namuTone(0xFFFDF1DC), shape = RoundedCornerShape(12.dp)) {
                Row(Modifier.padding(horizontal = 12.dp, vertical = 10.dp), horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                    Icon(Icons.Outlined.WarningAmber, null, Modifier.size(20.dp), tint = namuTone(0xFF6B4300))
                    Text(buildAnnotatedString {
                        append("규격을 바꾸면 ")
                        withStyle(SpanStyle(fontWeight = FontWeight.Bold)) { append("새 재고로 추가") }
                        append("돼요 (기존 재고 유지)")
                    }, fontSize = 15.sp, lineHeight = 20.3.sp, color = namuTone(0xFF6B4300))
                }
            }
            NamuCard {
                Column(Modifier.padding(horizontal = 12.dp, vertical = 10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    if (state.inputAgeReadOnly) Text("${state.inputAge} · PC 입력 규격", fontSize = 15.sp)
                    else {
                        SpecInputRow("년생") {
                            SmallAdjust("없음", { viewModel.updateAge("") }, width = 48.dp, selected = state.inputAge.isBlank())
                            SmallAdjust("−", { viewModel.updateAge(if (age > 1) "${age - 1}년생" else "") },
                                circle = true, enabled = age > 0)
                            SpecValue(state.inputAge, Modifier.weight(1f), empty = state.inputAge.isBlank())
                            SmallAdjust("+", { viewModel.updateAge("${age.coerceAtMost(Int.MAX_VALUE - 1) + 1}년생") }, circle = true)
                        }
                    }
                    if (state.inputSizeRaw != null) Text("${state.inputSizeRaw.orEmpty().ifBlank { "없음" }} · PC 입력 규격", fontSize = 15.sp)
                    else {
                        SpecInputRow("크기") {
                            BoxWithConstraints(Modifier.weight(1f)) {
                                val twoRows = maxWidth < 288.dp || LocalDensity.current.fontScale > 1f
                                val sizeIsEmpty = state.inputSizeMeters == 0f
                                val sizeText = String.format(Locale.KOREA, "%.1fm", state.inputSizeMeters)
                                if (twoRows) Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
                                    Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                        SmallAdjust("없음", { viewModel.updateSize(0f) }, width = 48.dp, selected = sizeIsEmpty)
                                        SpecValue(sizeText, Modifier.weight(1f), empty = sizeIsEmpty)
                                    }
                                    Row(horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                        SmallAdjust("−10cm", { changeSize(-0.1f) }, width = 56.dp, enabled = !sizeIsEmpty)
                                        SmallAdjust("+10cm", { changeSize(0.1f) }, width = 56.dp)
                                        SmallAdjust("+1m", { changeSize(1f) }, width = 48.dp)
                                    }
                                } else Row(verticalAlignment = Alignment.CenterVertically, horizontalArrangement = Arrangement.spacedBy(4.dp)) {
                                    SmallAdjust("없음", { viewModel.updateSize(0f) }, width = 48.dp, selected = sizeIsEmpty)
                                    SmallAdjust("−10cm", { changeSize(-0.1f) }, width = 56.dp, enabled = !sizeIsEmpty)
                                    SpecValue(sizeText, Modifier.weight(1f), empty = sizeIsEmpty)
                                    SmallAdjust("+10cm", { changeSize(0.1f) }, width = 56.dp)
                                    SmallAdjust("+1m", { changeSize(1f) }, width = 48.dp)
                                }
                            }
                        }
                    }
                    SpecChoice("타입", listOf("", "실생", "접목", "삽목", "근삽"), state.inputPlantType, viewModel::updatePlantType)
                    SpecChoice("품질", listOf("", "특묘", "상묘", "중묘", "하묘"), state.inputQuality, viewModel::updateQuality)
                }
            }
            NamuCard {
                Column(Modifier.padding(horizontal = 12.dp, vertical = 10.dp), verticalArrangement = Arrangement.spacedBy(8.dp)) {
                    NumberAdjust("수량", state.inputQuantity, "주", listOf(1, 10, 100), viewModel::setQuantity) { openNumber("수량", state.inputQuantity) }
                    NumberAdjust("도매가", state.inputWholesale, "원", listOf(100, 1000, 10000), viewModel::setWholesale) { openNumber("도매가", state.inputWholesale) }
                    NumberAdjust("소매가", state.inputRetail, "원", listOf(100, 1000, 10000), viewModel::setRetail) { openNumber("소매가", state.inputRetail) }
                }
            }
        }
        FarmFooter(topPadding = 8.dp, bottomPadding = 10.dp) {
            val spec = listOf(stockSpec(state.inputAge, (state.inputSizeRaw ?: String.format(Locale.KOREA, "%.1fm", state.inputSizeMeters))),
                state.inputPlantType, state.inputQuality).filter { it.isNotBlank() }.joinToString(" · ")
            Text(buildAnnotatedString {
                if (spec.isNotBlank()) append("$spec · ")
                withStyle(SpanStyle(color = NamuColors.text, fontWeight = FontWeight.Bold)) { append("${farmNumber(state.inputQuantity)}주") }
            }, fontSize = 15.sp, color = NamuColors.muted)
            Row(horizontalArrangement = Arrangement.spacedBy(8.dp)) {
                if (original == null) NamuSecondaryButton("취소", onBack, Modifier.weight(1f))
                else OutlinedButton(onClick = {
                    beforeDelete = state
                    viewModel.loadExistingRowToInput(original, state.allSpeciesList)
                    viewModel.setQuantity(0)
                    confirmSave = true
                }, modifier = Modifier.weight(1f).heightIn(min = 52.dp), shape = RoundedCornerShape(12.dp),
                    border = BorderStroke(1.5.dp, namuTone(0xFFE2B4AE))) {
                    Icon(Icons.Outlined.DeleteOutline, null, Modifier.size(18.dp), tint = NamuColors.danger)
                    Text("재고 삭제", color = NamuColors.danger, fontSize = 15.sp)
                }
                NamuPrimaryButton("저장", {
                    if (state.selectedFarm == null) farmWarning = true
                    else if (state.inputQuantity > 0 && (state.inputWholesale == 0 || state.inputRetail == 0)) priceWarning = true
                    else confirmSave = true
                }, Modifier.weight(1.6f), original != null || state.inputQuantity > 0)
            }
        }
    }
    if (numberField != null) AlertDialog(onDismissRequest = { numberField = null },
        title = { Text("${numberField} 입력") },
        text = { OutlinedTextField(digits, { if (it.length <= 9 && it.all { c -> c in '0'..'9' }) digits = it },
            singleLine = true, keyboardOptions = KeyboardOptions(keyboardType = KeyboardType.Number),
            placeholder = { Text("숫자 입력") }, supportingText = { Text("최대 9자리 · ${farmNumber(digits.toIntOrNull() ?: 0)}") }) },
        confirmButton = { TextButton(onClick = {
            val value = digits.toIntOrNull() ?: 0
            when (numberField) { "수량" -> viewModel.setQuantity(value); "도매가" -> viewModel.setWholesale(value); else -> viewModel.setRetail(value) }
            numberField = null
        }) { Text("확인") } }, dismissButton = { TextButton(onClick = { numberField = null }) { Text("취소") } })
    if (priceWarning) AlertDialog(onDismissRequest = { priceWarning = false }, title = { Text("가격을 입력해 주세요") },
        text = { Text("수량이 있는 재고는 도매가와 소매가를 모두 입력해야 해요.") },
        confirmButton = { TextButton(onClick = { priceWarning = false }) { Text("확인") } })
    if (farmWarning) AlertDialog(onDismissRequest = { farmWarning = false }, title = { Text("농원 선택 필요") },
        text = { Text("재고를 저장하려면 농원을 먼저 선택해주세요.") }, confirmButton = { TextButton(onClick = { farmWarning = false }) { Text("확인") } })
    if (confirmSave) {
        val isDelete = state.inputQuantity == 0
        AlertDialog(onDismissRequest = ::cancelSave, title = { Text(if (isDelete) "해당 재고 삭제" else "재고 저장 확인") },
            text = { Text("${state.selectedFarm?.farmName} · ${state.selectedSpecies?.speciesName}\n" +
                "${state.inputAge} · ${(state.inputSizeRaw ?: String.format(Locale.KOREA, "%.1fm", state.inputSizeMeters))} · ${state.inputPlantType} · ${state.inputQuality}\n" +
                "수량 ${farmNumber(state.inputQuantity)}주\n도매 ${farmNumber(state.inputWholesale)}원 · 소매 ${farmNumber(state.inputRetail)}원\n" +
                if (isDelete) "이 재고를 삭제할까요?" else "이 정보로 저장할까요?") },
            confirmButton = { TextButton(onClick = { beforeDelete = null; confirmSave = false; viewModel.saveInventory(onLocalSaved = onSaved) }) {
                Text(if (isDelete) "삭제 진행" else "저장 진행", color = if (isDelete) NamuColors.danger else NamuColors.primary)
            } }, dismissButton = { TextButton(onClick = ::cancelSave) { Text("취소") } })
    }
}

@Composable
internal fun SpecInputRow(label: String, content: @Composable RowScope.() -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(label, Modifier.width(40.dp), fontSize = 15.sp, color = NamuColors.text, fontWeight = FontWeight.Medium)
        Spacer(Modifier.width(4.dp))
        Row(Modifier.weight(1f), verticalAlignment = Alignment.CenterVertically,
            horizontalArrangement = Arrangement.spacedBy(4.dp), content = content)
    }
}

@Composable
internal fun SmallAdjust(label: String, onClick: () -> Unit, circle: Boolean = false,
    width: Dp? = null, enabled: Boolean = true, selected: Boolean = false) {
    Surface(onClick = onClick, enabled = enabled,
        modifier = Modifier.semantics { this.selected = selected },
        shape = if (circle) CircleShape else RoundedCornerShape(22.dp),
        border = if (selected) BorderStroke(2.dp, NamuColors.primary) else null,
        color = if (selected) NamuColors.soft else NamuColors.surface) {
        val bounds = if (circle) Modifier.size(48.dp) else
            Modifier.then(if (width != null) Modifier.width(width) else Modifier.padding(horizontal = 7.dp)).heightIn(min = 44.dp)
        Box(bounds, contentAlignment = Alignment.Center) {
            Text(label, color = if (enabled) NamuColors.primary else NamuColors.muted,
                fontSize = if (circle) 20.sp else 15.sp, fontWeight = FontWeight.Bold, textAlign = TextAlign.Center)
        }
    }
}

@Composable
internal fun SpecValue(text: String, modifier: Modifier, empty: Boolean) {
    Surface(modifier.widthIn(min = 64.dp).heightIn(min = 44.dp), shape = RoundedCornerShape(10.dp),
        border = BorderStroke(1.5.dp, NamuColors.input), color = NamuColors.surface) {
        Box(Modifier.padding(4.dp), contentAlignment = Alignment.Center) {
            Text(if (empty) "없음" else text, fontSize = 18.sp, fontWeight = FontWeight.Bold,
                color = if (empty) NamuColors.muted else NamuColors.text, textAlign = TextAlign.Center)
        }
    }
}

@OptIn(ExperimentalLayoutApi::class)
@Composable
internal fun SpecChoice(label: String, options: List<String>, selected: String, onSelect: (String) -> Unit) {
    Column(verticalArrangement = Arrangement.spacedBy(4.dp)) {
        Text(label, fontSize = 15.sp, color = NamuColors.muted)
        FlowRow(horizontalArrangement = Arrangement.spacedBy(6.dp), verticalArrangement = Arrangement.spacedBy(6.dp)) {
            options.forEach { value ->
                val active = value == selected
                Surface(onClick = { onSelect(value) }, modifier = Modifier.widthIn(min = 56.dp).heightIn(min = 48.dp), shape = RoundedCornerShape(10.dp),
                    border = BorderStroke(if (active) 2.dp else 1.dp, if (active) NamuColors.primary else NamuColors.input),
                    color = if (active) NamuColors.soft else NamuColors.surface) {
                    Box(Modifier.padding(3.dp), contentAlignment = Alignment.Center) {
                        Text(value.ifBlank { "없음" }, fontSize = 15.sp, textAlign = TextAlign.Center,
                            fontWeight = if (active) FontWeight.Bold else FontWeight.Normal, color = if (active) NamuColors.primary else NamuColors.text)
                    }
                }
            }
        }
    }
}

@Composable
private fun NumberAdjust(label: String, value: Int, unit: String, increments: List<Int>, onValue: (Int) -> Unit, onEdit: () -> Unit) {
    Row(verticalAlignment = Alignment.CenterVertically) {
        Text(label, Modifier.width(40.dp), fontSize = 15.sp, color = namuTone(0xFF33423A))
        Spacer(Modifier.width(4.dp))
        Surface(onClick = onEdit, modifier = Modifier.weight(1f).heightIn(min = 44.dp), shape = RoundedCornerShape(10.dp),
            color = NamuColors.surface, border = BorderStroke(1.5.dp, NamuColors.input)) {
            Text("${farmNumber(value)} $unit", Modifier.padding(horizontal = 12.dp, vertical = 9.dp), textAlign = TextAlign.End,
                fontSize = 18.sp, fontWeight = FontWeight.Bold)
        }
    }
    Row(Modifier.fillMaxWidth().padding(start = 44.dp), horizontalArrangement = Arrangement.spacedBy(6.dp)) {
        increments.forEach { delta ->
            OutlinedButton(onClick = { onValue((value.toLong() + delta).coerceAtMost(999999999L).toInt()) },
                modifier = Modifier.weight(1f).heightIn(min = 48.dp), shape = RoundedCornerShape(18.dp),
                contentPadding = PaddingValues(horizontal = 2.dp, vertical = 4.dp), border = BorderStroke(1.dp, namuTone(0xFFC9D4CE))) {
                Text(when (delta) { 1000 -> "+1천"; 10000 -> "+1만"; else -> "+$delta" }, fontSize = 15.sp)
            }
        }
        OutlinedButton(onClick = { onValue(0) }, modifier = Modifier.weight(1f).heightIn(min = 48.dp), shape = RoundedCornerShape(18.dp),
            contentPadding = PaddingValues(horizontal = 2.dp, vertical = 4.dp), border = BorderStroke(1.dp, namuTone(0xFFECC9C4))) {
            Text("지우기", fontSize = 15.sp, color = namuTone(0xFF9A2A22))
        }
    }
}
