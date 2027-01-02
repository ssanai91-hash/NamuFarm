"""판매완료 화면의 목록 부분.

배송완료(이전 자료의 판매완료 포함) 주문만 모아 보여 준다. 저장되는 주문 상태는 그대로 '배송완료'이며
삭제는 명시적으로 서버 반영을 확인한다. 날짜 기준(completed_day)은 매출 집계·엑셀과 같다.
"""
import copy
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QFileDialog, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QVBoxLayout, QWidget

from .app import fill_table, money, table
from .commerce import sale_number, tracking_number
from .domain import SEOUL
from .list_filters import ListPeriodFilter
from .presentation import completed_day, is_completed, phone_text
from .request_excel import write_completed_copy
from .sales_analytics import checked_sales
from .errors import UserError
from .ui_icons import set_button_icon


def sale_amount(row):
    return row["metadata"]["totalPrice"] + row["metadata"].get("taxAmount", 0)


class CompletedPage(QWidget):
    PERIODS = (("month", "이번 달"), ("year", "올해"), ("all", "전체"))

    def __init__(self, owner):
        super().__init__()
        self.owner, self.rows, self.matched, self.limit = owner, [], [], 50
        self.blocked, self.deleting = False, set()
        self.summary_text, self.totals = "", {key: (0, 0) for key, _title in self.PERIODS}
        layout = self.page_layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        bar = QHBoxLayout()
        self.search = QLineEdit()
        self.search.setPlaceholderText("고객 · 주문번호 · 묘목 · 송장 검색")
        self.search.setToolTip("고객명·연락처·주문번호·수령인·주소·묘목·송장번호를 검색합니다.")
        self.search.setClearButtonEnabled(True)
        self.search.setMinimumWidth(180)
        self.search.setMaximumWidth(400)
        self.search.textChanged.connect(self.filters_changed)
        self.period = ListPeriodFilter("all")
        self.period.changed.connect(self.filters_changed)
        bar.addWidget(self.search, 2)
        bar.addStretch(1)
        bar.addWidget(self.period)
        layout.addLayout(bar)
        self.table = table(["주문번호", "판매완료일", "고객명", "연락처", "품목", "송장번호", "판매금액"])
        self.table.set_column_layout(((0, .6, 180), (1, .5, 115), (2, .8, 130), (4, 2, 180), (5, .8, 130), (6, .7, 120)))
        self.table.itemSelectionChanged.connect(self.update_controls)
        self.table.itemDoubleClicked.connect(self.open_order)
        layout.addWidget(self.table, 1)
        self.more = QPushButton("50건 더 보기")
        self.more.clicked.connect(self.show_more)
        self.more.hide()
        layout.addWidget(self.more)
        bottom = QHBoxLayout()
        bottom.addStretch(1)
        self.report_button = QPushButton("매출 보기")
        self.report_button.clicked.connect(lambda: owner.navigate(owner.PAGE_REPORTS))
        self.quote_button = QPushButton("공식견적서 보기")
        self.quote_button.clicked.connect(self.open_quote)
        self.open_button = QPushButton("주문 상세 보기")
        self.open_button.setObjectName("primary")
        self.open_button.clicked.connect(self.open_order)
        self.delete_button = QPushButton("서버 포함 주문 삭제")
        self.delete_button.setToolTip("선택한 판매완료 주문을 서버에서 삭제하고 모든 기기에 반영합니다.")
        self.delete_button.clicked.connect(self.delete_order)
        for widget in (self.delete_button, self.report_button, self.quote_button, self.open_button):
            bottom.addWidget(widget)
        layout.addLayout(bottom)
        self.export_button = QPushButton("엑셀 저장")
        self.export_button.setToolTip("지금 보이는 조건의 판매완료 주문과 월별 매출을 엑셀로 저장합니다.")
        self.export_button.clicked.connect(self.export)
        set_button_icon(self.export_button, "document")

    def filters_changed(self, *_):
        self.limit = 50
        self.refresh()

    def show_more(self):
        self.limit += 50
        self.refresh()

    def reset(self):
        self.search.blockSignals(True)
        self.search.clear()
        self.search.blockSignals(False)
        self.period.reset()

    def has_more(self):
        return len(self.matched) > len(self.rows)

    def refresh(self):
        owner, number = self.owner, None
        if self.selected():
            number = self.selected()["metadata"]["orderNumber"]
        sales, duplicate = owner.dashboard_sales_rows(owner.data.get("sales", []))
        try:
            checked_sales(owner.data)
            self.blocked = False
        except UserError:
            self.blocked = True
        done = sorted((row for row in sales if is_completed(row)),
                      key=lambda row: (str(completed_day(row["metadata"]) or ""), row["metadata"].get("completedAt") or 0,
                                       row["metadata"]["orderNumber"]), reverse=True)
        today = datetime.now(SEOUL).date()
        starts = {"month": today.replace(day=1), "year": today.replace(month=1, day=1)}
        for key, _title in self.PERIODS:
            picked = [row for row in done if key == "all" or
                      (day := completed_day(row["metadata"])) is not None and starts[key] <= day <= today]
            self.totals[key] = (len(picked), sum(map(sale_amount, picked)))
        # 삭제를 눌렀지만 서버 확인을 받지 못한 주문. 확인 전까지는 매출에 그대로 남는다.
        self.deleting = {op["payload"]["orderNumber"] for op in owner.data.get("pending", []) if op.get("action") == "delete_sale"}
        waiting = sum(row["metadata"]["orderNumber"] in self.deleting for row in done)
        query = self.search.text().strip().casefold()
        phone_query = query.replace("-", "").replace(" ", "")
        self.matched = []
        for row in done:
            meta, order = row["metadata"], row["private"]["order"]
            if not self.period.matches(completed_day(meta)):
                continue
            text = " ".join((sale_number(row), meta["orderNumber"], *(str(order.get(key) or "") for key in (
                "customerName", "customerPhone", "customerEmail", "receiverName", "roadAddress", "detailAddress", "sourceQuoteNumber")),
                *(item["species"] for item in meta.get("items", [])), tracking_number(order))).casefold()
            if query and query not in text and not (phone_query.isdigit() and phone_query in
                    order.get("customerPhone", "").replace("-", "").replace(" ", "")):
                continue
            self.matched.append(row)
        self.rows = self.matched[:self.limit]
        self.more.setVisible(self.has_more() and not owner.modern_list_active("completed"))
        self.summary_text = (("집계 보류 · " if self.blocked else f"{len(self.matched):,}건 · {money(sum(map(sale_amount, self.matched)))} · ")
                             + f"{self.period.description()} · 배송완료일 기준"
                             + (f" · 삭제 대기 {waiting:,}건" if waiting else "")
                             + (" · 주문 연결 중복 확인 필요" if duplicate else "")
                             + (" · 일부 자료 읽기 실패" if owner.data.get("saleReadError") else ""))
        self.table.blockSignals(True)
        self.table.set_empty_message("조건에 맞는 판매완료 주문이 없습니다.")
        fill_table(self.table, [(
            sale_number(row) if sale_number(row).startswith("SOLD-") else "번호 발급 대기",
            completed_day(row["metadata"]) or "—", row["private"]["order"].get("customerName", ""),
            phone_text(row["private"]["order"].get("customerPhone", "")),
            ", ".join(f"{item['species']} {item['quantity']:,}주" for item in row["metadata"].get("items", [])) or "—",
            tracking_number(row["private"]["order"]) or "—", money(sale_amount(row))) for row in self.rows])
        for index in range(len(self.rows)):
            self.table.item(index, 6).setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.table.clearSelection()
        self.table.setCurrentCell(-1, -1)
        self.table.blockSignals(False)
        owner.set_page_count(owner.PAGE_COMPLETED, len(done))
        if number is None or not self.select_order(number):
            self.update_controls()

    def select_order(self, number):
        """같은 주문번호가 정확히 한 건일 때만 고른다."""
        found = [i for i, row in enumerate(self.rows) if row["metadata"]["orderNumber"] == number]
        if len(found) != 1:
            return False
        self.table.selectRow(found[0])
        return True

    def show_order(self, number):
        """주문 하나를 찾아 고른다. 첫 50건 밖이면 주문번호로 찾는다."""
        self.reset()
        if not self.select_order(number):
            self.search.setText(number)
            return self.select_order(number)
        return True

    def selected(self):
        index = self.table.currentRow()
        return self.rows[index] if 0 <= index < len(self.rows) else None

    def update_controls(self):
        owner, row = self.owner, self.selected()
        ready = bool(owner.manager and not owner.task and not getattr(owner, "demo_mode", False))
        self.open_button.setEnabled(ready and row is not None)
        self.delete_button.setEnabled(ready and row is not None and not getattr(self, "blocked", True))
        self.quote_button.setEnabled(ready and row is not None and bool(row["private"].get("quoteDocumentJson")))
        self.export_button.setEnabled(owner.task is None and bool(self.matched) and not getattr(self, "blocked", True))
        owner.sync_modern_lists()

    def open_order(self, *_):
        row = self.selected()
        if row is not None and self.open_button.isEnabled():
            self.owner.open_order_dialog(row)

    def open_quote(self, *_):
        row = self.selected()
        if row is not None and self.quote_button.isEnabled():
            self.owner.print_order_quote(row)

    def delete_order(self, *_):
        row, owner = self.selected(), self.owner
        if row is None or not self.delete_button.isEnabled() or not owner.allow_discard():
            return
        meta, order = row["metadata"], row["private"]["order"]
        answer = QMessageBox.question(self, "판매완료 주문 전체 기기 삭제",
            f"{sale_number(row)} · {order.get('customerName', '')} · {money(sale_amount(row))}\n"
            "이 주문을 서버와 이 PC에서 삭제합니다. Android와 다른 PC는 동기화하면 삭제됩니다.\n"
            "매출·묘목·고객 통계 및 관리용 엑셀에서 제외되며 되돌릴 수 없습니다.\n"
            "실제 고객의 주문도 같은 방식으로 삭제합니다. 계속할까요?",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        def done(value):
            owner.apply_view(value)
            owner.message.setText(value.get("copyError") or value["transferNotice"])
        owner.run_job("서버 주문 삭제 확인 중…",
                      lambda: owner.manager.delete_completed_sale_everywhere(meta["orderNumber"], meta["revision"]), done)

    def export(self, *_):
        if self.owner.task or not self.matched or getattr(self, "blocked", True):
            return
        rows = copy.deepcopy(self.matched)
        settings = QSettings("NamuFarm", "Desktop")
        folder = str(settings.value("salesReportExportFolder", "") or Path.home())
        name = f"나무팜_판매완료_{datetime.now(SEOUL):%Y%m%d-%H%M%S}.xlsx"
        filename, _ = QFileDialog.getSaveFileName(self, "판매완료 엑셀 저장", str(Path(folder) / name), "엑셀 파일 (*.xlsx)")
        if not filename:
            return
        path = Path(filename)
        if path.suffix.lower() != ".xlsx":
            path = Path(filename + ".xlsx")
            if path.exists() and QMessageBox.question(
                    self, "파일 덮어쓰기", f"{path.name} 파일을 덮어쓸까요?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return

        def saved(_value):
            settings.setValue("salesReportExportFolder", str(path.parent))
            self.owner.message.setText(f"판매완료 {len(rows):,}건 엑셀 저장 완료 · {path}")
        self.owner.run_job("판매완료 엑셀 저장 중…", lambda: write_completed_copy(path, rows), saved, False)
