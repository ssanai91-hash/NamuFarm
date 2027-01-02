"""V2 QML 묘목 재고 화면. 표시 전용.

NurseryPage의 농원별·묘목별 목록, 정렬, 재고 표와 버튼이 기준이다. 저장·삭제는 기존 창과 확인창을 그대로 거친다.
"""
from PySide6.QtCore import QObject, QTimer, Qt, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .modern_lists import face
from .modern_ui import QQuickWidget, _load
from .presentation import phone_text


class StockBridge(QObject):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    def _later(self, action):
        QTimer.singleShot(0, self, action)  # 작업창(모달)은 QML 클릭 처리가 끝난 뒤에 연다.

    @Slot(str)
    def mode(self, value):
        self._later(lambda: self.view.page.choose_stock_mode(value))

    @Slot(str)
    def initial(self, value):
        self._later(lambda: self.view.page.choose_stock_initial(value))

    @Slot(str)
    def entry(self, key):
        self._later(lambda: self.view.pick_entry(key))

    @Slot(int)
    def sort(self, index):
        self._later(lambda: self.view.page.stock_sort.setCurrentIndex(index))

    @Slot(str)
    def select(self, key):
        self._later(lambda: self.view.pick_row(key))

    @Slot(str, str)
    def run(self, name, key):
        page = self.view.page
        button = {"add": page.stock_add, "edit": page.stock_edit, "remove": page.stock_zero}[name]
        # 그 사이 목록이 바뀌어 고른 재고가 사라졌으면 아무것도 하지 않는다.
        self._later(lambda: button.click() if name == "add" or self.view.pick_row(key) else None)

    @Slot(str)
    def act(self, name):
        page = self.view.page
        self._later({"low": page.stock_low.click, "more": page.stock_more.click}[name])


class ModernStock(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.owner, self.page, self._shown = window, window.species_page, {}
        self.hide()  # 준비에 실패하면 숨은 채로 남아 기존 화면을 가리지 않는다.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = QQuickWidget(self)
        self.view.setClearColor(QColor("#15171A"))
        self.view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.bridge = StockBridge(self)
        self.view.rootContext().setContextProperty("namufarm", self.bridge)
        self.root = _load(self.view, "Stock.qml")
        layout.addWidget(self.view)
        self.setFocusProxy(self.view)

    def page_index(self):
        return self.owner.PAGE_SPECIES

    def pick_entry(self, key):
        index = next((i for i, entry in enumerate(self.page.stock_entries) if entry[0] == key), None)
        if index is not None:
            self.page.stock_list.setCurrentRow(index)

    def pick_row(self, key):
        index = next((i for i, row in enumerate(self.page.stock_rows) if row["_key"] == key), None)
        if index is None:
            return False
        self.page.stock_table.selectRow(index)
        return True

    def sync(self, busy, large):
        p = self.page
        farms, species, _ = p._stock_maps()
        by_farm, key = p.stock_mode == "farm", p.stock_key
        record = (farms if by_farm else species).get(key, {}) if key else {}
        title = record.get("farmName" if by_farm else "speciesName", "")
        pending = {op["key"] for op in (p.state or {}).get("pending", [])}
        entries = []
        for entry_key, name, count, total, _record in p.stock_entries:
            low = bool(count and total <= 20)
            entries.append({"id": entry_key, "name": name, "initial": name[:1], "face": face(name), "low": low, "empty": not count,
                            "note": f"{count}{'종' if by_farm else '곳'} · {total:,}주" + (" 남음" if low else "") if count else
                                    "재고 없음 · 추가 가능"})
        rows = []
        for row in p.stock_rows:
            name = (species.get(row["speciesKey"], {}).get("speciesName") or "묘목 없음") if by_farm else \
                (farms.get(row["farmKey"], {}).get("farmName") or "농원 없음")
            spec = " · ".join(value for value in (row["size"], row["quality"], row["age"], row["plantType"]) if value)
            rows.append({"id": row["_key"], "name": name, "initial": name[:1], "face": face(name), "spec": spec or "규격 없음",
                         "quantity": f"{row['quantity']:,}주", "low": row["quantity"] <= 20, "waiting": row["_key"] in pending,
                         "wholesale": f"{row['wholesalePrice']:,}원", "retail": f"{row['retailPrice']:,}원"})
        index = p.stock_table.currentRow()
        values = {
            "byFarm": by_farm, "entries": entries, "rows": rows, "entryId": key or "",
            "initials": [{"title": name, "on": name == p.stock_initial, "enabled": button.isEnabled(),
                          "stocked": name in p.stock_marks} for name, button in p.stock_initial_buttons.items()],
            "lowText": p.stock_low.text() if p.low_count else "", "moreText": p.stock_more_text,
            "entriesHint": "PC 자료를 열면 재고가 표시됩니다" if p.state is None else
                           "이 초성에는 재고가 없어요" if p.stock_more_text else "이 초성에는 등록된 " + ("농원" if by_farm else "묘목") + "이 없어요",
            "title": title, "titleInitial": title[:1], "titleFace": face(title),
            "phone": phone_text(record.get("phone", "")) if by_farm else "", "summary": p.stock_summary.text(),
            "sorts": [{"key": i, "title": p.stock_sort.itemText(i), "on": i == p.stock_sort.currentIndex()} for i in range(p.stock_sort.count())],
            "selectedId": p.stock_rows[index]["_key"] if 0 <= index < len(p.stock_rows) else "",
            "actions": {name: {"text": button.text(), "enabled": button.isEnabled()} for name, button in
                        (("add", p.stock_add), ("edit", p.stock_edit), ("remove", p.stock_zero))},
            "busy": busy, "large": large}
        for name, value in values.items():
            if name not in self._shown or self._shown[name] != value:
                self._shown[name] = value
                self.root.setProperty(name, value)

    def set_active(self, active):
        self.page.stock_classic.setVisible(not active)
        self.setVisible(active)
