"""Per-row seedling search with an offline base catalog and cached nursery names."""
import re
from html import escape

from PySide6.QtCore import QEvent, QPointF, QRect, QRectF, QTimer, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen, QPolygonF
from PySide6.QtWidgets import (QAbstractButton, QButtonGroup, QGridLayout, QHBoxLayout, QLabel,
    QLineEdit, QPushButton, QScrollArea, QSizePolicy, QWidget)

from .notice import CardDialog
from .nursery import INITIALS, initial
from .ui_icons import set_button_icon


# Website catalog (website/lib/species-data.json), with the same name grouping as
# species-catalog.ts. Kept in Python so the base list is also bundled in the EXE.
DEFAULT_SPECIES_NAMES = (
    "가죽나무", "감", "개나리", "개암", "계수나무", "고로쇠",
    "골담초", "구기자", "구상나무", "금송", "꽃잔디", "낙우송",
    "남경도", "남천", "눈주목", "느티나무", "능소화", "다래",
    "단풍나무", "담쟁이덩굴", "대왕송", "대추", "등나무", "때죽나무",
    "떡갈잎수국", "라일락", "러시아올리브", "마가목", "마로니에", "마키베리",
    "만병초", "매실", "맥문동", "메타세쿼이아", "명자나무", "모감주나무",
    "모과", "목련", "목백합", "무궁화", "무늬호랑가시", "무스카리",
    "무화과", "문그로우", "미니백일홍", "미산딸나무", "미스김라일락", "미측백나무",
    "민들레", "바이오체리", "박태기", "반송", "밤", "배",
    "백일홍", "벚나무", "별목련", "보리수", "복분자", "복숭아",
    "분꽃", "불두화", "블랙초코베리", "블랙커런트", "블루매트", "블루베리",
    "블루엔젤", "비파", "뽕", "사계패랭이", "사과", "사철나무",
    "산딸나무", "산사나무", "산수국", "산수유", "산초", "살구",
    "상수리나무", "석류나무", "설중매", "소나무", "소사나무", "수국",
    "수사해당화", "수생식물", "수선화", "슈가메이플", "슈퍼블랙베리", "스카이로켓",
    "스트로브잣나무", "아나벨수국", "아마릴리스", "앵두나무", "양잔디", "엄나무",
    "에메랄드 그린", "오가피", "오미자", "오이도", "옥향", "옻나무",
    "유칼립투스", "으름", "은목서", "은청가문비", "은테 사철", "은행나무",
    "이팝나무", "일세다래", "자귀나무", "자두", "자작나무", "잔디",
    "잣나무", "전나무", "조팝나무", "좀눈향", "주목", "쥐똥나무",
    "직립꽝꽝이", "직송", "짐드롭", "철쭉", "체리", "측백나무",
    "층층나무", "치자나무", "칠자화", "칼슘나무", "코니카가문비", "키위",
    "탱자", "팜콘수국", "팥배나무", "팽나무", "편백나무", "포도",
    "포포나무", "플루오트", "피라미드 수국", "피라칸타스", "피칸", "하이드랑게아",
    "해당화", "해송", "헛개나무", "호두", "홀리", "홍가시",
    "홍도화", "화살나무", "황금꽝꽝이", "황금주목", "황금측백", "황칠나무",
    "회양목", "회화나무", "히아신스",
)


class SpeciesNameEditor(QWidget):
    changed = Signal(str)
    pick_requested = Signal()
    activated = Signal()

    def __init__(self, text="", parent=None):
        super().__init__(parent)
        self.setObjectName("quoteSpeciesEditor")
        row = QHBoxLayout(self)
        row.setContentsMargins(6, 6, 6, 6)
        row.setSpacing(6)
        row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        self.input = QLineEdit(text)
        self.input.setPlaceholderText("묘목명")
        self.input.setMaxLength(200)
        self.input.setMinimumWidth(0)
        self.input.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.input.setAccessibleName("견적 묘목명")
        self.input.installEventFilter(self)
        self.input.textChanged.connect(self.changed.emit)
        row.addWidget(self.input, 1)
        self.search_button = QPushButton()
        set_button_icon(self.search_button, "search")
        self.search_button.setFixedSize(36, 36)
        self.search_button.setToolTip("다른 묘목으로 바꾸기 · 초성검색")
        self.search_button.setAccessibleName("다른 묘목으로 바꾸기 · 초성검색")
        self.search_button.installEventFilter(self)
        self.search_button.clicked.connect(lambda _checked=False: self.pick_requested.emit())
        row.addWidget(self.search_button)

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Type.FocusIn:
            self.activated.emit()
        return super().eventFilter(watched, event)


def species_base(name):
    """맨 앞 괄호를 뺀 이름. '(청)단풍나무'는 단풍나무로 묶고 찾는다."""
    return re.sub(r"^\s*(?:[(\[][^)\]]*[)\]]\s*)+", "", name) or name


def species_group(name):
    value = initial(species_base(name))
    return value if value in INITIALS else "기타"


class SpeciesTile(QAbstractButton):
    """앞 글자 배지와 이름을 보여 주는 묘목 버튼. 한 번 누르면 바로 고른다."""
    moved = Signal(int)

    def __init__(self, name, current, scale, parent):
        super().__init__(parent)
        self.setText(name)
        self.setAccessibleName(name + (" · 현재 묘목" if current else ""))
        self.setToolTip(f"<qt>{escape(name)}</qt>")
        self.current = current
        self.scale = scale
        self.setFixedHeight(round(56 * scale))
        self.setMinimumWidth(0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAttribute(Qt.WidgetAttribute.WA_Hover)
        self.setFocusPolicy(Qt.FocusPolicy.ClickFocus)  # 검색칸에서 ↓로 들어온다.

    def keyPressEvent(self, event):
        step = {Qt.Key.Key_Left: -1, Qt.Key.Key_Right: 1, Qt.Key.Key_Up: -2, Qt.Key.Key_Down: 2}.get(event.key())
        if step:
            self.moved.emit(step)
        elif event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
            self.click()
        else:
            super().keyPressEvent(event)

    def paintEvent(self, _event):
        size = lambda value: round(value * self.scale)
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        hover, down = self.underMouse(), self.isDown()
        box = QRectF(self.rect()).adjusted(1, 1, -1, -1)
        fill = QLinearGradient(box.topLeft(), box.bottomLeft())
        top, bottom = (("#3A8560", "#2A6146") if hover else ("#337655", "#25583E")) if self.current else \
                      (("#4A5560", "#323941") if hover else ("#3B434B", "#2A3036"))
        fill.setColorAt(0, QColor(bottom if down else top))
        fill.setColorAt(1, QColor(bottom))
        focus = self.hasFocus()
        edge = "#FFFFFF" if focus else "#80D5A1" if self.current else "#7C8994" if hover else "#56616B"
        painter.setPen(QPen(QColor(edge), 2 if focus or self.current else 1))
        painter.setBrush(fill)
        painter.drawRoundedRect(box, 11, 11)

        side = size(36)
        badge = QRectF(size(11), (self.height() - side) / 2, side, side)
        painter.setPen(QPen(QColor("#A9E2C1" if self.current else "#A67F45"), 1.2))
        painter.setBrush(QColor("#1F4A34" if self.current else "#40341F"))
        painter.drawEllipse(badge)
        font = self.font()
        font.setPixelSize(size(17))
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor("#D9F7E5" if self.current else "#F5CD8B"))
        painter.drawText(badge, Qt.AlignmentFlag.AlignCenter, species_base(self.text())[:1])

        left = round(badge.right()) + size(11)
        right = size(38) if self.current else size(10)
        area = QRect(left, 3, self.width() - left - right, self.height() - 6)
        flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter) | int(Qt.TextFlag.TextWrapAnywhere)
        text = self.text()
        for pixels in (18, 16, 14):  # 긴 이름은 글씨를 조금 줄여 두 줄까지 보여 준다.
            font.setPixelSize(size(pixels))
            painter.setFont(font)
            if painter.fontMetrics().horizontalAdvance(text) <= area.width():
                flags = int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
                break
            if pixels < 18 and painter.fontMetrics().boundingRect(area, flags, text).height() <= area.height():
                break
        else:
            text = painter.fontMetrics().elidedText(text, Qt.TextElideMode.ElideRight, round(area.width() * 1.8))
        painter.setPen(QColor("#FFFFFF"))
        painter.drawText(area, flags, text)
        if self.current:
            x, y, unit = self.width() - size(29), self.height() / 2, size(6)
            painter.setPen(QPen(QColor("#D9F7E5"), 2.6, Qt.PenStyle.SolidLine,
                                Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            painter.drawPolyline(QPolygonF([QPointF(x, y), QPointF(x + unit * .9, y + unit * .9),
                                            QPointF(x + unit * 2.6, y - unit * .9)]))


class QuoteSpeciesPicker(CardDialog):
    def __init__(self, names, current="", parent=None, notice=""):
        super().__init__(parent, "묘목 초성검색", 700)
        self.names = sorted(set(DEFAULT_SPECIES_NAMES) |
                            {str(name).strip() for name in names if str(name).strip()},
                            key=lambda name: (species_group(name) == "기타", species_base(name), name))
        self.selected_initial = ""
        self.selected_name = ""
        self.notice = notice
        layout = self.body
        layout.setSpacing(12)
        layout.addWidget(self.text("묘목 고르기", "noticeTitle"))
        layout.addWidget(self.text("묘목을 한 번 누르면 바로 선택됩니다."))
        self.search = QLineEdit()
        self.search.setPlaceholderText("묘목명 또는 초성 입력")
        self.search.setAccessibleName("묘목 검색")
        self.search.installEventFilter(self)
        layout.addWidget(self.search)
        grid = QGridLayout()
        grid.setSpacing(6)
        self.initial_group = QButtonGroup(self)
        self.initial_group.setExclusive(True)
        for i, title in enumerate(("전체", *INITIALS)):
            choice = QPushButton(title)
            choice.setAutoDefault(False)
            choice.setCheckable(True)
            choice.setChecked(title == "전체")
            choice.setObjectName("filterTab")
            self.initial_group.addButton(choice)
            choice.clicked.connect(lambda checked=False, value=title: self.choose_initial(value))
            grid.addWidget(choice, i // 8, i % 8)
        layout.addLayout(grid)

        self.results = QScrollArea()
        self.results.setObjectName("speciesResults")
        self.results.setAccessibleName("검색된 묘목 목록")
        self.results.setWidgetResizable(True)
        self.results.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.results.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        room = self.screen().availableGeometry().height() - round(440 * self.scale)
        self.results.setFixedHeight(max(240, min(round(440 * self.scale), room)))
        self.results.setStyleSheet(
            "QScrollArea#speciesResults{background:#15181B;border:1px solid #434C55;border-radius:12px;}"
            "QWidget#speciesSheet{background:transparent;}"
            f"QLabel#speciesGroup{{color:#F2C883;font-size:{round(18 * self.scale)}px;font-weight:700;padding:4px 2px 0 4px;}}"
            "QScrollBar:vertical{background:transparent;width:14px;margin:8px 3px 8px 0;}"
            "QScrollBar::handle:vertical{background:#5B6772;border-radius:5px;min-height:48px;}"
            "QScrollBar::handle:vertical:hover{background:#80909C;}"
            "QScrollBar::add-line:vertical,QScrollBar::sub-line:vertical{height:0;}"
            "QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{background:transparent;}")
        self.results.viewport().setAutoFillBackground(False)
        sheet = QWidget()
        sheet.setObjectName("speciesSheet")
        self.sheet = QGridLayout(sheet)
        self.sheet.setContentsMargins(12, 8, 8, 12)
        self.sheet.setSpacing(8)
        self.sheet.setColumnStretch(0, 1)
        self.sheet.setColumnStretch(1, 1)
        self.headers, self.tiles, self.shown = {}, {}, []
        for name in self.names:
            group = species_group(name)
            if group not in self.headers:
                label = QLabel(group, sheet)
                label.setObjectName("speciesGroup")
                self.headers[group] = label
            tile = SpeciesTile(name, name == current, self.scale, sheet)
            tile.clicked.connect(lambda _checked=False, value=name: self.pick(value))
            tile.moved.connect(self.move_focus)
            self.tiles[name] = tile
        self.results.setWidget(sheet)
        layout.addWidget(self.results, 1)

        actions = QHBoxLayout()
        actions.setSpacing(14)
        self.status = self.text(self.notice)
        actions.addWidget(self.status, 1)
        cancel = QPushButton("취소")
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        actions.addWidget(cancel)
        layout.addLayout(actions)
        self.search.textChanged.connect(self.refresh)
        self.refresh()
        self.search.setFocus()
        if current in self.tiles:
            QTimer.singleShot(0, self, lambda: self.results.ensureWidgetVisible(self.tiles[current], 0, 160))

    def eventFilter(self, watched, event):
        if watched is self.search and event.type() == QEvent.Type.KeyPress:
            if event.key() == Qt.Key.Key_Down and self.shown:
                self.focus_tile(0)
                return True
            if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter):
                query = self.search.text().strip()
                if query in self.shown:
                    self.pick(query)
                elif query and len(self.shown) == 1:
                    self.pick(self.shown[0])
                return True
        return super().eventFilter(watched, event)

    def focus_tile(self, index):
        tile = self.tiles[self.shown[index]]
        tile.setFocus(Qt.FocusReason.OtherFocusReason)
        self.results.ensureWidgetVisible(tile, 0, 60)

    def move_focus(self, step):
        here = self.shown.index(self.sender().text())
        there = here + step
        if abs(step) == 2:  # 초성 제목을 사이에 두고도 바로 위·아래 줄로 움직인다.
            row, column = self.places[here]
            rows = [r for r, _column in self.places if (r > row if step > 0 else r < row)]
            if not rows:
                if step < 0:
                    self.search.setFocus()
                return
            target = min(rows) if step > 0 else max(rows)
            there = max(i for i, (r, c) in enumerate(self.places) if r == target and c <= column)
        if 0 <= there < len(self.shown):
            self.focus_tile(there)

    def choose_initial(self, value):
        self.selected_initial = "" if value == "전체" else value
        self.refresh()

    def refresh(self):
        query = self.search.text().strip()
        self.shown = [name for name in self.names
                      if (not self.selected_initial or species_group(name) == self.selected_initial)
                      and (not query or query.casefold() in name.casefold()
                           or query in "".join(initial(char) for char in name))]
        sheet = self.results.widget()
        sheet.setUpdatesEnabled(False)
        while self.sheet.count():
            self.sheet.takeAt(0).widget()
        visible = set(self.shown)
        groups = {species_group(name) for name in self.shown}
        for name, tile in self.tiles.items():
            tile.setVisible(name in visible)
        for group, label in self.headers.items():
            label.setVisible(group in groups)
        for index in range(self.sheet.rowCount()):
            self.sheet.setRowStretch(index, 0)
        row = column = 0
        last, self.places = "", []
        for name in self.shown:
            group = species_group(name)
            if group != last:
                row += bool(column)
                self.sheet.addWidget(self.headers[group], row, 0, 1, 2)
                row, column, last = row + 1, 0, group
            self.sheet.addWidget(self.tiles[name], row, column)
            self.places.append((row, column))
            row, column = (row + 1, 0) if column else (row, 1)
        self.sheet.setRowStretch(row + 1, 1)
        sheet.setUpdatesEnabled(True)
        self.results.verticalScrollBar().setValue(0)
        self.status.setText(self.notice if self.shown else
                            "검색 결과가 없습니다. 검색어·초성을 바꾸거나 묘목명을 직접 입력해주세요.")

    def pick(self, name):
        self.selected_name = name
        self.accept()
