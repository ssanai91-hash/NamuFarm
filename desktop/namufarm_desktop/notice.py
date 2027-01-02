"""나피 공통 알림·확인창.

QMessageBox.question/information/warning/critical 호출부와 반환값은 그대로 두고 모양만 바꾼다(install).
- 버튼에는 '예/아니오' 대신 실제로 할 일을 적고, 되돌리기 어려운 일은 빨간 버튼으로 구분한다.
- 호출부가 기본 버튼을 정하지 않으면 '돌아가기'를 기본으로 둔다(Enter 실수로 발송되지 않게).
- 잘 끝났다는 알림만 오른쪽 아래에 잠깐 띄우고, 실패·대기·확인 필요 문구는 반드시 창으로 보여 준다.
"""
from PySide6.QtCore import QPoint, Qt
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication, QDialog, QFrame, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QSpinBox, QVBoxLayout

Yes, No, Ok = QMessageBox.StandardButton.Yes, QMessageBox.StandardButton.No, QMessageBox.StandardButton.Ok

# 종류: (기호, 글자색, 바탕색, 테두리색)
KINDS = {
    "done": ("✓", "#9DDFB4", "#24392D", "#4E8263"), "ask": ("?", "#9DDFB4", "#24392D", "#4E8263"),
    "info": ("i", "#A5C9FA", "#23354C", "#4B6F9C"), "warn": ("!", "#F2D38A", "#3B2F1A", "#8A6B33"),
    "danger": ("!", "#F4A6A0", "#41292B", "#915D60")}

# 확인창 제목 → (할 일, 돌아가기, 종류)
ACTIONS = {
    "새 자료로 시작": ("보관하고 새로 시작", "취소", "danger"), "미저장 수정": ("버리고 계속", "계속 작성", "danger"),
    "문의 삭제": ("요청 삭제", "취소", "danger"), "견적요청 삭제": ("요청 삭제", "취소", "danger"),
    "배송완료": ("배송완료 처리", "돌아가기", "ask"), "구매취소": ("구매취소 처리", "돌아가기", "danger"),
    "파일 덮어쓰기": ("덮어쓰기", "취소", "warn"), "발송내역 확인": ("발송되지 않음을 확인", "돌아가기", "warn"),
    "문자 답변 보내기": ("문자 보내기", "돌아가기", "ask"), "메일 답변 보내기": ("메일 보내기", "돌아가기", "ask"),
    "최신 기준으로 저장": ("내 초안으로 저장", "돌아가기", "warn"), "농원 삭제": ("농원 삭제", "취소", "danger"),
    "묘목 사용 중지": ("사용 중지", "취소", "danger"), "재고 삭제": ("재고 삭제", "취소", "danger"),
    "보관 기록 복구": ("다시 시도", "취소", "ask"), "관리자 확인": ("확인하고 처리", "돌아가기", "warn"),
    "작업대 닫기": ("닫기", "계속 작성", "warn"), "견적 확정": ("견적 확정", "돌아가기", "ask"),
    "입금확인": ("입금확인 처리", "돌아가기", "ask"), "임시저장한 수정본": ("이어서 수정", "불러오지 않기", "info"),
    "요청사항 확인": ("저장하지 않고 닫기", "계속 작성", "danger"), "입금확인 복원": ("입금확인으로 복원", "돌아가기", "ask"),
    "판매 주문 삭제": ("주문 삭제", "취소", "danger"), "판매완료 주문 전체 기기 삭제": ("주문 삭제", "취소", "danger"), "엑셀 내보내기": ("엑셀 갱신", "취소", "warn"),
    "로컬 엑셀 불러오기": ("자료 합치기", "취소", "ask"), "PC 견적 삭제": ("견적 삭제", "취소", "danger"),
    "송장번호 수정": ("번호 변경", "취소", "warn"), "중복 출고 확인": ("다시 내보내기", "취소", "warn"),
    "묘목 빼기": ("빼기", "취소", "danger"), "선불 택배비 0원": ("판매자가 부담", "택배비 입력하기", "warn"),
    "대체 발송": ("대신 보내기", "돌아가기", "warn")}

# 잘 끝났을 때만 잠깐 띄우는 알림. 아래 낱말이 있으면 아직 끝난 것이 아니므로 창으로 보여 준다.
TOAST_TITLES = {"처리 완료", "입금확인 완료", "메일 전송 완료", "매출 엑셀 메일 전송 완료"}
UNFINISHED = ("대기", "못", "실패", "불명", "남아", "확인해", "확인 필요", "다시", "오류", "충돌")


def large_font():
    return bool(QApplication.instance().property("namufarmLargeFont"))


class CardDialog(QDialog):
    """둥근 카드 모양 창. 윈도우 흰 제목줄 대신 창 안에 제목을 두고, 빈 곳을 끌어 옮길 수 있다."""
    def __init__(self, parent, title, width=480):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setWindowFlag(Qt.WindowType.FramelessWindowHint, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground)
        self.scale = 1.12 if large_font() else 1.0
        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSizeConstraint(QVBoxLayout.SizeConstraint.SetFixedSize)  # 안내 문구가 늘면 창도 함께 늘어난다.
        self.card = QFrame()
        self.card.setObjectName("noticeCard")
        self.card.setFixedWidth(round(width * self.scale))
        outer.addWidget(self.card)
        self.body = QVBoxLayout(self.card)
        self.body.setContentsMargins(26, 24, 26, 22)
        self.body.setSpacing(16)
        self._drag = None
        size = lambda value: round(value * self.scale)
        self.setStyleSheet(f"""
            CardDialog{{background:transparent;}}
            QFrame#noticeCard{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #262B31,stop:1 #1C2024);border:1px solid #55616D;border-radius:18px;}}
            QLabel{{background:transparent;border:0;color:#F2F4F3;font-size:{size(16)}px;}}
            QLabel#noticeTitle{{font-size:{size(21)}px;font-weight:700;}}
            QLabel#noticeLead{{font-size:{size(17)}px;font-weight:700;}}
            QLabel#noticeText{{color:#CBD3D9;}}
            QLabel#noticeCaption{{color:#B4BEC6;font-size:{size(15)}px;}}
            QCheckBox{{font-size:{size(17)}px;color:#F2F4F3;spacing:10px;}}
            QLineEdit,QPlainTextEdit,QComboBox,QSpinBox,QDateEdit{{background:#15181B;color:#F2F4F3;border:1px solid #66747F;border-radius:10px;padding:0 12px;min-height:{size(44)}px;font-size:{size(17)}px;}}
            QPlainTextEdit{{padding:8px 10px;}}
            QLineEdit:focus,QPlainTextEdit:focus,QComboBox:focus,QSpinBox:focus{{border:2px solid #80D5A1;}}
            QPushButton{{min-height:{size(48)}px;padding:0 20px;border-radius:12px;font-size:{size(17)}px;font-weight:700;color:#FFFFFF;
                border:1px solid #66737F;background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #3E464F,stop:1 #2A2F35);}}
            QPushButton:hover{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #4A5560,stop:1 #323941);}}
            QPushButton:focus{{border:2px solid #F2F4F3;}}
            QPushButton:checked{{color:#FFFFFF;border:2px solid #80D5A1;background:#2F6B4C;}}
            QCheckBox::indicator{{width:{size(24)}px;height:{size(24)}px;border:2px solid #66747F;border-radius:7px;background:#15181B;}}
            QCheckBox::indicator:checked{{border-color:#80D5A1;background:qradialgradient(cx:0.5,cy:0.5,radius:0.5,fx:0.5,fy:0.5,stop:0 #80D5A1,stop:0.55 #80D5A1,stop:0.6 #24392D,stop:1 #24392D);}}
            QPushButton[tone="main"]{{border-color:#4FB583;background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #369664,stop:1 #246A47);}}
            QPushButton[tone="main"]:hover{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #41A873,stop:1 #2C7B54);}}
            QPushButton[tone="danger"]{{border-color:#D98079;background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #A84B47,stop:1 #7D3330);}}
            QPushButton[tone="danger"]:hover{{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #BC5853,stop:1 #8E3C38);}}
            QPushButton[tone="main"]:focus,QPushButton[tone="danger"]:focus{{border:2px solid #FFFFFF;}}
            QPushButton:disabled{{color:#6A737B;background:#1C1F23;border:1px solid #2E343B;}}
        """)

    def heading(self, title, kind):
        mark, ink, back, edge = KINDS[kind]
        side = round(44 * self.scale)
        row = QHBoxLayout()
        row.setSpacing(14)
        badge = QLabel(mark)
        badge.setFixedSize(side, side)
        badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        badge.setStyleSheet(f"color:{ink};background:{back};border:1px solid {edge};border-radius:{side // 2}px;"
                            f"font-size:{round(22 * self.scale)}px;font-weight:700;")
        row.addWidget(badge)
        row.addWidget(self.text(title, "noticeTitle"), 1)
        self.body.addLayout(row)

    def form(self, cells, columns=2):
        """설명을 위에 둔 입력칸 묶음. cells: [(설명, 입력칸, 차지할 칸 수)]."""
        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(12)
        row = column = 0
        for caption, widget, span in cells:
            if column + span > columns:
                row, column = row + 1, 0
            if isinstance(widget, QSpinBox):
                widget.setButtonSymbols(QSpinBox.ButtonSymbols.NoButtons)  # 숫자를 직접 입력하는 칸
            box = QVBoxLayout()
            box.setSpacing(5)
            box.addWidget(self.text(caption, "noticeCaption"))
            box.addWidget(widget)
            grid.addLayout(box, row, column, 1, span)
            column += span
        for index in range(columns):
            grid.setColumnStretch(index, 1)
        self.body.addLayout(grid)
        return grid

    @staticmethod
    def text(value, name="noticeText"):
        widget = QLabel(str(value))
        widget.setTextFormat(Qt.TextFormat.PlainText)  # 고객 이름이 서식으로 해석되지 않게 한다.
        widget.setObjectName(name)
        widget.setWordWrap(True)
        return widget

    def showEvent(self, event):
        super().showEvent(event)
        self.adjustSize()
        parent = self.parentWidget()
        area = parent.window().frameGeometry() if parent is not None and parent.window().isVisible() else self.screen().availableGeometry()
        spot = area.center() - QPoint(self.width() // 2, self.height() // 2)
        limit = self.screen().availableGeometry()
        self.move(max(limit.left(), min(spot.x(), limit.right() - self.width())),
                  max(limit.top(), min(spot.y(), limit.bottom() - self.height())))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            self._drag = event.globalPosition().toPoint() - self.frameGeometry().topLeft()

    def mouseMoveEvent(self, event):
        if self._drag is not None and event.buttons() & Qt.MouseButton.LeftButton:
            self.move(event.globalPosition().toPoint() - self._drag)

    def mouseReleaseEvent(self, event):
        self._drag = None


class NoticeDialog(CardDialog):
    """choices: [(글자, 값, 모양)]. Esc·창 닫기는 escape 값을 돌려준다."""
    def __init__(self, parent, title, text, kind="info", choices=(("확인", Ok, "main"),), default=None, escape=None, detail=""):
        super().__init__(parent, title, 560 if len(choices) > 2 or len(str(text)) > 130 else 480)
        self.value = escape
        self._escape, self._buttons, self._default = escape, [], None
        self.heading(title, kind)
        lead, _, rest = str(text).strip().partition("\n")
        if len(lead) > 70 and not rest:
            lead, rest = "", lead
        if lead:
            self.body.addWidget(self.text(lead, "noticeLead"))
        if rest.strip():
            self.body.addWidget(self.text(rest.strip()))
        if detail:
            note = self.text(str(detail)[:600])
            note.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            self.body.addWidget(note)
        row = QHBoxLayout()
        row.setSpacing(10)
        row.addStretch(1)
        for label, value, tone in choices:
            button = QPushButton(label)
            button.setProperty("tone", tone)
            button.setAutoDefault(True)
            button.setMinimumWidth(round(128 * self.scale))
            button.clicked.connect(lambda _checked=False, chosen=value: self.choose(chosen))
            self._buttons.append(button)
            row.addWidget(button)
            if value == default or (default is None and self._default is None):
                self._default = button
        self.body.addSpacing(4)
        self.body.addLayout(row)
        self._default.setDefault(True)
        self._default.setFocus()

    def choose(self, value):
        self.value = value
        self.accept()

    def reject(self):
        self.value = self._escape
        super().reject()

    def buttons(self):
        return list(self._buttons)

    def defaultButton(self):
        return self._default


def name_buttons(box, go="", tone="main"):
    """QDialogButtonBox의 영어 버튼을 한국어로 바꾸고, 할 일 버튼을 오른쪽 끝에 크게 둔다."""
    box.setStyleSheet("QDialogButtonBox{button-layout:1;}")
    kind = type(box).StandardButton
    for standard, label, style in ((kind.Save, go or "저장", tone), (kind.Ok, go or "확인", tone),
                                   (kind.Cancel, "취소", ""), (kind.Close, "닫기", "")):
        button = box.button(standard)
        if button is not None:
            button.setText(label)
            button.setIcon(QIcon())
            button.setProperty("tone", style)
            button.setProperty("role", "primary" if style else None)  # 카드 창이 아닌 곳에서도 구분되게
            button.setMinimumWidth(120)
    return box


def choose(parent, title, text, choices, *, kind="warn", default=None, escape=None, detail=""):
    """세 가지 이상 고르는 창. 고른 값을 돌려주고, Esc는 escape."""
    dialog = NoticeDialog(parent, title, text, kind, choices, default, escape, detail)
    dialog.exec()
    dialog.deleteLater()
    return dialog.value


def ask_text(parent, title, prompt, go="저장", placeholder=""):
    """한 줄 입력. (글자, 확인 여부)를 돌려준다. 비어 있으면 확인 버튼이 눌리지 않는다."""
    dialog = NoticeDialog(parent, title, prompt, "info", (("취소", False, ""), (go, True, "main")), True, False)
    field = QLineEdit()
    field.setPlaceholderText(placeholder)
    field.setAccessibleName(prompt)
    accept = dialog.buttons()[1]
    accept.setEnabled(False)
    field.textChanged.connect(lambda text: accept.setEnabled(bool(text.strip())))
    dialog.body.insertWidget(dialog.body.count() - 2, field)
    field.setFocus()
    dialog.exec()
    dialog.deleteLater()
    return field.text(), bool(dialog.value)


def question(parent, title, text, buttons=Yes | No, default=None):
    if buttons != (Yes | No):
        return _original["question"](parent, title, text, buttons, default or QMessageBox.StandardButton.NoButton)
    go, back, kind = ACTIONS.get(title, ("예", "아니오", "ask"))
    default = default if default in (Yes, No) else No
    return choose(parent, title, text, ((back, No, ""), (go, Yes, "danger" if kind == "danger" else "main")),
                  kind=kind, default=default, escape=No)


def toast(parent, title, text):
    """메인 창 오른쪽 아래 알림. 새 화면을 끈 상태 등으로 띄울 수 없으면 False."""
    widget = parent
    while widget is not None:
        getter = getattr(widget, "modern_progress_toast", None)
        if callable(getter):
            view = getter()
            if view is None or not widget.isVisible():
                return False
            view.done(title, text, large_font())
            return True
        widget = widget.parentWidget()
    return False


def information(parent, title, text, *_args):
    finished = "완료" in title and not any(word in str(text) for word in UNFINISHED)
    if finished and title in TOAST_TITLES and toast(parent, title, text):
        return Ok
    return choose(parent, title, text, (("확인", Ok, "main"),), kind="done" if finished else "info", escape=Ok)


def warning(parent, title, text, *_args):
    return choose(parent, title, text, (("확인", Ok, "main"),), kind="warn", escape=Ok)


_original = {name: getattr(QMessageBox, name) for name in ("question", "information", "warning", "critical")}


def install():
    """프로그램 시작 때 한 번. 자동시험은 main()을 거치지 않으므로 Qt 기본 창을 그대로 쓴다."""
    for name, value in (("question", question), ("information", information), ("warning", warning), ("critical", warning)):
        setattr(QMessageBox, name, staticmethod(value))
