"""V2 QML 목록 화면(견적 작업대 목록·판매관리). 표시 전용.

기존 표(draft_table·sale_table)와 상태·기간·버튼 위젯이 기준이고, QML은 그 값을 보여 주고
기존 위젯을 눌러 줄 뿐이다. 삭제·입금·배송 처리의 활성 조건과 확인창은 기존 코드를 그대로 거친다.
"""
from PySide6.QtCore import QObject, Qt, QTimer, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from .commerce import draft_amounts, item_specification, sale_number, tracking_number
from .list_filters import first_date
from .modern_ui import QQuickWidget, _load
from .presentation import date_text, order_stage, phone_text, time_value
from .ui_theme import status_badge

QUOTE_TONES = {"견적확정": "#F3C377", "입금확인": "#9DDFB4", "작성중": "#A5C9FA"}
STAGES = ("입금확인", "배송준비", "송장등록", "배송완료")
SALE_TONES = {"입금확인": "#9DDFB4", "배송준비": "#6FD6CC", "송장등록": "#C8B9FC", "배송완료": "#C7D0D7", "구매취소": "#F4A6A0"}


def won(value):
    return f"{value:,}원"


def unique_keys(values):
    """같은 번호가 여러 건이면 줄 번호를 붙여, 누른 줄과 다른 자료가 선택되지 않게 한다."""
    return [value if values.count(value) == 1 else f"{value}#{index}" for index, value in enumerate(values)]


def item_line(items):
    return ", ".join(f"{item.get('species') or '묘목명 미입력'} {item.get('quantity') or 0:,}주" for item in items) or "품목 없음"


def item_rows(items):
    return [{"name": item.get("species") or "묘목명 미입력", "spec": item_specification(item) or "",
             "quantity": f"{item.get('quantity') or 0:,}주"} for item in items]


def person(name, phone):
    name = str(name or "").strip()
    return {"name": name or "고객명 미입력", "initial": name[:1] or "고", "phone": phone_text(phone)}


class ListBridge(QObject):
    def __init__(self, page):
        super().__init__(page)
        self.page = page
        self.phone = ""

    def _later(self, action):
        QTimer.singleShot(0, self, action)  # 작업창(모달)은 QML 클릭 처리가 끝난 뒤에 연다.

    @Slot(str)
    def select(self, key):
        self._later(lambda: self.page.select(key))

    @Slot(str, str)
    def run(self, name, key):
        def action():
            # 그 사이 목록이 바뀌어 자료가 사라졌으면 아무것도 하지 않는다.
            widget = self.page.adapter.buttons().get(name)
            if key and widget is not None and self.page.select(key):
                widget.click()
        self._later(action)

    @Slot(str)
    def filter(self, key):
        self._later(lambda: self.page.adapter.filter(key))

    @Slot(str)
    def act(self, name):
        self._later(lambda: self.page.adapter.act(name))

    @Slot()
    def copyPhone(self):
        QApplication.clipboard().setText(self.phone)


class QuoteListAdapter:
    """견적 작업대 목록"""
    kind = "draft"
    accent, pick_hint = "#F3C377", "견적 내용을 확인하고 이어서 처리할 수 있어요"

    def __init__(self, window):
        self.window, self.table, self.period = window, window.draft_table, window.draft_period

    def ready(self):
        return hasattr(self.window, "draft_rows") and hasattr(self.window, "draft_statuses")

    def keys(self):
        return unique_keys([draft["id"] for draft in self.window.draft_rows])

    def classic(self):
        w = self.window
        return [w.draft_cards, *w.draft_state_buttons.values(), w.draft_filter_summary, w.pending_quotes_button,
                w.draft_table, w.draft_selection_status, w.draft_delete, w.draft_open]

    def more_button(self):
        return self.window.draft_more

    def buttons(self):
        w = self.window
        return {"open": w.draft_open, "primary": w.draft_open, "remove": w.draft_delete}

    def actions(self):
        w = self.window
        return {"primary": {"text": w.draft_open.text() + "  →", "enabled": w.draft_open.isEnabled()},
                "remove": {"text": "이 PC에서 삭제", "enabled": w.draft_delete.isEnabled()}}

    def filter(self, key):
        self.window.draft_state.setCurrentText(key)

    def act(self, name):
        w = self.window
        if name == "allPeriod":
            w.draft_period.set_key("all")
        elif name == "sort":
            w.sort_drafts_by_header(3)
        elif name == "more":
            w.more_list_rows("draft")

    def header(self):
        w, wanted = self.window, self.window.draft_state.currentText()
        cards = []
        for key, state, title, tone in (("pending", "입금대기", "입금 대기", "#F3C377"), ("drafting", "작성중", "작성 중", "#A5C9FA"),
                                        ("all", "전체 상태", "전체 견적", "#C7D0D7")):
            _card, count, note = w.draft_cards._cards[key]
            number, _, unit = count.text().partition(" ")
            cards.append({"key": state, "title": title, "count": number, "unit": unit, "note": note.text(),
                          "tone": tone, "on": wanted == state})
        return {"cards": cards, "chips": [], "summary": w.draft_filter_summary.text(),
                "sortText": "견적번호 최신순 ↓" if w.draft_sort_descending else "견적번호 오래된순 ↑",
                "emptyTitle": "조건에 맞는 견적이 없습니다",
                "emptyHint": "검색어·기간을 바꾸거나 위의 상태 카드를 눌러 보세요."}

    def rows(self):
        w = self.window
        result = []
        for index, (draft, status, key) in enumerate(zip(w.draft_rows, w.draft_statuses, self.keys())):
            text = w.draft_table.item(index, 1).text()
            result.append({**{k: v for k, v in person(draft.get("customerName"), "").items() if k != "phone"}, "id": key,
                           "ref": w.draft_table.item(index, 0).text(), "items": item_line(draft.get("items", [])),
                           "amount": w.draft_table.item(index, 8).text(),
                           "date": date_text(time_value(draft.get("confirmedAt"), draft.get("createdAt"))),
                           "status": self.label(status), "tone": QUOTE_TONES.get(status, "#C7D0D7"),
                           "extra": text.partition(" · ")[2]})
        return result

    @staticmethod
    def label(status):
        return {"견적확정": "입금 대기", "작성중": "작성 중"}.get(status, status)

    def detail(self, index):
        w = self.window
        draft, status = w.draft_rows[index], w.draft_statuses[index]
        items = draft.get("items", [])
        info = []
        if status != "작성중":
            amount = draft_amounts(draft)
            prepaid = bool(draft.get("isPrepaid"))
            info += [["합계", won(amount["total"]), True],
                     ["택배비", f"선불 {won(int(draft.get('shippingFee') or 0))}" if prepaid else "후불(착불)", False]]
        info += [["이메일", draft.get("customerEmail") or "—", False],
                 ["공식견적서", "고객 요청" if draft.get("formalQuoteRequested") else "요청 없음", False]]
        return {**person(draft.get("customerName"), draft.get("customerPhone")), "status": self.label(status),
                "tone": QUOTE_TONES.get(status, "#C7D0D7"),
                "ref": w.draft_table.item(index, 0).text() + "  ·  " + date_text(time_value(draft.get("confirmedAt"), draft.get("createdAt"))),
                "warn": "다른 기기에서 수정한 내용이 있습니다. 열어서 사용할 내용을 골라 주세요." if draft.get("serverConflict") else "",
                "kinds": f"{len(items):,}종", "items": item_rows(items), "infoTitle": "견적 정보", "info": info,
                "noteTitle": "판매자 요청사항", "note": str(draft.get("note") or "")}


class SaleListAdapter:
    """판매관리"""
    kind = "sale"
    accent, pick_hint = "#9DDFB4", "배송 단계와 다음 할 일이 여기에 표시됩니다"

    def __init__(self, window):
        self.window, self.table, self.period = window, window.sale_table, window.sale_period

    def ready(self):
        return hasattr(self.window, "sale_rows") and getattr(self.window, "workspace_ready", False)

    def keys(self):
        return unique_keys([row["metadata"]["orderNumber"] for row in self.window.sale_rows])

    def classic(self):
        w = self.window
        return [w.sale_cards, *w.sales_filters.values(), w.sale_filter_summary, w.sale_splitter]

    def more_button(self):
        return self.window.sale_more

    def buttons(self):
        w = self.window
        return {"open": w.customer_open_button, "primary": w.sale_detail_primary, "edit": w.customer_open_button,
                "document": w.sale_quote_button, "remove": w.sale_cancel_button}

    def actions(self):
        w = self.window
        return {"primary": {"text": w.sale_detail_primary.text(), "enabled": w.sale_detail_primary.isEnabled()},
                "edit": {"text": "고객·배송 수정", "enabled": w.customer_open_button.isEnabled()},
                "document": {"text": "공식견적서 보기", "enabled": w.sale_quote_button.isEnabled()},
                "remove": {"text": "구매 취소", "enabled": w.sale_cancel_button.isEnabled()}}

    def filter(self, key):
        self.window.set_sales_filter(key)

    def act(self, name):
        if name == "allPeriod":
            self.window.sale_period.set_key("all")
        elif name == "more":
            self.window.more_list_rows("sale")

    def header(self):
        w, wanted = self.window, self.window.state_filter.currentText()
        cards = []
        for stage in STAGES:
            _card, count, note = w.sale_cards._cards[stage]
            number, _, unit = count.text().partition(" ")
            cards.append({"key": stage, "title": stage, "count": number, "unit": unit, "note": note.text(),
                          "tone": SALE_TONES[stage], "on": wanted == stage})
        chips = [{"key": key, "title": widget.text(), "on": wanted == key}
                 for key, widget in w.sales_filters.items() if key not in STAGES]
        return {"cards": cards, "chips": chips, "summary": w.sale_filter_summary.text(), "sortText": "",
                "emptyTitle": "조건에 맞는 판매 기록이 없습니다",
                "emptyHint": "검색어·기간을 바꾸거나 위의 단계 카드를 눌러 보세요."}

    def rows(self):
        w = self.window
        result = []
        for index, (row, key) in enumerate(zip(w.sale_rows, self.keys())):
            order, stage = row["private"]["order"], order_stage(row)
            cell = lambda column: w.sale_table.item(index, column).text()
            result.append({**{k: v for k, v in person(order.get("customerName"), "").items() if k != "phone"}, "id": key,
                           "ref": cell(0), "items": cell(8), "amount": cell(9), "date": cell(2), "status": status_badge(stage)["text"],
                           "tone": SALE_TONES.get(stage, "#C7D0D7"),
                           "extra": "배송지 입력 필요" if stage == "입금확인" and not order.get("roadAddress") else ""})
        return result

    def detail(self, index):
        row = self.window.sale_rows[index]
        order, meta, stage = row["private"]["order"], row["metadata"], order_stage(row)
        number = sale_number(row) if sale_number(row).startswith("SOLD-") else "번호 발급 대기"
        current = STAGES.index(stage) if stage in STAGES else -1
        address = " ".join(filter(None, (order.get("roadAddress"), order.get("detailAddress"))))
        prepaid = bool(meta.get("isPrepaid"))
        # 저장된 금액 구성값만 보여 주고 업무 합계를 다시 계산하지 않는다(기존 상세와 같은 식).
        info = [["결제금액", won(meta["totalPrice"] + meta.get("taxAmount", 0)), True],
                ["묘목 금액", won(meta["totalPrice"] - (meta.get("shippingFee", 0) if prepaid else 0)), False],
                ["택배비", f"선불 {won(meta.get('shippingFee', 0))}" if prepaid else "후불", False],
                ["수령인", order.get("receiverName") or "—", False], ["배송지", address or "입력 필요", False]]
        if tracking_number(order):
            info.append(["송장번호", tracking_number(order), False])
        items = meta.get("items", [])
        return {**person(order.get("customerName"), order.get("customerPhone")), "status": status_badge(stage)["text"],
                "tone": SALE_TONES.get(stage, "#C7D0D7"),
                "ref": number + "  ·  " + date_text(time_value(meta.get("paidAt"), meta.get("purchasedAt"))),
                "steps": [{"title": title, "state": "done" if i < current or stage == "배송완료" else "now" if i == current else "todo"}
                          for i, title in enumerate(STAGES)] if current >= 0 else [],
                "warn": "" if address or stage in ("배송완료", "구매취소") else "배송지를 입력해야 배송 준비를 할 수 있어요",
                "kinds": f"{len(items):,}종", "items": item_rows(items), "infoTitle": "결제 · 배송", "info": info, "note": ""}


class ModernList(QWidget):
    def __init__(self, adapter, parent=None):
        super().__init__(parent)
        self.adapter, self._shown = adapter, {}
        self.hide()  # 준비에 실패하면 숨은 채로 남아 기존 화면을 가리지 않는다.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = QQuickWidget(self)
        self.view.setClearColor(QColor("#15171A"))
        self.view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.bridge = ListBridge(self)
        self.view.rootContext().setContextProperty("namufarm", self.bridge)
        self.root = _load(self.view, "ListPage.qml")
        self.root.setProperty("accent", QColor(adapter.accent))
        self.root.setProperty("pickHint", adapter.pick_hint)
        layout.addWidget(self.view)
        self.setFocusProxy(self.view)

    def select(self, key):
        """새 화면의 선택을 기존 표에 반영한다. 목록에 없으면 False."""
        keys = self.adapter.keys() if self.adapter.ready() else []
        if key not in keys:
            return False
        index, table = keys.index(key), self.adapter.table
        if table.currentRow() != index or not table.item(index, 0).isSelected():
            table.selectRow(index)
        return True

    def sync(self, busy, large):
        adapter = self.adapter
        if not adapter.ready():
            return
        keys, index = adapter.keys(), adapter.table.currentRow()
        chosen = 0 <= index < len(keys)
        detail = adapter.detail(index) if chosen else {}
        values = {**adapter.header(), "rows": adapter.rows(), "selectedId": keys[index] if chosen else "", "detail": detail,
                  "actions": adapter.actions(), "allPeriod": adapter.period.key == "all",
                  "hasMore": bool(adapter.window._list_has_more.get(adapter.kind)),
                  "busy": busy, "large": large}
        self.bridge.phone = detail.get("phone", "")
        for name, value in values.items():
            if name not in self._shown or self._shown[name] != value:
                self._shown[name] = value
                self.root.setProperty(name, value)

    def set_active(self, active):
        for widget in self.adapter.classic():
            widget.setVisible(not active)
        self.adapter.more_button().setVisible(not active and bool(self.adapter.window._list_has_more.get(self.adapter.kind)))
        self.setVisible(active)

    def detail_inset(self):
        return int(self.root.property("detailWidth") or 0) + 12
