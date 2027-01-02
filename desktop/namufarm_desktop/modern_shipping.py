"""V2 QML 배송·송장 화면. 표시 전용.

기존 shipping_table의 선택(여러 건)과 송장번호 칸·버튼이 기준이다. 송장번호 등록·배송완료·XLS 저장은
기존 버튼을 눌러 활성 조건과 확인창을 그대로 거치며, 여기서 자동으로 저장하지 않는다.
"""
from PySide6.QtCore import QItemSelectionModel, QObject, QTimer, Qt, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from .app import money
from .commerce import SELLER_FREIGHT, customer_note, sale_number, seller_pays_freight, tracking_number
from .modern_lists import item_rows, person, unique_keys
from .modern_ui import QQuickWidget, _load
from .presentation import date_text, time_value

TONES = {"송장 발급 대기": "#F3C377", "출고 대기": "#C8B9FC", "배송완료": "#9DDFB4", "입금확인": "#9DDFB4"}


class ShippingBridge(QObject):
    def __init__(self, page):
        super().__init__(page)
        self.page, self.window, self.phone = page, page.window, ""

    def _later(self, action):
        QTimer.singleShot(0, self, action)

    @Slot(str, str)
    def pick(self, key, mode):
        self._later(lambda: self.page.pick(key, mode))

    @Slot(int)
    def filter(self, index):
        self._later(lambda: self.window.shipping_filter.setCurrentIndex(index))

    @Slot(str)
    def setTracking(self, value):
        field = self.window.tracking_input
        if not field.isReadOnly() and field.text() != value:
            field.setText(value)
            field.setModified(True)  # 직접 입력으로 표시해 기존의 입력 보호(화면 이동 시 유지)를 그대로 쓴다.

    @Slot(str)
    def act(self, name):
        w = self.window
        buttons = {"export": w.export_button, "logen": w.shipping_logen_button, "import": w.import_button, "print": w.print_button,
                   "register": w.tracking_save, "complete": w.shipping_complete, "edit": w.shipping_edit,
                   "selectAll": w.shipping_select_all, "clear": w.shipping_select_none}
        if name == "allPeriod":
            self._later(lambda: w.shipping_period.set_key("all"))
        elif name == "more":
            self._later(lambda: w.more_list_rows("shipping"))
        elif name in buttons:
            self._later(buttons[name].click)

    @Slot()
    def copyPhone(self):
        QApplication.clipboard().setText(self.phone)


class ModernShipping(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.window_, self._shown, self._anchor = window, {}, ""
        self.hide()  # 준비에 실패하면 숨은 채로 남아 기존 화면을 가리지 않는다.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = QQuickWidget(self)
        self.view.setClearColor(QColor("#15171A"))
        self.view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.bridge = ShippingBridge(self)
        self.view.rootContext().setContextProperty("namufarm", self.bridge)
        self.root = _load(self.view, "Shipping.qml")
        layout.addWidget(self.view)
        self.setFocusProxy(self.view)

    @property
    def window(self):
        return self.window_

    def keys(self):
        return unique_keys([row["metadata"]["orderNumber"] for row in getattr(self.window, "shipping_rows", [])])

    def chosen(self):
        return sorted({index.row() for index in self.window.shipping_table.selectionModel().selectedRows()})

    def pick(self, key, mode):
        keys, table = self.keys(), self.window.shipping_table
        if key not in keys:
            return
        index, model = keys.index(key), table.selectionModel()
        flag = QItemSelectionModel.SelectionFlag
        if mode == "range" and self._anchor in keys:
            first, last = sorted((keys.index(self._anchor), index))
            table.blockSignals(True)
            try:
                model.clearSelection()
                for row in range(first, last + 1):
                    model.select(table.model().index(row, 0), flag.Select | flag.Rows)
            finally:
                table.blockSignals(False)
            self.window.select_shipping()
            return
        self._anchor = key
        if mode == "toggle":
            model.select(table.model().index(index, 0), flag.Toggle | flag.Rows)
        elif self.chosen() != [index]:
            model.select(table.model().index(index, 0), flag.ClearAndSelect | flag.Rows)
        model.setCurrentIndex(table.model().index(index, 0), flag.NoUpdate)

    def focus_tracking(self):
        self.sync(self.window.task is not None, bool(self._shown.get("large")))
        self.view.setFocus()
        self.root.focusTracking()

    def detail(self, index):
        w = self.window
        row = w.shipping_rows[index]
        meta, order = row["metadata"], row["private"]["order"]
        cell = lambda column: w.shipping_table.item(index, column).text()
        zip_no = str(order.get("zipNo") or "")
        buyer, receiver = order.get("customerName") or "", order.get("receiverName") or ""
        info = ([["주문자", buyer]] if buyer and receiver and buyer != receiver else []) + [
                ["배송지", (f"({zip_no}) " if zip_no else "") + (cell(3) or "주소 없음")],
                ["택배비", SELLER_FREIGHT if seller_pays_freight(meta) else f"선불 {money(meta.get('shippingFee', 0))}" if meta.get("isPrepaid") else "후불(착불)"],
                ["결제금액", cell(8)]]
        if cell(7) != "—":
            info.append(["배송완료일", cell(7)])
        items = meta.get("items", [])
        return {**person(order.get("receiverName") or order.get("customerName"), order.get("customerPhone")),
                "status": cell(5), "tone": TONES.get(cell(5), "#C7D0D7"),
                "ref": self.number(row) + "  ·  입금 " + date_text(time_value(meta.get("paidAt"), meta.get("purchasedAt"))),
                "info": info, "kinds": f"{len(items):,}종", "items": item_rows(items), "note": customer_note(order),
                "hint": "실제 배송이 끝난 뒤 눌러주세요" if w.shipping_complete.isEnabled() else
                        "" if cell(5) == "배송완료" else "송장번호를 등록하면 배송완료를 누를 수 있어요"}

    @staticmethod
    def number(row):
        number = sale_number(row)
        return number if number.startswith("SOLD-") else "번호 발급 대기"

    def sync(self, busy, large):
        w = self.window
        if not hasattr(w, "shipping_rows") or not hasattr(w, "tracking_input"):
            return
        table, keys, chosen = w.shipping_table, self.keys(), [i for i in self.chosen() if i < len(w.shipping_rows)]
        rows = []
        for index, (row, key) in enumerate(zip(w.shipping_rows, keys)):
            order = row["private"]["order"]
            cell = lambda column: table.item(index, column).text()
            who = person(order.get("receiverName") or order.get("customerName"), "")
            rows.append({"id": key, "name": who["name"], "initial": who["initial"], "ref": self.number(row),
                         "address": cell(3) or "주소 없음", "qty": f"{int(row['metadata']['totalQty']):,}주", "status": cell(5),
                         "tone": TONES.get(cell(5), "#C7D0D7"), "tracking": tracking_number(order) or "번호 없음", "chosen": index in chosen})
        count = len(chosen)
        status = w.shipping_status.text()
        detail = self.detail(chosen[0]) if count == 1 else {}
        values = {
            "chips": [{"key": i, "title": w.shipping_filter.itemText(i), "on": w.shipping_filter.currentIndex() == i}
                      for i in range(w.shipping_filter.count())],
            "steps": [
                {"key": "export", "title": "출고 자료", "note": "고른 주문을 로젠 양식으로", "enabled": w.export_button.isEnabled(),
                 "button": f"로젠 XLS 저장 ({count}건)" if count else "로젠 XLS 저장"},
                {"key": "logen", "title": "송장 발급", "note": "로젠에서 접수·출력", "button": "로젠 열기 ↗", "enabled": not busy},
                {"key": "import", "title": "번호 반영", "note": "발급 파일로 한꺼번에", "button": "송장 파일 가져오기", "enabled": w.import_button.isEnabled()},
                {"key": "print", "title": "출고 확인", "note": "번호 등록된 주문", "button": "확인서 출력", "enabled": w.print_button.isEnabled()}],
            "rows": rows, "chosenCount": count, "detail": detail, "guide": status, "summary": w.shipping_filter_summary.text(),
            "allPeriod": w.shipping_period.key == "all", "hasMore": bool(w._list_has_more.get("shipping")),
            "emptyText": table._empty_message, "trackingLocked": w.tracking_input.isReadOnly(), "tracking": w.tracking_input.text(),
            "actions": {"register": w.tracking_save.isEnabled(), "complete": w.shipping_complete.isEnabled(),
                        "edit": w.shipping_edit.isEnabled(), "editText": w.shipping_edit.text()},
            "busy": busy, "large": large}
        self.bridge.phone = detail.get("phone", "")
        for name, value in values.items():
            if name not in self._shown or self._shown[name] != value:
                self._shown[name] = value
                self.root.setProperty(name, value)

    def classic(self):
        w = self.window
        return [w.shipping_filter, w.shipping_filter_summary, w.shipping_logen_button, w.shipping_table, w.shipping_status,
                w.shipping_prepare_label, w.shipping_select_all, w.shipping_select_none, w.shipping_panel]

    def page_index(self):
        return self.window.PAGE_SHIPPING

    def set_active(self, active):
        for widget in self.classic():
            widget.setVisible(not active)
        self.window.shipping_more.setVisible(not active and bool(self.window._list_has_more.get("shipping")))
        self.setVisible(active)

    def detail_inset(self):
        return int(self.root.property("detailWidth") or 0) + 12
