"""문자·메일 보내기 창의 표시 부품. 발송·결과 판정은 하지 않고 창이 가진 상태만 읽어 보여 준다."""
from datetime import datetime

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QApplication, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget, QSizePolicy

from .domain import SEOUL

# 상태: (글자색, 바탕색, 테두리색)
TONES = {"pending": ("#F2D38A", "#332B1C", "#8A6B33"), "ready": ("#A5C9FA", "#202D3D", "#4B6F9C"),
         "success": ("#9DDFB4", "#22362A", "#4E8263"), "failed": ("#F4A6A0", "#3A2729", "#915D60")}


def scale():
    return 1.12 if QApplication.instance().property("namufarmLargeFont") else 1.0


class DeliveryStatus(QLabel):
    """현재 상태 한 가지를 크게 보여 준다. 글자는 끌어서 복사할 수 있다."""
    changed = Signal()

    def __init__(self, initial, parent=None):
        super().__init__(parent)
        self.setObjectName("deliveryStatusLog")
        self.setAccessibleName("현재 전송 상태")
        self.setTextFormat(Qt.TextFormat.PlainText)
        self.setWordWrap(True)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Minimum)
        self._last_text = ""
        self.setText(initial)

    def text(self):
        return self._last_text

    def setText(self, text):
        text = str(text).strip()
        if not text or text == self._last_text:
            return
        if text.startswith(("문자 전송 성공 · 이전 주문", "현재 ")):
            state = "pending"
        elif text.startswith(("문자 전송 성공", "메일 전송 성공")):
            state = "success"
        elif text.startswith(("문자 전송 준비 실패", "메일 전송 준비 실패", "문자 전송 실패", "메일 전송 실패", "PC 연결 필요", "고객 이메일과")):
            state = "failed"
        elif text.startswith(("문자 전송 가능", "메일 전송 가능", "휴대폰 Wi-Fi 우선")) or text.endswith("다시 보내기 가능"):
            state = "ready"
        else:
            state = "pending"
        self.present(text, state)

    def present(self, text, state):
        """정해진 상태 색으로 문구를 보여 준다."""
        self._last_text = text
        self.setProperty("state", state)
        ink, back, edge = TONES[state]
        self.setStyleSheet(f"QLabel#deliveryStatusLog{{color:{ink};background:{back};border:1px solid {edge};border-radius:12px;"
                           f"padding:{round(11 * scale())}px 16px;font-size:{round(17 * scale())}px;font-weight:700;}}")
        super().setText(text)
        self.setToolTip(f"{datetime.now(SEOUL):%H:%M:%S} · {text}")
        self.changed.emit()


class DeliverySteps(QFrame):
    """작성 → 전송 → 전달 확인 (→ 입금확인). 확인되기 전에는 완료로 표시하지 않는다."""
    INK = {"done": ("#FFFFFF", "#276B49", "#5E9C78", "#BDE6CB"), "now": ("#15171A", "#F2D38A", "#F2D38A", "#F6E3B4"),
           "fail": ("#FFFFFF", "#9A4440", "#D98079", "#F6B5AF"), "todo": ("#98A3AC", "#22272C", "#4A545E", "#98A3AC")}

    def __init__(self, titles, parent=None):
        super().__init__(parent)
        self.setObjectName("deliverySteps")
        self.setStyleSheet("QFrame#deliverySteps{background:#1A1D21;border:1px solid #2C333B;border-radius:14px;}")
        row = QHBoxLayout(self)
        row.setContentsMargins(18, 10, 18, 10)
        row.setSpacing(10)
        self.marks, self.names, self.lines, self.states = [], [], [], None
        side = round(30 * scale())
        for index, title in enumerate(titles):
            if index:
                line = QFrame()
                line.setFixedHeight(2)
                line.setMinimumWidth(14)
                self.lines.append(line)
                row.addWidget(line, 1)
            mark = QLabel(str(index + 1))
            mark.setFixedSize(side, side)
            mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
            name = QLabel(title)
            self.marks.append(mark)
            self.names.append(name)
            row.addWidget(mark)
            row.addWidget(name)

    def show_states(self, states):
        if states == self.states:
            return
        self.states = states
        for index, state in enumerate(states):
            ink, back, edge, text = self.INK[state]
            mark = self.marks[index]
            mark.setText("✓" if state == "done" else "!" if state == "fail" else str(index + 1))
            mark.setStyleSheet(f"color:{ink};background:{back};border:1px solid {edge};border-radius:{mark.width() // 2}px;"
                               f"font-size:{round(15 * scale())}px;font-weight:700;")
            self.names[index].setStyleSheet(f"color:{text};background:transparent;border:0;font-size:{round(16 * scale())}px;"
                                            f"font-weight:{700 if state != 'todo' else 400};")
            if index:
                self.lines[index - 1].setStyleSheet(f"background:{'#5E9C78' if states[index - 1] == 'done' else '#3A424B'};border:0;")


def delivery_states(dialog, channel, payment=False):
    """창이 이미 판정한 값만으로 단계를 만든다."""
    state = dialog.status.property("state")
    saved = dialog.delivery_state or {}
    pending = saved.get("pendingDelivery")
    last = ["todo"] if payment else []
    if dialog.send_task is not None:
        return ["done", "now", "todo"] + last
    if pending:
        return ["done", "now", "todo"] + last  # 휴대폰에서 누르기 전이거나 결과 불명: 나갔다고 표시하지 않는다.
    if channel == "sms":
        if payment and dialog.payment_confirm_button.isEnabled():
            return ["done", "done", "done", "now"]
        if state == "success":
            return ["done", "done", "done"] + last
        if dialog.status_task is not None or dialog.status_timer.isActive() or "결과 확인" in dialog.status.text():
            return ["done", "done", "now"] + last
    elif dialog.success_confirmed:
        return ["done", "done", "done"]
    if state == "failed" and "준비 실패" not in dialog.status.text() and "전송 실패" in dialog.status.text():
        return ["done", "fail", "todo"] + last
    return ["now", "todo", "todo"] + last


INQUIRY_STEPS = {"sending": ("done", "now", "todo"), "unknown": ("done", "now", "todo"), "pending": ("done", "done", "now"),
                 "sent": ("done",) * 3, "success": ("done",) * 3, "failed": ("done", "fail", "todo")}
INQUIRY_TONES = {"sent": "success", "success": "success", "failed": "failed", "sending": "pending", "unknown": "pending", "pending": "pending"}


def person_card(name, fields):
    """받는 분 이름과 입력칸 묶음. fields: [(설명, 입력칸, 늘어나는 비율)]."""
    frame = QFrame()
    frame.setObjectName("emailAddressCard")
    row = QHBoxLayout(frame)
    row.setContentsMargins(18, 12, 18, 14)
    row.setSpacing(16)
    name.setStyleSheet(f"font-size:{round(18 * scale())}px;font-weight:700;color:#FFFFFF;background:transparent;border:0;")
    for caption, widget, stretch in (("받는 분", name, 3), *fields):
        column = QVBoxLayout()
        column.setSpacing(4)
        title = QLabel(caption)
        title.setStyleSheet(f"font-size:{round(14 * scale())}px;color:#B4BEC6;background:transparent;border:0;")
        column.addWidget(title)
        column.addWidget(widget)
        column.addStretch(1)
        box = QWidget()
        box.setStyleSheet("background:transparent;")
        box.setLayout(column)
        column.setContentsMargins(0, 0, 0, 0)
        row.addWidget(box, stretch)
    return frame
