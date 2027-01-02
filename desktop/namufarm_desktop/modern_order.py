"""V2 QML 고객·배송정보 수정 창. 기존 CustomerOrderDialog 위에 덮는 화면이며 업무 로직을 갖지 않는다.

QML 입력은 즉시 기존 입력칸에 넣고, 수정 저장·송장 준비·구매취소·복원과 입력 확인은
기존 버튼/함수를 그대로 거친다. 표시 오류로 기존 화면에 돌아가도 입력은 기존 칸에 남아 있다.
"""
from PySide6.QtCore import QObject, QTimer, Slot
from PySide6.QtWidgets import QApplication, QFrame

from .app import money, timestamp
from .commerce import SELLER_FREIGHT, sale_number, seller_pays_freight
from .modern_lists import SALE_TONES
from .modern_workbench import DialogOverlay
from .presentation import order_stage, phone_text
from .ui_theme import status_badge


class OrderBridge(QObject):
    def __init__(self, overlay):
        super().__init__(overlay)
        self.overlay, self.dialog = overlay, overlay.dialog

    def editable(self, widget):
        return widget is not None and widget.isEnabledTo(self.dialog) and not widget.isReadOnly()

    @Slot(str, str)
    def setField(self, name, value):
        field = self.overlay.field(name)
        if self.editable(field) and field.text() != value:
            field.setText(value)

    @Slot(str)
    def setNote(self, value):
        if self.editable(self.dialog.note) and self.dialog.note.toPlainText() != value:
            self.dialog.note.setPlainText(value)

    @Slot(str)
    def act(self, name):
        dialog = self.dialog
        if name == "copy":
            QApplication.clipboard().setText(phone_text(dialog.customer_fields["customerPhone"].text().strip()))
            return
        if name == "address":
            action = self.overlay.find_address
        elif name in self.overlay.buttons:
            action = self.overlay.buttons[name].click
        else:
            return
        QTimer.singleShot(0, self, lambda: self.overlay.run(action))


class OrderOverlay(DialogOverlay):
    qml_name, bridge_type = "Order.qml", OrderBridge

    def prepare(self):
        d = self.dialog
        self.buttons = {"close": d.close_order_button, "cancel": d.cancel_order_button, "restore": d.restore_button,
                        "save": d.save_button, "prepare": d.preparation_button, "tracking": d.tracking_entry_button}
        self.classic = [d.findChild(QFrame, "workbenchHeader"), d.customer_scroll, d.customer_workspace,
                        d.findChild(QFrame, "workbenchFooter")]

    def restored(self):
        self.dialog.fit_customer_content()

    def field(self, name):
        return self.dialog.tracking_number_edit if name == "trackingNumber" else self.dialog.customer_fields.get(name)

    def find_address(self):
        fields = self.dialog.customer_fields
        before = (fields["zipNo"].text(), fields["roadAddress"].text())
        self.dialog.address_button.click()
        self.sync()
        if (fields["zipNo"].text(), fields["roadAddress"].text()) != before:
            self.setFocus()
            self.root.focusField("detailAddress")

    def snapshot(self):
        d = self.dialog
        names = [*d.customer_fields, "trackingNumber"]
        row, meta = d.row, d.meta
        stage = order_stage(row)
        name = d.customer_fields["customerName"].text().strip()
        sold = meta.get("items", [])
        table = d.items
        cell = lambda index, column: table.item(index, column).text()
        actions = {key: {"text": widget.text(), "enabled": widget.isEnabledTo(d)} for key, widget in self.buttons.items()}
        actions["restore"]["text"] = "입금확인으로 복원"
        number = sale_number(row)
        return {
            "head": {"name": name or "고객명 미입력", "initial": name[:1] or "고",
                     "reference": number if number.startswith("SOLD-") else "판매번호 발급 대기",
                     "status": status_badge(stage)["text"], "tone": SALE_TONES.get(stage, "#C7D0D7"),
                     "state": d.edit_state.text(), "dirty": d.raw_input_state() != d._initial_input},
            "values": {key: self.field(key).text() for key in names},
            "limits": {key: self.field(key).maxLength() for key in names},
            "locks": {key: not self.bridge.editable(self.field(key)) for key in names},
            "info": [["주문일", timestamp(meta["orderDate"])], ["입금일", timestamp(meta["paidAt"])]],
            "items": [{"name": cell(i, 0), "spec": "" if cell(i, 1) == "—" else cell(i, 1), "quantity": cell(i, 2),
                       "price": cell(i, 3), "amount": cell(i, 4)} for i in range(table.rowCount())],
            "itemCount": f"{len(sold)}종 · {sum(int(i.get('quantity') or 0) for i in sold):,}주",
            "total": money(meta["totalPrice"] + meta.get("taxAmount", 0)),
            "shipText": SELLER_FREIGHT if seller_pays_freight(meta) else f"선불 {money(meta['shippingFee'])} 포함" if meta["isPrepaid"] else "후불",
            "request": d.request_note_view.toPlainText(), "note": d.note.toPlainText(), "actions": actions,
        }


def attach_order(dialog, on_graphics_error=None):
    return OrderOverlay(dialog, on_graphics_error)
