"""V2 QML 견적 작업대(시범). 기존 QuoteDialog 위에 덮는 화면이며 업무 로직을 갖지 않는다.

- 값의 기준은 항상 QuoteDialog의 기존 입력칸이다. QML 입력은 즉시 그 칸에 들어가고,
  계산·검증·임시저장·PDF·문자·메일·견적완료는 기존 버튼/함수를 그대로 거친다.
- 표시 오류가 나면 입력을 잃지 않고 자동으로 기존 화면으로 돌아간다(detach). 수동 전환은 연결·설정의 '새 화면 사용'.
- 작성(edit), 확정견적의 묘목정보 수정(items), 확정견적 확인(confirmed)에 함께 쓴다.
  confirmed에서는 품목·택배비 입력을 받지 않고, 입금확인은 기존 확인 문자 절차를 그대로 거친다.
"""
from PySide6.QtCore import QObject, Qt, QTimer, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QFrame, QLabel

from .modern_ui import QQuickWidget, _load
from .presentation import phone_text

FIELD_SPECS = (("customerName", "고객명", "고객명"), ("customerPhone", "연락처", "010-1234-5678"),
               ("customerEmail", "이메일", "메일 받을 주소"), ("requestRegion", "지역", "지역"))
COL_SPECIES, COL_QUANTITY, COL_AMOUNT, COL_PRICE, COL_NUMBER, COL_SPEC = 0, 1, 2, 3, 4, 5


class WorkbenchBridge(QObject):
    def __init__(self, overlay):
        super().__init__(overlay)
        self.overlay, self.dialog = overlay, overlay.dialog

    def _later(self, action):
        # 확인창·발송창(모달)은 QML 클릭 처리가 끝난 뒤에 연다.
        QTimer.singleShot(0, self, lambda: self.overlay.run(action))

    # ---- 입력: 바로 기존 입력칸에 넣는다 ----
    @Slot(str, str)
    def setField(self, key, value):
        field = self.dialog.fields.get(key)
        if field is not None and not field.isReadOnly() and field.text() != value:
            field.setText(value)

    @Slot(int, str, str)
    def setItem(self, row, name, value):
        items = self.dialog.items
        if self.overlay.mode == "confirmed" or not 0 <= row < items.rowCount():
            return
        if name == "species":
            editor = items.cellWidget(row, COL_SPECIES).input
            if editor.text() != value:
                editor.setText(value)
        elif name == "price":
            editor = self.dialog.unit_price_editor(row)
            if editor.text() != value:
                editor.input.setText(value)
        else:
            cell = items.item(row, COL_QUANTITY if name == "quantity" else COL_SPEC)
            if cell.text() != value:
                cell.setText(value)

    @Slot(str)
    def setNote(self, value):
        if not self.dialog.note.isReadOnly() and self.dialog.note.toPlainText() != value:
            self.dialog.note.setPlainText(value)

    @Slot(str)
    def setFee(self, value):
        if self.overlay.mode != "confirmed" and self.dialog.shipping_fee.text() != value:
            self.dialog.shipping_fee.setText(value)

    @Slot(bool)
    def setPrepaid(self, prepaid):
        if self.overlay.mode == "confirmed":
            return
        (self.dialog.shipping_prepaid if prepaid else self.dialog.shipping_cod).setChecked(True)

    @Slot(int, int)
    def stepPrice(self, row, direction):
        if self.overlay.mode != "confirmed" and 0 <= row < self.dialog.items.rowCount():
            editor = self.dialog.unit_price_editor(row)
            (editor.plus if direction > 0 else editor.minus).click()

    @Slot(int)
    def stepFee(self, direction):
        if self.overlay.mode != "confirmed" and self.dialog.shipping_prepaid.isChecked():
            editor = self.dialog.shipping_fee_editor
            (editor.plus if direction > 0 else editor.minus).click()

    # ---- 줄 단위 동작: 누른 순간의 칸을 기억해 줄 번호가 바뀌어도 다른 줄을 건드리지 않는다 ----
    @Slot(int)
    def removeItem(self, row):
        if self.overlay.mode == "confirmed":
            return
        cell = self.dialog.items.item(row, COL_NUMBER)

        def remove():
            current = self.dialog.items.row(cell) if cell is not None else -1
            if current >= 0:
                self.dialog.items.setCurrentCell(current, COL_SPECIES)
                self.dialog.ask_remove_item()
        self._later(remove)

    @Slot(int)
    def pick(self, row):
        if self.overlay.mode == "confirmed":
            return
        cell = self.dialog.items.item(row, COL_SPECIES)
        self._later(lambda: self.dialog.choose_quote_species(cell)
                    if cell is not None and self.dialog.items.row(cell) >= 0 else None)

    @Slot(str)
    def act(self, name):
        dialog = self.dialog
        if name == "copy":
            QApplication.clipboard().setText(phone_text(dialog.draft.get("customerPhone")))
            return
        buttons = {"add": dialog.add_item_button, "save": dialog.save_working_button, "close": dialog.close_button,
                   "generate": dialog.generate_quote_button, "preview": dialog.preview_quote_button,
                   "sms": dialog.sms_button, "mail": dialog.email_button, "finish": dialog.confirm_button,
                   "saveNote": getattr(dialog, "save_note_button", None)}
        if name == "add" and self.overlay.mode != "confirmed":
            self._later(self.overlay.add_item)
        elif buttons.get(name) is not None:
            self._later(buttons[name].click)  # 기존 활성 조건을 그대로 따른다.


class DialogOverlay(QQuickWidget if QQuickWidget is not None else QObject):
    """기존 작성 창 위에 QML을 덮는 공통 틀. 값의 기준은 숨긴 기존 입력칸이다(작업대·고객 배송정보 공용)."""
    qml_name, bridge_type = "", None

    def __init__(self, dialog, on_graphics_error=None):
        super().__init__(dialog)
        self.dialog, self._shown, self.active, self.classic = dialog, {}, False, []
        self.hide()  # 준비가 끝나기 전 실패하면 숨은 채로 남아 기존 화면을 가리지 않는다.
        self.prepare()
        self.setClearColor(QColor("#15171A"))
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.bridge = self.bridge_type(self)
        self.rootContext().setContextProperty("namufarm", self.bridge)
        self.root = _load(self, self.qml_name)
        self.root.setProperty("large", bool(QApplication.instance().property("namufarmLargeFont")))
        if any(widget is None for widget in self.classic):
            raise RuntimeError("작성 창 구성을 확인하지 못했습니다.")
        self._push(self.snapshot())  # 표시할 수 없는 자료면 여기서 실패해 기존 화면을 그대로 쓴다.
        for widget in self.classic:
            widget.hide()
        dialog.layout().setStretch(1, 0)  # 숨긴 기존 본문이 세로 공간을 차지하지 않게
        dialog.layout().addWidget(self, 1)
        self.show()
        self.active = True
        self.sceneGraphError.connect(lambda error, detail: QTimer.singleShot(0, self, self.detach))
        if on_graphics_error is not None:
            self.sceneGraphError.connect(on_graphics_error)
        # 발송 결과·PDF·저장 상태처럼 여러 곳에서 바뀌는 표시는 짧은 주기로 비교해 바뀐 것만 넘긴다.
        self._timer = QTimer(self)
        self._timer.timeout.connect(self.sync)
        self._timer.start(150)
        dialog.finished.connect(self._timer.stop)
        self.setFocus()
        QTimer.singleShot(0, self, self.ready)

    def prepare(self):
        """classic(숨길 기존 위젯)과 화면별 상태를 정한다."""

    def ready(self):
        """화면이 준비된 뒤 첫 입력칸 포커스 등."""

    def restored(self):
        """기존 화면으로 돌아간 뒤 배치를 다시 맞춘다."""

    def run(self, action):
        if not self.active:
            return
        action()
        self.sync()

    def detach(self):
        """입력값은 기존 칸에 모두 들어 있으므로 화면만 바꾼다."""
        if not self.active:
            return
        self.active = False
        self.dialog.modern_attach = None  # 이어서 여는 수정 창도 기존 화면으로 연다.
        self._timer.stop()
        self.hide()
        for widget in self.classic:
            widget.show()
        self.dialog.layout().setStretch(1, 1)
        self.restored()

    def sync(self):
        if not self.active:
            return
        try:
            self._push(self.snapshot())
        except Exception:  # 표시 실패가 작성 중인 내용을 막지 않도록 기존 화면으로 돌아간다.
            self.detach()

    def _push(self, values):
        for name, value in values.items():
            if name not in self._shown or self._shown[name] != value:
                self._shown[name] = value
                self.root.setProperty(name, value)


class WorkbenchOverlay(DialogOverlay):
    qml_name, bridge_type = "Workbench.qml", WorkbenchBridge

    def prepare(self):
        dialog = self.dialog
        self.mode = ("confirmed" if getattr(dialog, "confirmed_result", False) else
                     "items" if dialog.items_only else "edit")
        self.classic = [dialog.findChild(QFrame, "workbenchHeader"), dialog.customer_scroll,
                        dialog.workbench_scroll, dialog.workbench_footer]

    def ready(self):
        self.root.focusFirst()
        self.dialog.focus_freight = self.focus_freight

    def focus_freight(self):
        if self.active:
            self.setFocus()
            QTimer.singleShot(0, self, self.root.focusFee)
        else:
            self.dialog.shipping_fee.setFocus()

    def restored(self):
        self.dialog._workbench_fit_timer.start(0)

    def add_item(self):
        before = self.dialog.items.rowCount()
        self.dialog.add_item_button.click()
        self.sync()
        self.setFocus()
        if self.dialog.items.rowCount() > before:
            QTimer.singleShot(0, self, lambda: self.root.focusRow(before))

    def _problem(self, rows):
        """합계를 낼 수 없을 때 어디를 채워야 하는지 알려 준다(표시만)."""
        if not rows:
            return "묘목을 추가해주세요"
        for index, row in enumerate(rows, 1):
            for key, text in (("species", "묘목명을"), ("quantity", "수량을"), ("price", "판매 단가를")):
                if not row[key].strip() or (key == "quantity" and not row[key].strip("0")):
                    return f"{index}번 {text} 입력해주세요"
        if self.dialog.shipping_prepaid.isChecked() and not self.dialog.shipping_fee.text().strip():
            return "선불 택배비를 입력해주세요"
        return self.dialog.total.text()

    def snapshot(self):
        dialog, draft = self.dialog, self.dialog.draft
        items = dialog.items
        locked = self.mode == "confirmed"
        text = lambda row, column: items.item(row, column).text()
        # 확정견적 표의 마지막 줄은 택배비 기록이라 품목에서 뺀다(택배비 줄에 따로 표시).
        rows = [{"species": text(row, COL_SPECIES), "spec": text(row, COL_SPEC), "amount": text(row, COL_AMOUNT),
                 "quantity": text(row, COL_QUANTITY).replace(",", ""), "price": text(row, COL_PRICE).replace(",", "")}
                for row in range(items.rowCount() - 1)] if locked else [{"species": items.item(row, COL_SPECIES).text(), "spec": items.item(row, COL_SPEC).text(),
                 "quantity": items.item(row, COL_QUANTITY).text(), "price": dialog.unit_price_editor(row).text(),
                 "amount": items.item(row, COL_AMOUNT).text()} for row in range(items.rowCount())]
        fields = [{"key": key, "title": title, "hint": hint, "value": dialog.fields[key].text(),
                   "max": dialog.fields[key].maxLength()} for key, title, hint in FIELD_SPECS if key in dialog.fields]
        manual = bool(fields)
        name = (dialog.fields["customerName"].text() if manual else draft.get("customerName") or "").strip()
        info = [["수신방법", "문자 / 메일", False]] if fields else [
            ["수신인" if title == "견적서 수신인" else title.replace(" ", ""), value.text(), False] for title, value in dialog.customer_values.items()
            if title not in ("연락처", "견적번호")]
        if manual and self.mode != "edit":  # 확정된 고객 정보는 글자로만 보여 준다.
            info = [[field["title"], field["value"] or "미입력", False] for field in fields
                    if field["key"] != "customerPhone"] + info
            fields = []
        status = getattr(dialog, "payment_status", None) if locked else dialog.working_save_status
        reference = str(draft.get("requestReceiptNumber") or "")
        invalid = bool(dialog.total.property("invalid"))
        formal = bool(draft.get("formalQuoteRequested"))
        freight, prepaid = getattr(dialog, "freight_text", ""), dialog.shipping_prepaid.isChecked()

        def channel(button, badge):
            return {"status": badge.text(), "state": str(badge.property("state") or "idle"), "enabled": button.isEnabledTo(dialog)}
        return {
            "mode": self.mode, "badge": "입금확인 완료" if getattr(dialog, "payment_registered", False) else "",
            "addText": "묘목정보 수정" if locked else "+  묘목 추가", "noteLocked": dialog.note.isReadOnly(),
            "canSaveNote": locked and dialog.save_note_button.isEnabledTo(dialog),
            "head": {"title": dialog.findChild(QLabel, "workbenchTitle").text(), "name": name or ("새 견적" if manual else "고객명 없음"), "initial": name[:1] or "고",
                     "reference": dialog.quote_number() if self.mode != "edit" else "직접 작성" if manual else reference or "접수번호 없음",
                     "saveText": status.text() if status is not None else "", "phone": phone_text(draft.get("customerPhone"))},
            "info": info, "fields": fields, "rows": rows,
            "itemCount": dialog.workbench_items_count.text(), "canAdd": dialog.add_item_button.isEnabledTo(dialog),
            "doc": {"formal": "직접 작성" if manual else "고객 요청" if formal else "요청 없음", "requested": formal and not manual,
                    "file": dialog.quote_file_label.text(), "ready": bool(dialog.generated_quote_path),
                    "generate": "다시 만들기" if dialog.generated_quote_path else "견적서 만들기",
                    "preview": dialog.preview_quote_button.isEnabledTo(dialog)},
            "ship": {"prepaid": dialog.shipping_prepaid.isChecked(), "fee": dialog.shipping_fee.text()},
            "hasOriginal": bool(dialog.simple_request), "original": str(draft.get("requestNote") or ""),
            "note": dialog.note.toPlainText(),
            "total": {"text": self._problem(rows) if invalid else dialog.total.text(),
                      # 택배비는 금액 안내에서 떼어 합계 바로 위에 따로 보여 준다.
                      "detail": "" if invalid else dialog.amount_detail.text().replace(" · " + freight, ""),
                      "freight": "" if invalid else ("＋ " if freight.startswith("선불") else "") + freight, "prepaid": prepaid, "invalid": invalid},
            "sms": channel(dialog.sms_button, dialog.sms_status_badge),
            "mail": channel(dialog.email_button, dialog.email_status_badge),
            "done": {"text": dialog.confirm_button.text(), "enabled": dialog.confirm_button.isEnabledTo(dialog),
                     "hint": "" if dialog.completion_hint.isHidden() else "실제 입금 확인 후" if locked else "전송 확인 후 완료"},
            "canSave": dialog.save_working_button.isEnabledTo(dialog),
        }


def attach_workbench(dialog, on_graphics_error=None):
    """새 작업대를 덮는다. 대상이 아니거나 실패하면 None(기존 화면 그대로)."""
    if QQuickWidget is None or not dialog.workbench:
        return None
    return WorkbenchOverlay(dialog, on_graphics_error)
