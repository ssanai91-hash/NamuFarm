"""V2 QML 시범 화면(업무현황·견적요청·진행 알림). 표시 전용이며 저장·서버·발송 로직은 호출하지 않는다.

- 값은 기존 위젯 화면의 집계 결과를 그대로 받아 보여 준다.
- QML을 불러오지 못하면 None을 돌려주고, 호출 쪽은 기존 화면을 계속 쓴다.
"""
from pathlib import Path
from time import monotonic, time

from PySide6.QtCore import QObject, QUrl, Qt, Slot, QTimer, QEvent
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout

QML_DIR = Path(__file__).resolve().parent / "qml"

try:  # QtQuick 부품이 없는 배포본에서도 기존 화면은 그대로 동작해야 한다.
    from PySide6 import QtQml, QtQuick  # noqa: F401 - 배포본에 Qt Quick 부품이 포함되도록 명시
    from PySide6.QtQuickWidgets import QQuickWidget
except Exception:  # pragma: no cover - 환경에 따라 다름
    QQuickWidget = None


def qml_available():
    return QQuickWidget is not None and all((QML_DIR / name).is_file() for name in ("Dashboard.qml", "Requests.qml", "Workbench.qml", "ListPage.qml",
                                                                            "Order.qml", "Shipping.qml", "Stock.qml", "Report.qml", "Settings.qml"))


def use_software_rendering():
    """그래픽 드라이버 오류가 있던 PC용. 첫 QML 화면을 만들기 전에만 효과가 있다."""
    QtQuick.QQuickWindow.setGraphicsApi(QtQuick.QSGRendererInterface.GraphicsApi.Software)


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
        QTimer.singleShot(0, lambda: self._open_item(key))

    @Slot()
    def manualQuote(self):
        # 작성 창(모달)은 QML 클릭 처리가 끝난 뒤에 연다.
        QTimer.singleShot(0, self._manual_quote)

    @Slot()
    def shipping(self):
        QTimer.singleShot(0, self._shipping)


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


REPLY_CHANNELS = {"sms": "문자", "email": "메일", "both": "문자 · 메일"}


def request_list_row(row, drafting, phone_text, date_text):
    """목록 한 줄의 표시 글자만 만든다. 원본 row는 바꾸지 않는다."""
    person = row["personal"]
    items = person.get("items", [])
    name = person.get("customerName") or "이름 없음"
    quantity = sum(item.get("quantity") or 0 for item in items)
    return {"id": row["requestId"], "name": name, "initial": name[:1],
            "receipt": row.get("receiptNumber") or "접수번호 없음", "time": date_text(row.get("createdAt")),
            "phone": phone_text(person.get("customerPhone")) or "연락처 없음", "region": person.get("region") or "지역 미입력",
            "items": ", ".join(f"{item.get('species') or '—'} {item.get('quantity') or 0:,}주" for item in items) or "—",
            "total": f"{len(items):,}종 · 합계 {quantity:,}주",
            "formal": bool(person.get("formalQuoteRequested")), "draft": bool(drafting)}


def request_detail_data(row, drafting, phone_text, date_text):
    summary = request_list_row(row, drafting, phone_text, date_text)
    person = row["personal"]
    items = person.get("items", [])
    channel = person.get("replyChannel")
    return {"name": summary["name"], "initial": summary["initial"], "draft": summary["draft"],
            "phone": phone_text(person.get("customerPhone")), "reference": summary["receipt"] + "  ·  " + summary["time"],
            "info": [["지역", person.get("region") or "—", False],
                     ["받는 방법", REPLY_CHANNELS.get(channel, channel or "—"), False],
                     ["이메일", person.get("customerEmail") or "—", False],
                     ["공식견적서", "PDF 견적서 요청" if summary["formal"] else "요청 없음", summary["formal"]]],
            "kinds": f"{len(items):,}종",
            "items": [{"species": item.get("species") or "—", "spec": item.get("specification") or "규격 미입력",
                       "quantity": f"{item.get('quantity') or 0:,}주"} for item in items],
            "total": f"{sum(item.get('quantity') or 0 for item in items):,}주", "message": person.get("message") or ""}


class RequestsBridge(QObject):
    """QML → 기존 목록 선택·버튼. 항상 요청 ID로 찾아 다른 줄이 처리되지 않게 한다."""
    def __init__(self, select, open_request, delete, parent=None):
        super().__init__(parent)
        self._select, self._open, self._delete = select, open_request, delete
        self.phone = ""

    def _run(self, identifier, action):
        # 그 사이 목록이 갱신되어 요청이 사라졌으면 아무것도 하지 않는다.
        if identifier and self._select(identifier):
            action()

    @Slot(str)
    def select(self, identifier):
        QTimer.singleShot(0, lambda: self._select(identifier))

    @Slot(str)
    def open(self, identifier):
        QTimer.singleShot(0, lambda: self._run(identifier, self._open))

    @Slot(str)
    def remove(self, identifier):
        QTimer.singleShot(0, lambda: self._run(identifier, self._delete))

    @Slot()
    def copyPhone(self):
        QApplication.clipboard().setText(self.phone)


class ModernRequests(QWidget):
    def __init__(self, select, open_request, delete, parent=None):
        super().__init__(parent)
        self.hide()  # 준비에 실패하면 숨은 채로 남아 기존 화면을 가리지 않는다.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = QQuickWidget(self)
        self.view.setClearColor(QColor("#15171A"))
        self.view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.bridge = RequestsBridge(select, open_request, delete, self)
        self.view.rootContext().setContextProperty("namufarm", self.bridge)
        self.root = _load(self.view, "Requests.qml")
        self._shown = {}
        layout.addWidget(self.view)
        self.setFocusProxy(self.view)

    def update_values(self, **values):
        """바뀐 값만 넘겨 보던 위치·글자 선택이 갱신마다 초기화되지 않게 한다."""
        self.bridge.phone = (values.get("detail") or {}).get("phone", "")
        for name, value in values.items():
            if name not in self._shown or self._shown[name] != value:
                self._shown[name] = value
                self.root.setProperty(name, value)

    def detail_inset(self):
        return int(self.root.property("detailWidth") or 0) + 12


class ProgressToast(QQuickWidget if QQuickWidget is not None else QWidget):
    """창 오른쪽 아래에 떠 있는 진행 알림. 표시만 하며 작업을 취소하지 않는다."""
    MARGIN_RIGHT, MARGIN_BOTTOM = 20, 52

    def __init__(self, host):
        super().__init__(host)
        self.host = host
        self.setAttribute(Qt.WidgetAttribute.WA_AlwaysStackOnTop)
        self.setClearColor(Qt.GlobalColor.transparent)
        self.rootContext().setContextProperty("toastHost", self)
        self.root = _load(self, "ProgressToast.qml", QQuickWidget.ResizeMode.SizeViewToRootObject)
        # QML이 그려지는 도중 크기를 바꾸면 그리기가 중첩되므로(QQuickRenderControl 오류) 한 박자 뒤에 옮긴다.
        self._place_timer = QTimer(self)
        self._place_timer.setSingleShot(True)
        self._place_timer.timeout.connect(self.place)
        self.root.heightChanged.connect(lambda: self._place_timer.start(0))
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
        # 견적요청 화면에서는 오른쪽 아래 '견적 작성하기' 버튼을 가리지 않게 목록 쪽으로 옮긴다.
        inset = self.host.progress_toast_inset() if hasattr(self.host, "progress_toast_inset") else 0
        self.move(self.host.width() - width - self.MARGIN_RIGHT - inset, self.host.height() - height - self.MARGIN_BOTTOM)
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

    def done(self, title, message, large=False):
        """끝난 작업의 결과만 잠깐 보여 준다."""
        self.start(title, large)
        self.finish(True, message)

    @Slot()
    def dismiss(self):
        self.root.setProperty("phase", "hidden")
        self.hide()
