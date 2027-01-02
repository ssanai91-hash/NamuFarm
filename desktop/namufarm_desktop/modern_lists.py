"""V2 QML 목록 화면(견적 작업대 목록·판매관리). 표시 전용.

기존 표(draft_table·sale_table)와 상태·기간·버튼 위젯이 기준이고, QML은 그 값을 보여 주고
기존 위젯을 눌러 줄 뿐이다. 삭제·입금·배송 처리의 활성 조건과 확인창은 기존 코드를 그대로 거친다.
"""
from PySide6.QtCore import QObject, Qt, QTimer, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QVBoxLayout, QWidget

from .commerce import SELLER_FREIGHT, draft_amounts, item_specification, sale_number, sale_specifications, seller_pays_freight, tracking_number
from .list_filters import first_date
from .modern_ui import QQuickWidget, _load
from .presentation import date_text, order_stage, phone_text, time_value
from .ui_theme import status_badge
from .visuals import avatar_colors

QUOTE_TONES = {"견적확정": "#F3C377", "입금확인": "#9DDFB4", "작성중": "#A5C9FA"}
STAGES = ("입금확인", "배송준비", "송장등록", "배송완료")
SALE_TONES = {"입금확인": "#9DDFB4", "배송준비": "#6FD6CC", "송장등록": "#C8B9FC", "배송완료": "#C7D0D7", "구매취소": "#F4A6A0"}
DONE_TONE = "#E6E08A"  # 판매완료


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


class ListAdapter:
    """공통 목록 화면에 값을 주는 틀. 기존 위젯을 읽고 누를 뿐 자료를 바꾸지 않는다."""
    kind, accent, pick_hint, page_name = "", "#9DDFB4", "", ""
    window = table = None

    def page_index(self):
        return getattr(self.window, self.page_name)

    def has_more(self):
        return bool(self.window._list_has_more.get(self.kind))

    def more_button(self):
        return None

    def all_period(self):
        return True

    def filter(self, key):
        pass

    def act(self, name):
        pass

    def filtered(self):
        """검색어나 기간 때문에 목록이 줄었는지. 빈 목록에서 '전체 보기' 버튼을 낼 때 쓴다."""
        return False

    def trash(self):
        """줄마다 휴지통을 두는 목록이면 지금 누를 수 있는지, 아니면 None."""
        return None


class QuoteListAdapter(ListAdapter):
    """견적 작업대 목록"""
    kind, page_name = "draft", "PAGE_QUOTES"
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

    def trash(self):
        return bool(self.window.manager and not self.window.task and not getattr(self.window, "demo_mode", False))

    def filter(self, key):
        self.window.draft_state.setCurrentText(key)

    def act(self, name):
        w = self.window
        if name == "allPeriod":
            w.draft_period.set_key("all")
        elif name == "clearFilters":
            w.clear_list_filters("draft")
        elif name == "sort":
            w.sort_drafts_by_header(3)
        elif name == "more":
            w.more_list_rows("draft")

    def all_period(self):
        return self.window.draft_period.key == "all"

    def filtered(self):
        return bool(self.window.draft_search.text().strip()) or not self.all_period()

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
                     ["택배비", SELLER_FREIGHT if seller_pays_freight(draft) else f"선불 {won(int(draft.get('shippingFee') or 0))}" if prepaid else "후불(착불)", False]]
        info += [["이메일", draft.get("customerEmail") or "—", False],
                 ["공식견적서", "고객 요청" if draft.get("formalQuoteRequested") else "요청 없음", False]]
        return {**person(draft.get("customerName"), draft.get("customerPhone")), "status": self.label(status),
                "tone": QUOTE_TONES.get(status, "#C7D0D7"),
                "ref": w.draft_table.item(index, 0).text() + "  ·  " + date_text(time_value(draft.get("confirmedAt"), draft.get("createdAt"))),
                "warn": "다른 기기에서 수정한 내용이 있습니다. 열어서 사용할 내용을 골라 주세요." if draft.get("serverConflict") else "",
                "kinds": f"{len(items):,}종", "items": item_rows(items), "infoTitle": "견적 정보", "info": info,
                "noteTitle": "판매자 요청사항", "note": str(draft.get("note") or "")}


class SaleListAdapter(ListAdapter):
    """판매관리"""
    kind, page_name = "sale", "PAGE_SALES"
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
                "document": {"text": "공식견적서", "enabled": w.sale_quote_button.isEnabled()},
                "remove": {"text": "구매 취소", "enabled": w.sale_cancel_button.isEnabled()}}

    def filter(self, key):
        self.window.set_sales_filter(key)

    def act(self, name):
        if name == "allPeriod":
            self.window.sale_period.set_key("all")
        elif name == "clearFilters":
            self.window.clear_list_filters("sale")
        elif name == "more":
            self.window.more_list_rows("sale")

    def all_period(self):
        return self.window.sale_period.key == "all"

    def filtered(self):
        return bool(self.window.sale_search.text().strip()) or not self.all_period()

    def header(self):
        w, wanted = self.window, self.window.state_filter.currentText()
        cards = []
        for stage in (*STAGES[:-1], "판매완료"):
            _card, count, note = w.sale_cards._cards[stage]
            number, _, unit = count.text().partition(" ")
            cards.append({"key": stage, "title": stage, "count": number, "unit": unit, "note": note.text(),
                          "tone": SALE_TONES.get(stage, DONE_TONE), "on": wanted == stage})
        chips = [{"key": key, "title": widget.text(), "on": wanted == key}
                 for key, widget in w.sales_filters.items()
                 if key not in (*STAGES, "판매완료") and (key != "입금·완료" or wanted == key)]  # 입금액에서 왔을 때만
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
                ["택배비", SELLER_FREIGHT if seller_pays_freight(meta) else f"선불 {won(meta.get('shippingFee', 0))}" if prepaid else "후불", False],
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


class CompletedListAdapter(ListAdapter):
    """판매완료. 배송완료된 주문을 모아 보고 매출로 이어진다."""
    kind, page_name = "completed", "PAGE_COMPLETED"
    accent, pick_hint = DONE_TONE, "판매 내용과 송장번호를 다시 확인할 수 있어요"

    def __init__(self, window):
        self.window, self.page = window, window.completed_page
        self.table, self.period = self.page.table, self.page.period

    def ready(self):
        return getattr(self.window, "workspace_ready", False)

    def keys(self):
        return unique_keys([row["metadata"]["orderNumber"] for row in self.page.rows])

    def classic(self):
        p = self.page
        return [p.table, p.open_button, p.quote_button, p.report_button, p.delete_button]

    def has_more(self):
        return self.page.has_more()

    def more_button(self):
        return self.page.more

    def buttons(self):
        p = self.page
        return {"open": p.open_button, "primary": p.open_button, "document": p.quote_button, "remove": p.delete_button}

    def trash(self):
        return bool(self.window.manager and not self.window.task and not self.page.blocked and not getattr(self.window, "demo_mode", False))

    def actions(self):
        p = self.page
        return {"primary": {"text": "주문 상세 보기  →", "enabled": p.open_button.isEnabled()},
                "document": {"text": "공식견적서", "enabled": p.quote_button.isEnabled()}}

    def filter(self, key):
        self.page.period.set_key(key)

    def act(self, name):
        if name == "allPeriod":
            self.page.period.set_key("all")
        elif name == "clearFilters":
            self.page.reset()
        elif name == "more":
            self.page.show_more()

    def all_period(self):
        return self.page.period.key == "all"

    def filtered(self):
        return bool(self.page.search.text().strip()) or not self.all_period()

    def header(self):
        p = self.page
        cards = []
        for key, title in p.PERIODS:
            count, amount = p.totals[key]
            cards.append({"key": key, "title": title if p.blocked else f"{title}  ·  {count:,}건", "count": "—" if p.blocked else f"{amount:,}", "unit": "원", "note": "집계 보류" if p.blocked else "",
                          "tone": DONE_TONE, "on": p.period.key == key})
        searching = bool(p.search.text().strip())
        return {"cards": cards, "chips": [], "summary": p.summary_text, "sortText": "",
                "emptyTitle": "검색 결과가 없습니다" if searching else "아직 판매완료된 주문이 없습니다" if self.all_period() else "이 기간에는 판매완료 주문이 없습니다",
                "emptyHint": "" if searching else "배송 · 송장에서 배송완료를 누르면 여기로 옮겨집니다."}

    def rows(self):
        result = []
        for index, (row, key) in enumerate(zip(self.page.rows, self.keys())):
            order = row["private"]["order"]
            cell = lambda column: self.table.item(index, column).text()
            result.append({**{k: v for k, v in person(order.get("customerName"), "").items() if k != "phone"}, "id": key,
                           "ref": cell(0), "items": cell(4), "amount": cell(6), "date": "판매완료일  " + cell(1),
                           **({"status": "삭제 대기", "tone": SALE_TONES["구매취소"], "extra": "휴지통을 다시 눌러주세요"}
                              if row["metadata"]["orderNumber"] in self.page.deleting else
                              {"status": "판매완료", "tone": DONE_TONE, "extra": ""})})
        return result

    def detail(self, index):
        row = self.page.rows[index]
        order, meta = row["private"]["order"], row["metadata"]
        cell = lambda column: self.table.item(index, column).text()
        address = " ".join(filter(None, (order.get("roadAddress"), order.get("detailAddress"))))
        prepaid = bool(meta.get("isPrepaid"))
        items, receiver = meta.get("items", []), (order.get("receiverName") or "").strip()
        return {**person(order.get("customerName"), order.get("customerPhone")), "status": "판매완료", "tone": DONE_TONE, "slim": True,
                "ref": cell(0) + "  ·  판매완료 " + cell(1),
                "kinds": f"{len(items):,}종 · {int(meta['totalQty']):,}주",
                "items": [{**shown, "spec": spec} for shown, spec in zip(item_rows(items), sale_specifications(row))],
                "infoTitle": "매출 · 배송",
                "info": [["매출금액", cell(6), True],
                         ["택배비", SELLER_FREIGHT if seller_pays_freight(meta) else f"선불 {won(meta.get('shippingFee', 0))} 포함" if prepaid else "후불", False],
                         ["입금확인", date_text(time_value(meta.get("paidAt"), meta.get("purchasedAt"))), False, True],
                         *([["수령인", receiver, False]] if receiver and receiver != (order.get("customerName") or "").strip() else []),
                         ["배송지", address or "—", False], ["송장번호", cell(5), False]], "note": ""}


class InquiryListAdapter(ListAdapter):
    """고객문의. 답변·발송은 기존 답변 창에서 한다."""
    kind, page_name = "inquiry", "PAGE_INQUIRIES"
    accent, pick_hint = "#F0A8CB", "문의 내용과 보낸 답변이 여기에 표시됩니다"
    TONES = {"open": "#F3C377", "closed": "#9DDFB4"}
    LABELS = {"open": "답변 필요", "closed": "처리 완료"}

    def __init__(self, window):
        self.window, self.page = window, window.inquiries_page
        self.table = self.page.table

    def ready(self):
        return True

    def keys(self):
        return unique_keys([row["requestId"] for row in self.page.rows])

    def classic(self):
        p = self.page
        return [p.filter, p.summary, p.table, p.hint]

    def has_more(self):
        return bool(getattr(self.page, "has_more", False))

    def more_button(self):
        return self.page.more

    def buttons(self):
        return {"open": self.page.open_button, "primary": self.page.open_button}

    def actions(self):
        row = self.page.selected()
        text = "답변하기  →" if not row or row["status"] == "open" else "답변 내용 열기  →"
        return {"primary": {"text": text, "enabled": self.page.open_button.isEnabled()}}

    def filter(self, key):
        self.page.filter.setCurrentIndex(int(key))

    def act(self, name):
        if name == "more":
            self.page.load_more()

    def header(self):
        p, counts = self.page, getattr(self.page, "counts", (0, 0))
        wanted = p.filter.currentIndex()
        cards = [{"key": str(i), "title": title, "count": f"{count:,}", "unit": "건", "note": note, "tone": tone, "on": wanted == i}
                 for i, title, count, note, tone in (
                     (0, "답변 필요", counts[0], "모든 연도", "#F3C377"), (1, "처리 완료", counts[1], "보관된 문의", "#9DDFB4"),
                     (2, "전체 문의", sum(counts), "", "#C7D0D7"))]
        demo = bool(getattr(self.window, "demo_mode", False))
        problem = getattr(p, "copy_error", "") or getattr(p, "load_error", "")
        return {"cards": cards, "chips": [], "sortText": "",
                "summary": problem or (f"{p.matched_count:,}건 중 {len(p.rows):,}건 표시 · 최근 접수순" if self.has_more() else f"{len(p.rows):,}건 · 최근 접수순"),
                "emptyTitle": "미리보기에서는 문의를 불러오지 않습니다" if demo else
                              "검색 결과가 없습니다" if p.search.text().strip() else
                              "답변할 문의가 없습니다" if wanted == 0 else "보관된 문의가 없습니다",
                "emptyHint": "" if demo else "불러오기를 누르면 서버의 최신 문의를 확인합니다."}

    def rows(self):
        result = []
        for index, (row, key) in enumerate(zip(self.page.rows, self.keys())):
            q = row["inquiry"]
            delivery = self.table.item(index, 6).text()
            result.append({**{k: v for k, v in person(q["customerName"], "").items() if k != "phone"}, "id": key,
                           "ref": phone_text(q["customerPhone"]), "items": q["message"].replace("\n", " "),
                           "amount": q["category"], "date": date_text(row["createdAt"]) + "  ·  " + delivery,
                           "status": self.LABELS.get(row["status"], row["status"]), "tone": self.TONES.get(row["status"], "#C7D0D7"),
                           "extra": delivery + " · 확인 필요" if (row.get("delivery") or {}).get("state") in ("sending", "unknown", "failed") else ""})
        return result

    def detail(self, index):
        row = self.page.rows[index]
        q = row["inquiry"]
        reply = (row.get("reply") or {}).get("text") or ""
        return {**person(q["customerName"], q["customerPhone"]), "status": self.LABELS.get(row["status"], row["status"]),
                "tone": self.TONES.get(row["status"], "#C7D0D7"), "ref": row["inquiryNumber"] + "  ·  " + date_text(row["createdAt"]),
                "noteTitle": "문의 내용", "note": q["message"], "noteBig": True,
                "note2Title": "저장된 답변", "note2": reply, "infoTitle": "문의 정보",
                "info": [["종류", q["category"], False], ["이메일", q["customerEmail"] or "없음", False],
                         ["발송", self.table.item(index, 6).text(), False]]}


def face(name):
    """농원·묘목 이름마다 늘 같은 색. 어두운 화면이라 밝은 쪽 색을 쓴다."""
    return avatar_colors(name)[0]


class NurseryListAdapter(ListAdapter):
    """농원관리와 묘목 목록. 추가·수정·삭제는 기존 창과 확인창을 그대로 쓴다."""
    def __init__(self, window, page):
        self.window, self.page, self.table = window, page, page.table
        self.farms = page.kind == "farms"
        self.kind, self.page_name = page.kind, "PAGE_FARMS" if self.farms else "PAGE_SPECIES"
        self.accent = "#B9E0A0"
        self.pick_hint = "연락처·주소와 가진 묘목이 여기에 표시됩니다" if self.farms else "용도와 재고가 있는 농원이 여기에 표시됩니다"

    def ready(self):
        return True

    def keys(self):
        return [row["_key"] for row in self.page.rows]

    def classic(self):
        p = self.page
        return [p.table, p.edit_button, p.delete_button] + ([] if self.farms else [
            p.purpose_label, p.purpose_filter, *p.initial_buttons.values()])

    def buttons(self):
        p = self.page
        return {"open": p.edit_button, "primary": p.edit_button, "remove": p.delete_button}

    def actions(self):
        p = self.page
        return {"primary": {"text": "농원 정보 수정" if self.farms else "묘목 정보 수정", "enabled": p.edit_button.isEnabled()},
                "remove": {"text": p.delete_button.text(), "enabled": p.delete_button.isEnabled()}}

    def trash(self):
        return self.page.add_button.isEnabled() if self.farms else None  # 묘목은 삭제가 아니라 사용 중지

    def filter(self, key):
        kind, _, value = key.partition(":")
        if kind == "initial":
            self.page.choose_initial(value)
        elif kind == "purpose":
            self.page.purpose_filter.setCurrentIndex(max(0, self.page.purpose_filter.findData(value)))

    def header(self):
        p = self.page
        noun = "농원" if self.farms else "묘목"
        unit = "곳" if self.farms else "종"
        pending = {op["key"] for op in (p.state or {}).get("pending", [])}
        waiting = sum(row["_key"] in pending for row in p.rows)
        chosen = "" if self.farms else p.purpose_filter.currentData()
        searching = bool(p.search.text().strip())
        return {"cards": [], "sortText": "",
                "chips": [] if self.farms else [{"key": "initial:" + title, "title": title, "on": title == p.selected_initial}
                                                for title in p.initial_buttons],
                "chips2": [] if self.farms else [{"key": "purpose:" + p.purpose_filter.itemData(i),
                                                  "title": "전체 용도" if not i else p.purpose_filter.itemText(i),
                                                  "on": p.purpose_filter.itemData(i) == chosen} for i in range(p.purpose_filter.count())],
                "summary": f"{noun} {len(p.rows):,}{unit} · 이름순" + (f" · 전송 대기 {waiting:,}건" if waiting else ""),
                "emptyTitle": "PC 자료를 열면 목록이 표시됩니다" if p.state is None else
                              "검색 결과가 없습니다" if searching else f"표시할 {noun}이 없습니다",
                "emptyHint": "" if p.state is None or self.farms else "위에서 다른 초성이나 용도를 골라주세요."}

    def _stock(self):
        """{농원 또는 묘목: {상대 이름: 수량}}"""
        farms, species, rows = self.page._stock_maps()
        mine, other = ("farmKey", "speciesKey") if self.farms else ("speciesKey", "farmKey")
        names, name = (species, "speciesName") if self.farms else (farms, "farmName")
        result = {}
        for row in rows:
            bucket = result.setdefault(row[mine], {})
            title = names.get(row[other], {}).get(name, "이름 없음")
            bucket[title] = bucket.get(title, 0) + row["quantity"]
        return result

    def _status(self, row):
        if row["_key"] in {op["key"] for op in (self.page.state or {}).get("pending", [])}:
            return "전송 대기", "#F3C377"
        if not self.farms and not row["isActive"]:
            return "사용 중지", "#C7D0D7"
        return ("동기화됨" if self.farms else "사용 중"), "#9DDFB4"

    def rows(self):
        stock, unit, result = self._stock(), "종" if self.farms else "곳", []
        for row in self.page.rows:
            held = stock.get(row["_key"], {})
            status, tone = self._status(row)
            name = row["farmName"] if self.farms else row["speciesName"]
            result.append({**{k: v for k, v in person(name, "").items() if k != "phone"}, "id": row["_key"], "face": face(name),
                           "ref": (phone_text(row["phone"]) or "연락처 없음") if self.farms else (row["category"] or "용도 미지정"),
                           "items": (row["address"] or "주소 없음") if self.farms else
                                    (", ".join(list(held)[:3]) + (f" 외 {len(held) - 3}곳" if len(held) > 3 else "") or "재고 있는 농원 없음"),
                           "date": row["memo"].replace("\n", " ") or "메모 없음", "extra": "",
                           "amount": f"{sum(held.values()):,}주" if held else "재고 없음", "status": status, "tone": tone})
        return result

    def detail(self, index):
        row = self.page.rows[index]
        held = self._stock().get(row["_key"], {})
        status, tone = self._status(row)
        name = row["farmName"] if self.farms else row["speciesName"]
        info = ([["주소", row["address"] or "없음", False]] if self.farms else
                [["용도", row["category"] or "미지정", False], ["농원 사용명", row["farmName"] or "없음", False]])
        return {**person(name, row["phone"] if self.farms else ""), "face": face(name), "noPhone": not self.farms,
                "status": status, "tone": tone, "ref": "", "infoTitle": "농원 정보" if self.farms else "묘목 정보", "info": info,
                "itemsTitle": "가진 묘목" if self.farms else "재고 있는 농원",
                "kinds": f"{len(held):,}{'종' if self.farms else '곳'} · {sum(held.values()):,}주",
                "items": [{"name": title, "spec": "", "quantity": f"{count:,}주"}
                          for title, count in sorted(held.items(), key=lambda item: -item[1])],
                "noteTitle": "메모", "note": row["memo"]}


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
                  "actions": adapter.actions(), "allPeriod": adapter.all_period(), "canClear": adapter.filtered(),
                  "hasMore": adapter.has_more(), "rowTrash": adapter.trash() is not None, "trashEnabled": bool(adapter.trash()),
                  "busy": busy, "large": large}
        self.bridge.phone = detail.get("phone", "")
        for name, value in values.items():
            if name not in self._shown or self._shown[name] != value:
                self._shown[name] = value
                self.root.setProperty(name, value)

    def set_active(self, active):
        for widget in self.adapter.classic():
            widget.setVisible(not active)
        more = self.adapter.more_button()
        if more is not None:
            more.setVisible(not active and self.adapter.has_more())
        self.setVisible(active)

    def page_index(self):
        return self.adapter.page_index()

    def detail_inset(self):
        return int(self.root.property("detailWidth") or 0) + 12
