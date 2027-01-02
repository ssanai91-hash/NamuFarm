"""V2 QML 시범 화면(업무현황·진행 알림). 표시 전용이며 저장·서버·발송 로직은 호출하지 않는다.

- 값은 기존 위젯 화면의 집계 결과를 그대로 받아 보여 준다.
- QML을 불러오지 못하면 None을 돌려주고, 호출 쪽은 기존 화면을 계속 쓴다.
"""
from pathlib import Path
from time import monotonic, time

from PySide6.QtCore import QObject, QUrl, Qt, Slot, QTimer, QEvent
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QWidget, QVBoxLayout

QML_DIR = Path(__file__).resolve().parent / "qml"

try:  # QtQuick 부품이 없는 배포본에서도 기존 화면은 그대로 동작해야 한다.
    from PySide6.QtQuickWidgets import QQuickWidget
except Exception:  # pragma: no cover - 환경에 따라 다름
    QQuickWidget = None


def qml_available():
    return QQuickWidget is not None and (QML_DIR / "Dashboard.qml").is_file()


def _load(widget, name, mode=None):
    widget.setResizeMode(mode or QQuickWidget.ResizeMode.SizeRootObjectToView)
    widget.setSource(QUrl.fromLocalFile(str(QML_DIR / name)))
    if widget.status() != QQuickWidget.Status.Ready or widget.rootObject() is None:
        errors = "; ".join(error.toString() for error in widget.errors())
        raise RuntimeError(errors or f"{name} 화면을 불러오지 못했습니다.")
    return widget.rootObject()


class DashboardBridge(QObject):
    """QML 버튼 → 기존 이동 함수. 이동만 하며 자료를 바꾸지 않는다."""
    def __init__(self, open_item, manual_quote, shipping, parent=None):
        super().__init__(parent)
        self._open_item, self._manual_quote, self._shipping = open_item, manual_quote, shipping

    @Slot(str)
    def activate(self, key):
        self._open_item(key)

    @Slot()
    def manualQuote(self):
        self._manual_quote()

    @Slot()
    def shipping(self):
        self._shipping()


CARD_STYLE = {
    "requests": ("신규 견적", "#81B6FF", "견", "견적요청 열기"),
    "quotes": ("입금 대기", "#F3C377", "입", "확정견적 열기"),
    "shipping": ("배송 대기", "#F49797", "배", "판매관리 열기"),
    "inquiries": ("고객 문의", "#89C79B", "문", "고객문의 열기"),
}
AMOUNT_STYLE = {
    "today": ("오늘 입금액", "입금확인 기준 · 오늘"),
    "month": ("이번 달 판매액", "입금확인 기준 · 이번 달 1일부터"),
}


def split_value(text):
    """'3 건' → ('3','건'), '12,000원' → ('12,000','원'), '—' → ('—','')."""
    text = str(text or "—").strip()
    if text.endswith(" 건"):
        return text[:-2], "건"
    if text.endswith("원") and text[:-1].replace(",", "").lstrip("-").isdigit():
        return text[:-1], "원"
    return text, ""


class ModernDashboard(QWidget):
    def __init__(self, open_item, manual_quote, shipping, parent=None):
        super().__init__(parent)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = QQuickWidget(self)
        self.view.setClearColor(QColor("#15171A"))
        self.bridge = DashboardBridge(open_item, manual_quote, shipping, self)
        self.view.rootContext().setContextProperty("namufarm", self.bridge)
        self.root = _load(self.view, "Dashboard.qml")
        layout.addWidget(self.view)

    def update_values(self, values, *, date_text, status_text, alert, busy, manual_enabled, shipping_enabled, large):
        cards = []
        for key, (title, accent, glyph, hint) in CARD_STYLE.items():
            number, unit = split_value(values.get(key))
            cards.append({"key": key, "title": title, "number": number, "unit": unit,
                          "accent": accent, "glyph": glyph, "hint": hint})
        amounts = []
        for key, (title, caption) in AMOUNT_STYLE.items():
            number, unit = split_value(values.get(key))
            amounts.append({"key": key, "title": title, "number": number, "unit": unit, "caption": caption})
        for name, value in (("cards", cards), ("amounts", amounts), ("dateText", date_text),
                            ("statusText", status_text), ("statusAlert", bool(alert)), ("statusBusy", bool(busy)),
                            ("manualEnabled", bool(manual_enabled)), ("shippingEnabled", bool(shipping_enabled)),
                            ("large", bool(large))):
            self.root.setProperty(name, value)


class ProgressToast(QQuickWidget if QQuickWidget is not None else QWidget):
    """창 오른쪽 아래에 떠 있는 진행 알림. 작업을 막지 않고, 닫아도 작업을 취소하지 않는다."""
    MARGIN_RIGHT, MARGIN_BOTTOM = 20, 52

    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop)
        self.setClearColor(Qt.GlobalColor.transparent)
        self.rootContext().setContextProperty("toastHost", self)
        self.root = _load(self, "ProgressToast.qml", QQuickWidget.ResizeMode.SizeViewToRootObject)
        self.root.heightChanged.connect(self.place)
        self._steps, self._started = [], monotonic()
        host.installEventFilter(self)
        self.hide()

    def eventFilter(self, watched, event):
        if watched is self.host and event.type() == QEvent.Type.Resize and self.isVisible():
            self.place()
        return False

    def place(self):
        width = int(self.root.width())
        height = int(self.root.height() or 120)
        self.resize(width, height)
        self.move(self.host.width() - width - self.MARGIN_RIGHT, self.host.height() - height - self.MARGIN_BOTTOM)
        self.raise_()

    def start(self, title, large=False):
        self._steps, self._started = [], monotonic()
        for name, value in (("title", str(title or "처리 중")), ("steps", []), ("message", ""),
                            ("startedAt", time() * 1000), ("large", bool(large)), ("phase", "working")):
            self.root.setProperty(name, value)
        self.show()
        QTimer.singleShot(0, self.place)

    @Slot(str)
    def step(self, text):
        text = str(text or "").strip()
        if not text or self.root.property("phase") != "working":
            return
        base = text.split(" · ")[0]
        if self._steps and self._steps[-1].split(" · ")[0] == base:
            self._steps[-1] = text  # 같은 단계의 건수 갱신은 한 줄로 유지
        elif not self._steps or self._steps[-1] != text:
            self._steps.append(text)
        self.root.setProperty("steps", list(self._steps))
        QTimer.singleShot(0, self.place)

    def finish(self, ok, message):
        self.root.setProperty("finishedSeconds", round(monotonic() - self._started, 1))
        self.root.setProperty("message", str(message or ""))
        self.root.setProperty("phase", "success" if ok else "error")
        QTimer.singleShot(0, self.place)

    @Slot()
    def dismiss(self):
        self.root.setProperty("phase", "hidden")
        self.hide()
