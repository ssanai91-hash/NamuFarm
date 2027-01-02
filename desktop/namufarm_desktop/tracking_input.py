"""Small numeric waybill keypad; saving remains the sales dialog's responsibility."""
from PySide6.QtCore import Qt, QRegularExpression
from PySide6.QtGui import QRegularExpressionValidator
from PySide6.QtWidgets import QHBoxLayout, QGridLayout, QLineEdit, QPushButton

from .commerce import normalize_tracking
from .notice import CardDialog
from .errors import UserError


class TrackingNumberDialog(CardDialog):
    def __init__(self, value="", parent=None):
        super().__init__(parent, "송장번호 입력", 420)
        self.setObjectName("trackingInputDialog")
        self.setWindowModality(Qt.WindowModality.WindowModal)
        size = lambda value: round(value * self.scale)
        self.setStyleSheet(self.styleSheet() + f"""
            QLineEdit{{font-size:{size(26)}px;font-weight:700;min-height:{size(52)}px;}}
            QPushButton[keypad="true"]{{font-size:{size(24)}px;min-height:{size(54)}px;padding:0;}}""")
        self.number = value
        layout = self.body
        layout.setSpacing(12)
        layout.addWidget(self.text("로젠 송장번호 입력", "noticeTitle"))
        self.entry = QLineEdit(value)
        self.entry.setAccessibleName("송장번호 숫자와 하이픈 입력")
        self.entry.setPlaceholderText("123-4567-8901")
        self.entry.setMaxLength(20)
        self.entry.setValidator(QRegularExpressionValidator(QRegularExpression("[0-9-]{0,20}"), self.entry))
        layout.addWidget(self.entry)
        self.hint = self.text("하이픈을 제외한 숫자 11자리를 입력하세요.")
        layout.addWidget(self.hint)
        keys = QGridLayout()
        keys.setSpacing(8)
        for index, text in enumerate(("1", "2", "3", "4", "5", "6", "7", "8", "9", "-", "0", "⌫")):
            key = QPushButton(text)
            key.setProperty("keypad", True)
            key.setAutoDefault(False)
            key.setFocusPolicy(Qt.FocusPolicy.NoFocus)
            if text == "⌫":
                key.setAccessibleName("한 글자 지우기")
                key.clicked.connect(self.entry.backspace)
            else:
                key.clicked.connect(lambda _checked=False, value=text: self.entry.insert(value))
            keys.addWidget(key, index // 3, index % 3)
        layout.addLayout(keys)
        actions = QHBoxLayout()
        for text, callback in (("전체 지우기", self.entry.clear), ("취소", self.reject), ("입력", self.accept)):
            key = QPushButton(text)
            key.setAutoDefault(False)
            key.clicked.connect(callback)
            if text == "입력":
                key.setProperty("tone", "main")
                key.setDefault(True)
            actions.addWidget(key)
        layout.addLayout(actions)
        self.entry.setFocus()
        self.entry.setCursorPosition(len(value))

    def accept(self):
        try:
            raw = self.entry.text().strip()
            self.number = normalize_tracking(raw) if raw else ""
        except UserError as error:
            self.hint.setText(str(error))
            self.entry.setFocus()
            return
        super().accept()
