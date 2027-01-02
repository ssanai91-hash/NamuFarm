"""FHD seller workspace, built on the existing verified sync controller."""
import copy
import json
import sys
import tempfile
from time import monotonic
from datetime import datetime
from importlib.resources import files as package_files
from pathlib import Path
from html import escape as html_escape

from PySide6.QtCore import QSettings, Qt, QUrl, QSaveFile, QIODevice, QTimer, Signal, Slot, QRectF, QSize, QPoint, QEvent, QItemSelectionModel
from PySide6.QtGui import (QColor, QDesktopServices, QFont, QFontMetricsF, QImage, QIntValidator,
    QKeySequence, QPainter, QPdfWriter, QPen, QPixmap, QShortcut, QTextDocument, QTextOption, QPageSize)
from PySide6.QtPrintSupport import QPrinter, QPrintDialog
from PySide6.QtWidgets import (QApplication, QBoxLayout, QButtonGroup, QCheckBox, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFormLayout,
    QFrame, QGridLayout, QGroupBox, QHBoxLayout, QHeaderView, QLabel, QLineEdit, QListWidget,
    QMessageBox, QMenu, QPlainTextEdit, QProgressBar, QPushButton, QRadioButton, QScrollArea, QSplitter, QStackedWidget,
    QSizePolicy, QStyle, QSystemTrayIcon, QTableWidget, QTableWidgetItem, QTextBrowser, QVBoxLayout, QWidget, QSpinBox)

from . import __version__
from .ui_theme import (align_table, fit_fhd_workspace, scroll_dialog, scroll_page, workspace_style,
                       CustomerDelegate, StatusDelegate, customer_reference, CompactDateDelegate,
                       NavigationButton, CellWidgetDelegate, QuoteRemarksDelegate, RequestQuoteDelegate, SequenceDelegate, TOKENS, CATEGORY, SALES_STAGES, StageCards, status_badge, size_table_to_rows, collapsible, quote_workbench_style,
                       work_window_header, set_button_tier)
from .ui_icons import set_button_icon, ui_icon
from .app import MainWindow, Task, table, fill_table, money, timestamp
from .commerce import (SELLER_FREIGHT, freight_terms, official_freight_note, seller_pays_freight,
                       ISSUER, new_draft, new_manual_draft, draft_amounts, validate_draft, quote_html, quote_document_html, shipping_html,
                       shipping_problem, parse_tracking_csv, tracking_number, payment_account_text, payment_notice, quote_delivery_fingerprint,
                       payment_confirmation_message, seller_note_draft, customer_note, tracking_fields, shipping_prepared,
                       shipping_ready, TRACKING_PREFIX, sale_number, normalize_sms_recipient, item_specification, validate_working_draft)
from .domain import SEOUL, profit, require
from .errors import UserError
from . import notice
from .delivery_recovery import DeliveryRecoveryTools
from .delivery_view import DeliveryStatus, DeliverySteps, delivery_states, person_card
from .lan_delivery_ui import choose_phone_route
from .lan_monitor import PhoneMonitor
from .shipping_excel import shipping_xls, parse_tracking_xls, export_orders, UPLOAD_SHEET
from .nursery_ui import NurseryPage, DigitalClock
from .inquiry_ui import InquiryPage
from .completed_sales import CompletedPage
from .nursery import NurseryStore
from .quote_species import SpeciesNameEditor, QuoteSpeciesPicker
from .list_filters import ListPeriodFilter, first_date, record_date
from .presentation import (DetailPanel, RequestDetailPanel, completed_day, is_completed, phone_text, date_text, order_stage,
                           time_value)

STYLE = workspace_style()


def label(text, name="", wrap=False):
    widget = QLabel(text)
    widget.setTextFormat(Qt.TextFormat.PlainText)
    widget.setObjectName(name)
    widget.setWordWrap(wrap)
    if name in ("quoteStatusBadge", "customerStatusBadge"):
        badge = status_badge(text)
        widget.setText(badge["text"])
        widget.setStyleSheet(badge["style"])
    return widget


def button(text, callback=None, primary=False):
    widget = QPushButton(text)
    if primary:
        widget.setObjectName("primary")
    if callback:
        widget.clicked.connect(callback)
    return widget


def card(title):
    frame = QFrame()
    frame.setObjectName("card")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(16, 12, 16, 12)
    layout.setSpacing(12)
    layout.addWidget(label(title, "sectionTitle"))
    return frame, layout


FREIGHT_DEFAULT, FREIGHT_STEP = 5000, 1000  # 선불 택배비 기본값과 − / + 단위


def quote_freight_text(draft):
    if seller_pays_freight(draft):
        return "택배비 " + SELLER_FREIGHT
    return f"선불 택배비 {draft['shippingFee']:,}원" if draft["isPrepaid"] else "택배비 후불 · 별도"


def quote_amount_detail(draft):
    """The same item/freight breakdown beside totals and before delivery."""
    items = sum(item["quantity"] * item["unitPrice"] for item in draft["items"])
    freight = quote_freight_text(draft)
    parts = [f"묘목 {items:,}원", freight]
    if draft.get("taxAmount"):
        parts.append(f"세액 {draft['taxAmount']:,}원")
    return " · ".join(parts)


def fit_delivery_message(dialog):
    if not hasattr(dialog, "status") or getattr(dialog, "_delivery_fitting", False):
        return
    large = bool(QApplication.instance().property("namufarmLargeFont"))
    dialog.message.setMinimumHeight(100)
    layout = dialog.layout()
    low = dialog.height() < 700
    layout.setSpacing(6 if low else 10)
    layout.setContentsMargins(16, 10, 16, 10) if low else layout.setContentsMargins(20, 16, 20, 16)
    if not dialog.isVisible():
        return
    dialog._delivery_fitting = True
    try:
        layout.activate()
        body = dialog.message
        width = max(1, body.viewport().width() - 12)
        height = max(1, body.viewport().height() - 12)
        # Fit ordinary quotes while keeping long messages fully editable and accessible.
        minimum, preferred = (16, 19) if large else (14, 17)
        size = preferred
        document = QTextDocument()
        document.setDocumentMargin(0)
        document.setPlainText(body.toPlainText())
        option = document.defaultTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        document.setDefaultTextOption(option)
        while True:
            document.setDefaultFont(_quote_font(size))
            document.setTextWidth(width)
            if document.size().height() <= height or size <= minimum:
                break
            size -= 1
        if body.property("deliveryFontSize") != size:
            body.setProperty("deliveryFontSize", size)
            body.setStyleSheet(f"QPlainTextEdit{{padding:6px;font-size:{size}px;}}")
    finally:
        dialog._delivery_fitting = False


def setup_delivery_reading(dialog, layout):
    """Give the body all remaining space, with one line for the current status."""
    dialog.setMinimumSize(620, 560)
    dialog.message.setLineWrapMode(QPlainTextEdit.LineWrapMode.WidgetWidth)
    dialog.message.setStyleSheet("QPlainTextEdit{padding:10px;border-radius:12px;font-size:@size@px;}".replace(
        "@size@", "19" if QApplication.instance().property("namufarmLargeFont") else "17"))
    dialog.message.document().setDocumentMargin(0)
    dialog.message.textChanged.connect(lambda: fit_delivery_message(dialog))
    for widget in dialog.findChildren(QPushButton):
        widget.setAutoDefault(False)  # 번호·제목 칸에서 Enter를 눌러도 버튼이 눌리지 않게 한다.
    channel = "email" if isinstance(dialog, QuoteEmailDialog) else "sms"
    def show_steps():
        dialog.steps.show_states(delivery_states(dialog, channel, getattr(dialog, "payment_notice", False)))
    # 상태 문구 다음에 버튼·작업 값이 바뀌는 경우가 있어 한 박자 뒤에 읽는다.
    timer = QTimer(dialog)
    timer.setSingleShot(True)
    timer.timeout.connect(show_steps)
    dialog.status.changed.connect(lambda: timer.start(0))
    show_steps()
    fit_delivery_message(dialog)
    QTimer.singleShot(0, lambda: fit_delivery_message(dialog))



def polish_table(widget):
    large = bool(QApplication.instance().property("namufarmLargeFont"))
    compact = bool(QApplication.instance().property("namufarmCompactLayout"))
    row_height = 64 if large else 60
    widget.verticalHeader().setMinimumSectionSize(row_height)
    widget.verticalHeader().setDefaultSectionSize(row_height)
    widget.setShowGrid(False)
    widget.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
    widget.horizontalHeader().setDefaultAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    widget.horizontalHeader().setFixedHeight(48 if large else 44)
    if widget.property("visibleItemRows"):
        size_table_to_rows(widget, int(widget.property("visibleItemRows")))


def fit_quote_density(dialog):
    """Apply typography to logical window size, without scaling a rendered bitmap."""
    compact = dialog.width() < 1440 or dialog.height() < 850
    if dialog.property("compactLayout") == compact:
        return
    dialog.setProperty("compactLayout", compact)
    # Re-evaluate ancestor property selectors, including the sales dialog overrides.
    dialog.setStyleSheet(dialog.styleSheet())


class ProcessingDialog(notice.CardDialog):
    """Non-blocking task feedback; closing it must not imply cancellation."""
    def __init__(self, parent, title, text):
        super().__init__(parent, title, 480)
        self.setWindowModality(Qt.WindowModality.WindowModal)
        layout = self.body
        layout.addWidget(self.text(title, "noticeTitle"))
        self.status = self.text(text, "noticeLead")
        self.status.setMinimumHeight(round(50 * self.scale))  # 진행 문구가 바뀌어도 창이 들썩이지 않게 한다.
        layout.addWidget(self.status)
        progress = QProgressBar()
        progress.setRange(0, 0)
        progress.setTextVisible(False)
        progress.setFixedHeight(8)
        progress.setStyleSheet("QProgressBar{border:0;border-radius:4px;background:#2A3037;min-height:8px;max-height:8px;}"
                               "QProgressBar::chunk{background:#5FC493;border-radius:4px;}")
        layout.addWidget(progress)
        self.elapsed = self.text("처리 중 · 잠시 기다려주세요.\n결과 확인 전 다시 누르지 마세요.")
        layout.addWidget(self.elapsed)
        self.started = monotonic()
        self.timer = QTimer(self)
        self.timer.timeout.connect(self.update_elapsed)
        self.timer.start(1000)

    def update_elapsed(self):
        seconds = int(monotonic() - self.started)
        self.elapsed.setText(f"처리 중 · {seconds}초 경과\n결과 확인 전 다시 누르지 마세요.")

    def finish(self):
        self.timer.stop()
        QDialog.done(self, QDialog.DialogCode.Accepted)
        self.deleteLater()

    def reject(self):
        pass

    def closeEvent(self, event):
        event.ignore()


class GroupedPriceValidator(QIntValidator):
    """Validate the same integer range while accepting display separators."""
    def validate(self, text, position):
        raw = text.replace(",", "")
        state, _text, _position = super().validate(raw, min(position, len(raw)))
        return state, text, position


class UnitPriceEditor(QWidget):
    """Manual unit-price input with 500-won step buttons.

    Keeping the price in a dedicated editor also gives a future Excel price
    lookup one stable place to inject an automatically resolved unit price.
    """
    changed = Signal()
    STEP = 500
    MAX_PRICE = 2147483647

    def __init__(self, value=2000, parent=None, *, compact=False, caption="판매 단가", grouped=False, step=STEP):
        super().__init__(parent)
        self.grouped, self.step = grouped, step
        self.setObjectName("unitPriceEditor")
        large = bool(QApplication.instance().property("namufarmLargeFont"))
        control_height = 40 if compact else 44
        control_width = 40 if compact else 44
        row = QHBoxLayout(self)
        row.setContentsMargins(2 if compact else 3, 0, 2 if compact else 3, 0)
        row.setSpacing(6 if compact else 4)

        self.minus = QPushButton("-")
        self.minus.setToolTip(caption + f" {self.step:,}원 내리기")
        self.minus.setFixedSize(control_width, control_height)
        self.minus.setAccessibleName(caption + f" {self.step:,}원 내리기")
        self.minus.clicked.connect(lambda: self.adjust(-self.step))
        row.addWidget(self.minus)

        price = max(0, int(value or 0))
        self.input = QLineEdit(f"{price:,}" if grouped else str(price))
        validator = GroupedPriceValidator if grouped else QIntValidator
        self.input.setValidator(validator(0, self.MAX_PRICE, self.input))
        self.input.setAlignment(Qt.AlignmentFlag.AlignRight)
        self.input.setPlaceholderText(caption)
        self.input.setAccessibleName(caption + " (원)")
        if compact:
            self.input.setFixedHeight(control_height)
            input_width = 100
            if grouped:
                font = QFont("Consolas")
                font.setPixelSize(18 if large else 16)
                self.input.setFont(font)
                self.input.setStyleSheet("font-family:Consolas;font-size:%spx;" % (18 if large else 16))
                input_width = max(input_width, int(QFontMetricsF(font).horizontalAdvance(f"{self.MAX_PRICE:,}")) + 16)
            self.input.setFixedWidth(input_width)
        self.input.textChanged.connect(self.price_changed)
        row.addWidget(self.input, 1)

        self.plus = QPushButton("+")
        self.plus.setToolTip(caption + f" {self.step:,}원 올리기")
        self.plus.setFixedSize(control_width, control_height)
        self.plus.setAccessibleName(caption + f" {self.step:,}원 올리기")
        self.plus.clicked.connect(lambda: self.adjust(self.step))
        row.addWidget(self.plus)

    def text(self):
        text = self.input.text().strip()
        return text.replace(",", "") if self.grouped else text

    def price_changed(self, _text):
        raw = self.text()
        if self.grouped and raw.isascii() and raw.isdigit():
            # Preserve the edit position by counting digits to the right of it.
            tail = self.input.text()[self.input.cursorPosition():].replace(",", "")
            formatted = f"{int(raw):,}"
            if self.input.text() != formatted:
                blocked = self.input.blockSignals(True)
                self.input.setText(formatted)
                cursor, remaining = len(formatted), len(tail)
                while cursor > 0 and remaining:
                    cursor -= 1
                    if formatted[cursor].isdigit():
                        remaining -= 1
                self.input.setCursorPosition(cursor)
                self.input.blockSignals(blocked)
        self.changed.emit()

    def set_value(self, value):
        value = max(0, min(self.MAX_PRICE, int(value)))
        self.input.setText(f"{value:,}" if self.grouped else str(value))

    def adjust(self, delta):
        raw = self.text()
        current = int(raw) if raw.isascii() and raw.isdigit() else 0
        self.set_value(max(0, min(self.MAX_PRICE, current + delta)))

def center_table_columns(widget, columns=None):
    # Kept as a compatibility hook; presentation is now based on column meaning.
    align_table(widget)


def _quote_font(pixel_size, bold=False):
    font = QFont("Malgun Gothic")
    font.setPixelSize(pixel_size)
    font.setBold(bold)
    return font


def _paint_text(painter, rect, text, pixel_size=13, bold=False,
                align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                color=QColor("#111111"), wrap=False):
    painter.setPen(color)
    painter.setFont(_quote_font(pixel_size, bold))
    flags = align
    if wrap:
        flags |= Qt.TextFlag.TextWordWrap
    painter.drawText(QRectF(*rect), int(flags), str(text))


def _quote_wrapped_lines(text, width, size):
    """Preserve every character while measuring the same font used for printing."""
    metrics = QFontMetricsF(_quote_font(size))
    result, current = [], ""
    for character in str(text).replace("\t", " "):
        if character == "\n":
            result.append(current)
            current = ""
        elif current and metrics.horizontalAdvance(current + character) > width:
            result.append(current)
            current = character
        else:
            current += character
    result.append(current)
    return result


# Equal name/specification columns; keep the remaining widths and 884-pixel total.
OFFICIAL_QUOTE_COLUMN_WIDTHS = (207.5, 207.5, 64, 78, 151, 52, 124)


def official_quote_page_plan(draft):
    """Paginate item rows and long notes instead of dropping rows or clipping text."""
    validate_draft(draft)
    rows = [(item["species"], item.get("specification", ""), int(item["quantity"]),
             int(item["unitPrice"]), int(item["quantity"]) * int(item["unitPrice"]), "", item.get("remarks", ""))
            for item in draft["items"]]
    if draft.get("isPrepaid") and int(draft.get("shippingFee", 0)) > 0:
        fee = int(draft["shippingFee"])
        rows.append(("운반비", "선불", 1, fee, fee, "", "택배비"))
    pages, current, used = [], [], 0
    for values in rows:
        height = max(32, *[int(len(_quote_wrapped_lines(
                                  values[column], OFFICIAL_QUOTE_COLUMN_WIDTHS[column] - 8, size)) *
                                  QFontMetricsF(_quote_font(size)).height() + 8)
                          for column, size in ((0, 15), (1, 12), (6, 12))])
        require(height <= 743, "한 품목의 이름·규격·비고가 너무 깁니다. 내용을 줄여주세요.")
        if current and used + height > 743:
            pages.append({"rows": current})
            current, used = [], 0
        current.append((values, height))
        used += height
    pages.append({"rows": current})
    note_lines = _quote_wrapped_lines("요청사항 : " + (draft.get("note", "").strip() or "없음"), 664, 12)
    footer_count = max(1, int(56 / QFontMetricsF(_quote_font(12)).height()))
    first_note = "\n".join(note_lines[:footer_count])
    for page in pages:
        page.update(note=first_note, continuation="")
    remaining = note_lines[footer_count:]
    body_count = max(1, int(690 / QFontMetricsF(_quote_font(15)).height()))
    for offset in range(0, len(remaining), body_count):
        pages.append({"rows": [], "note": "요청사항은 위 본문을 확인해주세요.",
                      "continuation": "\n".join(remaining[offset:offset + body_count])})
    for index, page in enumerate(pages):
        page.update(number=index + 1, count=len(pages), noteContinues=bool(remaining))
    return pages


def render_official_quote_images(draft):
    return [render_official_quote_image(draft, _page=page) for page in official_quote_page_plan(draft)]


def render_official_quote_image(draft, *, _page=None):
    """Render at 3x resolution while preserving the supplied 955x1342 form geometry."""
    validate_draft(draft)
    if _page is None:
        pages = official_quote_page_plan(draft)
        require(len(pages) == 1, "여러 페이지 견적은 공식견적서 생성 기능을 사용해주세요.")
        _page = pages[0]
    width, height = 955, 1342
    render_scale = 3
    image = QImage(width * render_scale, height * render_scale, QImage.Format.Format_ARGB32)
    image.fill(QColor("white"))

    painter = QPainter(image)
    # Draw text and rules directly at print resolution; keep all layout coordinates unchanged.
    painter.scale(render_scale, render_scale)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    black = QColor("#222222")
    thin = QPen(black, 1)
    thick = QPen(black, 2)

    def line(x1, y1, x2, y2, pen=thin):
        painter.setPen(pen)
        painter.drawLine(int(x1), int(y1), int(x2), int(y2))

    def box(x1, y1, x2, y2, pen=thin):
        painter.setPen(pen)
        painter.drawRect(int(x1), int(y1), int(x2 - x1), int(y2 - y1))

    def fitted_text(rect, text, size=16, bold=False,
                    align=Qt.AlignmentFlag.AlignCenter, color=black, minimum=9, wrap=False):
        x, y, w, h = rect
        text = str(text)
        font = _quote_font(size, bold)
        while not wrap and font.pixelSize() > minimum:
            metrics = QFontMetricsF(font)
            if metrics.horizontalAdvance(text) <= max(2, w - 8) and metrics.height() <= max(2, h - 3):
                break
            font.setPixelSize(font.pixelSize() - 1)
        painter.setPen(color)
        painter.setFont(font)
        flags = int(align) | (int(Qt.TextFlag.TextWrapAnywhere) if wrap else 0)
        painter.drawText(QRectF(x + 4, y + 1, max(1, w - 8), max(1, h - 2)), flags, text)

    def phone(value):
        digits = "".join(ch for ch in str(value) if ch.isdigit())
        if len(digits) == 11:
            return f"{digits[:3]}-{digits[3:7]}-{digits[7:]}"
        if len(digits) == 10:
            return f"{digits[:3]}-{digits[3:6]}-{digits[6:]}"
        return str(value)

    quote_number = draft.get("requestReceiptNumber") or ("PCQ_" + draft["id"][:8])
    issuer = draft["issuer"]
    issued = datetime.now(SEOUL)
    amounts = draft_amounts(draft)

    # --- Top section: pixel positions measured from the supplied 955x1342 reference form. ---
    fitted_text((26, 13, 205, 24), f"NO. {quote_number}", 12, False,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    line(27, 35, 226, 35)

    title_font = _quote_font(39, False)
    title_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 15)
    painter.setFont(title_font)
    painter.setPen(black)
    painter.drawText(QRectF(292, 38, 298, 44), int(Qt.AlignmentFlag.AlignCenter), "견 적 서")
    line(294, 82, 587, 82, QPen(QColor("#555555"), 2))

    # Customer/date block: the original uses two horizontal rules, not boxed fields.
    fitted_text((42, 99, 250, 31), f"{issued.year}년  {issued.month}월  {issued.day}일",
                17, False, Qt.AlignmentFlag.AlignCenter)
    line(27, 132, 293, 132)
    fitted_text((120, 132, 220, 23), draft["customerName"], 16, False,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    fitted_text((52, 153, 286, 24), f"{phone(draft['customerPhone'])} 귀하", 16, False,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    line(27, 177, 343, 177)

    fitted_text((27, 184, 355, 31), "아래와같이 견적 합니다.", 16, False,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    # Supplier table exactly follows the reference grid:
    # x = 434,468,587,(712/765/835),910 and y = 109,132,155,177,208,231.
    sx0, sx1, sx2, sx3 = 434, 468, 587, 910
    sy = [109, 132, 155, 177, 208, 231]
    box(sx0, sy[0], sx3, sy[-1], thick)
    line(sx1, sy[0], sx1, sy[-1])
    line(sx2, sy[0], sx2, sy[-1])
    for yy in sy[1:-1]:
        line(sx1, yy, sx3, yy)

    fitted_text((sx0, sy[0], sx1 - sx0, sy[-1] - sy[0]), "공\n급\n자", 17, True,
                Qt.AlignmentFlag.AlignCenter)
    fitted_text((sx1, sy[0], sx2 - sx1, sy[1] - sy[0]), "등록번호", 15, True)
    fitted_text((sx2, sy[0], sx3 - sx2, sy[1] - sy[0]), issuer["businessNumber"], 15, False)

    # 상호 / 성명
    line(765, sy[1], 765, sy[2])
    line(835, sy[1], 835, sy[2])
    fitted_text((sx1, sy[1], sx2 - sx1, sy[2] - sy[1]), "상   호", 15, True)
    fitted_text((sx2, sy[1], 765 - sx2, sy[2] - sy[1]), issuer["businessName"], 15, False)
    fitted_text((765, sy[1], 835 - 765, sy[2] - sy[1]), "성명", 14, True)
    fitted_text((835, sy[1], sx3 - 835, sy[2] - sy[1]), issuer["representative"], 15, False, minimum=11)

    fitted_text((sx1, sy[2], sx2 - sx1, sy[3] - sy[2]), "사업장주소", 15, True)
    fitted_text((sx2, sy[2], sx3 - sx2, sy[3] - sy[2]), issuer["address"], 15, False, minimum=11)

    # 업태 / 종목
    line(712, sy[3], 712, sy[4])
    line(765, sy[3], 765, sy[4])
    fitted_text((sx1, sy[3], sx2 - sx1, sy[4] - sy[3]), "업   태", 15, True)
    fitted_text((sx2, sy[3], 712 - sx2, sy[4] - sy[3]),
                issuer.get("businessType") or "농업,도소매", 15, False, minimum=11)
    fitted_text((712, sy[3], 765 - 712, sy[4] - sy[3]), "종목", 14, True)
    fitted_text((765, sy[3], sx3 - 765, sy[4] - sy[3]),
                issuer.get("category") or "묘목,화훼", 15, False, minimum=11)

    fitted_text((sx1, sy[4], sx2 - sx1, sy[5] - sy[4]), "연락처", 15, True)
    fitted_text((sx2, sy[4], sx3 - sx2, sy[5] - sy[4]),
                "T:(043)732-0980 F:732-0981", 14, False, minimum=11)

    # Same stamp image cropped from the user's original form. Load it through
    # package resources so editable installs and packaged wheels behave the same.
    stamp = QImage()
    try:
        stamp_bytes = package_files("namufarm_desktop").joinpath("assets", "quote_stamp.png").read_bytes()
        stamp = QImage.fromData(stamp_bytes, "PNG")
    except (FileNotFoundError, OSError):
        pass
    if not stamp.isNull():
        painter.drawImage(QRectF(850, 82, 60, 56), stamp)
    else:
        # Visible emergency fallback: never silently omit the representative seal.
        painter.save()
        seal_pen = QPen(QColor("#a71919"), 2)
        painter.setPen(seal_pen)
        painter.drawEllipse(QRectF(854, 84, 52, 52))
        _paint_text(painter, (861, 87, 38, 46), "오\n진\n웅", 10, True,
                    Qt.AlignmentFlag.AlignCenter, QColor("#a71919"), True)
        painter.restore()

    # --- Main form grid: measured directly from the reference. ---
    left, right = 26, 910
    total_top, header_top, data_top, sum_top, notes_top, bottom = 231, 280, 312, 1055, 1087, 1268

    # Total box, split at x=292.
    box(left, total_top, right, header_top, thick)
    line(292, total_top, 292, header_top)
    fitted_text((left + 3, total_top, 292 - left - 3, header_top - total_top),
                "합계금액(공급가액+세액)", 20, True,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, minimum=14)
    fitted_text((303, total_top, right - 303, header_top - total_top),
                f"₩{amounts['total']:,}원", 19, True,
                Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)

    xs = [left]
    for column_width in OFFICIAL_QUOTE_COLUMN_WIDTHS:
        xs.append(xs[-1] + column_width)
    box(left, header_top, right, notes_top, thick)
    if _page["continuation"]:
        fitted_text((left, header_top, right - left, data_top - header_top), "요청사항 (계속)", 16, True)
        fitted_text((left + 12, data_top + 12, right - left - 24, sum_top - data_top - 24),
                    _page["continuation"], 15, False,
                    Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, minimum=15, wrap=True)
    else:
        headers = ["품   명", "규격", "수량", "단   가", "공급가액", "세   액", "비   고"]
        for x in xs[1:-1]:
            line(x, header_top, x, notes_top)
        line(left, data_top, right, data_top)
        for index, title in enumerate(headers):
            fitted_text((xs[index], header_top, xs[index + 1] - xs[index], data_top - header_top), title, 16, minimum=12)
        y = data_top
        for values, height in _page["rows"]:
            for column, value in enumerate(values):
                numeric = isinstance(value, int)
                text = f"{value:,}" if numeric else value
                align = Qt.AlignmentFlag.AlignVCenter | (Qt.AlignmentFlag.AlignRight if column in (3, 4, 5) else
                         Qt.AlignmentFlag.AlignLeft if column in (0, 6) else Qt.AlignmentFlag.AlignHCenter)
                fitted_text((xs[column], y, xs[column + 1] - xs[column], height), text,
                            15 if column == 0 or numeric else 12, align=align,
                            minimum=12 if column in (1, 6) else 10, wrap=column in (0, 1, 6))
            y += height
            line(left, y, right, y)
        while y + 32 < sum_top:
            y += 32
            line(left, y, right, y)
        line(left, sum_top, right, sum_top)

    # Sum row y=1055..1087.
    fitted_text((xs[0], sum_top, xs[1] - xs[0], notes_top - sum_top), "계", 16, False)
    fitted_text((xs[4], sum_top, xs[5] - xs[4], notes_top - sum_top),
                f"{amounts['supply']:,}", 15, False,
                Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
    if amounts["tax"]:
        fitted_text((xs[5], sum_top, xs[6] - xs[5], notes_top - sum_top),
                    f"{amounts['tax']:,}", 15, False,
                    Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)

    # Important notes, split exactly at x=226.
    box(left, notes_top, right, bottom, thick)
    line(226, notes_top, 226, bottom)
    fitted_text((left, notes_top, 200, bottom - notes_top), "중요사항", 18, False)

    payment = payment_account_text(draft)
    shipping_note = official_freight_note(draft)
    fitted_text((228, 1091, 672, 25), f"1. {payment}", 14,
                align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    fitted_text((228, 1119, 672, 25), "2. 견적후 일정기간후 금액변동 있을수 있음.", 14,
                align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
    fitted_text((228, 1146, 672, 28),
                "3. 계산서 또는 현금영수증발행은 정상가격 처리후 7일이내 발행가능함.", 13,
                align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, minimum=10)
    fitted_text((228, 1177, 672, 24), f"4. {shipping_note}", 13,
                align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter, minimum=11)
    fitted_text((228, 1205, 672, 60), _page["note"], 12,
                align=Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop, minimum=12, wrap=True)
    if _page["count"] > 1:
        caption = f"{_page['number']} / {_page['count']}쪽"
        if _page["noteContinues"] and not _page["continuation"]:
            caption += " · 긴 요청사항은 뒤쪽에 계속됩니다."
        fitted_text((26, 1280, 884, 28), caption, 13)

    painter.end()
    return image


def write_temporary_quote_pdf(image, path):
    """Write a temporary A4 PDF without touching the Windows printer subsystem."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists():
        path.unlink()

    writer = QPdfWriter(str(path))
    writer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
    writer.setResolution(300)

    painter = QPainter(writer)
    if not painter.isActive():
        raise UserError("공식견적서 PDF를 임시 생성하지 못했습니다.")
    page_rect = writer.pageLayout().paintRectPixels(writer.resolution())
    images = [image] if isinstance(image, QImage) else list(image)
    require(bool(images), "공식견적서에 출력할 페이지가 없습니다.")
    for index, page_image in enumerate(images):
        if index:
            require(writer.newPage(), "공식견적서의 다음 페이지를 생성하지 못했습니다.")
        printed = page_image.scaled(page_rect.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                    Qt.TransformationMode.SmoothTransformation)
        x = page_rect.x() + (page_rect.width() - printed.width()) // 2
        y = page_rect.y() + (page_rect.height() - printed.height()) // 2
        painter.drawImage(x, y, printed)
    painter.end()

    require(path.is_file() and path.stat().st_size > 0, "공식견적서 PDF를 임시 생성하지 못했습니다.")
    return path


class QuotePagePreview(QLabel):
    """Fit one complete page to the available viewport without scrollbars."""

    def __init__(self):
        super().__init__()
        self.page_image = QImage()
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setContentsMargins(8, 8, 8, 8)
        self.setStyleSheet("background:#101215;border:0;")
        self.setMinimumSize(0, 0)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)

    def set_page(self, image):
        self.page_image = image
        self.fit_page()

    def fit_page(self):
        size = self.contentsRect().size()
        if not self.page_image.isNull() and size.width() > 0 and size.height() > 0:
            self.setPixmap(QPixmap.fromImage(self.page_image).scaled(
                size, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation))

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self.fit_page()


def preview_temporary_quote(parent, image, *, pdf_path=None, filename="공식견적서.pdf"):
    """Fit, print or explicitly save the generated A4 quotation."""
    dialog = QDialog(parent)
    dialog.setWindowTitle("공식 견적서 미리보기")
    dialog.setSizeGripEnabled(True)
    screen = parent.screen() if parent is not None and hasattr(parent, "screen") else QApplication.primaryScreen()
    available = screen.availableGeometry() if screen else None
    if available:
        dialog.resize(min(1180, available.width() - 50), min(1000, available.height() - 50))
    else:
        dialog.resize(1120, 940)

    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(12, 12, 12, 10)

    images = [image] if isinstance(image, QImage) else list(image)
    require(bool(images), "공식견적서에 표시할 페이지가 없습니다.")
    page = QuotePagePreview()
    layout.addWidget(page, 1)

    row = QHBoxLayout()
    current_page = 0
    previous_button = button("이전")
    next_button = button("다음")
    page_number = label("")
    for control in (previous_button, page_number, next_button):
        control.setVisible(len(images) > 1)
        row.addWidget(control)

    def show_page(index):
        nonlocal current_page
        current_page = max(0, min(index, len(images) - 1))
        page.set_page(images[current_page])
        page_number.setText(f"{current_page + 1} / {len(images)}")
        previous_button.setEnabled(current_page > 0)
        next_button.setEnabled(current_page + 1 < len(images))

    previous_button.clicked.connect(lambda: show_page(current_page - 1))
    next_button.clicked.connect(lambda: show_page(current_page + 1))
    show_page(0)
    save_status = label("A4 전체 보기", "muted")
    save_status.setMinimumWidth(0)
    save_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
    row.addWidget(save_status, 1)

    def save_pdf():
        try:
            base = (Path(sys.executable).resolve().parent if getattr(sys, "frozen", False)
                    else Path(__file__).resolve().parents[1])
            folder = base / "자료" / "공식견적서"
            folder.mkdir(parents=True, exist_ok=True)
            target = folder / Path(filename).name
            original = target
            count = 2
            while target.exists():
                target = original.with_name(f"{original.stem} ({count}){original.suffix}")
                count += 1
            with tempfile.TemporaryDirectory(prefix="namufarm-quote-save-") as temporary:
                source = Path(pdf_path) if pdf_path else None
                if source is None or not source.is_file():
                    source = write_temporary_quote_pdf(images, Path(temporary) / "quote.pdf")
                data = source.read_bytes()
                require(bool(data), "저장할 공식견적서 PDF가 비어 있습니다.")
                output = QSaveFile(str(target))
                require(output.open(QIODevice.OpenModeFlag.WriteOnly), "공식견적서 저장 폴더를 확인해주세요.")
                if output.write(data) != len(data):
                    output.cancelWriting()
                    raise UserError("공식견적서를 저장하지 못했습니다.")
                require(output.commit(), "공식견적서를 저장하지 못했습니다.")
            save_status.setText("저장완료 · " + target.name)
            save_status.setToolTip(str(target))
        except (OSError, UserError) as error:
            QMessageBox.warning(dialog, "공식견적서 저장", str(error))

    def print_only():
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        if QPrintDialog(printer, dialog).exec() != QDialog.DialogCode.Accepted:
            return
        painter = QPainter(printer)
        page_rect = printer.pageLayout().paintRectPixels(printer.resolution())
        for index, page_image in enumerate(images):
            if index and not printer.newPage():
                painter.end()
                QMessageBox.warning(dialog, "프린터 출력", "다음 페이지를 출력하지 못했습니다.")
                return
            printed = page_image.scaled(page_rect.size(), Qt.AspectRatioMode.KeepAspectRatio,
                                       Qt.TransformationMode.SmoothTransformation)
            x = page_rect.x() + (page_rect.width() - printed.width()) // 2
            y = page_rect.y() + (page_rect.height() - printed.height()) // 2
            painter.drawImage(x, y, printed)
        painter.end()

    row.setSpacing(10)
    row.insertWidget(0, set_button_tier(button("닫기", dialog.accept), "quiet"))
    row.addWidget(button("프린터 출력", print_only))
    row.addWidget(set_button_tier(button("PDF 저장", save_pdf, True), "main"))
    layout.addLayout(row)
    dialog.exec()


def print_document(parent, html, filename):
    dialog = QDialog(parent)
    dialog.setWindowTitle("문서 미리보기")
    dialog.resize(990, 840)
    layout = QVBoxLayout(dialog)
    layout.setContentsMargins(20, 16, 20, 16)
    layout.setSpacing(12)
    layout.addWidget(work_window_header("문서 미리보기", "quotes", filename))
    view = QTextBrowser()
    # Document preview is paper, regardless of workspace colour.
    view.setStyleSheet('QTextBrowser{background:#FFFFFF;color:#222222;}')
    view.setHtml(html)
    layout.addWidget(view)
    row = QHBoxLayout()
    row.setSpacing(10)
    row.addWidget(set_button_tier(button("닫기", dialog.accept), "quiet"))
    row.addWidget(label("A4 문서 · 출력할 프린터 또는 PDF를 선택하세요.", "muted"))
    row.addStretch()
    def output(pdf):
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        printer.setPageSize(QPageSize(QPageSize.PageSizeId.A4))
        if pdf:
            path, _ = QFileDialog.getSaveFileName(dialog, "PDF 저장", filename + ".pdf", "PDF (*.pdf)")
            if not path:
                return
            if not path.lower().endswith(".pdf"):
                path += ".pdf"
            printer.setOutputFormat(QPrinter.OutputFormat.PdfFormat)
            printer.setOutputFileName(path)
        elif QPrintDialog(printer, dialog).exec() != QDialog.DialogCode.Accepted:
            return
        document = QTextDocument()
        document.setHtml(html)
        document.print_(printer)
        if pdf and (not Path(path).is_file() or Path(path).stat().st_size == 0):
            QMessageBox.warning(dialog, "저장 확인", "PDF를 저장하지 못했습니다. 폴더 권한과 파일 상태를 확인해주세요.")
    row.addWidget(button("PDF 저장", lambda: output(True)))
    row.addWidget(set_button_tier(button("프린터 출력", lambda: output(False), True), "main"))
    layout.addLayout(row)
    dialog.exec()


class SidebarTree(QLabel):
    """A scalable library tree symbol that yields space to navigation and the clock."""
    def __init__(self):
        super().__init__()
        self.setObjectName("sidebarTree")
        self.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.setMinimumHeight(0)
        self.setMaximumHeight(160)
        self.setAccessibleName("나무팜 나무 그림")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        extent = min(144, self.width() - 24, self.height() - 12)
        if extent < 24:
            self.clear()
        else:
            self.setPixmap(ui_icon("namufarm_tree", "#9dc7ac").pixmap(QSize(extent, extent), self.devicePixelRatioF()))


class CustomerInfoValue(QTextBrowser):
    """Selectable plain customer text that also wraps long e-mail/receipt tokens."""
    def __init__(self, text, object_name):
        super().__init__()
        self.setObjectName(object_name)
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.setOpenLinks(False)
        self.document().setDocumentMargin(0)
        option = self.document().defaultTextOption()
        option.setWrapMode(QTextOption.WrapMode.WrapAtWordBoundaryOrAnywhere)
        self.document().setDefaultTextOption(option)
        self.setPlainText(text)
        self.setFixedHeight(self.fontMetrics().height() + 4)

    def text(self):
        return self.toPlainText()

    def heightForWidth(self, width):
        self.ensurePolished()
        self.document().setDefaultFont(self.font())
        margins = self.contentsMargins()
        self.document().setTextWidth(max(1, width - margins.left() - margins.right()))
        return max(self.fontMetrics().height(), int(self.document().size().height())) + 4


class DeliveryActionButton(QPushButton):
    """Keyboard-accessible channel action with its status inside the left edge."""
    def __init__(self, title, icon, name, parent=None):
        super().__init__(parent)
        self.setObjectName(name)
        self.setAccessibleName(title)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        row = QHBoxLayout(self)
        row.setContentsMargins(8, 0, 8, 0)
        row.setSpacing(6)
        self.status_badge = label("", "channelStatusBadge")
        self.status_badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.status_badge.setMinimumHeight(28)
        # Natural height, centred: a minimum-only badge must not stretch over the button border.
        self.status_badge.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
        row.addWidget(self.status_badge, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addStretch(1)
        symbol = QLabel()
        self.symbol = symbol
        self.symbol_name = icon
        symbol.setFixedSize(18, 18)
        symbol.setPixmap(ui_icon(icon, TOKENS["primary"]).pixmap(18, 18))
        row.addWidget(symbol)
        self.title_label = label(title, "deliveryActionTitle")
        row.addWidget(self.title_label)
        row.addStretch(1)
        for child in (self.status_badge, symbol, self.title_label):
            child.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
        self.setMinimumWidth(0)

    def sizeHint(self):
        hint = super().sizeHint()
        if hasattr(self, "title_label"):
            # The native button hint only measures its empty text, not our child labels.
            content = self.layout().sizeHint()
            hint = hint.expandedTo(QSize(content.width() + 24, content.height() + 16))
        return hint

    def minimumSizeHint(self):
        return self.sizeHint()

    def refresh_symbol(self):
        color = TOKENS["muted"] if not self.isEnabled() else TOKENS["primary"]
        self.symbol.setPixmap(ui_icon(self.symbol_name, color).pixmap(18, 18))

    def changeEvent(self, event):
        super().changeEvent(event)
        if event.type() == QEvent.Type.EnabledChange and hasattr(self, "symbol_name"):
            self.refresh_symbol()


class QuoteDeliveryTools:
    """Shared document and channel actions for editing and confirmed quotations."""

    def build_delivery_tools(self, content, compact=False, document_content=None, delivery_content=None):
        tools = QHBoxLayout()
        tools.setSpacing(12 if compact else 24)
        self.delivery_tools_layout = tools
        document = QVBoxLayout()
        document.setSpacing(8)
        document.addWidget(label("공식견적서", "deliverySectionTitle"))
        if not compact:
            document_hint = label("고객 요청에 따른 공식견적서를 생성합니다.", "deliveryCaption", True)
            document_hint.setMinimumHeight(28)
            document.addWidget(document_hint)
        document_buttons = QHBoxLayout()
        self.document_buttons_layout = document_buttons
        document_buttons.setSpacing(12)
        self.generate_quote_button = QPushButton("공식견적서 생성")
        self.generate_quote_button.setObjectName("pdfAction")
        self.generate_quote_button.setProperty("documentGenerate", True)
        self.generate_quote_button.clicked.connect(self.generate_official_quote)
        self.preview_quote_button = QPushButton("미리보기")
        self.preview_quote_button.setObjectName("pdfAction")
        self.preview_quote_button.setEnabled(False)
        self.preview_quote_button.clicked.connect(self.preview_official_quote)
        document_buttons.addWidget(self.generate_quote_button, 1)
        document_buttons.addWidget(self.preview_quote_button, 1)
        document.addLayout(document_buttons)
        self.quote_file_label = label("공식 견적서 미생성", "deliveryPdfName", True)
        self.quote_file_label.setMinimumWidth(0)
        self.quote_file_label.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.quote_file_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.quote_file_label.setAccessibleName("생성된 공식견적서 PDF 파일명")
        document.addWidget(self.quote_file_label)
        self.delivery_tools_rule = None
        if document_content is None:
            tools.addLayout(document, 1)
            divider = QFrame()
            self.delivery_tools_rule = divider
            divider.setObjectName("deliveryVerticalRule")
            divider.setFixedWidth(1)
            tools.addWidget(divider)
        else:
            document_content.addLayout(document)
        integrated = compact and document_content is not None
        self.integrated_delivery = integrated
        delivery = QVBoxLayout() if delivery_content is None else None
        if delivery is not None:
            delivery.setSpacing(8)
            self.delivery_heading = label("고객 전달", "deliverySectionTitle")
            delivery.addWidget(self.delivery_heading)
        send_buttons = QHBoxLayout()
        self.delivery_send_layout = send_buttons
        send_buttons.setSpacing(12)
        if integrated:
            send_buttons.addStretch(1)
        if integrated:
            self.sms_button = DeliveryActionButton("문자 보내기", "message", "smsAction")
            self.email_button = DeliveryActionButton("메일 보내기", "mail", "mailAction")
            self.sms_status_badge = self.sms_button.status_badge
            self.email_status_badge = self.email_button.status_badge
        else:
            badges = QHBoxLayout()
            badges.setSpacing(8)
            self.sms_status_badge = QLabel()
            self.email_status_badge = QLabel()
            for badge in (self.sms_status_badge, self.email_status_badge):
                badge.setObjectName("channelStatusBadge")
                badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                badge.setMinimumHeight(28)
                badge.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Maximum)
                badges.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
            badges.addStretch()
            delivery.addLayout(badges)
            self.sms_button = QPushButton("문자 보내기")
            self.sms_button.setObjectName("smsAction")
            self.email_button = QPushButton("메일 보내기")
            self.email_button.setObjectName("mailAction")
            set_button_icon(self.sms_button, "message", "#ffffff")
            set_button_icon(self.email_button, "mail")
        self.sms_button.clicked.connect(self.open_sms)
        self.sms_button.setEnabled(bool(self.draft.get("customerPhone")))
        self.email_button.clicked.connect(self.open_email)
        self.email_button.setEnabled(bool(self.draft.get("customerEmail")))
        self.update_delivery_badges()
        send_buttons.addWidget(self.sms_button, 1)
        send_buttons.addWidget(self.email_button, 1)
        if delivery is not None:
            delivery.addLayout(send_buttons)
            if not integrated:
                delivery.addStretch()
            tools.addLayout(delivery, 1)
        else:
            delivery_content.addLayout(send_buttons, 1)
        content.addLayout(tools)

        set_button_icon(self.generate_quote_button, "document")
        set_button_icon(self.preview_quote_button, "document")

    def quote_number(self):
        return (
            self.draft.get("requestReceiptNumber")
            or ("PCQ_" + self.draft["id"][:8])
        )


    def update_delivery_badges(self):
        email_field = getattr(self, "fields", {}).get("customerEmail")
        customer_email = email_field.text().strip() if email_field is not None else self.draft.get("customerEmail")
        sms_state = self.delivery_state.get("smsState", "")
        if sms_state == "success":
            sms_text, sms_style, sms_done = "문자 전송완료", "success", True
        elif sms_state == "failed":
            sms_text, sms_style, sms_done = "문자 전송실패", "failed", False
        elif sms_state == "pending" or self.delivery_state.get("smsMessageId"):
            sms_text, sms_style, sms_done = "문자 결과확인", "pending", False
        else:
            sms_text, sms_style, sms_done = "문자 미전송", "idle", False

        email_done = bool(self.delivery_state.get("emailSentAt"))
        if getattr(self, "integrated_delivery", False):
            try:
                fingerprint = quote_delivery_fingerprint(self.collect())
            except UserError:
                fingerprint = None
            sms_current = fingerprint and self.delivery_state.get("smsQuoteFingerprint") == fingerprint
            email_current = fingerprint and self.delivery_state.get("emailQuoteFingerprint") == fingerprint
            if sms_done and not sms_current:
                sms_text, sms_style, sms_done = "문자 재전송", "pending", False
            if email_done and not email_current:
                email_done = False
                email_text = "메일 재전송"
            else:
                email_text = "메일 전송완료" if email_done else "메일 미전송" if customer_email else "이메일 없음"
        else:
            email_text = "메일 전송완료" if email_done else "메일 미전송" if customer_email else "이메일 없음"
        pending_delivery = self.delivery_state.get("pendingDelivery") or {}
        if pending_delivery.get("channel") == "sms":
            sms_text, sms_style, sms_done = "문자 결과불명", "pending", False
        elif pending_delivery.get("channel") == "email":
            email_text, email_done = "메일 결과불명", False
        self.sms_status_badge.setText(sms_text.removeprefix("문자 ") if getattr(self, "integrated_delivery", False) else sms_text)
        self.sms_status_badge.setProperty("done", sms_done)
        self.sms_status_badge.setProperty("state", sms_style)
        self.sms_status_badge.style().unpolish(self.sms_status_badge)
        self.sms_status_badge.style().polish(self.sms_status_badge)

        self.email_status_badge.setText(email_text.removeprefix("메일 ") if getattr(self, "integrated_delivery", False) else email_text)
        self.email_status_badge.setProperty("done", email_done)
        self.email_status_badge.setProperty("state", "success" if email_done else
                                            "pending" if email_text in ("메일 결과불명", "메일 재전송") else "idle")
        self.email_status_badge.style().unpolish(self.email_status_badge)
        self.email_status_badge.style().polish(self.email_status_badge)
        for action, text in ((self.sms_button, sms_text), (self.email_button, email_text)):
            action.setAccessibleName(action.title_label.text() + ", " + text if isinstance(action, DeliveryActionButton) else action.text())
            action.setToolTip(text)
        if hasattr(self, "update_completion_availability"):
            self.update_completion_availability()
        if getattr(self, "_workbench_ready", False) and not self._workbench_closed:
            self._workbench_fit_timer.start(0)



    def phone_delivery_result(self, identifier, channel, payment, sent):
        """발송창을 닫은 뒤 휴대폰에서 끝난 결과를 열려 있는 이 창에 바로 보여 준다."""
        if not self.manager or identifier != self.draft.get("id"):
            return False
        if not payment:
            self.delivery_state = self.manager.quote_delivery_state(identifier)
            self.update_delivery_badges()
        elif hasattr(self, "payment_status"):
            self.payment_status.setText("입금확인 문자 발송 확인 · 입금확인을 누르면 이어서 판매 등록할 수 있습니다." if sent else
                                        "입금확인 문자를 휴대폰에서 취소했습니다.")
        return True

    def open_sms(self):
        if not self.persist_shipping():
            return
        dialog = QuoteSmsDialog(self.draft, self.manager, self)
        dialog.exec()
        self.delivery_state = dict(dialog.delivery_state or (self.manager.quote_delivery_state(self.draft["id"]) if self.manager else self.delivery_state))
        self.update_delivery_badges()


    def open_email(self):
        if not self.persist_shipping():
            return
        email = self.draft.get("customerEmail", "").strip()
        if not email:
            QMessageBox.information(self, "메일 주소 확인", "고객 이메일이 입력되지 않았습니다.")
            return

        # Let the operator review the generated PDF selection in the mail window.
        attachment_path = self.generated_quote_path if self.generated_quote_path and Path(self.generated_quote_path).is_file() else None

        dialog = QuoteEmailDialog(
            self.draft, self.manager, self,
            attachment_path=attachment_path,
        )
        dialog.exec()
        # Uncertain sends are persisted even when the operator closes without success.
        self.delivery_state = dict(dialog.delivery_state or (self.manager.quote_delivery_state(self.draft["id"]) if self.manager else self.delivery_state))
        self.update_delivery_badges()


    def official_quote_filename(self):
        safe_number = self.quote_number().replace("/", "_").replace("\\", "_")
        return f"{safe_number}_공식견적서.pdf"


    def cleanup_generated_quote(self):
        path = self.generated_quote_path
        self.generated_quote_image = None
        self.generated_quote_images = []
        self.generated_quote_path = None
        self.quote_file_label.setToolTip("")
        if path:
            try:
                Path(path).unlink(missing_ok=True)
            except OSError:
                pass


    def generate_official_quote(self):
        if not self.persist_shipping():
            return
        try:
            images = render_official_quote_images(self.draft)
            filename = self.official_quote_filename()
            temp_dir = Path(tempfile.gettempdir()) / "NamuFarm" / "official_quotes"
            path = write_temporary_quote_pdf(images, temp_dir / filename)
            self.generated_quote_images = images
            self.generated_quote_image = images[0]
            self.generated_quote_path = path
            self.preview_quote_button.setEnabled(True)
            self.generate_quote_button.setText("공식견적서 재생성")
            self.quote_file_label.setText(filename)
            self.quote_file_label.setToolTip(filename)
        except (UserError, OSError) as error:
            self.cleanup_generated_quote()
            self.preview_quote_button.setEnabled(False)
            self.quote_file_label.setText("공식 견적서 생성실패")
            QMessageBox.warning(self, "공식견적서 생성", str(error))


    def preview_official_quote(self):
        if self.generated_quote_image is None or not self.generated_quote_path:
            QMessageBox.information(self, "공식견적서", "먼저 공식견적서를 생성해주세요.")
            return
        preview_temporary_quote(self, self.generated_quote_images or self.generated_quote_image,
                                pdf_path=self.generated_quote_path, filename=self.official_quote_filename())



class QuoteDialog(QuoteDeliveryTools, QDialog):
    """Website and seller-entered quotes share document, item and delivery tools."""
    def __init__(self, draft, parent=None, request_status='', manager=None, *, items_only=False):
        super().__init__(parent)
        draft = seller_note_draft(draft)
        self.draft, self.mode, self.request_status = (copy.deepcopy(draft), '', request_status)
        self._workbench_ready = False
        self.working_save_task = None
        self._workbench_closed = False
        self._workbench_fit_timer = QTimer(self)
        self._workbench_fit_timer.setSingleShot(True)
        self._workbench_fit_timer.timeout.connect(self.fit_workbench_rows)
        self._workbench_notes_timer = QTimer(self)
        self._workbench_notes_timer.setSingleShot(True)
        self._workbench_notes_timer.timeout.connect(self.align_workbench_notes)
        self.items_only = items_only
        self.confirmed_edit_base = copy.deepcopy(draft) if items_only else None
        self.simple_request = bool(draft.get('sourceRequestId'))
        self.manual_quote = not self.simple_request and draft.get('manualStatus') in ('작성중', '견적확정', '견적발송완료')
        self.workbench = self.simple_request or self.manual_quote or items_only or getattr(self, "confirmed_result", False)
        if self.simple_request:
            self.draft.setdefault('requestNote', self.draft.get('note', ''))
        self.manager = manager
        self.delivery_state = manager.quote_delivery_state(draft["id"]) if manager else {}
        self.generated_quote_image = None
        self.generated_quote_images = []
        self.generated_quote_path = None
        self.setWindowTitle('견적 작업대')
        self.setObjectName('quoteEditor')
        if self.workbench:
            self.build_request_workbench()
            return
        self.resize(1280, 840)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 16, 20, 16)
        layout.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(label('견적 작업대', 'pageTitle'))
        head.addStretch()
        layout.addLayout(head)
        split = QSplitter()
        self.fields = {}
        info = QWidget()
        form = QFormLayout(info)
        form.setContentsMargins(0, 0, 0, 0)
        form.setVerticalSpacing(4)
        form.setFormAlignment(Qt.AlignmentFlag.AlignTop)
        for key, title in (('customerName', '고객명'), ('customerPhone', '연락처'), ('customerEmail', '이메일'), ('receiverName', '수령인'), ('zipNo', '우편번호'), ('roadAddress', '도로명 주소'), ('detailAddress', '상세 주소'), ('validUntil', '견적 유효기간'), ('paymentAccount', '입금계좌 안내')):
            field = QLineEdit(str(draft.get(key, '')))
            field.setPlaceholderText(title)
            field.setAccessibleName(title)
            field.setToolTip(str(draft.get(key, '')))
            field.setCursorPosition(0)
            self.fields[key] = field
            form.addRow(title, field)
        self.note = QPlainTextEdit(draft.get('note', ''))
        self.note.setMaximumHeight(95)
        form.addRow('고객·배송 메모', self.note)
        self.prepaid = QCheckBox('선불 배송비를 합계에 포함')
        self.prepaid.setChecked(draft['isPrepaid'])
        form.addRow(self.prepaid)
        for key, title in (('shippingFee', '배송비 (원)'), ('taxAmount', '세액 (원)')):
            if key == 'shippingFee':
                self.shipping_fee_editor = UnitPriceEditor(draft[key], compact=True, caption="선불 택배비", step=FREIGHT_STEP)
                field = self.shipping_fee_editor.input
                form.addRow(title, self.shipping_fee_editor)
            else:
                field = QLineEdit(str(draft[key]))
                form.addRow(title, field)
            self.fields[key] = field
            field.textChanged.connect(self.recalculate)
        self.cost = QCheckBox('입력한 매입 원가를 확인했습니다')
        self.cost.setChecked(draft['costConfirmed'])
        form.addRow(self.cost)
        self.prepaid.toggled.connect(self.recalculate)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setWidget(info)
        split.addWidget(scroll)
        right = QWidget()
        content = QVBoxLayout(right)
        content.setContentsMargins(12, 0, 0, 0)
        content.setSpacing(8)
        content.addWidget(label('견적 품목', 'sectionTitle'))
        content.addWidget(label('수기 견적 품목으로 등록합니다. 휴대폰 재고 수량은 차감하지 않습니다.', 'muted', True))
        self.items = table(['묘목명', '규격', '수량', '판매 단가', '매입 단가', '판매 금액', '비고'])
        self.items.setEditTriggers(self.items.EditTrigger.DoubleClicked | self.items.EditTrigger.EditKeyPressed | self.items.EditTrigger.AnyKeyPressed)
        self.items.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Stretch)
        polish_table(self.items)
        self.items.set_column_layout(((0, 3), (1, 1.6), (2, 1), (3, 1.5), (4, 1.5), (5, 1.8), (6, 2)))
        self.items.itemChanged.connect(self.recalculate)
        content.addWidget(self.items)
        actions = QHBoxLayout()
        actions.addWidget(button('+ 품목 추가', self.add_item))
        actions.addWidget(button('선택 품목 삭제', self.remove_item))
        actions.addStretch()
        content.addLayout(actions)
        self.total = label('', 'metricValue', True)
        content.addWidget(self.total)
        self.amount_detail = label('', 'muted', True)
        content.addWidget(self.amount_detail)
        split.addWidget(right)
        split.setSizes([420, 780])
        layout.addWidget(split, 1)
        footer = QHBoxLayout()
        footer.addWidget(button('발행자 정보', self.edit_issuer))
        footer.addWidget(button('견적안 미리보기 / PDF', self.preview))
        footer.addStretch()
        footer.addWidget(button('닫기', self.reject))
        footer.addWidget(button('입금확인 · 판매 등록', lambda: self.finish('confirm'), True))
        layout.addLayout(footer)
        scroll_dialog(self, layout)
        for item in draft['items']:
            self.add_item(item)
        if not draft['items']:
            self.add_item()
        self.recalculate()
        self.initial = self.raw_state()

    def build_request_workbench(self):
        """Forest-green customer rail and a wide price-entry workspace."""
        self.setObjectName("quoteWorkbench")
        self.setSizeGripEnabled(True)
        large = bool(QApplication.instance().property("namufarmLargeFont"))
        self.setStyleSheet(quote_workbench_style(large))
        screen = self.parentWidget().screen() if self.parentWidget() else self.screen()
        screen = screen or QApplication.primaryScreen()
        if screen:
            available = screen.availableGeometry()
            width = min(1580, max(480, available.width() - 40))
            height = min(1000, int(available.height() * .95), available.height() - 48)
            self.setMinimumSize(min(960, width), min(600, height))
            self.resize(width, height)
        else:
            self.resize(1580, 980)
            self.setMinimumSize(960, 600)
        self.fields = {}
        self.cost = QCheckBox()
        self.note = QPlainTextEdit(self.draft.get("note", ""))
        self.note.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.note.setFixedHeight(76 if large else 64)
        self.note.setStyleSheet("QPlainTextEdit{padding:4px 6px;font-size:@size@px;}".replace(
            "@size@", "16" if large else "14"))
        self.note.document().setDocumentMargin(0)

        self.workbench_icons = []

        def workbench_icon(name, size=28, color="#B9DCC4"):
            icon = QLabel()
            icon.setObjectName("workbenchIcon")
            icon.setProperty("iconName", name)
            icon.setFixedSize(size, size)
            icon.setPixmap(ui_icon(name, color).pixmap(QSize(size, size), self.devicePixelRatioF()))
            self.workbench_icons.append(icon)
            return icon

        def section_heading(title, icon_name, size=28):
            section = QWidget()
            row = QHBoxLayout(section)
            row.setContentsMargins(0, 0, 0, 0)
            row.setSpacing(10)
            row.addWidget(workbench_icon(icon_name, size))
            row.addWidget(label(title, "workbenchSectionTitle"))
            row.addStretch(1)
            return section

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        header = QFrame()
        header.setObjectName("workbenchHeader")
        header.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        heading = QHBoxLayout(header)
        header.setMinimumHeight(72)
        heading.setContentsMargins(16, 8, 16, 8)
        heading.setSpacing(16)
        heading.addWidget(label("견적 작업대", "workbenchTitle"))
        heading.addWidget(label(self.draft.get("customerName") or "고객 입력", "workbenchBrand"))
        reference = label(str(self.draft.get("requestReceiptNumber") or "접수번호 없음"), "workbenchReference")
        reference.setMinimumWidth(0)
        reference.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        heading.addWidget(reference, 1)
        close_mark = button("✕", self.reject)
        close_mark.setObjectName("workbenchClose")
        close_mark.setAccessibleName("작업대 닫기")
        close_mark.setToolTip("닫기")
        close_mark.setFixedSize(44, 44)
        heading.addWidget(close_mark)
        root.addWidget(header)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        self.customer_scroll = QScrollArea()
        self.customer_scroll.setObjectName("workbenchCustomerScroll")
        self.customer_scroll.setWidgetResizable(True)
        self.customer_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.customer_scroll.setFixedWidth(360)
        rail = QWidget()
        rail.setObjectName("workbenchCustomerRail")
        customer = QVBoxLayout(rail)
        customer.setContentsMargins(16, 12, 16, 10)
        customer.setSpacing(10)
        formal = bool(self.draft.get("formalQuoteRequested"))
        self.workbench_customer_heading = QWidget()
        customer_title = QHBoxLayout(self.workbench_customer_heading)
        customer_title.setContentsMargins(0, 0, 0, 0)
        customer_title.setSpacing(8)
        customer_title.addWidget(workbench_icon("person", 36))
        customer_title.addWidget(label("고객 정보", "workbenchCustomerTitle"))
        customer.addWidget(self.workbench_customer_heading)
        heading_rule = QFrame()
        heading_rule.setObjectName("workbenchCustomerHeadingRule")
        heading_rule.setFixedHeight(2)
        customer.addWidget(heading_rule)
        self.workbench_formal_banner = QFrame()
        self.workbench_formal_banner.setObjectName("workbenchFormal")
        self.workbench_formal_banner.setProperty("requested", formal)
        formal_row = QHBoxLayout(self.workbench_formal_banner)
        formal_row.setContentsMargins(8, 8, 8, 8)
        formal_row.setSpacing(6)
        formal_row.addWidget(workbench_icon("document", 18, "#F1CD8D" if formal else "#ABB5BD"))
        formal_row.addWidget(label("판매자 직접 작성" if self.manual_quote else
                                  "공식 견적서 요청" if formal else "공식 견적서 미요청", "workbenchFormalText"))
        self.customer_values = {}
        self.customer_captions = {}
        identity = QGridLayout()
        identity.setHorizontalSpacing(8)
        identity.setVerticalSpacing(4)
        identity.setColumnStretch(1, 1)
        self.workbench_identity = identity

        def customer_row(row, title, value):
            display_title = {"견적서 수신인": "수신인", "수신 방법": "수신방법"}.get(title, title)
            caption = label(display_title, "workbenchCaption")
            identity.addWidget(caption, row, 0, Qt.AlignmentFlag.AlignVCenter)
            self.customer_captions[title] = caption
            field_key = {"고객명": "customerName", "연락처": "customerPhone", "이메일": "customerEmail", "지역": "requestRegion"}.get(title)
            if self.manual_quote and field_key:
                field = QLineEdit(str(value or ""))
                field.setObjectName("workbenchCustomerInput")
                field.setPlaceholderText({"연락처": "010-1234-5678", "이메일": "메일 받을 주소"}.get(title, title))
                field.setAccessibleName(title)
                field.setMaxLength({"customerName": 100, "customerPhone": 24, "customerEmail": 254, "requestRegion": 120}[field_key])
                field.setMinimumWidth(0)
                field.setMinimumHeight(44)
                field.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
                field.setCursorPosition(0)
                self.fields[field_key] = field
                field.textChanged.connect(self.recalculate)
                identity.addWidget(field, row, 1)
                return
            value_style = ("workbenchCustomerName" if title == "고객명" else
                           "workbenchReceipt" if title == "견적번호" else "workbenchInfo")
            text = CustomerInfoValue(phone_text(value) if title == "연락처" else str(value or "미입력"), value_style)
            text.setMinimumWidth(0)
            text.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Preferred)
            text_policy = text.sizePolicy()
            text_policy.setHeightForWidth(True)
            text.setSizePolicy(text_policy)
            text.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
            text.setAccessibleName(title)
            text.setToolTip(str(value or "미입력"))
            identity.addWidget(text, row, 1, Qt.AlignmentFlag.AlignVCenter)
            self.customer_values[title] = text

        for row, (title, value) in enumerate((("고객명", self.draft.get("customerName")),
                                             ("연락처", self.draft.get("customerPhone")),
                                             ("이메일", self.draft.get("customerEmail")),
                                             ("지역", self.draft.get("requestRegion")))):
            customer_row(row, title, value)
        customer_rule = QFrame()
        customer_rule.setObjectName("workbenchCustomerRule")
        customer_rule.setFixedHeight(1)
        identity.addWidget(customer_rule, 4, 0, 1, 2)
        formal_caption = label("공식견적서", "workbenchCaption")
        self.customer_captions["공식견적서"] = formal_caption
        identity.addWidget(formal_caption, 5, 0, Qt.AlignmentFlag.AlignVCenter)
        identity.addWidget(self.workbench_formal_banner, 5, 1, Qt.AlignmentFlag.AlignLeft)
        customer_row(6, "견적번호", self.draft.get("requestReceiptNumber") or self.draft.get("sourceRequestId"))
        channel = {"sms": "문자", "email": "메일", "both": "문자 / 메일"}.get(self.draft.get("quoteReplyChannel", "sms"), "문자")
        if formal:
            customer_row(7, "견적서 수신인", self.draft.get("quoteRecipientName") or self.draft.get("customerName"))
        customer_row(8 if formal else 7, "수신 방법", "문자 / 메일" if self.manual_quote else channel)
        customer.addLayout(identity)
        self.workbench_document_area = QFrame()
        self.workbench_document_area.setObjectName("workbenchDocumentTools")
        document_content = QVBoxLayout(self.workbench_document_area)
        document_content.setContentsMargins(10, 8, 10, 8)
        document_content.setSpacing(6)
        customer.addWidget(self.workbench_document_area)
        customer.addStretch(1)
        self.customer_scroll.setWidget(rail)
        body.addWidget(self.customer_scroll)

        self.workbench_scroll = QScrollArea()
        self.workbench_scroll.setWidgetResizable(True)
        self.workbench_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        right = QWidget()
        right.setObjectName("workbenchBody")
        content = QVBoxLayout(right)
        self.workbench_content_layout = content
        content.setContentsMargins(16, 14, 16, 8)
        content.setSpacing(6)
        self.workbench_items_panel = QFrame()
        self.workbench_items_panel.setObjectName("workbenchItemsPanel")
        self.workbench_items_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Expanding)
        item_content = QVBoxLayout(self.workbench_items_panel)
        item_content.setContentsMargins(0, 0, 0, 0)
        item_content.setSpacing(8)
        content.addWidget(self.workbench_items_panel, 1)
        item_tools = QHBoxLayout()
        item_tools.addWidget(section_heading("견적 품목", "leaf", 28), 1)
        self.workbench_items_hint = label("묘목명은 직접 입력하거나 초성검색 · 규격·수량은 두 번 클릭해 수정", "deliveryCaption", True)
        self.add_item_button = button("+ 묘목 추가", self.add_item)
        self.remove_item_button = button("선택 묘목 삭제", self.ask_remove_item)
        item_tools.addWidget(self.add_item_button)
        item_tools.addWidget(self.remove_item_button)
        item_content.addLayout(item_tools)
        item_content.addWidget(self.workbench_items_hint)
        # Logical indices stay stable for collection; visual order puts price before amount.
        self.items = table(["묘목명", "수량", "판매 금액", "판매 단가", "순번", "규격", "빼기"])
        self.items.setEditTriggers(self.items.EditTrigger.DoubleClicked | self.items.EditTrigger.EditKeyPressed | self.items.EditTrigger.AnyKeyPressed)
        self.items.setObjectName("workbenchItems")
        self.items.setProperty("preserveColumnMinimums", True)
        self.items.setMouseTracking(True)
        polish_table(self.items)
        self.items.horizontalHeader().setFixedHeight(40 if large else 36)
        self.items.verticalHeader().setMinimumSectionSize(48 if large else 40)
        self.items.verticalHeader().setDefaultSectionSize(48 if large else 40)
        # Specification is between seedling name and quantity, including on reopening.
        price_sample = UnitPriceEditor(2000, self.items, compact=True, grouped=True)
        price_margins = price_sample.layout().contentsMargins()
        self.workbench_price_width = (price_sample.input.width() + price_sample.minus.width()
                                      + price_sample.plus.width() + 2 * price_sample.layout().spacing()
                                      + price_margins.left() + price_margins.right() + 12)
        price_sample.hide()
        price_sample.deleteLater()
        self.items.set_column_layout(((4, 0, 48), (0, .7, 156), (5, 1.2, 112), (1, .2, 72),
                                      (3, 0, self.workbench_price_width), (2, .8, 144 if large else 128), (6, 0, 52)))
        self.items.horizontalHeader().setMinimumSectionSize(32)
        self.items.setItemDelegateForColumn(0, CellWidgetDelegate(self.items))
        self.items.setItemDelegateForColumn(5, QuoteRemarksDelegate(self.items, specification=True))
        self.items.setItemDelegateForColumn(4, SequenceDelegate(self.items))
        for column in range(self.items.columnCount()):
            alignment = (Qt.AlignmentFlag.AlignLeft if column in (0, 5) else
                         Qt.AlignmentFlag.AlignRight if column in (2, 3) else Qt.AlignmentFlag.AlignHCenter)
            self.items.horizontalHeaderItem(column).setTextAlignment(alignment | Qt.AlignmentFlag.AlignVCenter)
        self.items.fit_columns()
        self.items.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Ignored)
        self.items.itemChanged.connect(self.recalculate)
        self.items.cellClicked.connect(self.edit_specification_cell)
        item_content.addWidget(self.items, 1)

        shipping = QFrame()
        self.workbench_shipping = shipping
        shipping.setObjectName("workbenchShipping")
        shipping_row = QHBoxLayout(shipping)
        shipping_row.setContentsMargins(16, 8, 16, 8)
        shipping_row.setSpacing(12)
        shipping_row.addWidget(workbench_icon("shipping", 28))
        shipping_row.addWidget(label("택배비", "deliverySectionTitle"))
        shipping_choices = QWidget()
        shipping_choices.setObjectName("shippingChoices")
        shipping_choices.setStyleSheet(
            "QWidget#shippingChoices QRadioButton{spacing:8px;margin:0;padding:4px 2px;}"
            "QWidget#shippingChoices QRadioButton::indicator{width:20px;height:20px;}")
        choices = QHBoxLayout(shipping_choices)
        choices.setContentsMargins(6, 0, 6, 0)
        choices.setSpacing(18)
        self.shipping_cod = QRadioButton("후불(착불)")
        self.shipping_prepaid = QRadioButton("선불")
        self.shipping_prepaid.setChecked(bool(self.draft.get("isPrepaid")))
        self.shipping_cod.setChecked(not self.shipping_prepaid.isChecked())
        for choice in (self.shipping_cod, self.shipping_prepaid):
            choice.setMinimumSize(80 if large else 72, 38)
            choice.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
            choices.addWidget(choice)
        shipping_row.addWidget(shipping_choices)
        # 선불 0원은 판매자가 부담하기로 한 금액이므로 기본값으로 덮지 않는다.
        fee = int(self.draft.get("shippingFee") or 0)
        self.shipping_fee_editor = UnitPriceEditor(fee if fee or self.draft.get("isPrepaid") else FREIGHT_DEFAULT,
                                                   compact=True, caption="선불 택배비", step=FREIGHT_STEP)
        # 이미 확정된 견적의 선불 0원은 다시 묻지 않는다.
        self._seller_pays_freight = bool(self.items_only and self.draft.get("isPrepaid") and not fee)
        shipping_control_height = 40 if large else 36
        for control in (self.shipping_fee_editor.minus, self.shipping_fee_editor.plus):
            control.setFixedSize(shipping_control_height, shipping_control_height)
        self.shipping_fee_editor.input.setFixedHeight(shipping_control_height)
        self.shipping_fee_editor.setFixedSize(2 * shipping_control_height + 116, shipping_control_height + 4)
        shipping.setMinimumHeight(shipping_control_height + 24)
        shipping.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.shipping_fee = self.shipping_fee_editor.input
        self.focus_freight = self.shipping_fee.setFocus  # 새 화면은 자기 입력칸으로 바꿔 둔다.
        self.shipping_fee.setAccessibleName("선불 택배비 금액")
        shipping_row.addWidget(self.shipping_fee_editor)
        self.shipping_fee_unit = label("원")
        shipping_row.addWidget(self.shipping_fee_unit)
        self.shipping_status = label("", "deliveryCaption", True)
        self.shipping_status.setMinimumWidth(0)
        self.shipping_status.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        shipping_row.addWidget(self.shipping_status, 1)
        content.addWidget(shipping)
        self.workbench_total_rule = QFrame()
        self.workbench_total_rule.setObjectName("workbenchTotalRule")
        self.workbench_total_rule.setFixedHeight(3)
        content.addWidget(self.workbench_total_rule)
        self.workbench_summary = QFrame()
        self.workbench_summary.setObjectName("workbenchSummary")
        self.workbench_summary.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        summary = QHBoxLayout(self.workbench_summary)
        summary.setContentsMargins(16, 7, 16, 7)
        summary.setSpacing(12)
        summary.addWidget(workbench_icon("calculator", 40))
        summary.addWidget(label("합계", "workbenchSumTitle"))
        self.amount_detail = label("", "workbenchAmountDetail", True)
        summary.addWidget(self.amount_detail, 1)
        self.total = label("", "workbenchTotal")
        self.total.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        summary.addWidget(self.total)
        content.addWidget(self.workbench_summary)
        self.workbench_delivery_rule = QFrame()
        self.workbench_delivery_rule.setObjectName("workbenchTotalRule")
        self.workbench_delivery_rule.setFixedHeight(3)
        content.addWidget(self.workbench_delivery_rule)
        self.workbench_footer = QFrame()
        self.workbench_footer.setObjectName("workbenchFooter")
        footer = QHBoxLayout(self.workbench_footer)
        footer.setContentsMargins(16, 8, 16, 8)
        footer.setSpacing(12)
        self.build_delivery_tools(content, compact=True, document_content=document_content)
        self.delivery_heading.hide()

        self.workbench_original_area = QFrame()
        self.workbench_original_area.setObjectName("workbenchOriginalRequest")
        self.workbench_original_area.setStyleSheet(
            "QFrame#workbenchOriginalRequest{background:#222F29;border:1px solid #4E725C;border-radius:6px;}")
        original = QVBoxLayout(self.workbench_original_area)
        original.setContentsMargins(10, 6, 10, 6)
        original.setSpacing(4)
        original.addWidget(label("홈페이지 고객 요청사항", "deliverySectionTitle"))
        self.request_note_view = QPlainTextEdit(self.draft.get("requestNote", ""))
        self.request_note_view.setObjectName("workbenchOriginalText")
        self.request_note_view.setReadOnly(True)
        self.request_note_view.document().setDocumentMargin(0)
        self.request_note_view.setAccessibleName("홈페이지 고객 요청사항 원문")
        self.request_note_view.setPlaceholderText("고객이 남긴 요청사항이 없습니다.")
        self.request_note_view.setStyleSheet("border:0;background:transparent;padding:2px;")
        self.request_note_view.setFixedHeight(64 if large else 52)
        original.addWidget(self.request_note_view, 1)
        # Keep the original customer request visible between totals and delivery actions.
        content.insertWidget(content.indexOf(self.workbench_delivery_rule), self.workbench_original_area)
        self.workbench_original_area.setVisible(self.simple_request)
        self.workbench_scroll.setWidget(right)
        body.addWidget(self.workbench_scroll, 1)
        root.addLayout(body, 1)

        self.workbench_note_area = QWidget()
        notes = QVBoxLayout(self.workbench_note_area)
        notes.setContentsMargins(0, 4, 0, 0)
        notes.setSpacing(4)
        notes.addWidget(label("요청사항", "deliverySectionTitle"))
        self.note.setPlaceholderText("공식견적서 중요사항에 넣을 안내를 입력하세요")
        self.note.setAccessibleName("공식견적서 중요사항 · 판매자 입력")
        self.note.textChanged.connect(self.recalculate)
        self.note.textChanged.connect(lambda: self._workbench_notes_timer.start(0))
        notes.addWidget(self.note)
        document_content.addWidget(self.workbench_note_area)
        self.note.installEventFilter(self)
        self.workbench_original_area.installEventFilter(self)
        self.sms_button.installEventFilter(self)
        self.customer_scroll.viewport().installEventFilter(self)

        self.working_save_status = label("", "deliveryCaption", True)
        footer.addWidget(self.working_save_status, 1)
        self.save_working_button = button("임시저장", self.save_working_draft)
        self.save_working_button.setToolTip("이 PC에 임시저장하고 계속 수정합니다. 문자·메일 발송 후 견적완료까지 진행할 수 있습니다.")
        self.save_working_button.setVisible(not getattr(self, "confirmed_result", False))
        if self.items_only:
            self.save_working_button.setToolTip("수정 내용을 이 PC에만 임시저장합니다. 서버 반영은 ‘수정 저장’을 눌러주세요.")
        self.save_working_button.setEnabled(self.manager is not None)
        set_button_icon(self.save_working_button, "save", "#B9DCC4")
        footer.addWidget(self.save_working_button)
        self.close_button = button("닫기", self.reject)
        self.close_button.setMinimumWidth(64)
        footer.addWidget(self.close_button)
        self.confirm_button = button("견적완료",
                                     lambda: self.finish("save_manual" if self.manual_quote else "finalize"), True)
        self.confirm_button.setFixedWidth(180)
        self.confirm_button.setProperty("deliveryCompletion", True)
        self.confirm_button.setEnabled(self.request_status in ("", "신규"))
        set_button_icon(self.confirm_button, "check", "#ffffff")
        self.delivery_send_layout.addWidget(self.confirm_button)
        root.addWidget(self.workbench_footer)
        for item in self.draft["items"]:
            self.add_item(item)
        if self.manual_quote and not self.draft["items"]:
            self.add_item()
        row_height = self.items.verticalHeader().defaultSectionSize()
        table_header = self.items.horizontalHeader().height()
        self.items.setMinimumHeight(table_header + 5 * row_height + 4)
        self.shipping_cod.toggled.connect(self.recalculate)
        self.shipping_prepaid.toggled.connect(self.recalculate)
        self.shipping_fee.textChanged.connect(self.recalculate)
        self.apply_workbench_presentation()
        self._workbench_ready = True
        self.finished.connect(self.finish_workbench)
        self.recalculate()
        self.initial = self.raw_state()

    def apply_workbench_presentation(self):
        """A안: reparent existing editors/actions only; signals and collection indices stay intact.

        왼쪽은 고객 카드·공식견적서, 오른쪽은 견적 품목(택배비 포함)과 요청사항 두 칸,
        아래는 ① 고객에게 보내기 → ② 마무리 순서의 버튼줄입니다.
        """
        customer = self.customer_scroll.widget().layout()
        customer.setSpacing(12)
        customer.removeWidget(self.workbench_customer_heading)
        customer.removeItem(self.workbench_identity)
        info_card = QFrame()
        self.workbench_info_card = info_card
        info_card.setObjectName("card")
        info_layout = QVBoxLayout(info_card)
        info_layout.setContentsMargins(16, 16, 16, 16)
        info_layout.setSpacing(12)
        # 이름 첫 글자 원이 사람 아이콘을 대신합니다.
        for icon in self.workbench_customer_heading.findChildren(QLabel, "workbenchIcon"):
            icon.hide()
        name = str(self.draft.get("customerName") or "").strip()
        self.workbench_avatar = label(name[:1] or "고", "workbenchAvatar")
        self.workbench_avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.workbench_avatar.setFixedSize(48, 48)
        self.workbench_customer_heading.layout().insertWidget(0, self.workbench_avatar)
        if "customerName" in self.fields:
            self.fields["customerName"].textChanged.connect(
                lambda text: self.workbench_avatar.setText(text.strip()[:1] or "고"))
        info_layout.addWidget(self.workbench_customer_heading)
        phone = self.customer_values.get("연락처")
        if phone is not None:
            # 읽기 전용 연락처는 줄바꿈 없는 큰 번호와 복사 버튼으로 보여 줍니다.
            for widget in (self.customer_captions["연락처"], phone):
                self.workbench_identity.removeWidget(widget)
                widget.hide()
            info_layout.addWidget(self.build_workbench_phone_box(self.draft.get("customerPhone")))
        info_layout.addLayout(self.workbench_identity)
        customer.insertWidget(0, info_card)

        self.generate_quote_button.setText("견적서 PDF 생성")
        self.generate_quote_button.setProperty("role", "outline")
        self.document_buttons_layout.setStretch(0, 1)
        self.document_buttons_layout.setStretch(1, 0)

        # 판매자 요청사항: 고객 원문 옆, 주황 카드.
        self.workbench_document_area.layout().removeWidget(self.workbench_note_area)
        note_card = QFrame()
        self.workbench_note_card = note_card
        note_card.setObjectName("workbenchSellerNote")
        note_layout = QVBoxLayout(note_card)
        note_layout.setContentsMargins(16, 12, 16, 14)
        note_layout.addWidget(self.workbench_note_area)
        notes = self.workbench_note_area.layout()
        note_title = self.workbench_note_area.findChild(QLabel)
        note_title.setText("판매자 요청사항")
        note_title.setObjectName("workbenchSellerNoteTitle")
        notes.removeWidget(note_title)
        note_head = QHBoxLayout()
        note_head.setSpacing(8)
        note_head.addWidget(note_title)
        note_head.addStretch(1)
        note_head.addWidget(label("견적서 · 문자 · 메일에 들어가요", "workbenchSellerBadge"))
        notes.insertLayout(0, note_head)

        # 고객 요청사항: 홈페이지 원문, 수정 불가, 파랑 카드.
        original = self.workbench_original_area
        original.setStyleSheet("")
        self.request_note_view.setStyleSheet("")
        original.setMaximumHeight(16777215)
        original_layout = original.layout()
        original_layout.setContentsMargins(16, 12, 16, 14)
        original_layout.setSpacing(8)
        original_title = original.findChild(QLabel)
        original_title.setText("고객 요청사항")
        original_title.setObjectName("workbenchOriginalTitle")
        original_layout.removeWidget(original_title)
        original_head = QHBoxLayout()
        original_head.setSpacing(8)
        original_head.addWidget(original_title)
        original_head.addStretch(1)
        original_head.addWidget(label("홈페이지 원문 · 수정 불가", "workbenchOriginalBadge"))
        original_layout.insertLayout(0, original_head)

        # 견적 품목 카드: 주황 머리띠, 표, 택배비 줄을 한 카드에 둡니다.
        panel = self.workbench_items_panel
        panel.setObjectName("workbenchItemsCard")
        items_layout = panel.layout()
        items_layout.setContentsMargins(0, 0, 0, 0)
        items_layout.setSpacing(0)
        tools = items_layout.itemAt(0).layout()
        items_layout.removeItem(tools)
        items_layout.removeWidget(self.workbench_items_hint)
        band = QFrame()
        band.setObjectName("workbenchItemsHead")
        band_row = QHBoxLayout(band)
        band_row.setContentsMargins(16, 10, 16, 10)
        band_row.addLayout(tools)
        heading = tools.itemAt(0).widget().layout()
        self.workbench_items_count = label("", "workbenchItemsCount")
        heading.insertWidget(2, self.workbench_items_count)
        self.workbench_items_hint.setText("묘목명·규격·수량을 확인해주세요")
        self.workbench_items_hint.setWordWrap(False)
        heading.insertWidget(3, self.workbench_items_hint)
        self.add_item_button.setProperty("role", "itemAdd")
        self.remove_item_button.hide()
        items_layout.insertWidget(0, band)
        content = self.workbench_content_layout
        content.removeWidget(self.workbench_shipping)
        items_layout.addWidget(self.workbench_shipping)
        self.items.setAlternatingRowColors(True)
        panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        content.setStretch(0, 0)
        content.setSpacing(14)
        content.removeWidget(original)
        requests = QWidget()
        self.workbench_requests_row = requests
        request_row = QHBoxLayout(requests)
        request_row.setContentsMargins(0, 0, 0, 0)
        request_row.setSpacing(14)
        request_row.addWidget(original, 1)
        request_row.addWidget(note_card, 1)
        content.insertWidget(content.indexOf(panel) + 1, requests)
        content.addStretch(1)
        self.workbench_total_rule.hide()
        self.workbench_delivery_rule.hide()
        self.request_note_view.setFixedHeight(120)

        # 아래 버튼줄: 닫기 · 임시저장 | 합계 | ① 보내기 → ② 마무리
        self.workbench_footer.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        footer = self.workbench_footer.layout()
        footer.setContentsMargins(24, 12, 24, 12)
        footer.setSpacing(16)
        footer.removeWidget(self.working_save_status)
        footer.removeWidget(self.save_working_button)
        footer.removeWidget(self.close_button)
        information = QWidget()
        self.workbench_footer_information = information
        information_row = QHBoxLayout(information)
        information_row.setContentsMargins(0, 0, 0, 0)
        information_row.setSpacing(12)
        self.close_button.setProperty("role", "outline")
        self.close_button.setObjectName("workbenchCloseText")
        secondary_size = QSize(140, 48) if QApplication.instance().property("namufarmLargeFont") else QSize(124, 44)
        for control in (self.close_button, self.save_working_button):
            control.setProperty("footerSecondary", True)
            control.setFixedSize(secondary_size)
            control.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)
            information_row.addWidget(control, 0, Qt.AlignmentFlag.AlignVCenter)
        self.working_save_status.setWordWrap(True)
        self.working_save_status.setMaximumWidth(240)
        information_row.addWidget(self.working_save_status, 1)
        information_row.addStretch(1)
        self.workbench_summary.layout().removeWidget(self.amount_detail)
        self.workbench_summary.layout().removeWidget(self.total)
        self.workbench_summary.hide()
        summary = QWidget()
        amounts = QVBoxLayout(summary)
        amounts.setContentsMargins(0, 0, 0, 0)
        amounts.setSpacing(0)
        self.amount_detail.setObjectName("workbenchAmountDetail")
        self.amount_detail.setWordWrap(True)
        self.amount_detail.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        amounts.addWidget(self.amount_detail)
        amounts.addWidget(self.total)
        summary.setMinimumWidth(170)
        footer.addWidget(information, 1)
        delivery = self.delivery_send_layout.parent()
        if isinstance(delivery, QVBoxLayout):
            delivery.removeItem(self.delivery_send_layout)
        content.removeItem(self.delivery_tools_layout)
        self.delivery_send_layout.setSpacing(10)
        self.delivery_send_layout.removeWidget(self.confirm_button)
        actions = QWidget()
        self.workbench_footer_actions = actions
        action_row = QHBoxLayout(actions)
        action_row.setContentsMargins(0, 0, 0, 0)
        action_row.setSpacing(14)
        action_row.addWidget(summary)
        divider = QFrame()
        divider.setObjectName("workbenchFooterRule")
        divider.setFixedSize(1, 56)
        action_row.addWidget(divider)
        send = QVBoxLayout()
        send.setContentsMargins(0, 0, 0, 0)
        send.setSpacing(4)
        self.workbench_send_step = label("① 고객에게 보내기", "workbenchStepSend")
        send.addWidget(self.workbench_send_step)
        send.addLayout(self.delivery_send_layout)
        action_row.addLayout(send)
        arrow = label("→", "workbenchStepArrow")
        arrow.setAccessibleName("다음 단계")
        action_row.addWidget(arrow, 0, Qt.AlignmentFlag.AlignBottom)
        completion = QVBoxLayout()
        completion.setContentsMargins(0, 0, 0, 0)
        completion.setSpacing(4)
        self.workbench_done_step = label("② 마무리", "workbenchStepDone")
        completion.addWidget(self.workbench_done_step)
        self.confirm_button.setFixedWidth(200)
        completion.addWidget(self.confirm_button)
        self.completion_hint = label("전송 확인 후 누를 수 있어요", "workbenchCompletionHint")
        completion.addWidget(self.completion_hint)
        if self.items_only:
            self.workbench_send_step.hide()
            arrow.hide()
            self.workbench_done_step.setText("수정 마무리")
            self.completion_hint.hide()
        action_row.addLayout(completion)
        footer.addWidget(actions)
        self.shipping_status.setToolTip("후불이면 합계에 포함하지 않아요")

    def build_workbench_phone_box(self, value):
        """Read-only contact: one unbroken number and a copy button that never truncates."""
        box = QFrame()
        box.setObjectName("workbenchPhoneBox")
        row = QHBoxLayout(box)
        row.setContentsMargins(12, 8, 8, 8)
        row.setSpacing(8)
        text = QVBoxLayout()
        text.setSpacing(0)
        text.addWidget(label("연락처", "workbenchPhoneCaption"))
        number = phone_text(value) if value else ""
        self.workbench_phone = label(number or "미입력", "workbenchPhone")
        self.workbench_phone.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        self.workbench_phone.setAccessibleName("연락처")
        text.addWidget(self.workbench_phone)
        row.addLayout(text, 1)
        copy_button = QPushButton("복사")
        copy_button.setObjectName("workbenchPhoneCopy")
        copy_button.setAccessibleName("연락처 복사")
        copy_button.setEnabled(bool(number))
        copy_button.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
        self.workbench_phone_copy = copy_button

        def copy_phone():
            QApplication.clipboard().setText(number)
            copy_button.setText("복사됨")
            QTimer.singleShot(1500, copy_button, lambda: copy_button.setText("복사"))
        copy_button.clicked.connect(copy_phone)
        row.addWidget(copy_button, 0, Qt.AlignmentFlag.AlignVCenter)
        return box

    def set_workbench_items_count(self, items):
        if hasattr(self, "workbench_items_count"):
            quantity = sum(int(item.get("quantity") or 0) for item in items)
            self.workbench_items_count.setText(f"{len(items)}종 · {quantity:,}주")

    def update_completion_availability(self):
        if not hasattr(self, "completion_hint"):
            return
        if self.items_only:
            self.confirm_button.setEnabled(self.working_save_task is None)
            self.confirm_button.setToolTip("수정 내용을 저장하고 서버 반영 결과를 확인합니다.")
            self.completion_hint.hide()
            return
        if getattr(self, "confirmed_result", False):
            return
        state = self.delivery_state
        try:
            fingerprint = quote_delivery_fingerprint(self.collect())
            delivered = ((state.get("smsState") == "success" and state.get("smsQuoteFingerprint") == fingerprint)
                         or (bool(state.get("emailSentAt")) and state.get("emailQuoteFingerprint") == fingerprint))
        except UserError:
            delivered = False
        allowed = bool(delivered and not state.get("pendingDelivery") and not self.items_only
                       and self.request_status in ("", "신규"))
        self.confirm_button.setEnabled(allowed)
        self.completion_hint.setVisible(not allowed)
        self.confirm_button.setToolTip("현재 견적 전송이 확인되어야 완료할 수 있습니다." if not allowed else "견적완료")

    def save_working_draft(self):
        if not self.manager or self.working_save_task is not None:
            return
        try:
            self._working_snapshot = validate_working_draft(self.collect(False, working=True))
        except UserError as error:
            QMessageBox.warning(self, "임시저장", str(error))
            return
        self.setEnabled(False)
        self.working_save_status.setText("이 PC에 임시저장 중…")
        work = (lambda: self.manager.save_confirmed_working_draft(self.confirmed_edit_base, self._working_snapshot)) if self.items_only else (
            lambda: self.manager.save_working_draft(self._working_snapshot))
        task = Task(work, None, self)
        self.working_save_task = task
        task.completed.connect(self.working_draft_saved)
        task.start()

    @Slot(object, str, bool)
    def working_draft_saved(self, value, error, conflict):
        task = self.working_save_task
        if task is not None:
            task.wait()
            self.working_save_task = None
            task.deleteLater()
        self.setEnabled(True)
        if error:
            self.working_save_status.setText("저장 실패 · " + error)
            return
        self.draft = copy.deepcopy(self._working_snapshot)
        if not self.items_only:
            self.draft["workingCopy"] = True
        self.initial = self.raw_state()
        self.working_save_status.setText("이 PC에 임시저장 완료 · 서버 반영은 ‘수정 저장’을 눌러주세요." if self.items_only else
                                       "임시저장 완료 · 수정·발송 후 견적완료까지 진행할 수 있습니다.")

    def confirm_seller_freight(self, draft):
        """선불인데 0원이면 판매자가 부담하는 것이 맞는지 한 번 확인한다. 금액을 고치면 다시 묻는다."""
        if not self.workbench or not draft["isPrepaid"] or draft["shippingFee"]:
            self._seller_pays_freight = False
            return True
        if self._seller_pays_freight or getattr(self, "confirmed_result", False):
            return True
        if QMessageBox.question(self, "선불 택배비 0원",
                                "선불인데 택배비가 0원입니다.\n판매자가 택배비를 부담하는 견적이 맞나요?\n맞으면 고객 합계에 택배비를 더하지 않습니다.",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            self._seller_pays_freight = True
            return True
        self.focus_freight()
        return False

    def persist_shipping(self):
        """Prepare current inputs for PDF/messages without confirming the request."""
        try:
            draft = self.collect()
            if not self.confirm_seller_freight(draft):
                return False
            self.draft = draft
            return True
        except UserError as error:
            QMessageBox.warning(self, "견적 입력 확인", str(error))
            return False

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not getattr(self, "_workbench_ready", False) or self._workbench_closed:
            return
        fit_quote_density(self)
        large = bool(QApplication.instance().property("namufarmLargeFont"))
        self._workbench_fit_timer.start(0)
        compact = self.height() < 900
        if compact == getattr(self, "_workbench_compact", None):
            return
        self._workbench_compact = compact
        self.workbench_items_hint.setVisible(not compact)
        customer = self.customer_scroll.widget().layout()
        customer.setContentsMargins(16, 8 if compact else 12, 16, 8 if compact else 10)
        customer.setSpacing(8 if compact else 10)
        self.workbench_identity.setVerticalSpacing(8)

    def fit_workbench_rows(self):
        if not getattr(self, "_workbench_ready", False) or self._workbench_closed or not self.isVisible():
            return
        large = bool(QApplication.instance().property("namufarmLargeFont"))
        compact = self.width() < 1400
        rail_width = (360 if compact else 400) + (20 if large else 0)
        self.customer_scroll.setFixedWidth(rail_width)
        # A안: PDF 생성(넓게)과 미리보기(작게)를 한 줄에 둡니다.
        self.document_buttons_layout.setDirection(QBoxLayout.Direction.LeftToRight)
        caption_width = max(76, *(caption.sizeHint().width() for caption in self.customer_captions.values()))
        for caption in self.customer_captions.values():
            caption.setFixedWidth(caption_width)
        rail_margins = self.customer_scroll.widget().layout().contentsMargins()
        card_margins = self.workbench_info_card.layout().contentsMargins()
        value_width = max(80, self.customer_scroll.viewport().width() - rail_margins.left()
                          - rail_margins.right() - card_margins.left() - card_margins.right()
                          - caption_width - self.workbench_identity.horizontalSpacing())
        for value in self.customer_values.values():
            value.setMaximumWidth(value_width)
            value.setFixedHeight(value.heightForWidth(value_width))
        for action in (self.sms_button, self.email_button):
            action.title_label.setStyleSheet(f"font-size:{19 if large else 17}px;font-weight:700;")
            action.status_badge.setStyleSheet(f"font-size:{15 if large else 13}px;padding:2px 4px;")
            action.updateGeometry()
            action.refresh_symbol()
        footer = self.workbench_footer.layout()
        required_width = (self.workbench_footer_information.minimumSizeHint().width()
                          + self.workbench_footer_actions.minimumSizeHint().width() + 48)
        footer.setDirection(QBoxLayout.Direction.TopToBottom if self.width() < required_width
                            else QBoxLayout.Direction.LeftToRight)
        height = 68 if large else 64
        self.items.verticalHeader().setMinimumSectionSize(height)
        self.items.verticalHeader().setDefaultSectionSize(height)
        self.items.horizontalHeader().setFixedHeight(44)
        # 2027-01-02: 묘목은 최대 6줄까지 표가 늘어나고, 7줄부터는 표 안에서만 스크롤한다.
        # 아래 요청사항 두 칸은 고정 높이로 항상 보이게, 창이 낮으면 보이는 줄 수를 더 줄인다.
        max_rows = 6
        viewport = self.workbench_scroll.viewport().height()
        body = self.workbench_scroll.widget()
        if viewport > 0 and body is not None:
            others = body.sizeHint().height() - self.items.height()
            max_rows = max(3, min(6, (viewport - others - 48) // height))
        visible_rows = min(max_rows, max(3, self.items.rowCount()))
        self.items.setFixedHeight(44 + visible_rows * height + 4)
        self.items.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        # An Ignored policy drops the table from the card's size hint, so the Maximum-policy card
        # clipped every row below the header. The height is fixed here, so say so to the layout.
        self.items.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.align_workbench_notes()

    def showEvent(self, event):
        super().showEvent(event)
        if getattr(self, "_workbench_ready", False) and not self._workbench_closed:
            fit_quote_density(self)
            if not hasattr(self, "_workbench_compact"):
                self._workbench_compact = self.height() < 900
                self.workbench_items_hint.setVisible(not self._workbench_compact)
            self._workbench_fit_timer.start(0)

    @Slot(int)
    def finish_workbench(self, result):
        self._workbench_closed = True
        self._workbench_ready = False
        self._workbench_fit_timer.stop()
        self._workbench_notes_timer.stop()
        self.note.removeEventFilter(self)
        self.workbench_original_area.removeEventFilter(self)
        self.sms_button.removeEventFilter(self)
        self.customer_scroll.viewport().removeEventFilter(self)
        self.cleanup_generated_quote()

    def eventFilter(self, watched, event):
        if (getattr(self, "_workbench_ready", False) and not self._workbench_closed and
                event.type() in (QEvent.Type.Resize, QEvent.Type.Move) and watched in (
                self.note, self.workbench_original_area, self.sms_button,
                self.customer_scroll.viewport())):
            self._workbench_notes_timer.start(0)
            if watched is self.customer_scroll.viewport() and event.type() == QEvent.Type.Resize:
                self._workbench_fit_timer.start(0)
        return super().eventFilter(watched, event)

    def align_workbench_notes(self):
        if not getattr(self, "_workbench_ready", False) or self._workbench_closed:
            return
        height = 144 if QApplication.instance().property("namufarmLargeFont") else 120
        self.note.setFixedHeight(height)
        # 고객 원문과 판매자 요청사항 카드는 나란히 같은 높이로 둡니다.
        self.request_note_view.setFixedHeight(height)

    def edit_specification_cell(self, row, column):
        if column == 5:
            cell = self.items.item(row, column)
            if cell is not None and cell.flags() & Qt.ItemFlag.ItemIsEditable:
                self.items.editItem(cell)

    def add_item(self, item=None):
        is_new = not isinstance(item, dict)
        if is_new and self.items.rowCount() >= (50 if self.workbench else 100):
            QMessageBox.information(self, "묘목 추가", "견적 품목은 최대 50개까지 추가할 수 있습니다." if self.workbench else "견적 품목은 최대 100개까지 추가할 수 있습니다.")
            return
        item = copy.deepcopy(item) if isinstance(item, dict) else {"species": "", "specification": "", "quantity": 1, "unitPrice": 0, "unitCost": 0}
        if self.workbench and (is_new or not self.items_only) and not getattr(self, "confirmed_result", False) and not item.get("unitPrice"):
            item["unitPrice"] = 2000
        self.items.blockSignals(True)
        index = self.items.rowCount()
        self.items.insertRow(index)
        if self.workbench:
            number = QTableWidgetItem(str(index + 1))
            number.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
            number.setFlags(number.flags() & ~Qt.ItemFlag.ItemIsEditable)
            number.setData(Qt.ItemDataRole.UserRole, copy.deepcopy(item))
            self.items.setItem(index, 4, number)
            values = (item["species"], item["quantity"], f"{item['quantity'] * item['unitPrice']:,}")
            for column, value in enumerate(values):
                cell = QTableWidgetItem(str(value))
                cell.setTextAlignment((Qt.AlignmentFlag.AlignLeft if column == 0 else Qt.AlignmentFlag.AlignRight) | Qt.AlignmentFlag.AlignVCenter)
                if column == 2:
                    cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
                    amount_font = QFont("Consolas")
                    amount_font.setPixelSize(18 if QApplication.instance().property("namufarmLargeFont") else 16)
                    amount_font.setBold(True)
                    cell.setFont(amount_font)
                if column == 0:
                    cell.setToolTip(str(value))
                    font = cell.font()
                    font.setBold(False)
                    cell.setFont(font)
                elif column == 1:
                    font = cell.font()
                    font.setPixelSize(19 if QApplication.instance().property("namufarmLargeFont") else 17)
                    font.setBold(True)
                    cell.setFont(font)
                    cell.setTextAlignment(Qt.AlignmentFlag.AlignCenter)
                self.items.setItem(index, column, cell)
                if column == 0:
                    species_editor = SpeciesNameEditor(str(value), self.items)
                    species_editor.changed.connect(cell.setText)
                    species_editor.activated.connect(lambda target=cell: self.items.setCurrentItem(target))
                    species_editor.pick_requested.connect(lambda target=cell: self.choose_quote_species(target))
                    self.items.setCellWidget(index, 0, species_editor)
            price_editor = UnitPriceEditor(item["unitPrice"], self.items, compact=True, grouped=True)
            price_editor.changed.connect(self.recalculate)
            self.items.setCellWidget(index, 3, price_editor)
            specification = QTableWidgetItem(item_specification(item))
            specification.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            specification.setToolTip("홈페이지 희망 규격입니다. 클릭해서 입력하거나 수정할 수 있습니다.")
            self.items.setItem(index, 5, specification)
            if self.items.columnCount() > 6:
                remove = button("")
                remove.setProperty("role", "danger")
                remove.setToolTip("이 묘목 빼기")
                remove.setAccessibleName("이 묘목 빼기")
                set_button_icon(remove, "trash", TOKENS["danger"], 18)
                def remove_current(checked=False, target=number):
                    row = self.items.row(target)
                    if row >= 0:
                        self.items.setCurrentCell(row, 0)
                        self.ask_remove_item()
                remove.clicked.connect(remove_current)
                self.items.setCellWidget(index, 6, remove)
            self.items.setRowHeight(index, self.items.verticalHeader().defaultSectionSize())
        else:
            for column, key in enumerate(("species", "specification", "quantity", "unitPrice", "unitCost")):
                cell = QTableWidgetItem(str(item[key]))
                if column >= 2:
                    cell.setTextAlignment((Qt.AlignmentFlag.AlignLeft if column == 0 else Qt.AlignmentFlag.AlignRight) | Qt.AlignmentFlag.AlignVCenter)
                self.items.setItem(index, column, cell)
            amount = QTableWidgetItem("")
            amount.setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            amount.setFlags(amount.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.items.setItem(index, 5, amount)
            self.items.setItem(index, 6, QTableWidgetItem(item.get("remarks", "")))
        self.items.blockSignals(False)
        self.recalculate()
        if is_new:
            self.items.setCurrentCell(index, 0)
            if self.workbench:
                self.items.cellWidget(index, 0).input.setFocus()
            else:
                self.items.editItem(self.items.item(index, 0))

    def choose_quote_species(self, cell):
        self.items.setCurrentItem(cell)
        names = {self.items.item(row, 0).text().strip() for row in range(self.items.rowCount())}
        notice = "목록에 없는 묘목은 작업대에서 직접 입력할 수 있습니다."
        if self.manager is not None and hasattr(self.manager, "vault"):
            try:
                rows = NurseryStore(self.manager).read().get("species", [])
                names.update(row.get("speciesName", "") for row in rows
                             if not row.get("_deleted") and row.get("isActive", 1) == 1)
            except UserError as error:
                notice = "기본 묘목 목록만 보여드립니다. " + str(error)
        picker = QuoteSpeciesPicker(names, cell.text(), self, notice=notice)
        if picker.exec() == QDialog.DialogCode.Accepted and self.items.row(cell) >= 0:
            editor = self.items.cellWidget(self.items.row(cell), 0)
            if isinstance(editor, SpeciesNameEditor):
                editor.input.setText(picker.selected_name)
            cell.setText(picker.selected_name)

    def unit_price_editor(self, row):
        editor = self.items.cellWidget(row, 3) if self.workbench else None
        require(isinstance(editor, UnitPriceEditor), "판매 단가 입력칸을 확인해주세요.")
        return editor

    def set_unit_price(self, row, value):
        """Set one request item's unit price; future Excel lookup can call this."""
        self.unit_price_editor(row).set_value(value)

    def ask_remove_item(self):
        """고른 묘목을 빼기 전에 확인한다. 묘목명·규격을 적지 않은 새 줄은 바로 뺀다."""
        row = self.items.currentRow()
        if row < 0:
            return
        cell = lambda column: self.items.item(row, column).text().strip()
        number, name, spec, amount = self.items.item(row, 4), cell(0), cell(5), cell(2)
        if name or spec:
            detail = " · ".join(filter(None, (spec, cell(1) + "주" if cell(1) else "", amount + "원" if amount not in ("", "0") else "")))
            if QMessageBox.question(self, "묘목 빼기",
                                    f"{name or '묘목명 미입력'}" + (f"\n{detail}" if detail else "") + "\n이 묘목을 견적에서 뺄까요?",
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
        row = self.items.row(number)
        if row >= 0:
            self.items.setCurrentCell(row, 0)
            self.remove_item()

    def remove_item(self):
        index = self.items.currentRow()
        if index >= 0:
            self.items.removeRow(index)
            if self.workbench:
                self.items.blockSignals(True)
                for row in range(self.items.rowCount()):
                    self.items.item(row, 4).setText(str(row + 1))
                self.items.blockSignals(False)
            self.recalculate()

    def show_request_note(self):
        dialog = notice.CardDialog(self, "고객이 접수한 요청사항 원문", 620)
        layout = dialog.body
        layout.addWidget(dialog.text("고객이 접수한 요청사항 원문", "noticeTitle"))
        text = QPlainTextEdit(self.draft.get("requestNote", ""))
        text.setReadOnly(True)
        layout.addWidget(text)
        layout.addWidget(button("닫기", dialog.accept))
        dialog.exec()

    def raw_state(self):
        if self.workbench:
            item_state = [[self.items.item(r, 0).text(), self.items.item(r, 1).text(), self.unit_price_editor(r).text(), self.items.item(r, 5).text()]
                          for r in range(self.items.rowCount())]
        else:
            item_state = [[self.items.item(r, c).text() for c in (0, 1, 2, 3, 4, 6)] for r in range(self.items.rowCount())]
        fields = [field.text() for field in self.fields.values()]
        if self.workbench:
            fields += [self.shipping_fee.text(), self.shipping_prepaid.isChecked()]
        return (fields, self.note.toPlainText(), item_state,
                copy.deepcopy(self.draft["issuer"]))

    def reject(self):
        if self.working_save_task is not None:
            return
        if hasattr(self, "initial") and self.raw_state() != self.initial:
            message = ("견적을 저장하지 않고 작업대를 닫을까요?\n이미 발송한 문자·메일은 취소되지 않습니다."
                       if self.workbench else "저장하지 않은 입력을 버리고 닫을까요?")
            if QMessageBox.question(self, "작업대 닫기", message, QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
        super().reject()

    def collect(self, validate=True, *, working=False):
        draft = copy.deepcopy(self.draft)
        if self.workbench:
            if self.manual_quote:
                for key, field in self.fields.items():
                    draft[key] = field.text().strip()
                draft["customerPhone"] = draft["customerPhone"].replace("-", "").replace(" ", "")
                draft["receiverName"] = draft["customerName"]
            fee = self.shipping_fee.text().strip() or ("0" if working else "")
            prepaid = self.shipping_prepaid.isChecked()
            require(not prepaid or (fee.isascii() and fee.isdigit()), "선불 택배비를 0 이상의 정수로 입력해주세요.")
            draft.update(shippingFee=int(fee) if prepaid else 0, isPrepaid=prepaid,
                         taxAmount=draft.get("taxAmount", 0) if self.items_only else 0,
                         costConfirmed=draft.get("costConfirmed", False) if self.items_only else False,
                         items=[], note=self.note.toPlainText().strip())
            for row in range(self.items.rowCount()):
                species = self.items.item(row, 0).text().strip()
                quantity = self.items.item(row, 1).text().strip() or ("0" if working else "")
                price = self.unit_price_editor(row).text() or ("0" if working else "")
                require(quantity.isascii() and quantity.isdigit() and price.isascii() and price.isdigit(),
                        f"{row+1}번째 품목 수량·판매 단가를 정수로 입력해주세요.")
                original = self.items.item(row, 4).data(Qt.ItemDataRole.UserRole) or {}
                current = {**original, "species": species, "specification": self.items.item(row, 5).text().strip(),
                           "quantity": int(quantity), "unitPrice": int(price), "unitCost": original.get("unitCost", 0),
                           "remarks": ""}
                if original.get("remarks"):
                    current["legacyRemarks"] = original["remarks"]
                draft["items"].append(current)
            return validate_draft(draft) if validate else draft

        for key, field in self.fields.items():
            value = field.text().strip()
            if key in ("shippingFee", "taxAmount"):
                require(value.isascii() and value.isdigit(), "배송비와 세액을 0 이상의 정수로 입력해주세요.")
                value = int(value)
            draft[key] = value
        draft["customerPhone"] = draft["customerPhone"].replace("-", "").replace(" ", "")
        draft.update(note=self.note.toPlainText().strip(), isPrepaid=self.prepaid.isChecked(), costConfirmed=self.cost.isChecked(), items=[])
        for row in range(self.items.rowCount()):
            values = [self.items.item(row, c).text().strip() for c in range(5)]
            require(all(v.isascii() and v.isdigit() for v in values[2:]), f"{row+1}번째 품목 수량·단가를 정수로 입력해주세요.")
            draft["items"].append(dict(species=values[0], specification=values[1], quantity=int(values[2]), unitPrice=int(values[3]), unitCost=int(values[4]), remarks=self.items.item(row, 6).text().strip()))
        return validate_draft(draft) if validate else draft

    def recalculate(self, *args):
        if not hasattr(self, "items") or not hasattr(self, "total"):
            return
        if (self.workbench and hasattr(self, "working_save_status") and hasattr(self, "initial") and
                self.working_save_task is None and self.raw_state() != self.initial):
            self.working_save_status.setText("수정 중 · 임시저장을 눌러 보관하세요.")
        if self.workbench and hasattr(self, "add_item_button"):
            self.add_item_button.setEnabled(self.items.rowCount() < 50)
        if self.workbench and self.generated_quote_path:
            self.cleanup_generated_quote()
            self.preview_quote_button.setEnabled(False)
            self.generate_quote_button.setText("공식견적서 생성")
            self.quote_file_label.setText("공식 견적서 미생성")
        if self.workbench:
            prepaid = self.shipping_prepaid.isChecked()
            self.shipping_fee_editor.setEnabled(prepaid)
            self.shipping_fee_editor.setVisible(prepaid)
            self.shipping_fee_unit.setVisible(prepaid)
            self.shipping_fee.setEnabled(prepaid)
            self.shipping_status.setText("선불 · 합계 포함" if prepaid else "후불 · 별도")
        elif hasattr(self, "shipping_fee_editor"):
            self.shipping_fee_editor.setEnabled(self.prepaid.isChecked())
        invalid, draft = False, None
        try:
            draft = self.collect(False)
            self.items.blockSignals(True)
            if self.workbench:
                for row, item in enumerate(draft["items"]):
                    species_editor = self.items.cellWidget(row, 0)
                    raw_species = self.items.item(row, 0).text()
                    if isinstance(species_editor, SpeciesNameEditor) and species_editor.input.text() != raw_species:
                        species_editor.input.blockSignals(True)
                        species_editor.input.setText(raw_species)
                        species_editor.input.blockSignals(False)
                    self.items.item(row, 2).setText(f"{item['quantity'] * item['unitPrice']:,}")
                    self.items.item(row, 0).setToolTip(item['species'])
                    self.items.item(row, 5).setToolTip(
                        (item.get('specification', '') + "\n" if item.get('specification') else "") +
                        "클릭해서 규격을 입력하거나 수정할 수 있습니다.")
            else:
                for row, item in enumerate(draft["items"]):
                    self.items.item(row, 5).setText(f"{item['quantity'] * item['unitPrice']:,}")
            self.items.blockSignals(False)
            amount = draft_amounts(draft)
            if self.workbench:
                self.set_workbench_items_count(draft["items"])
            self.total.setText(f"{amount['total']:,}원" if self.workbench else f"합계 {amount['total']:,}원")
            if self.workbench:
                self.amount_detail.setText(f"총 수량 {amount['quantity']:,}주 · {quote_amount_detail(draft)}")
                self.freight_text = quote_freight_text(draft)
            else:
                self.amount_detail.setText(
                    f"{amount['quantity']:,}주   ·   공급가 {amount['supply']:,}원   ·   세액 {amount['tax']:,}원\n"
                    f"매입 원가 {amount['cost']:,}원"
                )
        except UserError:
            invalid = True
            if self.workbench and draft is not None:
                self.set_workbench_items_count(draft["items"])  # 다 뺐거나 단가가 비어도 종·수량은 실제와 맞춘다.
            self.total.setText("판매 단가를 입력해주세요")
            self.amount_detail.setText("판매 금액 = 수량 × 판매 단가" if self.workbench else "판매 금액은 수량 × 판매 단가로 계산합니다.")
        if self.workbench and self.total.property("invalid") != invalid:
            self.total.setProperty("invalid", invalid)
            self.total.style().unpolish(self.total)
            self.total.style().polish(self.total)
        if self.workbench and hasattr(self, "sms_status_badge"):
            if self.manual_quote:
                self.sms_button.setEnabled(bool(self.fields["customerPhone"].text().strip()))
                self.email_button.setEnabled(bool(self.fields["customerEmail"].text().strip()))
            self.update_delivery_badges()
            self.update_completion_availability()
            if self.items_only:
                for control in (self.sms_button, self.email_button):
                    control.setEnabled(False)
        if self.workbench and getattr(self, "_workbench_ready", False) and not self._workbench_closed:
            self._workbench_fit_timer.start(0)

    def edit_issuer(self):
        if self.workbench:
            return
        dialog = notice.CardDialog(self, "견적 발행자", 620)
        dialog.body.addWidget(dialog.text("견적 발행자", "noticeTitle"))
        cells = []
        fields = {}
        titles = ("상호", "사업자등록번호", "대표자", "주소", "연락처", "업태", "종목")
        for (key, value), title in zip(self.draft["issuer"].items(), titles):
            field = QLineEdit(value)
            fields[key] = field
            cells.append((title, field, 2 if title == "주소" else 1))
        dialog.form(cells)
        apply_button = button("적용", dialog.accept)
        apply_button.setProperty("tone", "main")
        dialog.body.addWidget(apply_button)
        if dialog.exec() == QDialog.DialogCode.Accepted:
            self.draft["issuer"] = {key: field.text().strip() for key, field in fields.items()}

    def preview(self):
        if self.workbench:
            return
        try:
            draft = self.collect()
            print_document(self, quote_html(draft), "나무팜_견적안_" + draft["id"][:8])
        except UserError as error:
            QMessageBox.warning(self, "견적 입력 확인", str(error))

    def finish(self, mode):
        try:
            require(mode in ("finalize", "confirm", "save_manual"), "견적 저장·확정 또는 판매 등록을 선택해주세요.")
            require(mode != "save_manual" or self.manual_quote, "직접 작성한 견적만 수기 견적으로 저장할 수 있습니다.")
            draft = self.collect()
            if not self.confirm_seller_freight(draft):
                return
            if mode == "save_manual":
                fingerprint = quote_delivery_fingerprint(draft)
                state = self.delivery_state
                delivered = not state.get("pendingDelivery") and ((state.get("smsState") == "success" and state.get("smsQuoteFingerprint") == fingerprint)
                             or (bool(state.get("emailSentAt")) and state.get("emailQuoteFingerprint") == fingerprint))
                draft["manualStatus"] = "견적발송완료" if delivered else "견적확정"
            if self.workbench and mode in ("finalize", "save_manual"):
                fingerprint = quote_delivery_fingerprint(draft)
                state = self.delivery_state
                delivered = not state.get("pendingDelivery") and ((state.get("smsState") == "success" and state.get("smsQuoteFingerprint") == fingerprint)
                             or (bool(state.get("emailSentAt")) and state.get("emailQuoteFingerprint") == fingerprint))
                if not delivered:
                    QMessageBox.warning(self, "고객 전달 확인", "문자 또는 메일을 먼저 보내 주세요.\n현재 견적의 전송이 완료되어야 견적완료할 수 있습니다.\n문자 결과확인 중이면 최종 전송 결과를 확인해 주세요.")
                    return
            if mode == "finalize" and QMessageBox.question(self, "견적 확정", "판매 단가와 합계를 확인했나요?\n확정하면 온라인 요청 상태가 '견적확정'으로 바뀌고 확정 견적으로 이동합니다.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            if mode == "confirm" and QMessageBox.question(self, "입금확인", "고객의 구매와 입금을 확인했나요?\n품목·수량·금액은 판매 등록 후 변경할 수 없습니다.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            self.draft, self.mode = draft, mode
            self.accept()
        except UserError as error:
            QMessageBox.warning(self, "견적 입력 확인", str(error))


class QuoteSmsDialog(DeliveryRecoveryTools, QDialog):
    """견적 문자 작성, 실제 발송, 최종 성공/실패 확인 팝업."""

    def __init__(self, draft, manager=None, parent=None, *, payment=False):
        super().__init__(parent)
        self.draft = copy.deepcopy(draft)
        self.manager = manager
        self.payment_notice = payment
        self.success_confirmed = False
        self._sender_ready = False
        try:
            self.delivery_state = (manager.payment_delivery_state(self.draft["id"]) if payment else
                                   manager.quote_delivery_state(self.draft["id"])) if manager else {}
        except Exception:
            self.delivery_state = {}
        self.profile_task = None
        self.send_task = None
        self.status_task = None
        self.poll_count = 0
        self.max_auto_polls = 20
        self.status_timer = QTimer(self)
        self.status_timer.setSingleShot(True)
        self.status_timer.setInterval(3000)
        self.status_timer.timeout.connect(self.check_status)

        self.setObjectName("quoteSmsDialog")
        self.setWindowTitle("입금확인 문자 보내기" if payment else "견적 문자 보내기")
        self.setSizeGripEnabled(True)

        screen = parent.screen() if parent is not None and hasattr(parent, "screen") else QApplication.primaryScreen()
        available = screen.availableGeometry() if screen else None
        if available:
            large = bool(QApplication.instance().property("namufarmLargeFont"))
            width = min(820 if large else 760, available.width() - 40)
            height = min(1160, max(720, int(available.height() * 0.96)))
            width = min(width, max(620, available.width() - 40))
            height = min(height, max(620, available.height() - 50))
            self.resize(width, height)
        else:
            self.resize(760, 960)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)
        layout.addWidget(work_window_header("입금확인 문자 보내기" if payment else "견적 문자 보내기",
                                            "sales" if payment else "quotes",
                                            f"{self.draft.get('customerName') or '고객'} · {self.quote_number()}"))
        self.steps = DeliverySteps(["문자 작성", "전송", "전달 확인"] + (["입금확인"] if payment else []))
        layout.addWidget(self.steps)

        self.recipient_name = label(self.draft.get("customerName") or "고객", wrap=True)
        self.recipient_phone = QLineEdit(self.draft.get("customerPhone", ""))
        self.recipient_phone.setMaxLength(20)
        self.recipient_phone.setAccessibleName("문자 수신 전화번호 · 수정 가능")
        self.recipient_phone.setPlaceholderText("수신 전화번호")
        self.recipient_phone.setToolTip("이번 문자 수신번호입니다. 원래 고객 연락처는 바뀌지 않습니다.")
        self.recipient_phone.textChanged.connect(self.recipient_changed)
        self.sender_phone = QLineEdit("발신 설정 확인 중…")
        self.sender_phone.setReadOnly(True)
        for field in (self.recipient_phone, self.sender_phone):
            field.setMinimumWidth(170)
        layout.addWidget(person_card(self.recipient_name, (("받는 번호 · 이번 문자만 수정", self.recipient_phone, 2),
                                                           ("보내는 방법", self.sender_phone, 2))))

        layout.addWidget(label("문자 내용", "emailSectionTitle"))
        self.message = QPlainTextEdit(self.default_message())
        self.message.setMinimumHeight(260)
        layout.addWidget(self.message, 1)

        self.status = DeliveryStatus("문자 전송 준비 중", self)
        layout.addWidget(self.status)

        actions = QHBoxLayout()
        actions.setSpacing(12)
        self.cancel_button = set_button_tier(button("닫기", self.reject), "quiet")
        self.check_button = QPushButton("결과 확인")
        self.check_button.setEnabled(not payment and bool(self.delivery_state.get("smsMessageId")))
        self.check_button.clicked.connect(self.check_status)
        self.send_button = QPushButton("문자 전송")
        self.send_button.setObjectName("smsSendPrimary")
        self.send_button.setEnabled(False)
        self.send_button.clicked.connect(self.send_sms)
        set_button_tier(self.send_button, "main")
        actions.addWidget(self.cancel_button)
        actions.addStretch()
        actions.addWidget(self.check_button)
        actions.addWidget(self.send_button)
        if payment:
            self.payment_confirm_button = set_button_tier(button("입금확인", self.confirm_payment, True), "main")
            self.payment_confirm_button.setEnabled(False)
            actions.addWidget(self.payment_confirm_button)
        self.setup_delivery_recovery(actions, "sms")
        layout.addLayout(actions)
        setup_delivery_reading(self, layout)

        QTimer.singleShot(0, self.load_profile)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        fit_delivery_message(self)

    def quote_number(self):
        return self.draft.get("requestReceiptNumber") or ("PCQ_" + self.draft["id"][:8])

    def default_message(self):
        if self.payment_notice:
            return payment_confirmation_message(self.draft)
        customer = self.draft.get("customerName") or "고객"
        lines = [
            f"{customer}님, 안녕하세요.",
            "",
            "나무팜농원입니다.",
            "요청하신 묘목 견적을 안내드립니다.",
            "",
            f"견적번호 : {self.quote_number()}",
            "",
        ]
        for index, item in enumerate(self.draft.get("items", []), 1):
            quantity = int(item["quantity"])
            amount = quantity * int(item["unitPrice"])
            lines.extend([
                f"품목{index} : {item['species']} {quantity:,}주",
                f"판매금액 : {amount:,}원",
            ])
            if item_specification(item):
                lines.append("규격 : " + item_specification(item))
            lines.append("")
        if self.draft.get("note", "").strip():
            lines.extend(["요청사항 : " + self.draft["note"].strip(), ""])
        total = draft_amounts(self.draft)["total"]
        shipping_line = "택배비 : " + freight_terms(self.draft)
        included = self.draft.get("isPrepaid") and not seller_pays_freight(self.draft)
        total_line = f"총금액 : {total:,}원" + (" (택배비 포함)" if included else "")
        lines.extend([
            shipping_line,
            total_line,
            "",
            payment_notice(self.draft),
            "",
            "감사합니다.",
        ])
        return "\n".join(lines).strip()

    def recipient_changed(self, _text=""):
        if not hasattr(self, "send_button"):
            return
        try:
            normalize_sms_recipient(self.recipient_phone.text())
            valid = True
        except UserError:
            valid = False
        idle = not (self.profile_task or self.send_task or self.status_task or self.delivery_state.get("pendingDelivery"))
        self.send_button.setEnabled(bool(self.manager and self._sender_ready and valid and idle))

    def load_profile(self):
        if self.restore_uncertain_delivery():
            return
        self.sender_phone.setText("휴대폰 Wi-Fi 우선")
        self._sender_ready = bool(self.manager)
        self.recipient_changed()
        self.status.setText("휴대폰 Wi-Fi 우선 · 연결 실패 시 SOLAPI 선택 가능" if self.manager else "PC 연결 필요")
        if (self.payment_notice and self.manager and self.delivery_state.get("smsState") == "success" and
                self.delivery_state.get("smsQuoteFingerprint") == quote_delivery_fingerprint(self.draft)):
            # 창을 닫은 사이 발송이 확인된 경우. 같은 문자를 또 보내지 않고 이어서 입금확인할 수 있다.
            self.payment_confirm_button.setEnabled(True)
            self.status.setText("문자 전송 성공 · 이미 보낸 문자입니다. 입금확인을 누르면 판매관리에 등록됩니다.")

    @Slot(object, str, bool)
    def profile_loaded(self, value, error, conflict):
        task = self.profile_task
        if task is not None:
            task.wait()
            self.profile_task = None
            task.deleteLater()
        if self.payment_notice:
            self.check_button.setEnabled(bool(self.delivery_state.get("smsMessageId")))
        if error:
            self.sender_phone.setText("확인 실패")
            self.status.setText("문자 전송 준비 실패 · " + error)
            self.send_button.setEnabled(False)
            return
        if not isinstance(value, dict) or value.get("configured") is not True:
            self.sender_phone.setText("설정 필요")
            self.status.setText("문자 전송 준비 실패 · 발신 설정이 필요합니다. 관리자 설정을 확인해주세요.")
            self.send_button.setEnabled(False)
            return

        sender = str(value.get("senderPhone") or "")
        self.sender_phone.setText(sender)
        self._sender_ready = bool(sender)
        self.recipient_changed()
        ready = self.send_button.isEnabled()
        # A previous send is not replayed as a success when this window opens.
        self.status.setText("문자 전송 가능" if ready else
                            "문자 전송 준비 실패 · 수신번호와 발신번호를 확인해주세요.")

    def send_sms(self):
        message = self.message.toPlainText().strip()
        if not message:
            self.status.setText("문자 전송 준비 실패 · 문자 내용을 입력해주세요.")
            QMessageBox.warning(self, "문자 확인", "문자 내용을 입력해주세요.")
            return
        if not self.manager or self.profile_task or self.send_task or self.status_task or self.restore_uncertain_delivery():
            return
        try:
            recipient = normalize_sms_recipient(self.recipient_phone.text())
        except UserError as error:
            self.status.setText("문자 전송 준비 실패 · " + str(error))
            self.recipient_phone.setFocus()
            return
        route = choose_phone_route(self, self.manager, "sms")
        if route is None:
            return
        self.status_timer.stop()
        self.poll_count = 0
        self.success_confirmed = False
        if self.payment_notice:
            self.payment_confirm_button.setEnabled(False)
        self.message.setEnabled(False)
        self.recipient_phone.setReadOnly(True)
        self.send_button.setEnabled(False)
        self.check_button.setEnabled(False)
        self.status.setText("문자 전송 중")
        send = self.manager.send_payment_sms if self.payment_notice else self.manager.send_quote_sms
        # The override changes only this dispatch, not the saved customer/quote fingerprint.
        def server_send():
            profile = self.manager.sms_profile()
            require(profile.get("configured") and profile.get("senderPhone"), "SOLAPI 발신 설정을 확인해주세요.")
            return send(self.draft, message, recipient_phone=recipient)
        task = Task((lambda: self.manager.send_lan_quote(self.draft, "sms", message,
                    recipient_phone=recipient, payment=self.payment_notice)) if route == "lan" else server_send, None, self)
        self.send_task = task
        task.completed.connect(self.sms_sent)
        task.start()

    @Slot(object, str, bool)
    def sms_sent(self, value, error, conflict):
        task = self.send_task
        if task is not None:
            task.wait()
            self.send_task = None
            task.deleteLater()
        if self.restore_uncertain_delivery():
            return
        if error:
            self.message.setEnabled(True)
            self.recipient_phone.setReadOnly(False)
            self.recipient_changed()
            self.check_button.setEnabled(bool(self.delivery_state.get("smsMessageId")))
            self.status.setText("문자 전송 실패 · " + error)
            return
        if not isinstance(value, dict):
            self.message.setEnabled(True)
            self.recipient_phone.setReadOnly(False)
            self.recipient_changed()
            self.check_button.setEnabled(bool(self.delivery_state.get("smsMessageId")))
            self.status.setText("문자 전송 결과 확인 필요 · 서버 응답을 확인하지 못했습니다. 결과 확인 후 재전송해주세요.")
            return

        self.delivery_state = dict(value.get("delivery") or {})
        self.sender_phone.setText(str(value.get("senderPhone") or self.sender_phone.text()))
        self.check_button.setEnabled(True)
        self.status.setText("문자 전송 결과 확인 중")
        self.status_timer.start()

    def check_status(self, checked=False):
        if not self.manager or self.profile_task or self.status_task or self.send_task:
            return
        if self.recovery_state().get("pendingDelivery"):
            self.check_uncertain_delivery()
            return
        if not self.delivery_state.get("smsMessageId"):
            self.status.setText("문자 전송 결과 확인 필요 · 확인할 발송 기록이 없습니다.")
            return
        self.check_button.setEnabled(False)
        self.status.setText("문자 전송 결과 확인 중")
        refresh = self.manager.refresh_payment_sms_status if self.payment_notice else self.manager.refresh_quote_sms_status
        task = Task(lambda: refresh(self.draft["id"]), None, self)
        self.status_task = task
        task.completed.connect(self.sms_status_checked)
        task.start()

    @Slot(object, str, bool)
    def sms_status_checked(self, value, error, conflict):
        task = self.status_task
        if task is not None:
            task.wait()
            self.status_task = None
            task.deleteLater()
        if error:
            self.check_button.setEnabled(True)
            self.status.setText("문자 전송 결과 확인 실패 · " + error + " · 결과 확인을 다시 눌러주세요.")
            return
        if not isinstance(value, dict):
            self.check_button.setEnabled(True)
            self.status.setText("문자 전송 결과 확인 실패 · 응답을 확인하지 못했습니다. 결과 확인을 다시 눌러주세요.")
            return

        self.delivery_state = dict(value)
        state = self.delivery_state.get("smsState", "")
        if state == "success":
            self.status_timer.stop()
            self.check_button.setEnabled(False)
            if self.payment_notice:
                if self.delivery_state.get("smsQuoteFingerprint") != quote_delivery_fingerprint(self.draft):
                    self.status.setText("문자 전송 성공 · 이전 주문 내용입니다. 현재 주문 금액으로 다시 전송해주세요.")
                    self.message.setEnabled(True)
                    self.send_button.setEnabled(True)
                    return
                self.payment_confirm_button.setEnabled(True)
                self.status.setText("문자 전송 성공 · 입금확인을 누르면 판매관리에 등록됩니다.")
            else:
                self.status.setText("문자 전송 성공")
            return
        if state == "failed":
            self.status_timer.stop()
            self.status.setText("문자 전송 실패" + (" · " + self.delivery_state["smsStatusMessage"] if self.delivery_state.get("smsStatusMessage") else ""))
            self.message.setEnabled(True)
            self.recipient_phone.setReadOnly(False)
            if not self._sender_ready:
                self.load_profile()
            else:
                self.recipient_changed()
            self.check_button.setEnabled(True)
            return

        self.poll_count += 1
        self.check_button.setEnabled(True)
        if self.poll_count < self.max_auto_polls:
            self.status.setText("문자 전송 결과 확인 중")
            self.status_timer.start()
        else:
            self.status.setText("문자 전송 결과 확인 중 · 자동 확인을 마쳤습니다. 결과 확인을 다시 눌러주세요.")

    def delivery_recovered(self, state):
        self.delivery_state = dict(state)
        self.message.setEnabled(True)
        if state.get("deliveryResolution") in ("not_found", "rejected", "dismissed"):
            self.recipient_phone.setReadOnly(False)
            self.check_button.setEnabled(False)
            self.load_profile()
            kept = state.get("deliveryResolution") == "not_found" and state.get("smsState") == "success"
            self.status.setText("이번 발송 취소 · 앞서 보낸 문자 기록 유지 · 다시 보내기 가능" if kept else
                                "발송 기록 없음 · 다시 보내기 가능" if state.get("deliveryResolution") == "not_found" else "발송 미완료 · 다시 보내기 가능")
        else:
            self.sms_status_checked(state, "", False)

    def confirm_payment(self):
        # Delivery success never registers a sale without this explicit click.
        if not self.payment_notice or self.profile_task or self.send_task or self.status_task:
            return
        if (self.recovery_state().get("pendingDelivery") or self.delivery_state.get("smsState") != "success" or
                self.delivery_state.get("smsQuoteFingerprint") != quote_delivery_fingerprint(self.draft)):
            return
        self.success_confirmed = True
        self.status_timer.stop()
        self.accept()

    def reject(self):
        if self.profile_task or self.send_task or self.status_task:
            self.status.setText("현재 문자 처리가 끝난 뒤 창을 닫아주세요.")
            return
        self.status_timer.stop()
        super().reject()


class QuoteEmailDialog(DeliveryRecoveryTools, QDialog):
    """메일 내용 확인과 실제 전송에 집중한 간결한 견적 메일 창."""

    SENDER_EMAIL = "ssanai91@gmail.com"

    def __init__(self, draft, manager=None, parent=None, attachment_path=None):
        super().__init__(parent)
        self.draft = copy.deepcopy(draft)
        self.manager = manager
        self.attachment_path = Path(attachment_path) if attachment_path else None
        self.delivery_state = {}
        self.success_confirmed = False
        self.profile_task = None
        self.send_task = None
        self.setObjectName("quoteEmailDialog")
        self.setWindowTitle("견적 메일 보내기")
        self.setSizeGripEnabled(True)

        screen = parent.screen() if parent is not None and hasattr(parent, "screen") else QApplication.primaryScreen()
        available = screen.availableGeometry() if screen else None
        if available:
            large = bool(QApplication.instance().property("namufarmLargeFont"))
            width = min(920 if large else 860, available.width() - 40)
            height = min(1160, max(720, int(available.height() * 0.96)))
            width = min(width, max(620, available.width() - 40))
            height = min(height, max(560, available.height() - 50))
            self.resize(width, height)
        else:
            self.resize(860, 960)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 20, 24, 20)
        layout.setSpacing(12)

        layout.addWidget(work_window_header("견적 메일 보내기", "quotes",
                                            f"{self.draft.get('customerName') or '고객'} · {self.quote_number()}"))

        self.steps = DeliverySteps(["메일 작성", "전송", "전송 확인"])
        layout.addWidget(self.steps)

        # 메일 수신인은 고객명을 기본으로 사용합니다.
        self.recipient_name = label(self.draft.get("customerName") or "고객", wrap=True)
        self.recipient_email = QLineEdit(self.draft.get("customerEmail", ""))
        self.recipient_email.setReadOnly(True)
        self.recipient_email.setMinimumWidth(0)
        self.sender_email = QLineEdit(self.SENDER_EMAIL)
        self.sender_email.setReadOnly(True)
        self.sender_email.setMinimumWidth(0)
        layout.addWidget(person_card(self.recipient_name, (("받는 메일", self.recipient_email, 3),
                                                           ("보내는 방법", self.sender_email, 2))))

        subject_row = QHBoxLayout()
        subject_row.setSpacing(12)
        subject_row.addWidget(label("제목", "emailSectionTitle"))
        self.subject = QLineEdit("묘목 견적 안내")
        self.subject.setMaxLength(160)
        subject_row.addWidget(self.subject, 1)
        layout.addLayout(subject_row)

        self.attachment_check = None
        if self.attachment_path is not None:
            attachment_row = QHBoxLayout()
            attachment_row.setSpacing(12)
            self.attachment_check = QCheckBox("공식견적서 PDF 첨부")
            self.attachment_check.setChecked(True)
            self.attachment_check.setEnabled(False)
            self.attachment_label = label(self.attachment_path.name, "quoteFileName", True)
            self.attachment_label.setToolTip(self.attachment_path.name)
            attachment_row.addWidget(self.attachment_check)
            attachment_row.addWidget(self.attachment_label, 1)
            layout.addLayout(attachment_row)
        else:
            layout.addWidget(label("첨부파일 없음 · 공식견적서는 작업대에서 생성할 수 있습니다.", "muted", True))

        layout.addWidget(label("메일 내용", "emailSectionTitle"))

        self.message = QPlainTextEdit(self.default_message())
        self.message.setMinimumHeight(420)
        layout.addWidget(self.message, 1)

        self.status = DeliveryStatus("메일 전송 준비 중", self)
        layout.addWidget(self.status)

        actions = QHBoxLayout()
        actions.setSpacing(12)
        self.cancel_button = set_button_tier(button("닫기", self.reject), "quiet")
        self.send_button = QPushButton("메일 전송")
        self.send_button.setObjectName("emailSendPrimary")
        self.send_button.setEnabled(False)
        self.send_button.clicked.connect(self.send_email)
        set_button_tier(self.send_button, "main")
        actions.addWidget(self.cancel_button)
        actions.addStretch()
        actions.addWidget(self.send_button)
        self.setup_delivery_recovery(actions, "email")
        actions.removeWidget(self.check_button)  # 문자 창과 같은 순서: 닫기 … 결과 확인, 전송
        actions.insertWidget(actions.indexOf(self.send_button), self.check_button)
        layout.addLayout(actions)
        setup_delivery_reading(self, layout)

        QTimer.singleShot(0, self.load_profile)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        fit_delivery_message(self)

    def quote_number(self):
        return self.draft.get("requestReceiptNumber") or ("PCQ_" + self.draft["id"][:8])

    def default_message(self):
        customer = self.draft.get("customerName") or "고객"
        item_lines = []
        for index, item in enumerate(self.draft.get("items", []), 1):
            quantity = int(item["quantity"])
            amount = quantity * int(item["unitPrice"])
            item_lines.extend([
                f"품목{index} : {item['species']} {quantity:,}주",
                f"판매금액 : {amount:,}원",
            ])
            if item_specification(item):
                item_lines.append("규격 : " + item_specification(item))
            item_lines.append("")
        if self.draft.get("note", "").strip():
            item_lines.extend(["요청사항 : " + self.draft["note"].strip(), ""])
        total = draft_amounts(self.draft)["total"]
        shipping_line = "택배비 : " + freight_terms(self.draft)
        included = self.draft.get("isPrepaid") and not seller_pays_freight(self.draft)
        total_line = f"총금액 : {total:,}원" + (" (택배비 포함)" if included else "")

        return "\n".join([
            f"{customer}님, 안녕하세요.",
            "",
            "나무팜농원입니다.",
            "요청하신 묘목 견적을 안내드립니다.",
            "",
            f"견적번호 : {self.quote_number()}",
            "",
            *item_lines,
            shipping_line,
            total_line,
            "",
            payment_notice(self.draft),
            "",
            "견적 내용을 확인하시고 궁금하신 사항은 편하게 연락 부탁드립니다.",
            "감사합니다.",
            "",
            "나무팜농원",
            "010-4446-0304 / 043-732-0980",
        ]).strip()

    def load_profile(self):
        if self.restore_uncertain_delivery():
            return
        self.sender_email.setText("휴대폰 Wi-Fi 우선")
        ready = bool(self.manager and self.recipient_email.text().strip())
        self.send_button.setEnabled(ready)
        if self.attachment_check is not None:
            self.attachment_check.setEnabled(ready)
        self.status.setText("휴대폰 Wi-Fi 우선 · 연결 실패 시 기존 Gmail 선택 가능" if ready else "고객 이메일과 PC 연결을 확인해주세요.")

    @Slot(object, str, bool)
    def profile_loaded(self, value, error, conflict):
        task = self.profile_task
        if task is not None:
            task.wait()
            self.profile_task = None
            task.deleteLater()
        if error:
            self.status.setText("메일 전송 준비 실패 · " + error)
            self.send_button.setEnabled(False)
            return
        if not isinstance(value, dict):
            self.status.setText("메일 전송 준비 실패 · 발신 설정 응답을 확인하지 못했습니다.")
            self.send_button.setEnabled(False)
            return
        sender = str(value.get("senderEmail") or "")
        if sender.lower() != self.SENDER_EMAIL.lower():
            self.status.setText(f"메일 전송 준비 실패 · 발신 계정을 확인해주세요. 현재 계정: {sender or '확인 불가'}")
            self.send_button.setEnabled(False)
            return
        self.sender_email.setToolTip(str(value.get("senderName") or "나무팜농원"))
        self.sender_email.setText(self.SENDER_EMAIL)
        try:
            quota = int(value.get("remainingDailyQuota", 0) or 0)
        except (TypeError, ValueError):
            quota = 0
        ready = bool(self.recipient_email.text().strip()) and quota > 0
        self.send_button.setEnabled(ready)
        if self.attachment_check is not None:
            self.attachment_check.setEnabled(ready)
        if not self.recipient_email.text().strip():
            self.status.setText("메일 전송 준비 실패 · 고객 이메일을 입력해주세요.")
        elif quota <= 0:
            self.status.setText("메일 전송 준비 실패 · 오늘 남은 메일 전송 한도가 없습니다.")
        else:
            self.status.setText(f"메일 전송 가능 · 오늘 남은 전송 한도 {quota:,}건")

    def plain_body(self):
        return self.message.toPlainText().strip()

    def html_body(self):
        message = html_escape(self.plain_body()).replace("\n", "<br>")
        return (
            "<div style='font-family:Arial,Malgun Gothic,sans-serif;color:#263e35;"
            "font-size:14px;line-height:1.75'>"
            f"{message}"
            "</div>"
        )

    def send_email(self):
        subject = self.subject.text().strip()
        message = self.message.toPlainText().strip()
        if not subject or not message:
            self.status.setText("메일 전송 준비 실패 · 메일 제목과 내용을 입력해주세요.")
            QMessageBox.warning(self, "메일 확인", "메일 제목과 내용을 입력해주세요.")
            return
        if not self.manager or self.profile_task or self.send_task or self.status_task or self.success_confirmed or self.restore_uncertain_delivery():
            return
        route = choose_phone_route(self, self.manager, "email")
        if route is None:
            return
        self.subject.setEnabled(False)
        self.message.setEnabled(False)
        self.send_button.setEnabled(False)
        self.cancel_button.setEnabled(False)
        self.status.setText("메일 전송 중")
        plain, html = self.plain_body(), self.html_body()
        attachment = self.attachment_path if self.attachment_check is not None and self.attachment_check.isChecked() else None
        if self.attachment_check is not None:
            self.attachment_check.setEnabled(False)
        def server_send():
            profile = self.manager.email_profile()
            require(profile.get("senderEmail", "").lower() == self.SENDER_EMAIL.lower() and
                    profile.get("remainingDailyQuota", 0) > 0, "Gmail 발신 설정과 전송 한도를 확인해주세요.")
            return self.manager.send_quote_email(self.draft, subject, plain, html, attachment_path=attachment)
        task = Task(
            (lambda: self.manager.send_lan_quote(self.draft, "email", plain, subject=subject, attachment_path=attachment))
            if route == "lan" else server_send, None, self
        )
        self.send_task = task
        # Keep status-log updates and dialog results on the GUI thread.
        task.completed.connect(self.email_sent)
        task.start()

    @Slot(object, str, bool)
    def email_sent(self, value, error, conflict):
        task = self.send_task
        if task is not None:
            task.wait()
            self.send_task = None
            task.deleteLater()
        if self.restore_uncertain_delivery():
            return
        if error:
            self.subject.setEnabled(True)
            self.message.setEnabled(True)
            self.cancel_button.setEnabled(True)
            self.send_button.setEnabled(True)
            if self.attachment_check is not None:
                self.attachment_check.setEnabled(True)
            self.status.setText("메일 전송 실패 · " + error)
            return
        if not isinstance(value, dict):
            self.subject.setEnabled(True)
            self.message.setEnabled(True)
            self.cancel_button.setEnabled(True)
            self.send_button.setEnabled(True)
            if self.attachment_check is not None:
                self.attachment_check.setEnabled(True)
            self.status.setText("메일 전송 결과 확인 필요 · 응답을 확인하지 못했습니다. 전송 내역을 확인해주세요.")
            return
        self.delivery_state = dict(value.get("delivery") or {})
        self.sender_email.setText(self.delivery_state.get("senderEmail") or self.SENDER_EMAIL)
        attached = bool(value.get("attachmentName"))
        self.success_confirmed = True
        self.status.setText("메일 전송 성공" + (" · 휴대폰에서 발송 확인" if self.delivery_state.get("senderEmail") == "연결 휴대폰" else "") + (" · 공식견적서 첨부" if attached else ""))
        self.subject.setReadOnly(True)
        self.subject.setEnabled(True)
        self.message.setReadOnly(True)
        self.message.setEnabled(True)
        self.cancel_button.setText("닫기")
        self.cancel_button.setEnabled(True)
        # Keep the result log visible; the parent receives Accepted when closed.

    def delivery_recovered(self, state):
        self.delivery_state = dict(state)
        self.check_button.setEnabled(False)
        if state.get("deliveryResolution") == "sent":
            # Recovery confirms the send, not the currently displayed PDF selection.
            self.email_sent({"delivery": state, "attachmentName": state.get("lanAttachmentName", "") if state.get("senderEmail") == "연결 휴대폰" else ""}, "", False)
        else:
            self.subject.setEnabled(True)
            self.message.setEnabled(True)
            self.load_profile()
            self.status.setText("발송 기록 없음 · 다시 보내기 가능" if state.get("deliveryResolution") == "not_found" else "발송 미완료 · 다시 보내기 가능")

    def reject(self):
        if self.profile_task or self.send_task or self.status_task:
            self.status.setText("현재 메일 처리가 끝난 뒤 창을 닫아주세요.")
            return
        if self.success_confirmed:
            self.accept()
        else:
            super().reject()

class QuoteDeliveryDialog(QuoteDialog):
    """Workbench-style review with explicit item editing and a separate payment step."""

    def __init__(self, draft, request_status, manager=None, delivery_state=None, parent=None,
                 payment_order=None):
        snapshot = seller_note_draft(draft)
        self.payment_registered = bool(snapshot.pop("paymentRegistered", False) or
                                       snapshot.get("quoteStatus") == "입금확인" or payment_order)
        self.confirmed_result = True
        self.original_quote = copy.deepcopy(snapshot)
        self.action_task = None
        self.payment_view = None
        self.local_changed = False
        super().__init__(snapshot, parent, request_status=request_status, manager=manager)
        self.setWindowTitle("확정견적 확인")
        self.findChild(QLabel, "workbenchTitle").setText("확정견적 확인")
        self.delivery_state = dict(delivery_state or self.delivery_state)
        for field in self.fields.values():
            field.setReadOnly(True)
        self.note.setReadOnly(self.payment_registered)
        self.note.setAccessibleName("공식견적서 중요사항 · 판매자 입력")
        self.save_note_button = button("요청사항 저장", lambda: self.save_confirmed_note())
        self.workbench_note_area.layout().addWidget(self.save_note_button)
        self.workbench_shipping.hide()
        self.delivery_heading.hide()
        self.workbench_items_hint.setText("확정 품목은 읽기 전용입니다. 변경하려면 묘목정보 수정을 눌러주세요.")
        self.add_item_button.clicked.disconnect()
        self.add_item_button.setText("묘목정보 수정")
        self.add_item_button.clicked.connect(self.edit_confirmed_items)
        self.remove_item_button.hide()
        self.confirm_button.clicked.disconnect()
        self.confirm_button.clicked.connect(self.receive_payment)
        self.payment_status = label("", "deliveryCaption", True)
        self.workbench_content_layout.addWidget(self.payment_status)
        self._render_confirmed_items()
        self._set_actions_enabled()
        self.recalculate()
        self.initial = self.raw_state()

    def _render_confirmed_items(self):
        # The final row is an audit of the quoted fee, never an editable order item.
        self.items.blockSignals(True)
        self.items.setRowCount(0)
        for index, item in enumerate(self.original_quote["items"]):
            self.items.insertRow(index)
            values = (item["species"], f"{item['quantity']:,}",
                      f"{item['quantity'] * item['unitPrice']:,}", f"{item['unitPrice']:,}",
                      str(index + 1), item_specification(item))
            for column, value in enumerate(values):
                cell = QTableWidgetItem(value)
                cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
                cell.setTextAlignment((Qt.AlignmentFlag.AlignLeft if column in (0, 5) else
                                       Qt.AlignmentFlag.AlignCenter if column in (1, 4) else
                                       Qt.AlignmentFlag.AlignRight) | Qt.AlignmentFlag.AlignVCenter)
                cell.setToolTip(value)
                self.items.setItem(index, column, cell)
        row = self.items.rowCount()
        self.items.insertRow(row)
        prepaid = bool(self.original_quote.get("isPrepaid"))
        fee = int(self.original_quote.get("shippingFee", 0) or 0) if prepaid else 0
        values = ("택배비 (견적 당시)", "", f"{fee:,}", "", "—",
                  SELLER_FREIGHT if prepaid and not fee else "선불 · 합계 포함" if prepaid else "후불 · 별도")
        for column, value in enumerate(values):
            cell = QTableWidgetItem(value)
            cell.setFlags(cell.flags() & ~Qt.ItemFlag.ItemIsEditable)
            cell.setBackground(QColor("#24392D"))
            cell.setTextAlignment((Qt.AlignmentFlag.AlignRight if column == 2 else
                                   Qt.AlignmentFlag.AlignLeft) | Qt.AlignmentFlag.AlignVCenter)
            self.items.setItem(row, column, cell)
        self.items.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        # No embedded text fields or +/- buttons in the review table.
        self.items.setItemDelegateForColumn(5, self.items.itemDelegate())
        self.items.set_column_layout(((4, 0, 44), (0, 3, 190), (5, 3, 140), (1, 0, 96),
                                      (3, 0, 116), (2, 0, 126)))
        self.items.blockSignals(False)
        self.fit_workbench_rows()

    def collect(self, validate=True):
        draft = copy.deepcopy(self.draft)
        draft.pop("paymentRegistered", None)
        if hasattr(self, "note"):
            draft["note"] = self.note.toPlainText().strip()
        return validate_draft(draft) if validate else draft

    def raw_state(self):
        return None  # Review is read-only; the separate editor saves explicitly.

    def recalculate(self, *args):
        if not hasattr(self, "shipping_fee") or not hasattr(self, "total"):
            return
        if self.generated_quote_path:
            self.cleanup_generated_quote()
            self.preview_quote_button.setEnabled(False)
            self.generate_quote_button.setText("공식견적서 생성")
            self.quote_file_label.setText("공식 견적서 미생성")
        self.shipping_fee_editor.setEnabled(False)
        self.shipping_fee.setEnabled(False)
        invalid = False
        try:
            current = self.collect(False)
            amount = draft_amounts(current)
            self.set_workbench_items_count(current["items"])
            self.total.setText(f"{amount['total']:,}원")
            self.amount_detail.setText(f"총 수량 {amount['quantity']:,}주 · {quote_amount_detail(current)}")
            self.freight_text = quote_freight_text(current)
        except UserError:
            invalid = True
            self.total.setText("택배비를 확인해주세요")
        self.total.setProperty("invalid", invalid)
        self.total.style().unpolish(self.total)
        self.total.style().polish(self.total)
        if hasattr(self, "sms_status_badge"):
            self.update_delivery_badges()

    def _set_actions_enabled(self):
        idle = self.action_task is None
        editable = idle and not self.payment_registered and self.manager is not None
        self.add_item_button.setEnabled(editable)
        self.note.setReadOnly(not editable)
        self.save_note_button.setEnabled(editable)
        self.confirm_button.setEnabled(editable)
        self.confirm_button.setText("입금확인 완료" if self.payment_registered else "입금확인")
        self.completion_hint.setText("실제 입금을 확인해주세요")
        self.completion_hint.setVisible(not self.payment_registered)
        self.shipping_cod.setEnabled(False)
        self.shipping_prepaid.setEnabled(False)
        self.shipping_fee_editor.setEnabled(False)
        self.shipping_fee.setEnabled(False)
        self.sms_button.setEnabled(editable and bool(self.draft.get("customerPhone")))
        self.email_button.setEnabled(editable and bool(self.draft.get("customerEmail")))
        self.generate_quote_button.setEnabled(idle)
        self.preview_quote_button.setEnabled(idle and bool(self.generated_quote_path))
        self.close_button.setEnabled(idle)

    def _run_action(self, text, work, completed):
        if self.action_task is not None:
            return
        self.payment_status.setText(text)
        self.action_progress = ProcessingDialog(self, "확정견적 처리 중", text)
        self.action_progress.show()
        self.action_task = Task(work, None, self, progress_source=self.manager)
        self.action_task.progress.connect(self.action_progress.status.setText)
        self.action_task.completed.connect(completed)
        self._set_actions_enabled()
        self.action_task.start()

    def _finish_action(self, error):
        task = self.action_task
        if task is not None:
            task.wait()
            self.action_progress.finish()
            self.action_task = None
            task.deleteLater()
        self._set_actions_enabled()
        if error:
            self.payment_status.setText(error)
            QMessageBox.warning(self, "확정견적 처리", error)
            return False
        return True

    def open_sms(self):
        self._open_confirmed_delivery("sms")

    def open_email(self):
        self._open_confirmed_delivery("email")

    def _open_confirmed_delivery(self, channel):
        if self.payment_registered or self.action_task is not None or self.manager is None:
            return
        if self.note.toPlainText().strip() != self.original_quote.get("note", "").strip():
            self.save_confirmed_note(then_delivery=channel)
            return
        if channel == "sms":
            QuoteDeliveryTools.open_sms(self)
        else:
            QuoteDeliveryTools.open_email(self)

    def save_confirmed_note(self, then_payment=False, then_delivery=None):
        if self.payment_registered or self.action_task or self.manager is None:
            return
        try:
            self._pending_note_edit = self.collect()
        except UserError as error:
            QMessageBox.warning(self, "요청사항 저장", str(error))
            return
        self._notes_then_payment = then_payment
        self._notes_then_delivery = then_delivery
        updated = copy.deepcopy(self._pending_note_edit)
        self._run_action("판매자 요청사항을 저장하고 반영 결과를 확인하고 있습니다…",
                         lambda: self.manager.save_draft(updated), self._note_saved)

    @Slot(object, str, bool)
    def _note_saved(self, value, error, conflict):
        if not self._finish_action(error):
            return
        self.original_quote = copy.deepcopy(self._pending_note_edit)
        self.draft = copy.deepcopy(self.original_quote)
        self.local_changed = True
        self.recalculate()
        self.payment_status.setText("판매자 요청사항을 저장했습니다.")
        if self._notes_then_payment:
            self.receive_payment()
        elif self._notes_then_delivery:
            self._open_confirmed_delivery(self._notes_then_delivery)

    def edit_confirmed_items(self):
        if self.payment_registered or self.action_task or self.manager is None:
            return
        snapshot = self.collect(False)
        saved = self.manager.confirmed_working_draft(snapshot["id"])
        restored = False
        if saved:
            changed = saved.get("base") != self.original_quote
            message = "이 PC에 임시저장한 수정 내용을 불러올까요?\n서버 반영은 ‘수정 저장’을 눌러야 합니다."
            if changed:
                message += "\n\n임시저장 이후 원본 견적이 바뀌었습니다. 불러온 품목·택배비·요청사항을 최신 내용과 확인해주세요."
            if QMessageBox.question(self, "임시저장한 수정본", message,
                                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                    QMessageBox.StandardButton.No if changed else QMessageBox.StandardButton.Yes) == QMessageBox.StandardButton.Yes:
                for key in ("items", "shippingFee", "isPrepaid", "note"):
                    snapshot[key] = copy.deepcopy(saved["draft"][key])
                restored = True
        editor = QuoteDialog(snapshot, self, request_status=self.request_status,
                             manager=self.manager, items_only=True)
        editor.confirmed_edit_base = copy.deepcopy(self.original_quote)
        editor.setWindowTitle("확정견적 묘목정보 수정")
        editor.findChild(QLabel, "workbenchTitle").setText("묘목정보 수정")
        for field in editor.fields.values():
            field.setReadOnly(True)
        editor.note.setReadOnly(False)
        editor.shipping_fee.setText(str(snapshot["shippingFee"]))
        editor.sms_button.hide()
        editor.email_button.hide()
        editor.delivery_heading.hide()
        editor.recalculate()
        editor.confirm_button.clicked.disconnect()
        editor.confirm_button.setText("수정 저장")
        editor.confirm_button.setEnabled(True)
        if restored:
            editor.working_save_status.setText("PC 임시저장본을 불러왔습니다. 서버 반영은 ‘수정 저장’을 눌러주세요.")

        def save_items():
            try:
                edited = copy.deepcopy(self.original_quote)
                values = editor.collect()
                if not editor.confirm_seller_freight(values):
                    return
                for key in ("items", "shippingFee", "isPrepaid", "note"):
                    edited[key] = values[key]
                editor.draft = validate_draft(edited)
                editor.accept()
            except UserError as error:
                QMessageBox.warning(editor, "묘목정보 확인", str(error))

        editor.confirm_button.clicked.connect(save_items)
        if getattr(self, "modern_attach", None):
            self.modern_attach(editor)
        if editor.exec() != QDialog.DialogCode.Accepted:
            return
        updated = copy.deepcopy(editor.draft)
        self._pending_item_edit = updated
        self._run_action("묘목정보·택배비·요청사항을 저장하고 반영 결과를 확인하고 있습니다…",
                         lambda: self.manager.save_draft(updated), self._items_saved)

    @Slot(object, str, bool)
    def _items_saved(self, value, error, conflict):
        if not self._finish_action(error):
            return
        cleanup_notice = ""
        try:
            self.manager.clear_confirmed_working_draft(self.original_quote)
        except Exception:
            cleanup_notice = " PC 임시저장본 정리는 완료하지 못해 그대로 보관합니다."
        self.original_quote = copy.deepcopy(self._pending_item_edit)
        self.draft = copy.deepcopy(self.original_quote)
        self.local_changed = True
        self.note.blockSignals(True)
        self.note.setPlainText(self.draft.get("note", ""))
        self.note.blockSignals(False)
        self._render_confirmed_items()
        self.recalculate()
        self.payment_status.setText("묘목정보·택배비·판매자 요청사항을 저장했습니다." + cleanup_notice)

    def receive_payment(self):
        if self.payment_registered or self.action_task or self.manager is None:
            return
        if self.note.toPlainText().strip() != self.original_quote.get("note", "").strip():
            self.save_confirmed_note(then_payment=True)
            return
        try:
            self._payment_draft = self.collect()
        except UserError as error:
            QMessageBox.warning(self, "입금확인", str(error))
            return
        sms = QuoteSmsDialog(self._payment_draft, self.manager, self, payment=True)
        if sms.exec() != QDialog.DialogCode.Accepted or not sms.success_confirmed:
            sent = (sms.delivery_state.get("smsState") == "success" and
                    sms.delivery_state.get("smsQuoteFingerprint") == quote_delivery_fingerprint(self._payment_draft))
            self.payment_status.setText("문자 발송 완료 · 입금확인을 누르지 않아 판매 등록하지 않았습니다." if sent else
                                        "입금확인 문자 전송이 완료되지 않아 판매 등록하지 않았습니다.")
            return
        self._run_action("입금확인과 판매 등록을 처리하고 서버 반영 결과를 확인하고 있습니다…",
                         lambda: self.manager.confirm_received_payment(self._payment_draft, sms_required=True),
                         self._payment_saved)

    @Slot(object, str, bool)
    def _payment_saved(self, value, error, conflict):
        if not self._finish_action(error):
            return
        self.payment_view = value
        if value.get("copyError"):
            QMessageBox.warning(self, "입금확인 처리 결과", value["copyError"])
        else:
            QMessageBox.information(self, "입금확인 완료", value.get("transferNotice") or "입금확인과 판매 등록 처리를 완료했습니다.")
        self.accept()

    def reject(self):
        if self.action_task is not None:
            return
        if self.note.toPlainText().strip() != self.original_quote.get("note", "").strip():
            if QMessageBox.question(
                    self, "요청사항 확인", "저장하지 않은 요청사항을 버리고 닫을까요?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
        QDialog.reject(self)


def customer_status_text(status):
    return {
        "구매확정": "입금확인",
        "배송확인": "입금확인",
        "판매완료": "배송완료",
        "주문취소": "구매취소",
    }.get(status, status)


def draft_quote_number(draft):
    return draft.get("requestReceiptNumber") or ("PCQ_" + draft["id"][:8])


def draft_quote_sort_key(draft):
    """Stable quote-number ordering; created/id are deterministic tie breakers."""
    return (
        draft_quote_number(draft).casefold(),
        int(draft.get("createdAt", 0) or 0),
        str(draft.get("id", "")),
    )


class CustomerOrderDialog(QDialog):
    """판매 품목은 조회하고 배송정보·메모를 로컬에서 관리하는 팝업."""

    def __init__(self, row, parent=None):
        super().__init__(parent)
        self.row = copy.deepcopy(row)
        self.meta = self.row["metadata"]
        self.order = self.row["private"]["order"]
        # The issued quote preserves the customer's words independently of shipping edits.
        try:
            document = json.loads(self.row["private"].get("quoteDocumentJson") or "{}")
        except (ValueError, TypeError):
            document = {}
        request_note = document.get("customerRequestNote", "") if isinstance(document, dict) else ""
        if not isinstance(request_note, str):
            request_note = ""
        source = self.order.get("sourceRequestId")
        if not request_note and source and parent is not None:
            request = next((r for r in getattr(parent, "data", {}).get("requests", [])
                            if r["requestId"] == source), None)
            if request:
                request_note = request.get("personal", {}).get("message", "")
        self.mode = ""
        self.collected_fields = None
        self.setObjectName("quoteWorkbench")
        self.setWindowTitle("판매관리 · 고객·배송 정보")
        self.setSizeGripEnabled(True)
        large = bool(QApplication.instance().property("namufarmLargeFont"))
        identity_height = 48 if large else 44
        self.setProperty("category", "sales")
        self.setStyleSheet(quote_workbench_style(large, "sales") + """
QDialog#quoteWorkbench QLabel#workbenchCaption{padding:4px 8px;}
QDialog#quoteWorkbench QLineEdit#workbenchCustomerInput{min-height:@input@px;padding:4px 8px;}
QDialog#quoteWorkbench QLineEdit#workbenchCustomerInput:focus{padding:3px 7px;}
QDialog#quoteWorkbench QPushButton{min-height:36px;padding:0 12px;}
QDialog#quoteWorkbench QPushButton[deliveryCompletion="true"]{min-height:52px;max-width:400px;font-size:18px;border-radius:12px;}
QDialog#quoteWorkbench QPushButton#salesSaveButton{min-height:48px;}
QDialog#quoteWorkbench QPushButton#workbenchPhoneCopy{min-height:0;min-width:72px;}
QDialog#quoteWorkbench QFrame#workbenchSummary{background:#202B25;border:0;border-top:1px solid #4E725C;border-bottom-left-radius:14px;border-bottom-right-radius:14px;}
QDialog#quoteWorkbench QLabel#salesTotal{font-size:@freight@px;font-weight:700;color:#9DDFB4;}
QDialog#quoteWorkbench #workbenchShipping QLabel#workbenchSectionTitle{color:#9DDFB4;}
QDialog#quoteWorkbench QWidget#workbenchCustomerRail QLineEdit#workbenchCustomerInput{min-height:@identity@px;padding:6px 8px;}
QDialog#quoteWorkbench QWidget#workbenchCustomerRail QLineEdit#workbenchCustomerInput:focus{padding:5px 7px;}
QDialog#quoteWorkbench QWidget#workbenchCustomerRail QLineEdit#workbenchCustomerInput[customerName="true"]{font-size:@namefont@px;font-weight:600;}
QDialog#quoteWorkbench QFrame#workbenchShipping{background:#202328;border:1px solid #4E725C;border-radius:14px;}
QDialog#quoteWorkbench QLabel#salesShippingFee{font-size:@freight@px;font-weight:600;color:#B9DCC4;}
QDialog#quoteWorkbench[compactLayout="true"] QFrame#workbenchShipping QLineEdit#workbenchCustomerInput{font-size:@shipfont@px;min-height:22px;padding:3px 6px;}
QDialog#quoteWorkbench[compactLayout="true"] QFrame#workbenchShipping QLineEdit#workbenchCustomerInput:focus{padding:2px 5px;}
QDialog#quoteWorkbench[compactLayout="true"] QFrame#workbenchShipping QPushButton{font-size:@shipfont@px;min-height:28px;padding:0 8px;}
QDialog#quoteWorkbench[compactLayout="true"] QFrame#workbenchShipping QLabel#workbenchCaption{font-size:@shipfont@px;padding:3px 6px;}
QDialog#quoteWorkbench[compactLayout="true"] QFrame#workbenchShipping QLabel#workbenchSectionTitle{font-size:16px;}
""".replace("@input@", "28" if large else "26").replace("@identity@", "34" if large else "30").replace("@freight@", "22" if large else "20").replace("@shipfont@", "16" if large else "14").replace("@namefont@", "24" if large else "22"))
        screen = parent.screen() if parent is not None and hasattr(parent, "screen") else QApplication.primaryScreen()
        if screen:
            available = screen.availableGeometry()
            width = min(1580, max(480, available.width() - 40))
            height = min(1000, int(available.height() * .95), available.height() - 48)
            self.setMinimumSize(min(960, width), min(600, height))
            self.resize(width, height)
        else:
            self.resize(1580, 980)
            self.setMinimumSize(960, 600)

        def icon(name, size=26, color="#B9DCC4"):
            widget = QLabel()
            widget.setFixedSize(size, size)
            widget.setPixmap(ui_icon(name, color).pixmap(QSize(size, size), self.devicePixelRatioF()))
            return widget

        def section(title, name):
            widget = QWidget()
            heading = QHBoxLayout(widget)
            heading.setContentsMargins(0, 0, 0, 0)
            heading.setSpacing(10)
            heading.addWidget(icon(name))
            heading.addWidget(label(title, "workbenchSectionTitle"))
            heading.addStretch(1)
            return widget

        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        header = QFrame()
        header.setObjectName("workbenchHeader")
        heading = QHBoxLayout(header)
        # 견적 작업대와 같은 머리띠: 업무 칩 · 고객명 · 판매번호 · 단계 · 닫기 (판매관리는 초록).
        header.setMinimumHeight(72)
        heading.setContentsMargins(16, 8, 16, 8)
        heading.setSpacing(16)
        heading.addWidget(label("판매관리", "workbenchTitle"))
        heading.addWidget(label(self.order.get("customerName") or "고객", "workbenchBrand"))
        reference = label("판매번호  " + sale_number(self.row), "workbenchReference", True)
        reference.setMinimumWidth(0)
        reference.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        reference.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        heading.addWidget(reference, 1)
        close_mark = button("✕", self.reject)
        close_mark.setObjectName("workbenchClose")
        close_mark.setAccessibleName("판매관리 창 닫기")
        close_mark.setToolTip("닫기")
        close_mark.setFixedSize(44, 44)
        heading.addWidget(close_mark)
        root.addWidget(header)

        body = QHBoxLayout()
        body.setContentsMargins(0, 0, 0, 0)
        body.setSpacing(0)
        customer_scroll = QScrollArea()
        self.customer_scroll = customer_scroll
        customer_scroll.setObjectName("workbenchCustomerScroll")
        customer_scroll.setWidgetResizable(True)
        customer_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        customer_scroll.setMinimumWidth(360 if large else 340)
        customer_scroll.setMaximumWidth(520 if large else 480)
        rail = QWidget()
        rail.setObjectName("workbenchCustomerRail")
        customer = QVBoxLayout(rail)
        customer.setContentsMargins(16, 12, 16, 10)
        customer.setSpacing(10)
        customer_heading = QWidget()
        customer_title = QHBoxLayout(customer_heading)
        customer_title.setContentsMargins(0, 0, 0, 0)
        customer_title.setSpacing(8)
        avatar = label((str(self.order.get("customerName") or "").strip()[:1] or "고"), "workbenchAvatar")
        avatar.setAlignment(Qt.AlignmentFlag.AlignCenter)
        avatar.setFixedSize(48, 48)
        customer_title.addWidget(avatar)
        customer_title.addWidget(label("고객 정보", "workbenchCustomerTitle"))
        customer_title.addStretch(1)
        customer.addWidget(customer_heading)
        rule = QFrame()
        rule.setObjectName("workbenchCustomerHeadingRule")
        rule.setFixedHeight(2)
        customer.addWidget(rule)
        self.customer_fields = {}

        def field(name, caption):
            edit = QLineEdit(str(self.order.get(name, "") or ""))
            edit.setObjectName("workbenchCustomerInput")
            edit.setProperty("customerName", name == "customerName")
            edit.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            edit.setAccessibleName(caption)
            edit.setMinimumWidth(0)
            edit.setMaxLength({"customerEmail": 254, "roadAddress": 300, "detailAddress": 300,
                               "receiverName": 100, "customerName": 50, "customerPhone": 20, "zipNo": 10}[name])
            self.customer_fields[name] = edit
            return edit

        identity = QGridLayout()
        identity.setHorizontalSpacing(8)
        identity.setVerticalSpacing(4)
        identity.setColumnStretch(1, 1)
        identity.setColumnMinimumWidth(0, 84 if large else 76)

        def identity_caption(text):
            caption = label(text, "workbenchCaption")
            caption.setMinimumHeight(identity_height)
            return caption

        for index, (name, caption) in enumerate((("customerName", "고객명"), ("customerPhone", "연락처"),
                                                  ("customerEmail", "이메일"))):
            identity.addWidget(identity_caption(caption), index, 0)
            edit = field(name, caption)
            edit.setMinimumHeight(identity_height)
            if name == "customerPhone":
                # 연락처는 입력칸 옆 복사 버튼으로 바로 옮겨 적을 수 있게 합니다.
                phone_row = QHBoxLayout()
                phone_row.setContentsMargins(0, 0, 0, 0)
                phone_row.setSpacing(6)
                phone_row.addWidget(edit, 1)
                copy_phone = QPushButton("복사")
                copy_phone.setObjectName("workbenchPhoneCopy")
                copy_phone.setAccessibleName("연락처 복사")
                copy_phone.setFixedHeight(identity_height)

                def copy_current_phone(checked=False, source=edit, target=copy_phone):
                    QApplication.clipboard().setText(phone_text(source.text().strip()))
                    target.setText("복사됨")
                    QTimer.singleShot(1500, target, lambda: target.setText("복사"))
                copy_phone.clicked.connect(copy_current_phone)
                phone_row.addWidget(copy_phone)
                identity.addLayout(phone_row, index, 1)
                continue
            identity.addWidget(edit, index, 1)
        if self.row["private"].get("quoteDocumentJson"):
            self.customer_fields["customerPhone"].setReadOnly(True)
            self.customer_fields["customerPhone"].setToolTip("확정 견적서와 연결된 고객 전화번호는 유지합니다.")
        for index, (caption, value) in enumerate((("상태", customer_status_text(self.meta["status"])),
                ("주문일", timestamp(self.meta["orderDate"])), ("입금일", timestamp(self.meta["paidAt"]))), 3):
            identity.addWidget(identity_caption(caption), index, 0)
            display = QLineEdit(value)
            display.setObjectName("workbenchCustomerInput")
            display.setAccessibleName(caption)
            display.setReadOnly(True)
            display.setMinimumWidth(0)
            display.setMinimumHeight(identity_height)
            display.setCursorPosition(0)
            display.setToolTip(value)
            identity.addWidget(display, index, 1)
        customer.addLayout(identity)

        self.note = QPlainTextEdit(customer_note(self.order))
        self.note.setAccessibleName("배송 메모")
        self.note.setPlaceholderText("포장·배송 시 확인할 내용을 입력하세요")
        self.note.setMinimumHeight(112 if large else 96)
        self.customer_note_section = collapsible("배송 메모", self.note, expanded=self.height() >= 900)
        customer.addWidget(self.customer_note_section)
        customer.addStretch(1)
        customer_scroll.setWidget(rail)
        body.addWidget(customer_scroll)

        work_scroll = QScrollArea()
        self.work_scroll = work_scroll
        work_scroll.setWidgetResizable(True)
        work_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        workspace = QWidget()
        workspace.setObjectName("workbenchBody")
        self.customer_workspace = workspace
        content = QVBoxLayout(workspace)
        content.setContentsMargins(12, 8, 12, 8)
        content.setSpacing(8)
        self.customer_items_panel = QFrame()
        self.customer_items_panel.setObjectName("workbenchItemsCard")
        self.customer_items_panel.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        item_content = QVBoxLayout(self.customer_items_panel)
        item_content.setContentsMargins(0, 0, 0, 0)
        item_content.setSpacing(0)
        self.customer_items_heading = section("판매 품목", "leaf")
        sold_items = self.meta.get("items", [])
        self.customer_items_heading.layout().insertWidget(
            2, label(f"{len(sold_items)}종 · {sum(int(i.get('quantity') or 0) for i in sold_items):,}주", "workbenchItemsCount"))
        items_band = QFrame()
        items_band.setObjectName("workbenchItemsHead")
        band_row = QHBoxLayout(items_band)
        band_row.setContentsMargins(16, 8, 16, 8)
        band_row.addWidget(self.customer_items_heading)
        item_content.addWidget(items_band)
        content.addWidget(self.customer_items_panel)
        self.items = table(["묘목명", "규격", "수량", "판매 단가", "판매 금액"])
        self.items.setObjectName("workbenchItems")
        specifications = [parts[3].strip() if len(parts) in (9, 10) else ""
                          for parts in (line.split("|") for line in self.order.get("itemSummary", "").splitlines() if line.strip())]
        fill_table(self.items, [
            (item["species"], (specifications[index] if index < len(specifications) else "") or "—", f"{item['quantity']:,}주",
             money(item["unitPrice"]), money(item["quantity"] * item["unitPrice"]))
            for index, item in enumerate(self.meta.get("items", []))
        ])
        polish_table(self.items)
        center_table_columns(self.items, (1, 2, 3, 4))
        self.items.set_column_layout(((0, 3.5), (1, 1.5), (2, 1), (3, 1.7), (4, 2)))
        self.items.horizontalHeader().setFixedHeight(38 if large else 34)
        # Override the main-list minimum before setting the compact item height.
        roomy = not screen or screen.availableGeometry().height() >= 900
        row_height = (42 if large else 38) if roomy else (36 if large else 32)
        self.items.verticalHeader().setMinimumSectionSize(row_height)
        self.items.verticalHeader().setDefaultSectionSize(row_height)
        self.items.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.items.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.items.setFixedHeight(self.items.horizontalHeader().height() + 5 * row_height + 4)
        item_content.addWidget(self.items)
        item_summary = QFrame()
        self.customer_items_summary = item_summary
        item_summary.setObjectName("workbenchSummary")
        item_summary.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        totals = QHBoxLayout(item_summary)
        totals.setContentsMargins(16, 8, 16, 8)
        shipping_text = (SELLER_FREIGHT if seller_pays_freight(self.meta) else
                         f"선불 {money(self.meta['shippingFee'])} 포함" if self.meta["isPrepaid"] else "후불")
        totals.addStretch(1)
        total_text = money(self.meta["totalPrice"] + self.meta.get("taxAmount", 0))
        totals.addWidget(label(f"총금액  {total_text} ({shipping_text})", "salesTotal"))
        item_content.addWidget(item_summary)
        request_area = QFrame()
        request_area.setObjectName("workbenchOriginalRequest")
        request_layout = QVBoxLayout(request_area)
        request_layout.setContentsMargins(0, 0, 0, 0)
        request_layout.setSpacing(8)
        self.request_note_view = QPlainTextEdit(request_note)
        self.request_note_view.setObjectName("workbenchOriginalText")
        self.request_note_view.setAccessibleName("고객의 견적요청 원문")
        self.request_note_view.setReadOnly(True)
        self.request_note_view.setPlaceholderText("저장된 고객 요청사항이 없습니다.")
        self.request_note_view.document().setDocumentMargin(0)
        self.request_note_view.setFixedHeight(64 if large else 52)
        self.request_note_view.setStyleSheet("QPlainTextEdit{padding:4px 6px;font-size:@size@px;}".replace(
            "@size@", "16" if large else "14"))
        request_layout.addWidget(self.request_note_view)
        self.customer_request_section = collapsible("고객 요청정보", request_area, expanded=self.height() >= 900)

        shipping = QFrame()
        shipping.setObjectName("workbenchShipping")
        shipping_layout = QVBoxLayout(shipping)
        shipping_layout.setContentsMargins(10, 6, 10, 6)
        shipping_layout.setSpacing(4)
        shipping_layout.addWidget(section("배송 정보 · 송장", "shipping"))
        # Keep addresses readable without stretching the fields across the whole table.
        form_area = QWidget()
        form_area.setMaximumWidth(860 if large else 820)
        form_area.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        form = QGridLayout(form_area)
        form.setContentsMargins(0, 0, 0, 0)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(4)
        form.addWidget(label("수령인", "workbenchCaption"), 0, 0)
        recipient_row = QHBoxLayout()
        recipient_row.setContentsMargins(0, 0, 0, 0)
        recipient_row.setSpacing(8)
        receiver = field("receiverName", "수령인")
        receiver.setMinimumWidth(100)
        receiver.setMaximumWidth(240 if large else 220)
        recipient_row.addWidget(receiver, 1)
        recipient_row.addWidget(label("우편번호", "workbenchCaption"))
        postal = field("zipNo", "우편번호")
        postal.setFixedWidth(110 if large else 100)
        postal.setPlaceholderText("우편번호")
        recipient_row.addWidget(postal)
        self.address_button = button("주소찾기", self.find_address)
        recipient_row.addWidget(self.address_button)
        recipient_row.addStretch(1)
        form.addLayout(recipient_row, 0, 1)
        for r, (name, caption) in enumerate((("roadAddress", "도로명 주소"),
                                            ("detailAddress", "상세주소")), 1):
            form.addWidget(label(caption, "workbenchCaption"), r, 0)
            form.addWidget(field(name, caption), r, 1)
        self.tracking_number_edit = QLineEdit(tracking_number(self.order))
        self.tracking_number_edit.setObjectName("workbenchCustomerInput")
        self.tracking_number_edit.setAccessibleName("로젠 송장번호")
        self.tracking_number_edit.setPlaceholderText("로젠 송장번호 11자리")
        self.tracking_number_edit.setMaximumWidth(280 if large else 260)
        self.tracking_number_edit.setMaxLength(20)
        form.addWidget(label("송장번호", "workbenchCaption"), 3, 0)
        tracking_row = QHBoxLayout()
        tracking_row.setSpacing(8)
        tracking_row.addWidget(self.tracking_number_edit, 1)
        self.tracking_entry_button = button("송장번호 입력", self.enter_tracking)
        tracking_row.addWidget(self.tracking_entry_button)
        tracking_row.addStretch(1)
        form.addLayout(tracking_row, 3, 1)
        form.setColumnStretch(1, 1)
        form_row = QHBoxLayout()
        form_row.setContentsMargins(0, 0, 0, 0)
        form_row.addWidget(form_area, 1)
        form_row.addStretch(0)
        shipping_layout.addLayout(form_row)
        # Only delivery details scroll; the item table and totals retain their own space.
        delivery_details = QWidget()
        self.customer_delivery_details = delivery_details
        details = QVBoxLayout(delivery_details)
        details.setContentsMargins(0, 0, 0, 0)
        details.setSpacing(10)
        details.addWidget(shipping)
        details.addStretch(1)
        for section_widget in (self.customer_note_section, self.customer_request_section):
            section_widget.findChild(QPushButton).toggled.connect(lambda: self.fit_customer_content())
        work_scroll.setWidget(delivery_details)
        work_scroll.setMinimumHeight(120)
        content.addWidget(work_scroll, 1)
        # Keep customer requests visible independently of the delivery form's viewport.
        content.addWidget(self.customer_request_section)
        body.addWidget(workspace, 1)
        root.addLayout(body, 1)

        terminal = self.meta["status"] in ("배송완료", "구매취소", "판매완료", "주문취소")
        if terminal:
            for widget in (*self.customer_fields.values(), shipping):
                widget.setEnabled(False)
        footer = QFrame()
        footer.setObjectName("workbenchFooter")
        footer_layout = QVBoxLayout(footer)
        footer_layout.setContentsMargins(14, 7, 14, 8)
        footer_layout.setSpacing(6)
        self.edit_state = label("송장 등록 · 출고 대기" if shipping_ready(self.order) else
                                "주소 확인완료 · 송장 발급 대기" if shipping_prepared(self.order) else
                                "주소 확인 후 송장 준비를 누르세요. 송장번호는 발급 후 등록할 수 있습니다.", "deliveryCaption", True)
        footer_layout.addWidget(self.edit_state)
        actions = QHBoxLayout()
        actions.setSpacing(12)
        # 버튼 위계: 닫기(가장 약함) · 되돌리기 작업 | 수정 저장 · 마지막 단계(가장 큼)
        self.close_order_button = set_button_tier(button("닫기", self.reject), "quiet")
        actions.addWidget(self.close_order_button)
        self.cancel_order_button = button("구매 취소", lambda: self.finish("cancel"))
        self.cancel_order_button.setObjectName("danger")
        self.cancel_order_button.setEnabled(self.meta["status"] in ("입금확인", "구매확정"))
        actions.addWidget(self.cancel_order_button)
        self.restore_button = button("입금확인으로 복원", lambda: self.finish("restore"))
        self.restore_button.setEnabled(self.meta["status"] in ("구매취소", "주문취소"))
        actions.addWidget(self.restore_button)
        actions.addStretch(1)
        self.save_button = button("수정 저장", lambda: self.finish("save"))
        self.save_button.setObjectName("salesSaveButton")
        self.save_button.setEnabled(True)
        self.save_button.setText("메모 저장" if terminal else "수정 저장")
        actions.addWidget(self.save_button)
        self.preparation_button = button("배송준비완료" if tracking_number(self.order) else "주소확인 · 송장 준비",
                                         lambda: self.finish("prepare"), True)
        self.preparation_button.setEnabled(self.meta["status"] == "입금확인")
        self.preparation_button.setProperty("deliveryCompletion", True)
        self.preparation_button.setMinimumWidth(198)
        self.preparation_button.setToolTip("수령인·연락처·주소를 확인하고 배송·송장 목록에 표시합니다. 송장번호 없이도 로젠 XLS를 저장할 수 있습니다.")
        actions.addWidget(self.preparation_button)
        footer_layout.addLayout(actions)
        root.addWidget(footer)
        for edit in (*self.customer_fields.values(), self.tracking_number_edit):
            edit.textChanged.connect(lambda _text: self.edit_state.setText("수정 중 · 저장 필요"))
        self.note.textChanged.connect(lambda: self.edit_state.setText("수정 중 · 저장 필요"))
        for widget, name, color in ((self.cancel_order_button, "trash", "#F19B94"), (self.save_button, "save", "#B9DCC4"),
                (self.preparation_button, "shipping", "#ffffff"),
                (self.restore_button, "refresh", "#B9DCC4")):
            set_button_icon(widget, name, color)
        self.fit_customer_rail()
        self.fit_customer_content()
        self._initial_input = self.raw_input_state()

    def raw_input_state(self):
        return (tuple((name, edit.text()) for name, edit in self.customer_fields.items()),
                self.tracking_number_edit.text(), self.note.toPlainText())

    def reject(self):
        if self.raw_input_state() != self._initial_input:
            if notice.choose(self, "수정 내용 확인", "저장하지 않은 수정 내용이 있습니다.\n저장하지 않고 닫을까요?",
                             (("계속 작성", "keep", ""), ("저장하지 않고 닫기", "discard", "danger")),
                             kind="danger", default="keep") != "discard":
                return
        super().reject()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "customer_scroll"):
            fit_quote_density(self)
            self.fit_customer_rail()
        if hasattr(self, "customer_request_section"):
            self.fit_customer_content()

    def fit_customer_content(self):
        compact = self.height() < 900
        if compact != getattr(self, "_customer_compact", None):
            self._customer_compact = compact
            for section in (self.customer_note_section, self.customer_request_section):
                section.findChild(QPushButton).setChecked(not compact)
        large = bool(QApplication.instance().property("namufarmLargeFont"))
        dense = bool(self.property("compactLayout"))
        row_height = (32 if large else 28) if dense else (42 if large else 38)
        self.items.verticalHeader().setMinimumSectionSize(row_height)
        self.items.verticalHeader().setDefaultSectionSize(row_height)
        self.items.horizontalHeader().setFixedHeight((34 if large else 30) if dense else (38 if large else 34))
        for row in range(self.items.rowCount()):
            self.items.setRowHeight(row, row_height)
        layout = self.customer_workspace.layout()
        layout.activate()
        margins = layout.contentsMargins()
        item_layout = self.customer_items_panel.layout()
        item_overhead = (self.customer_items_heading.sizeHint().height() +
                         self.customer_items_summary.sizeHint().height() + 2 * item_layout.spacing())
        # Fit the full delivery form first, then reserve 5–8 rows in the remaining space.
        delivery_height = (self.customer_delivery_details.minimumSizeHint().height() +
                           self.customer_request_section.minimumSizeHint().height())
        room = (self.customer_workspace.height() - margins.top() - margins.bottom() -
                (layout.count() - 1) * layout.spacing() - delivery_height - item_overhead -
                self.items.horizontalHeader().height() - 4)
        rows = max(5, min(8, room // row_height))
        table_height = self.items.horizontalHeader().height() + rows * row_height + 4
        self.items.setFixedHeight(table_height)
        # Reserve the whole group, not just the table, before allocating delivery space.
        panel_height = table_height + item_overhead
        self.customer_items_panel.setFixedHeight(panel_height)
        item_layout.invalidate()

    def showEvent(self, event):
        super().showEvent(event)
        fit_quote_density(self)
        self.fit_customer_rail()
        self.fit_customer_content()
        QTimer.singleShot(0, self.fit_customer_content)

    def fit_customer_rail(self):
        # Give the uniform customer fields a little more width than the quote rail.
        large = bool(QApplication.instance().property("namufarmLargeFont"))
        width = min(520 if large else 480, max(360 if large else 340, self.width() - 860))
        self.customer_scroll.setFixedWidth(width)

    def find_address(self):
        from .address_search import AddressSearchDialog
        try:
            dialog = AddressSearchDialog(self)
        except (OSError, UserError) as error:
            QMessageBox.warning(self, "주소찾기", str(error) if isinstance(error, UserError) else
                                "주소검색 창을 준비하지 못했습니다. 잠시 후 다시 시도해주세요.")
            return
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted and dialog.address:
                data = dialog.address
                changed_address = (self.customer_fields["zipNo"].text() != data["zipNo"] or
                                   self.customer_fields["roadAddress"].text() != data["address"])
                self.customer_fields["zipNo"].setText(data["zipNo"])
                self.customer_fields["roadAddress"].setText(data["address"])
                if changed_address:
                    self.customer_fields["detailAddress"].clear()
                self.customer_fields["detailAddress"].setFocus()
        finally:
            dialog.deleteLater()

    def enter_tracking(self):
        from .tracking_input import TrackingNumberDialog
        dialog = TrackingNumberDialog(self.tracking_number_edit.text(), self)
        try:
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.tracking_number_edit.setText(dialog.number)
                self.tracking_number_edit.setFocus()
        finally:
            dialog.deleteLater()

    def collect_fields(self):
        terminal = self.meta["status"] in ("배송완료", "구매취소", "판매완료", "주문취소")
        note = self.note.toPlainText().strip()
        if terminal:
            number = tracking_number(self.order)
            if number:
                note = (note + "\n" if note else "") + TRACKING_PREFIX + number
            return {"note": note}
        result = {name: edit.text().strip() for name, edit in self.customer_fields.items()}
        result["note"] = note
        tracking = self.tracking_number_edit.text().strip()
        if tracking:
            result.update(tracking_fields({**self.order, **result}, tracking))
        return result

    def finish(self, mode):
        try:
            fields = self.collect_fields()
            if mode == "prepare":
                order = {**self.order, **fields}
                problem = shipping_problem(order)
                require(not problem, problem)
            elif mode == "cancel":
                answer = QMessageBox.question(
                    self, "구매취소", "이 주문을 구매취소로 처리할까요?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No,
                )
                if answer != QMessageBox.StandardButton.Yes:
                    return
            elif mode == "restore":
                answer = QMessageBox.question(
                    self, "입금확인 복원", "구매취소를 되돌리고 입금확인 상태로 복원할까요?",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No)
                if answer != QMessageBox.StandardButton.Yes:
                    return
            self.collected_fields = fields
            self.mode = mode
            self.accept()
        except UserError as error:
            QMessageBox.warning(self, "입력 확인", str(error))


class ShippingExportDialog(QDialog):
    def __init__(self, rows, saved_sender=None, parent=None):
        super().__init__(parent)
        self.rows = copy.deepcopy(export_orders(rows))
        self.setWindowTitle("로젠 XLS · 출고자료 확인")
        self.resize(1240, 740)
        layout = QVBoxLayout(self)
        layout.addWidget(work_window_header("로젠 XLS 저장", "shipping", f"입금확인 {len(rows)}건 · 출고자료 확인"))
        layout.addWidget(label("첨부 양식의 A~X열과 빈 열을 유지합니다. 첫 줄은 제목, 실제 주문은 2행부터입니다.", "muted", True))
        sender_group = QGroupBox("발송인 · 실제 출고지를 확인하세요")
        form = QGridLayout(sender_group)
        defaults = {"name": ISSUER["businessName"], "address": ISSUER["address"], "phone": ISSUER["phone"], "mobile": ""}
        defaults.update(saved_sender or {})
        form.setColumnStretch(1, 3)
        form.setColumnStretch(3, 2)
        self.sender_inputs = {}
        for index, (key, title) in enumerate((("name", "발송인명"), ("phone", "전화"), ("address", "주소"), ("mobile", "휴대폰(선택)"))):
            widget = QLineEdit(defaults[key])
            widget.setMaxLength(300 if key == "address" else 100 if key == "name" else 20)
            self.sender_inputs[key] = widget
            form.addWidget(label(title), index // 2, index % 2 * 2)
            form.addWidget(widget, index // 2, index % 2 * 2 + 1)
        layout.addWidget(sender_group)
        common = QHBoxLayout()
        self.common_freight = QSpinBox()
        self.common_freight.setRange(-1, 99999999)
        self.common_freight.setValue(-1)
        self.common_freight.setSpecialValueText("직접 입력")
        self.common_freight.setSuffix(" 원")
        self.common_code = QLineEdit()
        self.common_code.setMaxLength(3)
        self.common_code.setPlaceholderText("예: 1 또는 010")
        self.common_jeju = QLineEdit()
        self.common_jeju.setMaxLength(3)
        self.common_jeju.setPlaceholderText("미사용 시 빈칸")
        common.addWidget(label("공통 운임"))
        common.addWidget(self.common_freight)
        common.addWidget(label("선착불 코드"))
        common.addWidget(self.common_code)
        common.addWidget(label("제주 코드"))
        common.addWidget(self.common_jeju)
        common.addWidget(button("입력값 전체 적용", self.apply_common))
        layout.addLayout(common)
        layout.addWidget(label("운임은 주문별 계약 운임 합계입니다. 고객에게 받은 배송비와 구분해 입력하세요. 선착불 코드는 로젠 설정을 확인해 입력합니다.", "muted", True))
        self.parcel_table = table(["주문번호", "수령인", "묘목 수량", "고객 배송비", "박스 수", "계약 운임", "선착불 코드", "제주 코드"])
        fill_table(self.parcel_table, [(sale_number(r), r["private"]["order"]["receiverName"],
            f"{r['metadata']['totalQty']}주", "선불" if r["private"]["order"]["isPrepaid"] else "착불", "", "", "", "") for r in rows])
        polish_table(self.parcel_table)
        center_table_columns(self.parcel_table, range(8))
        self.parcel_table.horizontalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Interactive)
        for index, width in enumerate((270, 110, 90, 100, 85, 125, 120, 120)):
            self.parcel_table.setColumnWidth(index, width)
        self.parcel_inputs = []
        for y in range(len(rows)):
            self.parcel_table.setRowHeight(y, 56)
            boxes, freight = QSpinBox(), QSpinBox()
            boxes.setRange(1, 999)
            boxes.setValue(1)
            freight.setRange(-1, 99999999)
            freight.setValue(-1)
            freight.setSpecialValueText("입력 필요")
            fare, jeju = QLineEdit(), QLineEdit()
            fare.setMaxLength(3)
            jeju.setMaxLength(3)
            fare.setPlaceholderText("입력 필요")
            boxes.lineEdit().setAlignment(Qt.AlignmentFlag.AlignCenter)
            freight.lineEdit().setAlignment(Qt.AlignmentFlag.AlignCenter)
            fare.setAlignment(Qt.AlignmentFlag.AlignCenter)
            jeju.setAlignment(Qt.AlignmentFlag.AlignCenter)
            for x, widget in enumerate((boxes, freight, fare, jeju), 4):
                self.parcel_table.setCellWidget(y, x, widget)
            self.parcel_inputs.append((boxes, freight, fare, jeju))
        layout.addWidget(self.parcel_table, 1)
        layout.addWidget(label("박스 수는 묘목 수량과 별도입니다. 여러 박스의 송장은 로젠에서 각각 확인하세요. 나무팜에는 현재 주문별 대표 송장 1개를 등록합니다.", "muted", True))
        self.error_label = label("", "notice", True)
        self.error_label.hide()
        layout.addWidget(self.error_label)
        actions = QHBoxLayout()
        actions.setSpacing(12)
        actions.addWidget(set_button_tier(button("취소", self.reject), "quiet"))
        actions.addWidget(label("저장한 XLS를 로젠에 불러온 후 공식 송장을 출력합니다.", "muted", True), 1)
        actions.addWidget(set_button_tier(button("확인 후 XLS 저장", self.validate_export, True), "main"))
        layout.addLayout(actions)
        scroll_dialog(self, layout)

    def apply_common(self):
        for _, freight, fare, jeju in self.parcel_inputs:
            if self.common_freight.value() >= 0:
                freight.setValue(self.common_freight.value())
            if self.common_code.text().strip():
                fare.setText(self.common_code.text().strip())
            jeju.setText(self.common_jeju.text().strip())

    def collect(self):
        sender = {k: widget.text().strip() for k, widget in self.sender_inputs.items()}
        parcels = {row["metadata"]["orderNumber"]: {"boxes": widgets[0].value(), "freight": widgets[1].value(),
                    "fareCode": widgets[2].text().strip(), "jejuCode": widgets[3].text().strip()}
                   for row, widgets in zip(self.rows, self.parcel_inputs)}
        return sender, parcels

    def validate_export(self):
        try:
            self.sender, self.parcels = self.collect()
            self.xls_data = shipping_xls(self.rows, self.parcels, self.sender)
            self.accept()
        except (UserError, UnicodeError) as error:
            self.error_label.setText(str(error))
            self.error_label.show()


class SellerWindow(MainWindow):
    (PAGE_REQUESTS, PAGE_QUOTES, PAGE_SALES, PAGE_SHIPPING, PAGE_COMPLETED, PAGE_REPORTS, PAGE_FARMS, PAGE_SPECIES,
     PAGE_ANALYTICS, PAGE_INQUIRIES, PAGE_SETTINGS, PAGE_HOME) = range(12)
    MODERN_OWN_ACTION = (PAGE_SHIPPING, PAGE_INQUIRIES, PAGE_SETTINGS)  # 새 화면 안에 같은 버튼이 있는 화면
    PAGES = (("견적요청", "INBOX"), ("견적 작업대", "QUOTATIONS"),
             ("판매관리", "ORDERS"), ("배송 · 송장", "FULFILLMENT"), ("판매완료", "COMPLETED"), ("매출", "REPORTS"),
             ("농원관리", "FARMS"), ("묘목관리", "SPECIES"), ("고객관리", "CUSTOMERS"), ("고객문의", "INQUIRIES"), ("연결 · 설정", "SETTINGS"), ("업무현황", "HOME"))

    def __init__(self, vault_path=None):
        self.workspace_ready = False
        self._last_storage_transfer_error = ""
        self._request_arrival_notice = ""
        self.request_unread_count = 0
        self.request_nav_badge = None
        self.tray_icon = None
        self.page_counts = {}
        self._list_limits = {"draft": 50, "sale": 50, "shipping": 50}
        self._list_has_more, self.modern_lists, self.modern_lists_on = {}, {}, False
        super().__init__(vault_path)
        self.setWindowTitle(f"나무팜 판매관리 | Ver {__version__}")
        fit_fhd_workspace(self)
        self.setStyleSheet(STYLE)
        old_root = self.takeCentralWidget()
        old_pages = []
        while self.tabs.count():
            page = self.tabs.widget(0)
            self.tabs.removeTab(0)
            page.setParent(None)
            old_pages.append(page)
        # Keep the hidden legacy editor alive for inherited control updates.
        self._legacy_sales_page = old_pages[1]
        self._legacy_sales_page.setParent(self)
        self._legacy_sales_page.hide()
        self.tabs.setParent(self)
        self.tabs.hide()
        root = QWidget()
        root.setObjectName("workspace")
        self.setCentralWidget(root)
        outer = QHBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        sidebar = QFrame()
        sidebar.setObjectName("sidebar")
        self.sidebar = sidebar
        sidebar.setMinimumWidth(0)
        side = QVBoxLayout(sidebar)
        side.setContentsMargins(16, 24, 16, 24)
        side.setSpacing(10)
        self.brand_panel = QFrame()
        self.brand_panel.setObjectName("brandPanel")
        brand_layout = QHBoxLayout(self.brand_panel)
        brand_layout.setContentsMargins(8, 8, 8, 8)
        leaf = QLabel()
        leaf.setFixedSize(30, 30)
        leaf.setPixmap(ui_icon("leaf", TOKENS["accent"]).pixmap(30, 30))
        brand_layout.addWidget(leaf)
        brand_words = QVBoxLayout()
        self.brand_label = label("나무팜 판매관리", "brand")
        brand_words.addWidget(self.brand_label)
        brand_words.addWidget(label("Ver " + __version__, "navFoot"))
        brand_layout.addLayout(brand_words)
        side.addWidget(self.brand_panel)
        self.nav, self.nav_badges = [], {}
        self.home_nav = NavigationButton("업무현황")
        self.home_nav.setCheckable(True)
        self.home_nav.setMinimumHeight(52)
        set_button_icon(self.home_nav, "reports", "#89C79B", 22)
        self.home_nav.clicked.connect(lambda: self.navigate(self.PAGE_HOME))
        side.addWidget(self.home_nav)
        for index, (title, _) in enumerate(self.PAGES[:-1]):
            if index in (self.PAGE_REQUESTS, self.PAGE_REPORTS):
                if index == self.PAGE_REPORTS:
                    side.addSpacing(10)
                    divider = QFrame()
                    divider.setObjectName("navDivider")
                    divider.setFixedHeight(1)
                    side.addWidget(divider)
                    side.addSpacing(6)
                side.addWidget(label("업무" if index == self.PAGE_REQUESTS else "관리", "navGroup"))
            if index == self.PAGE_SETTINGS:
                side.addStretch(1)
                self.pending_button = button("대기 내역", self.open_pending_center)
                self.pending_button.setToolTip("서버 저장·발송 결과를 개별 확인하고 관리자 해제")
                side.addWidget(self.pending_button)
                self.sidebar_connection = label("● 연결 전", "navFoot")
                self.sidebar_transfer = label("가져오기 전 · 전송 대기 0건", "navFoot", True)
                side.addWidget(self.sidebar_connection)
                side.addWidget(self.sidebar_transfer)
                # 2026-11-07 요청: 사이드바에는 서버 대기 내역 대신 날짜·요일·시계 (대기 내역은 판매관리 › 자료 관리).
                for hidden in (self.pending_button, self.sidebar_connection, self.sidebar_transfer):
                    hidden.hide()
                self.sidebar_clock = QFrame()
                self.sidebar_clock.setObjectName("sidebarClock")
                clock_layout = QVBoxLayout(self.sidebar_clock)
                clock_layout.setContentsMargins(14, 12, 14, 12)
                clock_layout.setSpacing(2)
                self.sidebar_date = label("", "sidebarDate")
                self.sidebar_time = label("", "sidebarTime")
                for clock_label in (self.sidebar_date, self.sidebar_time):
                    clock_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
                    clock_layout.addWidget(clock_label)
                side.addWidget(self.sidebar_clock)
                self.update_sidebar_clock()
                self.sidebar_clock_timer = QTimer(self)
                self.sidebar_clock_timer.setInterval(1000)
                self.sidebar_clock_timer.timeout.connect(self.update_sidebar_clock)
                self.sidebar_clock_timer.start()
            widget = NavigationButton(title)
            widget.clicked.connect(lambda checked=False, i=index: self.open_sales_analytics("customers") if i == self.PAGE_ANALYTICS else self.navigate(i))
            icons = ("requests", "confirmed", "orders", "shipping", "completed", "reports", "farm", "leaf", "orders", "requests", "settings")
            category = {self.PAGE_REQUESTS: "requests", self.PAGE_QUOTES: "quotes", self.PAGE_SALES: "sales"}.get(index)
            # A안: 업무 메뉴는 자기 색(견적요청 파랑·작업대 주황·판매 초록), 나머지는 차분한 밝은 색.
            tint = CATEGORY[category]["nav"] if category else ("#6FD3D1", "#E6E08A", "#B9A8F5", "#B9E0A0", "#B9E0A0", "#89C7D3", "#F0A8CB", "#DCE6E0")[
                max(0, index - self.PAGE_SHIPPING)]
            set_button_icon(widget, icons[index], tint, 22)
            if category:
                widget.setProperty("category", category)
            widget.setCheckable(True)
            widget.setMinimumHeight(52)
            self.nav.append(widget)
            row = QWidget()
            row.setObjectName("navRow")
            row_layout = QHBoxLayout(row)
            row_layout.setContentsMargins(0, 0, 0, 0)
            row_layout.setSpacing(8)
            row_layout.addWidget(widget, 1)
            if index in (self.PAGE_REQUESTS, self.PAGE_QUOTES, self.PAGE_SALES, self.PAGE_SHIPPING, self.PAGE_COMPLETED, self.PAGE_INQUIRIES):
                badge = label("0", "navBadge")
                badge.setProperty("kind", {self.PAGE_REQUESTS: "requests", self.PAGE_QUOTES: "quotes", self.PAGE_SALES: "sales"}.get(
                    index, {self.PAGE_INQUIRIES: "inquiry", self.PAGE_COMPLETED: "completed"}.get(index, "count")))
                # Square count box: same width and height, centred beside the menu.
                badge.setAlignment(Qt.AlignmentFlag.AlignCenter)
                badge.setFixedHeight(38)
                badge.setMinimumWidth(38)
                badge.setSizePolicy(QSizePolicy.Policy.Minimum, QSizePolicy.Policy.Fixed)
                self.nav_badges[index] = badge
                row_layout.addWidget(badge, 0, Qt.AlignmentFlag.AlignVCenter)
                if index == self.PAGE_REQUESTS:
                    self.request_nav_badge = badge
            side.addWidget(row)
        self.sidebar_scroll = QScrollArea()
        self.sidebar_scroll.setObjectName("sidebarScroll")
        self.sidebar_scroll.setWidgetResizable(True)
        self.sidebar_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.sidebar_scroll.setFixedWidth(264)
        self.sidebar_scroll.setWidget(sidebar)
        outer.addWidget(self.sidebar_scroll)
        content = QWidget()
        content_layout = QVBoxLayout(content)
        self.page_content_layout = content_layout
        content_layout.setContentsMargins(16, 0, 16, 0)
        content_layout.setSpacing(8)
        self.other_page_title = label("", "pageTitle")
        self.other_page_title.hide()
        self.page_summary = QFrame(content)  # Retained compatibility object; never a visible card.
        QVBoxLayout(self.page_summary)
        self.page_summary.hide()
        self.page_header = QFrame()
        self.page_header.setObjectName("pageHeader")
        self.page_header.setMinimumHeight(64)
        header = QHBoxLayout(self.page_header)
        self.page_header_layout = header
        header.setContentsMargins(16, 8, 16, 8)
        header.setSpacing(8)
        self.page_title = label("", "pageTitle")
        self.page_count_number = label("0", "summaryCount")
        self.page_count_unit = label("건", "summaryCountUnit")
        header.addWidget(self.page_title)
        header.addWidget(self.page_count_number)
        header.addWidget(self.page_count_unit)
        header.addStretch(1)
        self.phone_connection_button = button("휴대폰 등록", self.configure_phone_connection)
        self.phone_connection_button.setObjectName("syncSecondary")
        header.addWidget(self.phone_connection_button)
        self.phone_monitor = PhoneMonitor(self, self.phone_connection_button)
        self.sync_button.setText("새 견적 확인 (F5)")
        self.sync_button.setObjectName("syncSecondary")
        self.sync_button.setToolTip("견적요청·확정견적만 서버 원본으로 갱신합니다. 판매·문의·관리자료는 모든 자료 받기를 이용하세요. · F5")
        self.sync_button.setAccessibleName("새 견적 확인 · F5 · 견적요청과 확정견적만 갱신")
        set_button_icon(self.sync_button, "refresh")
        self.transfer_buttons = QBoxLayout(QBoxLayout.Direction.LeftToRight)
        self.transfer_buttons.setSpacing(8)
        self.transfer_buttons.addWidget(self.sync_button)
        self.full_sync_button = button("모든 자료 받기", self.full_sync)
        self.full_sync_button.setObjectName("syncSecondary")
        self.full_sync_button.setToolTip("견적·판매·고객문의·농원·묘목·재고의 서버 최신 자료를 PC에 반영합니다. 미반영 PC 수정은 복구 기록에 보관합니다.")
        self.full_sync_button.setAccessibleName("모든 자료 받기 · 서버 원본을 PC에 반영")
        set_button_icon(self.full_sync_button, "refresh")
        self.transfer_buttons.addWidget(self.full_sync_button)
        header.addLayout(self.transfer_buttons)
        self.header_actions = QHBoxLayout()
        header.addLayout(self.header_actions)
        content_layout.addWidget(self.page_header)
        self.error_banner = QFrame()
        self.error_banner.setObjectName("errorBanner")
        error_layout = QHBoxLayout(self.error_banner)
        error_layout.setContentsMargins(16, 8, 8, 8)
        self.error_text = label("", wrap=True)
        error_layout.addWidget(self.error_text, 1)
        error_close = button("닫기", self.error_banner.hide)
        error_close.setProperty("role", "danger")
        error_layout.addWidget(error_close)
        self.error_banner.hide()
        content_layout.addWidget(self.error_banner)
        self.server_log_frame = QFrame()  # Same status state/progress owner, moved to the bottom.
        self.server_log_frame.setObjectName("statusBar")
        self.server_log_frame.setMinimumHeight(34)
        self.server_log_frame.setProperty("state", "idle")
        self.status_pulse_timer = QTimer(self)
        self.status_pulse_timer.setInterval(550)
        self.status_pulse_timer.timeout.connect(self.pulse_status_background)
        status_layout = QHBoxLayout(self.server_log_frame)
        status_layout.setContentsMargins(8, 0, 8, 0)
        status_layout.setSpacing(8)
        self.status_connection = label("● 연결 전")
        self.status_pending = label("전송 대기 0건")
        self.status_auto = label("자동 가져오기 켜짐")
        self.status_title = label("준비")
        for item in (self.status_connection, self.status_pending, self.status_auto, self.status_title):
            status_layout.addWidget(item)
        self.message.setObjectName("serverLogText")
        self.message.setWordWrap(False)
        self.message.setMinimumWidth(0)
        self.message.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)
        self.message.setAccessibleName("연결 및 작업 상태 · 전체 문구는 도움말")
        status_layout.addWidget(self.message, 1)
        self.storage_status = label("", "storageStatus", True)
        self.storage_status.hide()
        self.stack = QStackedWidget()
        self.stack.addWidget(old_pages[0])
        self.stack.addWidget(self.build_drafts())
        self.stack.addWidget(self.build_customer_management())
        self.stack.addWidget(self.build_shipping())
        self.completed_page = CompletedPage(self)
        self.stack.addWidget(self.completed_page)
        self.stack.addWidget(scroll_page(old_pages[2]))
        self.farms_page = NurseryPage(self, 'farms')
        self.species_page = NurseryPage(self, 'species')
        self.stack.addWidget(self.farms_page)
        self.stack.addWidget(self.species_page)
        from .modern_analytics import AnalyticsPage
        self.analytics_page = AnalyticsPage(self)
        self.stack.addWidget(self.analytics_page)
        self.inquiries_page = InquiryPage(self)
        self.stack.addWidget(self.inquiries_page)
        self.stack.addWidget(old_pages[3])
        self.stack.addWidget(self.build_dashboard())
        for index in range(self.stack.count()):
            self.stack.widget(index).setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Ignored)
        content_layout.addWidget(self.stack, 1)
        content_layout.addWidget(self.server_log_frame)
        outer.addWidget(content, 1)
        old_root.deleteLater()
        self.manual_quote_button = button("+ 견적", self.new_manual_quote)
        self.manual_quote_button.setObjectName("requestQuote")
        self.manual_quote_button.setMinimumWidth(140)
        self.manual_quote_button.setAccessibleName("새 견적 직접 작성")
        self.manual_quote_button.setToolTip("요청을 선택하지 않고 고객 정보와 묘목을 직접 입력해 견적을 작성합니다.")
        self.request_actions.insertWidget(1, self.manual_quote_button)
        self.request_quote_button = button("선택 요청 견적", self.quote_request)
        self.request_quote_button.setObjectName("requestQuote")
        self.request_quote_button.setMinimumWidth(160)
        self.request_quote_button.setToolTip("목록에서 견적요청을 선택한 뒤 작성하세요. 요청을 두 번 클릭해도 열립니다.")
        self.request_table.itemDoubleClicked.connect(self.quote_request)
        self.request_actions.insertWidget(2, self.request_quote_button)
        self.request_table.setWordWrap(False)
        self.request_table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.request_table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.configure_request_columns()
        self.request_table.setItemDelegateForColumn(0, self.request_table.itemDelegate())
        request_layout = old_pages[0].layout()
        request_layout.setContentsMargins(0, 0, 0, 0)
        request_layout.setSpacing(8)
        self.request_table.setItemDelegateForColumn(1, self.request_table.itemDelegate())
        self.request_table.setItemDelegateForColumn(7, RequestQuoteDelegate(self.request_table))
        self.build_request_detail(old_pages[0])
        self.request_table.horizontalHeaderItem(1).setToolTip("접수일 · 전체 날짜와 시간은 셀 도움말에서 확인합니다.")
        set_button_icon(self.request_quote_button, "document", "#80D5A1")
        self.configure_page_actions()
        self.ui_settings = QSettings("NamuFarm", "NamuFarmDesktop")
        self.large_font_check.setChecked(self.ui_settings.value("ui/largeFont", False, type=bool))
        self.large_font_check.toggled.connect(self.apply_design_scale)
        self.modern_ui_check.setChecked(self.ui_settings.value("ui/modernUi", True, type=bool))
        self.modern_ui_check.toggled.connect(self.apply_modern_ui)
        self.progress_toast = None
        if self.ui_settings.value("ui/softwareRender", False, type=bool):
            from .modern_ui import qml_available, use_software_rendering
            if qml_available():
                use_software_rendering()
        for widget in self.findChildren(type(self.request_table)):
            polish_table(widget)
        self.apply_design_scale(self.large_font_check.isChecked())
        self.apply_modern_ui(self.modern_ui_check.isChecked())
        self.save_button.setObjectName("primary")
        self.next_button.setObjectName("primary")
        # 판매·고객 관리는 목록 + 전용 팝업으로 동작합니다. 기존 내장 편집기는
        # MainWindow 호환을 위해 객체만 유지하고 실제 작업 화면에는 노출하지 않습니다.

        if QSystemTrayIcon.isSystemTrayAvailable():
            self.tray_icon = QSystemTrayIcon(self)
            icon = self.windowIcon()
            if icon.isNull():
                icon = self.style().standardIcon(QStyle.StandardPixmap.SP_ComputerIcon)
            self.tray_icon.setIcon(icon)
            self.tray_icon.setToolTip("나무팜 판매관리")
            self.tray_icon.messageClicked.connect(self.open_new_requests_from_notification)
            self.tray_icon.show()

        self.workspace_ready = True
        self.navigate(self.PAGE_HOME)
        QShortcut(QKeySequence("F5"), self, activated=self.manual_sync)
        for widget, action in ((self.request_table, self.quote_request),
                               (self.draft_table, self.open_draft),
                               (self.sale_table, self.open_customer_order)):
            shortcut = QShortcut(QKeySequence("Return"), widget, activated=action)
            shortcut.setContext(Qt.ShortcutContext.WidgetWithChildrenShortcut)
        self.refresh_workspace()
        self.update_controls()

    def configure_phone_connection(self):
        if not self.manager:
            QMessageBox.information(self, "휴대폰 연결", "먼저 PC 로컬 보관함을 열어주세요.")
            return
        choose_phone_route(self, self.manager, "sms", configure_only=True)
        self.phone_monitor.refresh()

    def configure_page_actions(self):
        self.page_action_widgets = {
            self.PAGE_REQUESTS: self.manual_quote_button, self.PAGE_SALES: self.sales_data_button,
            self.PAGE_SHIPPING: self.export_button, self.PAGE_COMPLETED: self.completed_page.export_button,
            self.PAGE_REPORTS: self.report_export_button,
            self.PAGE_FARMS: self.farms_page.add_button, self.PAGE_SPECIES: self.species_page.add_button,
            self.PAGE_INQUIRIES: self.inquiries_page.open_button, self.PAGE_SETTINGS: self.connect_button,
        }
        for page, widget in self.page_action_widgets.items():
            self.header_actions.addWidget(widget)
            if page != self.PAGE_SALES:
                widget.setObjectName("primary")
            widget.hide()
        self.report_shipping_history = button("판매완료 내역", lambda: self.open_completed_sales())
        self.header_actions.insertWidget(self.header_actions.indexOf(self.report_export_button), self.report_shipping_history)
        self.report_shipping_history.hide()
        self.species_analysis_button = button("묘목 판매분석", lambda: self.open_sales_analytics("species"))
        self.header_actions.addWidget(self.species_analysis_button)
        self.species_analysis_button.hide()
        for page in (self.farms_page, self.species_page):
            page.sync_button.setObjectName("secondary")
            page.sync_button.setText("관리자료 동기화")
            page.sync_button.setToolTip("농원·묘목·재고의 서버 최신 자료를 PC에 반영합니다.")
        self.inquiries_page.load.setObjectName("secondary")
        self.inquiries_page.load.setText("고객문의 가져오기")
        self.connect_button.setText("서버 연결 · 새 견적 확인")
        self.connect_button.setToolTip("PC 연결을 확인하고 견적요청·확정견적을 받습니다. 전체 자료는 모든 자료 받기를 이용하세요.")
        for search in (self.draft_search, self.sale_search, self.shipping_search, self.completed_page.search,
                       self.farms_page.search, self.species_page.search, self.inquiries_page.search):
            search.setMinimumWidth(180)
            search.setMaximumWidth(340)
            search.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            search.addAction(ui_icon("search", TOKENS["muted"]), QLineEdit.ActionPosition.LeadingPosition)
        self.export_button.setText("선택 주문 로젠 XLS 저장")
        self.report_export_button.setText("엑셀 저장")

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if not hasattr(self, "ui_settings"):
            return
        self.update_responsive_layout()
        QTimer.singleShot(0, self, self.fit_sidebar)  # 왼쪽 메뉴의 새 높이가 정해진 뒤에 계산한다.

    def fit_sidebar(self):
        """창이 낮으면 메뉴 높이와 간격을 조금씩 줄여 왼쪽 메뉴에 세로 스크롤이 생기지 않게 한다."""
        if not hasattr(self, "_nav_height") or not hasattr(self, "sidebar_scroll"):
            return
        layout = self.sidebar.layout()
        rows = {self.home_nav, *(nav.parentWidget() for nav in self.nav)}
        items = [layout.itemAt(i) for i in range(layout.count())]
        others = sum(item.sizeHint().height() for item in items
                     if item.widget() not in rows and (item.widget() is None or not item.widget().isHidden()))
        margins, count = layout.contentsMargins(), len(items)
        room = self.sidebar_scroll.viewport().height() - margins.top() - margins.bottom() - others
        spacing = 6 if self._responsive_state[0] else 8
        for height in range(self._nav_height, 33, -2):
            gap = max(2, spacing - (self._nav_height - height) // 2)
            if height * len(rows) + gap * count <= room:
                break
        if getattr(self, "_sidebar_fit", None) == (height, gap):
            return
        self._sidebar_fit = (height, gap)
        layout.setSpacing(gap)
        # 높이는 스타일로만 정한다. 위젯에 직접 지정하면 메뉴를 누를 때(스타일 재적용) 원래 높이로 돌아가 밀린다.
        self.sidebar.setStyleSheet(
            f"#sidebar NavigationButton{{min-height:{height}px;max-height:{height}px;}}"
            f'#sidebar NavigationButton[keyboardFocus="true"]{{min-height:{height - 4}px;max-height:{height - 4}px;}}')
        for badge in self.nav_badges.values():
            badge.setFixedHeight(min(38, height - 4))

    def apply_design_scale(self, large):
        app = QApplication.instance()
        app.setProperty("namufarmLargeFont", bool(large))
        self.ui_settings.setValue("ui/largeFont", bool(large))
        self._responsive_state = None
        self.update_responsive_layout()
        QTimer.singleShot(0, self, self.fit_sidebar)
        if self.workspace_ready:
            self.refresh_storage_status()
            self.refresh_request_detail()
            self.refresh_sale_detail()
            self.sync_modern_lists()

    def update_responsive_layout(self):
        # Qt geometry is in logical pixels: 1920x1200 at 150% is about 1280x800.
        app = QApplication.instance()
        large = bool(app.property("namufarmLargeFont"))
        narrow = self.width() < 1440
        compact = narrow or self.height() < (960 if large else 900)
        stacked_tools = self.width() < 1240
        state = (compact, large, stacked_tools, narrow)
        if state == getattr(self, "_responsive_state", None):
            return
        self._responsive_state = state
        app.setProperty("namufarmCompactLayout", compact)
        style = workspace_style(large, compact)
        app.setStyleSheet(style)
        self.setStyleSheet(style)
        self.sidebar_scroll.setFixedWidth((248 if narrow else 264) + (20 if large else 0))
        self.sidebar.layout().setContentsMargins(12, 16, 12, 16)
        self.brand_panel.layout().setContentsMargins(8, 10, 8, 10)
        nav_height = (52 if large else 48) if compact else (56 if large else 52)
        self._nav_height, self._sidebar_fit = nav_height, None  # fit_sidebar가 높이와 간격을 정한다.
        self.page_content_layout.setContentsMargins(16, 0, 16, 0)
        self.page_content_layout.setSpacing(10)
        self.page_header_layout.setSpacing(10)
        header_height = 52 if large else 48
        self.page_header.setMinimumHeight(header_height + 16)
        for widget in (self.sync_button, self.full_sync_button, self.sale_register_button, *self.page_action_widgets.values()):
            widget.setFixedHeight(header_height)
        self.request_count_pill.setFixedHeight(header_height)
        self.request_search.setFixedHeight(header_height)
        self.update_request_header_height()
        # At FHD, keep both server actions on one line even in large-font mode.
        self.transfer_buttons.setDirection(QBoxLayout.Direction.TopToBottom if stacked_tools
                                           else QBoxLayout.Direction.LeftToRight)
        self.sales_toolbar.setDirection(QBoxLayout.Direction.TopToBottom if stacked_tools
                                        else QBoxLayout.Direction.LeftToRight)
        # Do not restyle a modal editor's deliberately short item rows.
        for widget in self.stack.findChildren(QTableWidget):
            polish_table(widget)
            if hasattr(widget, "fit_columns"):
                widget.fit_columns()
        self.configure_request_columns()
        # Two-line customer cells retain extra space; single-line shipping can be denser.
        for table_widget, normal_height in ((self.draft_table, 56), (self.sale_table, 56), (self.shipping_table, 48)):
            row_height = normal_height + (4 if large else 0)
            header = table_widget.verticalHeader()
            header.setMinimumSectionSize(row_height)
            header.setDefaultSectionSize(row_height)
        self.draft_table.set_column_layout(
            ((3, 2, 174), (1, .5, 112), (7, 3, 150), (8, 1, 108), (9, .5, 76)) if compact else
            ((3, 2, 215), (1, .5, 140), (7, 3, 235), (8, 1, 155), (9, .5, 100)))
        self.sale_table.set_column_layout(((0, .2, 180), (3, .8, 130), (8, 1.2, 100), (9, .6, 92), (1, .6, 88), (2, .5, 72)))
        for panel_name in ("request_detail", "sale_detail"):
            panel = getattr(self, panel_name, None)
            if panel:
                if panel_name == "request_detail":
                    width = (400 if large else 360) if self.width() < 1500 else (420 if large else 400)
                else:
                    width = 360 if self.width() < 1500 else 400
                panel.setFixedWidth(width)
        self.update_page_title(self.stack.currentIndex())

    def run_job(self, title, work, on_success=None, refresh_on_error=True, on_failure=None, *, progress_title=None):
        starting = self.task is None
        progress = ProcessingDialog(self, progress_title, title) if starting and progress_title else None
        if progress is not None:
            progress.show()
        super().run_job(title, work, on_success, refresh_on_error, on_failure)
        if progress is not None:
            self.task.operation_progress = progress
            self.task.progress.connect(progress.status.setText)
        elif starting and self.task is not None and self.workspace_ready:
            # V2 진행 알림: 기존 진행 문구를 그대로 보여 주기만 한다(작업 흐름·재시도 불변).
            toast = self.modern_progress_toast()
            if toast is not None:
                toast.start(title, bool(QApplication.instance().property("namufarmLargeFont")))
                self.task.progress.connect(toast.step)
                self.task.progress_toast = toast
        if starting and self.workspace_ready:
            self.set_status_state("working", "처리 중")

    def set_status_state(self, state, title):
        self.status_pulse_timer.stop()
        self.status_title.setText("처리 중…" if state == "working" else title)
        if hasattr(self, "error_banner"):
            self.error_banner.setVisible(state == "error")
            if state == "error":
                self.error_text.setText(getattr(self.message, "details", self.message.text()))
        self.server_log_frame.setProperty("state", state)
        self.server_log_frame.setProperty("pulse", False)
        self.repaint_status_background()
        if state == "working":
            self.status_pulse_timer.start()

    def pulse_status_background(self):
        if self.server_log_frame.property("state") != "working":
            self.status_pulse_timer.stop()
            return
        self.server_log_frame.setProperty(
            "pulse", not bool(self.server_log_frame.property("pulse")))
        self.repaint_status_background()

    def repaint_status_background(self):
        self.server_log_frame.style().unpolish(self.server_log_frame)
        self.server_log_frame.style().polish(self.server_log_frame)
        self.server_log_frame.update()

    def configure_request_columns(self):
        large = bool(QApplication.instance().property("namufarmLargeFont"))
        self.request_table.setObjectName("requestInboxTable")
        self.request_table.setProperty("preserveColumnMinimums", True)
        self.request_table.set_column_layout(((0, .15, 196 if large else 180), (1, .2, 116 if large else 104),
                                             (3, .8, 144 if large else 130), (4, .2, 164 if large else 148),
                                             (8, 1.3, 160), (7, 0, 96 if large else 84)))
        height = 56 if large else 52
        self.request_table.verticalHeader().setMinimumSectionSize(height)
        self.request_table.verticalHeader().setDefaultSectionSize(height)
        self.request_table.horizontalHeader().setFixedHeight(48 if large else 44)
        for column, title in ((0, "접수번호"), (1, "시각"), (3, "고객"), (4, "전화번호"), (8, "희망 묘목"), (7, "견적서")):
            alignment = ((Qt.AlignmentFlag.AlignHCenter if column == 7 else Qt.AlignmentFlag.AlignLeft)
                         | Qt.AlignmentFlag.AlignVCenter)
            self.request_table.horizontalHeaderItem(column).setText(title)
            self.request_table.horizontalHeaderItem(column).setTextAlignment(alignment)
            for row in range(self.request_table.rowCount()):
                cell = self.request_table.item(row, column)
                if cell is not None:
                    cell.setTextAlignment(alignment)
                    if column in (0, 3, 4):
                        font = QFont("Consolas") if column == 4 else cell.font()
                        font.setPixelSize((16 if column == 3 else 15) + (2 if large else 0))
                        font.setBold(column != 4)
                        cell.setFont(font)

    def build_request_detail(self, page):
        layout = page.layout()
        self.request_quick_filter = "all"
        page.setProperty("category", "requests")
        blue = CATEGORY["requests"]
        self.request_table.set_row_stripe(lambda row: blue["solid"] if self.request_table.item(row, 0) is not None
                                          and self.request_table.item(row, 0).isSelected() else None, width=4)
        layout.removeWidget(self.request_search)
        self.request_header_group = QScrollArea()
        self.request_header_group.setObjectName("requestHeaderGroup")
        self.request_header_group.setWidgetResizable(True)
        self.request_header_group.setFrameShape(QFrame.Shape.NoFrame)
        self.request_header_group.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.request_header_group.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
        self.request_header_group.setMinimumWidth(0)
        self.request_header_group.setFixedHeight(48)
        self.request_header_group.horizontalScrollBar().rangeChanged.connect(
            lambda _minimum, _maximum: self.update_request_header_height())
        request_header = QWidget()
        header_row = QHBoxLayout(request_header)
        header_row.setContentsMargins(0, 0, 0, 0)
        header_row.setSpacing(12)
        header_row.setAlignment(Qt.AlignmentFlag.AlignVCenter)
        count_pill = QFrame()
        self.request_count_pill = count_pill
        count_pill.setObjectName("requestCountPill")
        count_pill.setFixedHeight(48)
        pill_row = QHBoxLayout(count_pill)
        pill_row.setContentsMargins(14, 0, 14, 0)
        pill_row.setSpacing(8)
        dot = label("", "requestCountDot")
        dot.setFixedSize(10, 10)
        pill_row.addWidget(dot)
        pill_row.addWidget(label("견적요청", "requestCountTitle"))
        self.request_header_count = label("0", "requestCountValue")
        pill_row.addWidget(self.request_header_count)
        pill_row.addWidget(label("건", "requestCountUnit"))
        header_row.addWidget(count_pill)
        self.request_search.setObjectName("requestHeaderSearch")
        self.request_search.setMinimumWidth(180)
        self.request_search.setMaximumWidth(16777215)
        self.request_search.setFixedHeight(48)
        self.request_search.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.request_search.addAction(ui_icon("search", TOKENS["muted"]), QLineEdit.ActionPosition.LeadingPosition)
        header_row.addWidget(self.request_search, 1)
        self.request_header_group.setWidget(request_header)
        self.page_header_layout.insertWidget(3, self.request_header_group, 1)
        self.request_header_group.hide()
        position = layout.indexOf(self.request_table)
        layout.removeWidget(self.request_table)
        self.request_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.request_splitter.setChildrenCollapsible(False)
        self.request_detail = RequestDetailPanel()
        self.request_splitter.addWidget(self.request_table)
        self.request_splitter.addWidget(self.request_detail)
        self.request_splitter.setStretchFactor(0, 1)
        self.request_splitter.setSizes([700, 400])
        self.request_filter_summary = label("", "muted")
        self.request_filter_summary.hide()
        layout.insertWidget(position, self.request_filter_summary)
        layout.insertWidget(position + 1, self.request_splitter, 1)
        self.request_page_layout = layout  # V2 QML 목록은 이 자리에 나란히 두고 하나만 보인다.
        self.modern_requests = None
        layout.removeItem(self.request_actions)
        self.request_actions_box = QWidget(self)
        self.request_actions_box.setLayout(self.request_actions)
        self.request_actions_box.hide()
        self.request_actions.removeWidget(self.manual_quote_button)
        self.manual_quote_button.setText("+ 직접 견적 작성")
        self.manual_quote_button.setObjectName("primary")
        self.header_actions.addWidget(self.manual_quote_button)
        self.request_detail_primary = button("견적 작성하기 →", self.request_quote_button.click, True)
        self.request_detail_primary.setMinimumHeight(52)
        self.request_detail_delete = button("요청 삭제", self.delete_button.click)
        self.request_detail_delete.setObjectName("requestDetailDelete")
        self.request_detail_delete.setProperty("role", "danger")
        self.request_detail.footer.addWidget(self.request_detail_primary)
        footer_row = QHBoxLayout()
        footer_row.addWidget(label("더블클릭 · Enter로도 열 수 있어요", "requestOpenHint"), 1)
        footer_row.addWidget(self.request_detail_delete)
        self.request_detail.footer.addLayout(footer_row)
        self.request_table.itemSelectionChanged.connect(self.refresh_request_detail)
        self.refresh_request_detail()

    def update_request_header_height(self):
        if not hasattr(self, "request_count_pill"):
            return
        bar = self.request_header_group.horizontalScrollBar()
        extra = bar.sizeHint().height() + 2 if bar.maximum() > 0 else 0
        self.request_header_group.setFixedHeight(self.request_count_pill.height() + extra)

    def refresh_request_detail(self):
        if not hasattr(self, "request_detail"):
            return
        index = self.request_table.currentRow()
        selected = 0 <= index < len(self.request_rows)
        self.request_detail_primary.setEnabled(selected and self.request_quote_button.isEnabled())
        self.request_detail_delete.setEnabled(selected and self.delete_button.isEnabled())
        if not selected:
            self.request_detail_primary.setText("견적 작성하기 →")
            self.request_detail.show_request(None)
            self.sync_modern_requests()
            return
        row = self.request_rows[index]
        recovery = (self.data.get("quoteRecovery") or {}).get("draft") or {}
        has_draft = recovery.get("sourceRequestId") == row["requestId"] or any(
            draft.get("sourceRequestId") == row["requestId"] for draft in self.data.get("drafts", []))
        self.request_detail_primary.setText("이어서 작성 →" if has_draft else "견적 작성하기 →")
        self.request_detail.show_request(row)
        self.sync_modern_requests()

    def select_request_id(self, identifier):
        """새 화면의 선택을 기존 목록에 반영한다. 목록에 없으면 False."""
        index = next((i for i, row in enumerate(self.request_rows) if row["requestId"] == identifier), None)
        if index is None:
            return False
        if self.request_table.currentRow() != index or not self.request_table.item(index, 0).isSelected():
            self.request_table.selectRow(index)
        return True

    def sync_modern_requests(self):
        view = getattr(self, "modern_requests", None)
        if view is None or not self.modern_ui_check.isChecked():
            return
        if not hasattr(self, "request_rows"):
            return  # 시작 중: 첫 자료(apply_view)가 들어오면 다시 호출된다.
        from .modern_ui import request_detail_data, request_list_row
        try:
            drafting = {draft.get("sourceRequestId") for draft in self.data.get("drafts", [])}
            drafting.add(((self.data.get("quoteRecovery") or {}).get("draft") or {}).get("sourceRequestId"))
            index = self.request_table.currentRow()
            row = self.request_rows[index] if 0 <= index < len(self.request_rows) else None
            searching = bool(self.request_search.text().strip())
            view.update_values(
                rows=[request_list_row(item, item["requestId"] in drafting, phone_text, date_text) for item in self.request_rows],
                selectedId=row["requestId"] if row else "",
                detail=request_detail_data(row, row["requestId"] in drafting, phone_text, date_text) if row else None,
                emptyTitle="검색 결과가 없습니다" if searching else "새 견적요청이 없습니다",
                emptyHint="검색어를 지우거나 F5로 견적을 가져와 확인하세요." if searching else "F5 또는 업무현황의 새 견적 확인으로 최신 요청을 확인하세요.",
                openEnabled=self.request_detail_primary.isEnabled(), deleteEnabled=bool(self.manager and not self.task and self.data.get("paired") and not getattr(self, "demo_mode", False)),
                busy=self.task is not None, large=bool(QApplication.instance().property("namufarmLargeFont")))
        except Exception as error:  # 표시 실패가 업무를 막지 않도록 기존 목록으로 돌아간다.
            self.message.setText("새 화면 표시 오류로 기존 화면을 사용합니다 · " + str(error)[:160])
            view.hide()
            self.request_splitter.show()

    def progress_toast_inset(self):
        views = [getattr(self, "modern_requests", None), *self.modern_lists.values()]
        return next((view.detail_inset() for view in views if hasattr(view, "detail_inset") and view.isVisible()), 0)

    def modern_list_active(self, kind):
        return kind in self.modern_lists and self.modern_lists_on

    def sync_modern_lists(self, *_):
        if not getattr(self, "modern_lists_on", False):
            return
        large = bool(QApplication.instance().property("namufarmLargeFont"))
        try:
            # 보이는 화면만 갱신하고, 다른 화면은 이동할 때 갱신한다.
            for view in self.modern_lists.values():
                if view.page_index() == self.stack.currentIndex():
                    view.sync(self.task is not None, large)
        except Exception as error:  # 표시 실패가 업무를 막지 않도록 기존 목록으로 돌아간다.
            self.set_modern_lists(False)
            self.message.setText("새 목록 표시 오류로 기존 목록을 사용합니다 · " + str(error)[:160])

    def set_modern_lists(self, active):
        self.modern_lists_on = bool(active and self.modern_lists)
        for view in self.modern_lists.values():
            view.set_active(self.modern_lists_on)
        if self.modern_lists and hasattr(self, "page_action_widgets"):
            for page in self.MODERN_OWN_ACTION:
                self.page_action_widgets[page].setVisible(not self.modern_lists_on and self.stack.currentIndex() == page)

    def update_sidebar_clock(self):
        current = datetime.now(SEOUL)
        weekday = ("월", "화", "수", "목", "금", "토", "일")[current.weekday()]
        self.sidebar_date.setText(f"{current:%Y.%m.%d} ({weekday})")
        self.sidebar_time.setText(current.strftime("%H:%M:%S"))

    def set_page_count(self, index, count, badge=None):
        """count: 지금 보이는 건수(화면 제목). badge: 검색·필터와 무관한 메뉴 숫자(없으면 count와 같다)."""
        self.page_counts[index] = count
        if hasattr(self, "nav_badges") and index in self.nav_badges:
            if index == self.PAGE_REQUESTS:
                # The sidebar counts all pending requests, independent of list filters.
                self.update_request_badge()
            else:
                self.nav_badges[index].setText(str(count if badge is None else badge))
        if hasattr(self, "stack") and self.stack.currentIndex() == index:
            self.update_page_title(index)

    def update_page_title(self, index):
        count = self.page_counts.get(index, 0)
        self.page_summary.hide()
        self.other_page_title.hide()
        request_page = index == self.PAGE_REQUESTS
        for widget in (self.page_title, self.page_count_number, self.page_count_unit):
            widget.setVisible(not request_page)
        if hasattr(self, "request_header_group"):
            self.request_header_group.setVisible(request_page)
            self.page_header_layout.setStretch(3, 1 if request_page else 0)
            self.page_header_layout.setStretch(4, 0 if request_page else 1)
            total = sum(row.get("status", "신규") == "신규" for row in self.data.get("requests", []))
            self.request_header_count.setText(f"{total:,}")
            self.request_header_count.setAccessibleName(f"견적요청 {total:,}건")
            self.request_header_group.setToolTip(f"전체 신규 견적요청 {total:,}건 · 검색어와 무관한 건수입니다.")
            stacked_buttons = not request_page and self.width() < 1240
            self.transfer_buttons.setDirection(QBoxLayout.Direction.TopToBottom if stacked_buttons
                                               else QBoxLayout.Direction.LeftToRight)
            if request_page:
                self.page_header.setAccessibleName(f"견적요청 {total:,}건")
                return
        self.page_title.setText(self.PAGES[index][0])
        self.page_count_number.setText(("신규 " if index == self.PAGE_REQUESTS else "처리할 주문 " if index == self.PAGE_SALES else "") + f"{count:,}")
        self.page_count_number.setToolTip(f"현재 화면 {count:,}건")
        self.page_count_unit.setText("건")
        if index == self.PAGE_ANALYTICS:
            species = self.analytics_page.mode == "species"
            self.page_title.setText("묘목 판매분석" if species else "고객관리")
            self.page_count_unit.setText("종" if species else "명")
        if index == self.PAGE_HOME:
            self.page_count_number.hide()
            self.page_count_unit.hide()
        self.page_header.setAccessibleName(f"{self.PAGES[index][0]} {count:,}건")

    def refresh_requests(self):
        super().refresh_requests()
        if hasattr(self, "page_title"):
            self.set_page_count(self.PAGE_REQUESTS, len(self.request_rows))
            if hasattr(self, "request_filter_summary"):
                total = sum(row.get("status", "신규") == "신규" for row in self.data.get("requests", []))
                filtered = bool(self.request_search.text().strip()) or self.request_quick_filter != "all"
                self.request_filter_summary.setText(f"검색 결과 {len(self.request_rows):,}건 / 전체 신규 {total:,}건")
                self.request_filter_summary.setVisible(filtered)
            for i, row in enumerate(self.request_rows):
                self.request_table.item(i, 0).setData(Qt.ItemDataRole.UserRole, date_text(row["createdAt"]))
                self.request_table.item(i, 0).setToolTip((row.get("receiptNumber") or "접수번호 없음") + "\n" + timestamp(row["createdAt"]))
                self.request_table.item(i, 1).setText(date_text(row["createdAt"]))
                self.request_table.item(i, 1).setForeground(QColor("#ABB5BD"))
                self.request_table.item(i, 1).setToolTip(timestamp(row["createdAt"]))
                self.request_table.item(i, 4).setText(phone_text(row["personal"]["customerPhone"]))
            self.configure_request_columns()
            self.refresh_request_detail()

    def filter_buttons(self, choices, callback):
        row = QHBoxLayout()
        group = QButtonGroup(self)
        group.setExclusive(True)
        buttons = {}
        for title, value in choices:
            item = button(title, lambda checked=False, v=value: callback(v))
            item.setObjectName("filterTab")
            item.setCheckable(True)
            group.addButton(item)
            buttons[value] = item
            row.addWidget(item)
        next(iter(buttons.values())).setChecked(True)
        row.addStretch()
        return row, buttons

    def set_sales_filter(self, value):
        if value == "판매완료":  # 배송완료된 주문은 판매완료 화면에 모여 있다.
            self.open_completed_sales()
            return
        self.state_filter.setCurrentText(value)

    def refresh_filtered_list(self, kind):
        self._list_limits[kind] = 50
        {"draft": self.refresh_workspace, "sale": self.refresh_sales,
         "shipping": self.refresh_shipping}[kind]()

    def more_list_rows(self, kind):
        self._list_limits[kind] += 50
        {"draft": self.refresh_workspace, "sale": self.refresh_sales,
         "shipping": self.refresh_shipping}[kind]()

    def clear_list_filters(self, kind):
        """검색어·기간·상태를 풀어 그 화면의 전체 목록을 본다. 자료는 건드리지 않는다."""
        search, period, state = {
            "draft": (self.draft_search, self.draft_period, self.draft_state),
            "sale": (self.sale_search, self.sale_period, self.state_filter),
            "shipping": (self.shipping_search, self.shipping_period, None),
        }[kind]
        widgets = [widget for widget in (search, state) if widget is not None]
        for widget in widgets:
            widget.blockSignals(True)
        search.clear()
        if state is not None:
            state.setCurrentText("전체 상태")
        for widget in widgets:
            widget.blockSignals(False)
        period.set_key("all")

    def open_order_quote_picker(self):
        if not self.manager or self.task or getattr(self, "demo_mode", False):
            return
        self.show_pending_quotes()
        self.navigate(self.PAGE_QUOTES)
        self.draft_search.setFocus()

    def show_pending_quotes(self):
        self.draft_search.clear()
        self.draft_state.setCurrentText("입금대기")
        self.draft_period.set_key("all")


    def build_drafts(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        self.draft_search = QLineEdit()
        self.draft_search.setPlaceholderText("고객명 · 견적번호 · 연락처 · 묘목 검색")
        self.draft_search.setToolTip("견적번호·고객명·연락처·메일주소·묘목·규격·판매자 요청사항을 검색합니다.")
        self.draft_search.setClearButtonEnabled(True)
        self.draft_search.textChanged.connect(lambda: self.refresh_filtered_list("draft"))
        self.draft_search.setMinimumWidth(150)
        self.draft_search.setMaximumWidth(400)
        filters = QHBoxLayout()
        filters.addWidget(self.draft_search, 2)
        filters.addStretch(1)
        self.draft_period = ListPeriodFilter("month")
        self.draft_state = QComboBox()
        self.draft_state.addItems(["전체 상태", "입금대기", "작성중"])
        self.draft_state.setAccessibleName("견적 상태")
        self.draft_period.changed.connect(lambda: self.refresh_filtered_list("draft"))
        self.draft_state.currentIndexChanged.connect(lambda: self.refresh_filtered_list("draft"))
        filters.addWidget(self.draft_period)
        filters.addWidget(self.draft_state)
        # A안: 견적 작업대는 주황 하나. 카드와 필터는 작업대 안의 구분(입금대기·작성중·전체)만.
        page.setProperty("category", "quotes")
        amber = CATEGORY["quotes"]
        self.draft_cards = StageCards(page)
        self.draft_cards.add("pending", "입금대기 견적", amber["solid"], amber["on"])
        self.draft_cards.add("drafting", "작성중", amber["tint"], amber["ink"], "확정 전 견적")
        self.draft_cards.add("all", "전체 견적", amber["tint"], amber["ink"], "이 PC에 보관된 견적")
        layout.addWidget(self.draft_cards)
        state_tabs, self.draft_state_buttons = self.filter_buttons(
            (("입금대기", "입금대기"), ("작성중", "작성중"), ("전체", "전체 상태")),
            lambda value: self.draft_state.setCurrentText(value))
        self.draft_state.hide()
        layout.addLayout(state_tabs)
        layout.addLayout(filters)
        summary = QHBoxLayout()
        self.draft_filter_summary = label("", "muted", True)
        summary.addWidget(self.draft_filter_summary, 1)
        self.pending_quotes_button = button("전체 입금대기 보기", self.show_pending_quotes)
        summary.addWidget(self.pending_quotes_button)
        layout.addLayout(summary)
        self.draft_table = table(["견적번호", "상태", "작성일", "고객명", "연락처", "메일", "공식견적서", "품목", "판매금액", "자료 위치"])
        self.draft_sort_descending = True
        header = self.draft_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setSortIndicatorShown(True)
        header.setSortIndicator(3, Qt.SortOrder.DescendingOrder)
        self.draft_table.horizontalHeaderItem(3).setText("고객 / 견적번호 ↕")
        self.draft_table.horizontalHeaderItem(3).setToolTip("클릭하면 견적번호 순서를 바꿉니다.")
        header.sectionClicked.connect(self.sort_drafts_by_header)
        header.setMinimumSectionSize(70)
        for column, width in enumerate((190, 115, 145, 100, 135, 220, 105, 320, 120)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
            self.draft_table.setColumnWidth(column, width)
        header.setSectionResizeMode(7, QHeaderView.ResizeMode.Stretch)
        self.draft_table.set_column_layout(((3, 2, 215), (1, .5, 140), (7, 3, 235), (8, 1, 155), (9, .5, 100)))
        self.draft_table.setItemDelegateForColumn(3, CustomerDelegate(self.draft_table))
        self.draft_table.setItemDelegateForColumn(1, StatusDelegate(self.draft_table))
        self.draft_table.set_row_stripe(lambda row: (
            amber["solid"] if 0 <= row < len(getattr(self, "draft_statuses", [])) and self.draft_statuses[row] != "작성중"
            else amber["line"]))
        self.draft_table.itemSelectionChanged.connect(self.update_controls)
        self.draft_table.itemDoubleClicked.connect(self.open_draft)
        layout.addWidget(self.draft_table)
        self.draft_page_layout = layout  # V2 QML 목록을 표 자리에 나란히 둔다.
        self.draft_more = button("50건 더 보기", lambda: self.more_list_rows("draft"))
        self.draft_more.hide()
        layout.addWidget(self.draft_more)
        bar = QHBoxLayout()
        self.draft_open = button("견적 결과 확인", self.open_draft, True)
        set_button_icon(self.draft_open, "open", "#ffffff")
        self.draft_selection_status = label("견적을 선택하세요.", "muted", True)
        bar.addWidget(self.draft_selection_status, 1)
        self.draft_delete = button("삭제", self.delete_selected_draft)
        self.draft_delete.setObjectName("danger")
        set_button_icon(self.draft_delete, "trash", "#F19B94")
        self.draft_delete.setToolTip("이 PC의 확정견적만 삭제 · Google Sheets 견적확정 원본 유지")
        bar.addWidget(self.draft_delete)
        bar.addWidget(self.draft_open)
        layout.addLayout(bar)
        return page

    def sort_drafts_by_header(self, section):
        if section not in (0, 3):
            return
        self.draft_sort_descending = not self.draft_sort_descending
        self.draft_table.horizontalHeader().setSortIndicator(
            3,
            Qt.SortOrder.DescendingOrder if self.draft_sort_descending else Qt.SortOrder.AscendingOrder,
        )
        self.refresh_workspace()

    def build_customer_management(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)

        bar = QHBoxLayout()
        self.sales_toolbar = bar
        self.sale_search = QLineEdit()
        self.sale_search.setClearButtonEnabled(True)
        self.sale_search.setPlaceholderText("고객 · 주문번호 · 연락처 검색")
        self.sale_search.setToolTip("주문번호·고객명·연락처·이메일·수령인·주소·품목을 검색합니다.")
        self.sale_search.setMinimumWidth(180)
        self.sale_search.setMaximumWidth(400)
        self.sale_search.textChanged.connect(lambda: self.refresh_filtered_list("sale"))
        self.state_filter = QComboBox()
        self.state_filter.setParent(page)
        self.state_filter.addItems(["전체 상태", "입금확인", "배송준비", "송장등록", "배송 대기", "입금·완료"])
        self.state_filter.setCurrentText("입금확인")
        self.state_filter.currentIndexChanged.connect(lambda: self.refresh_filtered_list("sale"))
        self.sale_period = ListPeriodFilter("all")
        self.sale_period.changed.connect(lambda: self.refresh_filtered_list("sale"))
        self.state_filter.setAccessibleName("판매 상태")
        bar.addWidget(self.sale_search, 2)
        bar.addStretch(1)
        bar.addWidget(self.sale_period)
        bar.addWidget(self.state_filter)
        self.sales_upload_button = button("서버에 올리기", self.upload_sales)
        self.sales_download_button = button("서버로부터 가져오기", self.download_sales)
        self.sales_export_button = button("엑셀 파일 저장", self.export_local_sales)
        self.sales_import_button = button("엑셀 파일 불러오기", self.import_local_sales)
        self.sales_upload_button.setToolTip("로컬 변경 자료만 주문번호·변경 버전을 확인한 뒤 서버에 저장합니다.")
        self.sales_download_button.setToolTip("서버 자료를 합칩니다. 로컬 미전송 수정과 삭제 기록은 유지합니다.")
        self.sales_export_button.setToolTip("확정견적·판매관리 두 엑셀에 복원용 원본과 미전송 변경을 보관합니다.")
        self.sales_import_button.setToolTip("나피에서 내보낸 파일의 보관자료를 합칩니다. 표의 셀을 직접 수정한 내용은 반영하지 않습니다.")
        tools = QHBoxLayout()
        tools.setContentsMargins(0, 0, 0, 0)
        for widget in (self.sales_upload_button, self.sales_download_button,
                       self.sales_export_button, self.sales_import_button):
            tools.addWidget(widget)
        layout.addLayout(bar)
        self.state_filter.hide()
        self.sale_search.setMaximumWidth(340)
        tabs, self.sales_filters = self.filter_buttons(
            (("입금확인", "입금확인"), ("배송준비", "배송준비"), ("송장등록", "송장등록"),
             ("판매완료", "판매완료"), ("배송 대기", "배송 대기"),
             ("입금·완료", "입금·완료"), ("전체", "전체 상태")), self.set_sales_filter)
        for value, tab in self.sales_filters.items():
            tab.setObjectName("stageTab")
            tab.setProperty("stage", SALES_STAGES.get("배송완료" if value == "판매완료" else value, SALES_STAGES["입금확인"])["key"])
        layout.insertLayout(0, tabs)
        # A안: 판매관리는 초록 계열. 카드는 처리할 단계(입금확인 → 송장등록)와 판매완료 화면으로 가는 카드.
        page.setProperty("category", "sales")
        self.sale_cards = StageCards(page)
        for stage, caption in (("입금확인", "배송 준비로 넘기기"), ("배송준비", "송장 출력 전"),
                               ("송장등록", "배송 중"), ("판매완료", "따로 모아 보기 →")):
            colors = SALES_STAGES.get(stage, SALES_STAGES["배송완료"])
            self.sale_cards.add(stage, stage, colors["solid"], colors["on"], caption)
        layout.insertWidget(0, self.sale_cards)
        self.sale_register_button = button("주문 등록 ▾", primary=True)
        register_menu = QMenu(self.sale_register_button)
        register_menu.addAction("기존 견적에서 입금확인", self.open_order_quote_picker)
        register_menu.addAction("신규 주문용 견적 작성", self.new_manual_quote)
        self.sale_register_button.setMenu(register_menu)
        self.sale_register_button.setToolTip("기존 견적 검색 또는 직접 견적 작성 · 입금확인으로 판매등록")
        self.header_actions.addWidget(self.sale_register_button)
        self.sale_register_button.hide()
        self.sales_data_button = button("자료 관리 ▾")
        self.sales_data_menu = QMenu(self)
        self.sales_data_actions = []
        for old_button in (self.sales_upload_button, self.sales_download_button, self.sales_export_button, self.sales_import_button):
            old_button.hide()
            action = self.sales_data_menu.addAction(old_button.text())
            action.triggered.connect(old_button.click)
            self.sales_data_actions.append((action, old_button))
        self.sales_data_menu.addSeparator()
        self.local_excel_folder_action = self.sales_data_menu.addAction("로컬 엑셀 폴더 열기", self.open_local_excel_folder)
        self.storage_status_action = self.sales_data_menu.addAction("자료 보관 상태")
        self.storage_status_action.triggered.connect(self.request_storage_status)
        self.pending_center_action = self.sales_data_menu.addAction("대기 내역 · 복구 기록", self.open_pending_center)
        self.sales_data_button.setMenu(self.sales_data_menu)
        self.sales_data_menu.aboutToShow.connect(self.update_sales_menu)
        self.header_actions.addWidget(self.sales_data_button)
        self.sales_data_button.hide()
        self.sale_filter_summary = label("", "muted", True)
        layout.addWidget(self.sale_filter_summary)
        tools.addStretch(1)
        self.sales_tools_box = QWidget(page)
        self.sales_tools_box.setLayout(tools)
        self.sales_tools_box.hide()

        self.sale_table = table([
            "주문번호", "상태", "주문일", "고객명", "연락처", "이메일",
            "수령인", "배송주소", "품목", "결제금액"
        ])
        header = self.sale_table.horizontalHeader()
        header.setStretchLastSection(False)
        header.setMinimumSectionSize(70)
        for column, width in enumerate((185, 105, 145, 110, 135, 205, 110, 260, 300, 120)):
            header.setSectionResizeMode(column, QHeaderView.ResizeMode.Interactive)
            self.sale_table.setColumnWidth(column, width)
        header.setSectionResizeMode(8, QHeaderView.ResizeMode.Stretch)
        self.sale_table.setWordWrap(False)
        self.sale_table.setTextElideMode(Qt.TextElideMode.ElideRight)
        self.sale_table.verticalHeader().setSectionResizeMode(QHeaderView.ResizeMode.Fixed)
        self.sale_table.set_column_layout(((0, .2, 180), (3, .8, 130), (8, 1.2, 100), (9, .6, 92), (1, .6, 88), (2, .5, 72)))
        self.sale_table.setItemDelegateForColumn(2, CompactDateDelegate(self.sale_table))
        self.sale_table.setItemDelegateForColumn(3, CustomerDelegate(self.sale_table))
        self.sale_table.setItemDelegateForColumn(1, StatusDelegate(self.sale_table))
        self.sale_table.itemSelectionChanged.connect(self.select_sale)
        self.sale_table.itemDoubleClicked.connect(self.open_customer_order)
        self.sale_splitter = QSplitter(Qt.Orientation.Horizontal)
        self.sale_splitter.setChildrenCollapsible(False)
        self.sale_detail = DetailPanel()
        self.sale_splitter.addWidget(self.sale_table)
        self.sale_splitter.addWidget(self.sale_detail)
        self.sale_splitter.setSizes([700, 400])
        self.sale_splitter.setStretchFactor(0, 1)
        layout.addWidget(self.sale_splitter, 1)
        self.sale_page_layout = layout
        self.sale_more = button("50건 더 보기", lambda: self.more_list_rows("sale"))
        self.sale_more.hide()
        layout.addWidget(self.sale_more)

        bottom = QHBoxLayout()
        self.customer_list_status = label("주문을 선택하세요.", "muted", True)
        bottom.addWidget(self.customer_list_status, 1)
        self.customer_open_button = button("고객 관리 열기", self.open_customer_order, True)
        self.sale_delete_button = button("삭제", self.delete_selected_sale)
        self.sale_delete_button.setObjectName("danger")
        set_button_icon(self.sale_delete_button, "trash", "#F19B94")
        self.sale_delete_button.hide()
        self.sale_delete_action = self.sales_data_menu.addAction("이 PC에서 삭제")
        self.sale_delete_action.triggered.connect(self.sale_delete_button.click)
        self.sales_data_actions.append((self.sale_delete_action, self.sale_delete_button))
        set_button_icon(self.customer_open_button, "orders", "#ffffff")
        self.customer_open_button.setText("고객 · 배송정보 수정")
        self.customer_open_button.setObjectName("secondary")
        self.sale_detail_primary = button("배송 준비 완료", self.sale_next_action, True)
        self.sale_detail.footer.addWidget(self.sale_detail_primary)
        self.sale_detail.footer.addWidget(self.customer_open_button)
        self.sale_quote_button = button("공식견적서 보기", self.print_saved_quote)
        self.sale_detail.footer.addWidget(self.sale_quote_button)
        self.sale_cancel_button = button("구매 취소", lambda: self.open_sale_action("cancel"))
        self.sale_cancel_button.setProperty("role", "danger")
        self.sale_detail.footer.addWidget(self.sale_cancel_button)
        self.customer_list_status.hide()
        self.refresh_sale_detail()
        return page

    def build_shipping(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        bar = QHBoxLayout()
        self.shipping_search = QLineEdit()
        self.shipping_search.setClearButtonEnabled(True)
        self.shipping_search.setPlaceholderText("주문번호 · 수령인 · 주소 · 송장번호 검색")
        self.shipping_search.setMinimumWidth(150)
        self.shipping_search.setMaximumWidth(400)
        self.shipping_search.textChanged.connect(lambda: self.refresh_filtered_list("shipping"))
        self.shipping_period = ListPeriodFilter("all")
        self.shipping_period.changed.connect(lambda: self.refresh_filtered_list("shipping"))
        bar.addWidget(self.shipping_search, 2)
        bar.addStretch(1)
        bar.addWidget(self.shipping_period)
        layout.addLayout(bar)
        info = QHBoxLayout()
        self.shipping_filter_summary = label("", "muted", True)
        info.addWidget(self.shipping_filter_summary, 1)
        self.shipping_logen_button = button("로젠 기업택배 열기 ↗", lambda: QDesktopServices.openUrl(QUrl("https://logis.ilogen.com")))
        info.addWidget(self.shipping_logen_button)
        layout.addLayout(info)
        self.shipping_table = table(["주문번호", "수령인", "연락처", "배송주소", "수량", "배송 상태", "송장번호", "판매금액"])
        self.shipping_table.setSelectionMode(self.shipping_table.SelectionMode.ExtendedSelection)
        self.shipping_table.itemSelectionChanged.connect(self.select_shipping)
        self.shipping_columns = ((0, .6, 180), (1, 1, 130), (3, 2.8), (4, 1), (5, 1.8), (6, 1.8))
        self.shipping_table.set_column_layout(self.shipping_columns)
        layout.addWidget(self.shipping_table, 1)
        self.shipping_page_layout = layout
        self.shipping_more = button("50건 더 보기", lambda: self.more_list_rows("shipping"))
        self.shipping_more.hide()
        layout.addWidget(self.shipping_more)
        self.shipping_status = label("주문을 선택하세요. Ctrl 또는 Shift로 여러 주문을 선택할 수 있습니다.", "muted", True)
        layout.addWidget(self.shipping_status)
        panel, box = card("송장번호 반영 · 확인")
        line = QHBoxLayout()
        self.tracking_input = QLineEdit()
        self.tracking_input.setPlaceholderText("로젠에서 발급받은 송장번호 11자리")
        self.tracking_input.setMaxLength(20)
        self.tracking_input.setClearButtonEnabled(True)
        self.tracking_input.setReadOnly(True)
        self.tracking_input.setToolTip("선택한 한 건에만 반영됩니다. 번호 등록을 눌러 저장하세요.")
        self.tracking_save = button("번호 등록", self.save_tracking, True)
        self.shipping_edit = button("배송정보 수정", self.edit_shipping_order)
        line.addWidget(self.tracking_input, 1)
        line.addWidget(self.tracking_save)
        line.addWidget(self.shipping_edit)
        box.addLayout(line)
        actions = QHBoxLayout()
        self.export_button = button("선택 주문 로젠 XLS 저장", self.export_shipping, True)
        self.import_button = button("송장 XLS / CSV 가져오기", self.import_shipping)
        self.print_button = button("송장번호 · 출고 확인서 출력", self.print_shipping)
        self.shipping_complete = button("배송완료 처리", self.complete_shipping, True)
        self.shipping_complete.setEnabled(False)
        self.shipping_complete.setToolTip("실제 배송이 완료된 주문을 선택해 완료 처리합니다.")
        preparation = QHBoxLayout()
        self.shipping_prepare_label = label("송장 준비", "sectionTitle")
        preparation.addWidget(self.shipping_prepare_label)
        preparation.addWidget(self.export_button)
        preparation.addStretch()
        self.shipping_select_all = button("전체 선택", self.shipping_table.selectAll)
        self.shipping_select_none = button("선택 해제", self.shipping_table.clearSelection)
        preparation.addWidget(self.shipping_select_all)
        preparation.addWidget(self.shipping_select_none)
        layout.addLayout(preparation)
        actions.addWidget(self.import_button)
        actions.addStretch()
        actions.addWidget(self.shipping_complete)
        actions.addWidget(self.print_button)
        box.addLayout(actions)
        layout.addWidget(panel)
        self.shipping_panel = panel
        self.export_button.setToolTip("선택 주문을 로젠 XLS로 저장하고 로젠 프로그램에 불러와 운송장을 출력하세요.")
        set_button_icon(self.export_button, "document", "#ffffff")
        set_button_icon(self.import_button, "folder")
        set_button_icon(self.tracking_save, "save", "#ffffff")
        return page

    def open_sales_analytics(self, mode="customers"):
        self.analytics_page.set_mode(mode)
        self.navigate(self.PAGE_ANALYTICS)

    def navigate(self, index):
        self.stack.setCurrentIndex(index)
        if index == self.PAGE_ANALYTICS:
            self.analytics_page.refresh()
        if index == self.PAGE_HOME:
            self.refresh_dashboard()
        if index == self.PAGE_INQUIRIES:
            self.inquiries_page.refresh_local()
        if index in (self.PAGE_FARMS, self.PAGE_SPECIES):
            # Do not rebuild the hidden species/inventory page when opening farms.
            page = self.farms_page if index == self.PAGE_FARMS else self.species_page
            page.refresh_local()
            self.set_page_count(index, len(page.rows))
        if index == self.PAGE_COMPLETED:
            self.completed_page.refresh()
        self.update_page_title(index)
        if hasattr(self, "full_sync_button"):
            # 2027-01-02 요청: 휴대폰 연결·새 견적 확인·모든 자료 받기 버튼은 업무현황에만 둔다(F5는 어느 화면에서나 동작).
            for widget in (self.phone_connection_button, self.sync_button, self.full_sync_button):
                widget.setVisible(index == self.PAGE_HOME)
        if hasattr(self, "page_action_widgets"):
            for page, widget in self.page_action_widgets.items():
                # 새 화면 안에 같은 버튼이 있으면 머리글에서는 숨긴다.
                widget.setVisible(index == page and not (self.modern_lists_on and page in self.MODERN_OWN_ACTION))
            self.report_shipping_history.setVisible(index == self.PAGE_REPORTS)
            self.species_analysis_button.setVisible(index in (self.PAGE_SPECIES, self.PAGE_REPORTS))
        if hasattr(self, "manual_quote_button"):
            self.manual_quote_button.setVisible(index == self.PAGE_REQUESTS)
        if hasattr(self, "sales_data_button"):
            self.sales_data_button.setVisible(index == self.PAGE_SALES)
            self.sale_register_button.setVisible(index == self.PAGE_SALES)
        for i, widget in enumerate(self.nav):
            widget.setChecked(i == index)
        self.home_nav.setChecked(index == self.PAGE_HOME)
        if index == self.PAGE_REQUESTS and self.workspace_ready:
            self.mark_requests_seen()
        self.sync_modern_lists()

    def build_dashboard(self):
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(30, 26, 30, 26)
        layout.setSpacing(20)
        header = QHBoxLayout()
        brand = label("NAMUFARM")
        brand.setStyleSheet("color:#89C79B;font-size:34px;font-weight:700;")
        header.addWidget(brand)
        header.addStretch()
        header.addWidget(label("오늘의 업무", "sectionTitle"))
        layout.addLayout(header)
        self.dashboard_values = {}
        # 2027-01-02: 카드 높이는 QSS로 지정한다(전역 QPushButton min-height가 setMinimumHeight를 덮어써 카드가 짓눌렸음).
        # 위쪽 업무색 띠 + 위 밝고 아래 어두운 면 + 아래 그림자 테두리로 입체감을 준다.
        def dashboard_box(accent, height, radius):
            return (f"QPushButton{{min-height:{height}px;max-height:{height + 40}px;padding:0;text-align:left;"
                    "background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #30363D,stop:1 #22262B);"
                    f"border:1px solid #454E58;border-top:4px solid {accent};border-radius:{radius}px;}}"
                    "QPushButton:hover{background:qlineargradient(x1:0,y1:0,x2:0,y2:1,stop:0 #3A424A,stop:1 #2A2F35);"
                    f"border-color:{accent};}}"
                    "QPushButton:pressed{background:#1D2125;}"
                    f"QPushButton:focus{{border-color:{accent};}}")
        cards = QHBoxLayout()
        cards.setSpacing(18)
        for key, title, color in (("requests", "신규 견적", "#81B6FF"), ("quotes", "입금 대기", "#F3C377"),
                                  ("shipping", "배송 대기", "#F49797"), ("inquiries", "고객 문의", "#89C79B")):
            tile = QPushButton()
            tile.setStyleSheet(dashboard_box(color, 160, 14))
            tile.setAccessibleName(title)
            tile.setCursor(Qt.CursorShape.PointingHandCursor)
            tile.clicked.connect(lambda checked=False, k=key: self.open_dashboard_item(k))
            box = QVBoxLayout(tile)
            box.setContentsMargins(22, 18, 22, 18)
            box.setSpacing(6)
            caption = label(title)
            caption.setStyleSheet("color:#C4CDD0;font-size:21px;font-weight:600;background:transparent;border:0;")
            value = label("—")
            value.setStyleSheet(f"color:{color};font-size:46px;font-weight:700;background:transparent;border:0;")
            for item in (caption, value):
                item.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
                box.addWidget(item)
            box.addStretch()
            self.dashboard_values[key] = value
            cards.addWidget(tile, 1)
        layout.addLayout(cards)
        amounts = QHBoxLayout()
        amounts.setSpacing(18)
        for key, title in (("today", "오늘 입금액"), ("month", "이번 달 매출")):
            row = QPushButton()
            row.setStyleSheet(dashboard_box("#5E8F72", 92, 12))
            row.setAccessibleName(title)
            row.setCursor(Qt.CursorShape.PointingHandCursor)
            row.clicked.connect(lambda checked=False, k=key: self.open_dashboard_item(k))
            inner = QHBoxLayout(row)
            inner.setContentsMargins(24, 10, 24, 10)
            name, value = label(title), label("—")
            name.setStyleSheet("color:#C4CDD0;font-size:20px;font-weight:600;background:transparent;border:0;")
            value.setStyleSheet("color:#F2F4F3;font-size:31px;font-weight:700;background:transparent;border:0;")
            for item in (name, value):
                item.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)
            inner.addWidget(name)
            inner.addStretch()
            inner.addWidget(value)
            self.dashboard_values[key] = value
            amounts.addWidget(row, 1)
        layout.addLayout(amounts)
        shortcuts = QHBoxLayout()
        shortcuts.setSpacing(18)
        self.dashboard_manual_quote = button("+ 직접 견적", self.new_manual_quote, True)
        self.dashboard_manual_quote.setMinimumHeight(48)
        self.dashboard_manual_quote.setToolTip("기존 견적 작성 창을 바로 엽니다.")
        self.dashboard_shipping_shortcut = button("송장 관리", self.open_dashboard_shipping)
        self.dashboard_shipping_shortcut.setMinimumHeight(48)
        self.dashboard_shipping_shortcut.setToolTip("주소 확인 및 배송 준비가 끝난 주문의 송장 목록을 엽니다.")
        for shortcut in (self.dashboard_manual_quote, self.dashboard_shipping_shortcut):
            shortcut.setStyleSheet("QPushButton{min-height:56px;font-size:18px;font-weight:700;border-radius:12px;}")
            shortcut.setCursor(Qt.CursorShape.PointingHandCursor)
        shortcuts.addWidget(self.dashboard_manual_quote, 1)
        shortcuts.addWidget(self.dashboard_shipping_shortcut, 1)
        layout.addLayout(shortcuts)
        self.dashboard_sync = label("로컬 자료 확인 전", wrap=True)
        self.dashboard_sync.setStyleSheet("color:#ABB5BD;font-size:16px;")
        layout.addWidget(self.dashboard_sync)
        layout.addStretch()
        # V2 QML 시범 화면은 같은 자리에 겹쳐 두고, 설정에서 켜면 보여 준다(기존 화면은 항상 유지).
        self.dashboard_stack = QStackedWidget()
        self.dashboard_stack.addWidget(page)
        self.modern_dashboard = None
        return self.dashboard_stack

    @staticmethod
    def dashboard_sale_matches(row, wanted):
        stage = order_stage(row)
        if wanted == "배송 대기":
            return stage in ("입금확인", "배송준비", "송장등록")
        if wanted == "입금·완료":
            # Android normalizes legacy 배송확인 as delivered. Count it only as
            # paid here; the existing PC action/status rules stay unchanged.
            return stage in ("입금확인", "배송준비", "송장등록", "배송완료", "배송확인")
        if wanted == "판매완료":
            return stage == "배송완료"
        if wanted == "전체 상태":
            return stage != "배송완료"  # 배송완료 주문은 판매완료 화면에 모은다.
        return stage == wanted

    @staticmethod
    def dashboard_sales_rows(rows):
        """Remove literal duplicate rows only; different rows with the same ID stay visible."""
        unique = []
        by_number, by_sold, by_source = {}, {}, {}
        conflict = False
        for row in rows:
            number = row["metadata"]["orderNumber"]
            same = by_number.setdefault(number, [])
            if row in same:
                continue
            if same:
                conflict = True
            same.append(row)
            sold = sale_number(row)
            if sold.startswith("SOLD-"):
                previous = by_sold.setdefault(sold, number)
                if previous != number:
                    conflict = True
            if is_completed(row):
                source = row["private"]["order"].get("sourceRequestId")
                if source and by_source.setdefault(source, number) != number:
                    conflict = True
            unique.append(row)
        return unique, conflict

    def refresh_dashboard(self):
        if not hasattr(self, "dashboard_values") or not hasattr(self, "stack") or self.stack.currentIndex() != self.PAGE_HOME:
            return
        available = bool(self.manager or getattr(self, "demo_mode", False))
        values = {key: "—" for key in self.dashboard_values}
        sales, duplicate_orders = self.dashboard_sales_rows(self.data.get("sales", []))
        if available:
            values["requests"] = f'{sum(r.get("status", "신규") == "신규" for r in self.data.get("requests", [])):,} 건'
            if not self.data.get("quoteReadError"):
                values["quotes"] = f'{sum(not r.get("paymentRegistered") for r in self.data.get("confirmedQuotes", [])):,} 건'
            sales_ready = not (self.data.get("saleReadError") or duplicate_orders)
            if sales_ready:
                values["shipping"] = f'{sum(self.dashboard_sale_matches(r, "배송 대기") for r in sales):,} 건'
            now = datetime.now(SEOUL).date()
            today, month, incomplete = 0, 0, False
            for row in sales:
                if not self.dashboard_sale_matches(row, "입금·완료"):
                    continue
                meta = row["metadata"]
                day = first_date(meta.get("paidAt"), meta.get("purchasedAt"), meta.get("orderDate"))
                if day is None:
                    incomplete = True
                    continue
                amount = meta["totalPrice"] + meta.get("taxAmount", 0)
                if day == now:
                    today += amount
                if is_completed(row) and now.replace(day=1) <= completed_day(meta) <= now:
                    month += amount
            if sales_ready and not incomplete:
                values["today"], values["month"] = money(today), money(month)
            if not getattr(self, "demo_mode", False) and self.manager:
                try:
                    rows = self.inquiries_page.service().store.rows()
                    values["inquiries"] = f'{sum(r.get("status") == "open" and not r.get("expired") for r in rows):,} 건'
                except Exception:
                    pass  # Unavailable is not an empty inbox.
        for key, value in values.items():
            self.dashboard_values[key].setText(value)
        if getattr(self, "demo_mode", False):
            status = "예시 자료 · 실제 서버 미연결"
        elif not available:
            status = "PC 자료를 열어주세요."
        elif self.task is not None:
            status = "동기화·작업 진행 중 · 현재 로컬 자료 기준"
        elif duplicate_orders:
            status = "중복 주문 연결 확인 필요 · 배송·금액 집계 보류"
        elif self._last_storage_transfer_error or self.data.get("copyError") or self.data.get("salesSyncConflict"):
            status = "자료 확인 필요 · 현재 로컬 자료 기준"
        else:
            status = "로컬 자료 기준"
        if available and not getattr(self, "demo_mode", False):
            pending = self.data.get("pendingCounts")
            total_pending = sum(pending.values()) if isinstance(pending, dict) else len(self.data.get("pending", []))
            summary = self.data.get("pendingSummary") or {}
            status += f" · 저장 확인 {summary.get('writePending', total_pending):,}건 · 결과 확인 {summary.get('resultPending', 0):,}건"
            status += "\n최근 서버 반영: " + self.last_sync_label.text()
        self.dashboard_sync.setText(status)
        self.dashboard_manual_quote.setEnabled(bool(self.manager and not self.task and not getattr(self, "demo_mode", False)))
        self.dashboard_shipping_shortcut.setEnabled(available)
        self.dashboard_sync.setStyleSheet("color:" + ("#F49797" if duplicate_orders or self._last_storage_transfer_error or self.data.get("copyError") else "#ABB5BD") + ";font-size:16px;")
        self.sync_modern_dashboard(bool(duplicate_orders or self._last_storage_transfer_error or self.data.get("copyError")))

    def apply_modern_ui(self, enabled):
        """V2 QML 화면 켜기/끄기. 불러오기 실패 시 기존 화면으로 돌아가고 설정을 끈다."""
        enabled = bool(enabled)
        self.ui_settings.setValue("ui/modernUi", enabled)
        if enabled and (self.modern_dashboard is None or self.modern_requests is None or not self.modern_lists):
            from .modern_ui import ModernDashboard, ModernRequests, qml_available
            try:
                if not qml_available():
                    raise RuntimeError("QML 화면 부품이 설치되어 있지 않습니다.")
                if self.modern_dashboard is None:
                    self.modern_dashboard = ModernDashboard(self.open_dashboard_item, self.new_manual_quote,
                                                            self.open_dashboard_shipping, self)
                    self.modern_dashboard.view.sceneGraphError.connect(self.modern_graphics_failed)
                    self.dashboard_stack.addWidget(self.modern_dashboard)
                # 열기·삭제는 기존 버튼을 눌러 활성 조건과 삭제 확인창을 그대로 거친다.
                if self.modern_requests is None:
                    self.modern_requests = ModernRequests(self.select_request_id, self.request_quote_button.click,
                                                          self.delete_button.click, self)
                    self.modern_requests.view.sceneGraphError.connect(self.modern_graphics_failed)
                    self.request_page_layout.insertWidget(
                        self.request_page_layout.indexOf(self.request_splitter) + 1, self.modern_requests, 1)
                from .modern_lists import CompletedListAdapter, InquiryListAdapter, ModernList, NurseryListAdapter, QuoteListAdapter, SaleListAdapter
                views = {"draft": ModernList(QuoteListAdapter(self), self), "sale": ModernList(SaleListAdapter(self), self),
                         "completed": ModernList(CompletedListAdapter(self), self),
                         "inquiry": ModernList(InquiryListAdapter(self), self),
                         "farms": ModernList(NurseryListAdapter(self, self.farms_page), self),
                         "species": ModernList(NurseryListAdapter(self, self.species_page), self)}
                from .modern_shipping import ModernShipping
                from .modern_report import ModernReport
                from .modern_settings import ModernSettings
                from .modern_stock import ModernStock
                views["shipping"], views["stock"] = ModernShipping(self), ModernStock(self)
                views["report"], views["settings"] = ModernReport(self), ModernSettings(self)
                for kind, page_layout, anchor in (("shipping", self.shipping_page_layout, self.shipping_table),
                                                  ("inquiry", self.inquiries_page.layout(), self.inquiries_page.table),
                                                  ("farms", self.farms_page.layout(), self.farms_page.table),
                                                  ("species", self.species_page.species_layout, self.species_page.table),
                                                  ("stock", self.species_page.stock_layout, self.species_page.stock_classic),
                                                  ("report", self.report_page_layout, self.report_table),
                                                  ("settings", self.connection_page_layout, self.connection_scroll),
                                                  ("draft", self.draft_page_layout, self.draft_table),
                                                  ("sale", self.sale_page_layout, self.sale_splitter),
                                                  ("completed", self.completed_page.page_layout, self.completed_page.table)):
                    views[kind].view.sceneGraphError.connect(self.modern_graphics_failed)
                    page_layout.insertWidget(page_layout.indexOf(anchor) + 1, views[kind], 1)
                self.modern_lists = views
            except Exception as error:
                self.message.setText("새 화면을 불러오지 못해 기존 화면을 사용합니다 · " + str(error)[:160])
                self.modern_ui_check.blockSignals(True)
                self.modern_ui_check.setChecked(False)
                self.modern_ui_check.blockSignals(False)
                self.ui_settings.setValue("ui/modernUi", False)
                enabled = False
        if self.modern_dashboard is not None:
            self.dashboard_stack.setCurrentWidget(self.modern_dashboard if enabled else self.dashboard_stack.widget(0))
        if self.modern_requests is not None:
            self.request_splitter.setVisible(not enabled)
            self.modern_requests.setVisible(enabled)
        self.set_modern_lists(enabled)
        if not enabled and self.progress_toast:
            self.progress_toast.dismiss()
        self.refresh_dashboard()
        self.sync_modern_requests()
        self.sync_modern_lists()

    def attach_modern_workbench(self, dialog):
        """V2 작업대를 덮는다. 실패하면 기존 작업대를 그대로 쓴다."""
        if not self.modern_ui_check.isChecked():
            return
        try:
            from .modern_workbench import attach_workbench
            if attach_workbench(dialog, self.modern_graphics_failed) is not None:
                dialog.modern_attach = self.attach_modern_workbench  # 확정견적에서 여는 수정 창에도 적용
        except Exception as error:
            self.message.setText("새 작업대를 불러오지 못해 기존 작업대를 사용합니다 · " + str(error)[:160])

    def attach_modern_order(self, dialog):
        """V2 고객·배송정보 창을 덮는다. 실패하면 기존 창을 그대로 쓴다."""
        if not self.modern_ui_check.isChecked():
            return
        try:
            from .modern_order import attach_order
            attach_order(dialog, self.modern_graphics_failed)
        except Exception as error:
            self.message.setText("새 배송정보 창을 불러오지 못해 기존 창을 사용합니다 · " + str(error)[:160])

    def modern_graphics_failed(self, _error, detail):
        """그래픽 초기화 실패: 지금은 기존 화면, 다음 실행은 소프트웨어 그리기로 자동 재시도(한 번)."""
        retry = not self.ui_settings.value("ui/softwareRender", False, type=bool)
        self.ui_settings.setValue("ui/softwareRender", True)
        def fall_back():
            self.modern_ui_check.setChecked(False)
            if retry:
                self.ui_settings.setValue("ui/modernUi", True)
            self.message.setText("그래픽 오류로 기존 화면을 사용합니다" + (" · 다음 실행 때 호환 모드로 다시 시도합니다" if retry else "")
                                 + " · " + str(detail)[:120])
        QTimer.singleShot(0, fall_back)

    def sync_modern_dashboard(self, alert=False):
        if getattr(self, "modern_dashboard", None) is None or self.dashboard_stack.currentWidget() is not self.modern_dashboard:
            return
        current = datetime.now(SEOUL)
        weekday = ("월", "화", "수", "목", "금", "토", "일")[current.weekday()]
        try:
            self.modern_dashboard.update_values(
                {key: widget.text() for key, widget in self.dashboard_values.items()},
                date_text=f"{current:%Y.%m.%d} ({weekday})", status_text=self.dashboard_sync.text(),
                alert=alert, busy=self.task is not None,
                manual_enabled=self.dashboard_manual_quote.isEnabled(),
                shipping_enabled=self.dashboard_shipping_shortcut.isEnabled(),
                large=bool(QApplication.instance().property("namufarmLargeFont")))
        except Exception as error:  # 표시 실패가 업무를 막지 않도록 기존 화면으로 돌아간다.
            self.message.setText("새 화면 표시 오류로 기존 화면을 사용합니다 · " + str(error)[:160])
            self.dashboard_stack.setCurrentIndex(0)

    def modern_progress_toast(self):
        if not (hasattr(self, "modern_ui_check") and self.modern_ui_check.isChecked()):
            return None
        if self.progress_toast is None:
            from .modern_ui import ProgressToast, qml_available
            if not qml_available():
                return None
            try:
                self.progress_toast = ProgressToast(self)
            except Exception:
                self.progress_toast = False  # 한 번 실패하면 기존 아래 상태줄만 사용
        return self.progress_toast or None

    def open_dashboard_shipping(self):
        if self.tracking_input.isModified() and self.tracking_input.text().strip():
            self.navigate(self.PAGE_SHIPPING)
            self.message.setText("입력 중인 송장번호를 유지했습니다.")
            return
        self.shipping_search.clear()
        self.shipping_period.set_key("all")
        self.navigate(self.PAGE_SHIPPING)

    def open_dashboard_item(self, key):
        if key == "requests":
            self.request_quick_filter = "all"
            self.request_search.clear()
            self.refresh_requests()
            self.navigate(self.PAGE_REQUESTS)
        elif key == "quotes":
            self.show_pending_quotes()
            self.navigate(self.PAGE_QUOTES)
        elif key == "inquiries":
            self.inquiries_page.search.clear()
            self.inquiries_page.filter.setCurrentIndex(0)
            self.navigate(self.PAGE_INQUIRIES)
        elif key == "month":
            self.open_completed_sales(period="month")
        else:
            self.sale_search.clear()
            self.state_filter.setCurrentText("배송 대기" if key == "shipping" else "입금·완료")
            self.sale_period.set_key({"shipping": "all", "today": "today"}[key])
            self.navigate(self.PAGE_SALES)

    def request_sequence_max(self):
        return max(
            (int(row.get("sequence", 0) or 0) for row in self.data.get("requests", [])),
            default=0,
        )

    def update_request_badge(self, state=None):
        if self.request_nav_badge is None:
            return
        if state is None and self.manager and hasattr(self.manager, "request_notification_state"):
            state = self.manager.request_notification_state()
        seen = int((state or {}).get("seenSequence", 0) or 0)
        requests = [row for row in self.data.get("requests", []) if row.get("status", "신규") == "신규"]
        self.request_unread_count = sum(int(row.get("sequence", 0) or 0) > seen for row in requests)
        total = len(requests)
        # Keep the blue/white request count visible after opening the page, including zero.
        self.request_nav_badge.setText(str(total))
        self.request_nav_badge.setToolTip(f"견적요청 {total:,}건 · 미확인 {self.request_unread_count:,}건")
        self.request_nav_badge.setAccessibleName(f"견적요청 {total:,}건")
        self.request_nav_badge.show()

    def mark_requests_seen(self):
        if (
            getattr(self, "demo_mode", False)
            or not self.manager
            or not self.data.get("paired")
            or not hasattr(self.manager, "request_notification_state")
        ):
            self.update_request_badge({"seenSequence": self.request_sequence_max()})
            return
        state = self.manager.request_notification_state()
        current = self.request_sequence_max()
        if state is None:
            state = self.manager.save_request_notification_state(current, current)
        else:
            state = self.manager.save_request_notification_state(
                max(int(state.get("seenSequence", 0) or 0), current),
                max(int(state.get("notifiedSequence", 0) or 0), current),
            )
        self.update_request_badge(state)

    def refresh_request_notifications(self):
        if (
            getattr(self, "demo_mode", False)
            or not self.workspace_ready
            or not self.manager
            or not self.data.get("paired")
            or not hasattr(self.manager, "request_notification_state")
        ):
            self.update_request_badge({"seenSequence": self.request_sequence_max()})
            return

        current = self.request_sequence_max()
        state = self.manager.request_notification_state()
        if state is None:
            # First run on an already paired PC: use the existing local snapshot as
            # the baseline so old requests are not announced as newly arrived.
            state = self.manager.save_request_notification_state(current, current)
            self.update_request_badge(state)
            return

        notified = int(state.get("notifiedSequence", 0) or 0)
        arrivals = [
            row for row in self.data.get("requests", [])
            if row.get("status", "신규") == "신규"
            and int(row.get("sequence", 0) or 0) > notified
        ]
        if current > notified:
            state = self.manager.save_request_notification_state(
                int(state.get("seenSequence", 0) or 0),
                current,
            )

        if arrivals:
            count = len(arrivals)
            self._request_arrival_notice = f"NEW RFQ  >  신규 견적요청 {count}건 도착"
            if self.tray_icon is not None:
                self.tray_icon.showMessage(
                    "나무팜 · 신규 견적 요청",
                    f"새 견적 요청 {count}건이 들어왔습니다.",
                    QSystemTrayIcon.MessageIcon.Information,
                    6000,
                )
            if not self.isActiveWindow():
                QApplication.alert(self, 5000)

        if self.stack.currentIndex() == self.PAGE_REQUESTS:
            self.mark_requests_seen()
        else:
            self.update_request_badge(state)

    def open_new_requests_from_notification(self):
        self.showNormal()
        self.raise_()
        self.activateWindow()
        self.navigate(self.PAGE_REQUESTS)

    def job_finished(self, task, value, error, conflict, on_success):
        read_scope = getattr(task, "read_scope", "")
        read_started = getattr(task, "read_started", None)
        progress = getattr(task, "operation_progress", None)
        if progress is not None:
            progress.finish()
        super().job_finished(task, value, error, conflict, on_success)
        if progress is not None:
            if error:
                QMessageBox.warning(self, "처리 결과 확인", error)
            elif isinstance(value, dict) and value.get("copyError"):
                QMessageBox.warning(self, "처리 결과 확인", value["copyError"])
            else:
                QMessageBox.information(self, "처리 완료", self.message.text())
        if self.workspace_ready:
            self.refresh_nursery()
        self.set_status_state("error" if error else "success", "처리 실패" if error else "처리 완료")
        title = getattr(task, "operation_title", "")
        server_transfer = any(token in title for token in (
            "동기화", "서버 연결", "판매자료를 서버에 올리는", "서버 판매자료를 합치는",
            "서버 최신 자료를 PC", "서버 판매자료를 PC", "서버에서 농원", "새 견적 확인", "모든 자료 받기"))
        sync_errors = value.get("syncErrors", []) if isinstance(value, dict) else []
        if server_transfer:
            self._last_storage_transfer_error = str(error or " / ".join(sync_errors))
        if (not error and not sync_errors and isinstance(value, dict) and "requests" in value
                and server_transfer):
            completed = timestamp(datetime.now(SEOUL).timestamp() * 1000)
            completed_scope = read_scope or ("판매자료 반영" if "판매" in title else "서버 자료 반영")
            self.last_sync_label.setText("성공 · " + completed_scope + " · " + completed)
            if self.manager and not getattr(self, "demo_mode", False):
                try:
                    self.manager.vault.save_preference("storage-last-server-sync-at", int(datetime.now(SEOUL).timestamp() * 1000))
                    self.manager.vault.save_preference("storage-last-server-sync-scope", completed_scope)
                except Exception:
                    self.message.setText("서버 반영은 완료했으나 마지막 동기화 시각을 저장하지 못했습니다.")
            self.set_status_state("error" if sync_errors else "success", "일부 반영 · 확인 필요" if sync_errors else "동기화 완료")
        if self._request_arrival_notice:
            current = getattr(self.message, "details", self.message.text()).strip()
            self.message.setText(
                self._request_arrival_notice + ("  |  " + current if current else "")
            )
            self._request_arrival_notice = ""
        if not error and isinstance(value, dict) and value.get("transferNotice"):
            self.message.setText(value["transferNotice"])
            if value.get("salesSyncConflict") or "서버 반영 대기" in value["transferNotice"]:
                self.set_status_state("error", "서버 반영 대기")
        if read_scope:
            elapsed = f" · {monotonic() - read_started:.1f}초" if read_started is not None else ""
            copy_error = value.get("copyError", "") if isinstance(value, dict) else ""
            if error:
                message = f"{read_scope} 실패{elapsed} · {error}"
            else:
                message = value.get("transferNotice") or f"{read_scope} 완료 · 서버 → PC 반영"
                message += elapsed
                if copy_error:
                    message += " · " + copy_error
            self.message.setText(message)
            self.set_status_state("error" if error or sync_errors or copy_error else "success",
                                  read_scope + (" 실패" if error else " 일부 확인 필요" if sync_errors or copy_error else " 완료"))
        self.refresh_storage_status()
        toast = getattr(task, "progress_toast", None)
        if toast is not None and getattr(self.task, "progress_toast", None) is None:  # 이어진 새 작업의 알림은 건드리지 않음
            toast.finish(self.server_log_frame.property("state") != "error",
                         getattr(self.message, "details", self.message.text()))

    def refresh_storage_status(self):
        if not hasattr(self, "storage_status"):
            return
        pending = len(self.data.get("pending", []))
        if isinstance(self.data.get("pendingCounts"), dict):
            pending = sum(self.data["pendingCounts"].values())
        summary = self.data.get("pendingSummary") or {}
        write_pending = summary.get("writePending", pending)
        result_pending = summary.get("resultPending", 0)
        color = "#ABB5BD"
        if getattr(self, "demo_mode", False):
            text = "예시 자료 · 실제 저장·서버 반영은 하지 않습니다."
        elif self.manager is None:
            text = "PC 자료를 열면 저장·서버 반영 상태가 표시됩니다."
        else:
            local = "입력 중 · PC 저장 필요" if self.dirty else "PC 저장완료"
            if self.data.get("copyError"):
                local = "로컬 자료 확인 필요"
            transfer = f"서버 저장 확인 {write_pending:,}건 · 발송·문의 확인 {result_pending:,}건"
            if self.task is not None:
                transfer += " · 처리 중"
            elif self._last_storage_transfer_error:
                transfer += " · 서버 반영 실패, 다시 시도해주세요"
            recent = self.last_sync_label.text().removeprefix("성공 · ")
            text = f"{local} · {transfer} · 최근 서버 반영: {recent}"
            if pending or self.dirty or self.data.get("copyError") or self._last_storage_transfer_error:
                color = "#F1CD8D"
        if hasattr(self, "sidebar_connection"):
            failed = bool(self._last_storage_transfer_error)
            key = "danger" if failed else "accent"
            self.sidebar_connection.setStyleSheet(f"color:{TOKENS[key]};font-size:14px;")
            self.sidebar_connection.setText("● " + ("서버 확인 필요" if failed else "서버 연결 설정됨" if self.data.get("paired") else "연결 전"))
            self.sidebar_transfer.setText(f"서버 저장 확인 {write_pending:,}건\n발송·문의 확인 {result_pending:,}건")
            self.pending_button.setText(f"대기 내역 · {pending:,}건")
            self.pending_button.setEnabled(bool(self.manager and not self.task and not getattr(self, "demo_mode", False)))
        if hasattr(self, "status_pending"):
            self.status_connection.setText(self.sidebar_connection.text())
            copy_error = bool(self.data.get("copyError"))
            self.status_pending.setText(f"저장 확인 {write_pending:,} · 결과 확인 {result_pending:,}" +
                                        (" · 엑셀 확인 필요" if copy_error else ""))
            self.status_pending.setToolTip(text + "\n" + str(self.data.get("copyError") or
                                                               "판매관리 › 자료 관리 › 대기 내역에서 개별 확인"))
            self.status_pending.setStyleSheet(f"color:{TOKENS['quote-fg'] if pending or copy_error else TOKENS['muted']};")
            self.status_auto.setText("자동 가져오기 켜짐" if self.auto_check.isChecked() else "자동 가져오기 꺼짐")
        self.storage_status.setText(text)
        self.storage_status.setToolTip(
            "서버가 원본입니다. 업무현황의 새 견적 확인(F5)은 견적요청·확정견적만 갱신합니다. "
            "모든 자료 받기는 견적·판매·문의·농원·묘목·재고를 서버에서 받습니다. "
            "판매는 로컬 DB에서 관리하고 저장한 변경은 즉시 서버 전송을 시도합니다. "
            "‘엑셀 파일 저장’은 파일 내보내기이며 서버에 전송하지 않습니다.\n" +
            (self._last_storage_transfer_error or self.data.get("copyError", "")))
        large = bool(QApplication.instance().property("namufarmLargeFont"))
        self.storage_status.setStyleSheet(f"color:{color};font-size:{16 if large else 14}px;padding:0 8px;")
        self.refresh_dashboard()

    def update_controls(self):
        super().update_controls()
        if not self.workspace_ready:
            return
        ready = self.manager is not None and self.task is None
        self.full_sync_button.setEnabled(ready and not getattr(self, "demo_mode", False))
        paired = ready
        self.stack.setEnabled(self.task is None)
        for page in (self.farms_page, self.species_page):
            page.update_controls()
        self.inquiries_page.refresh_local()
        self.inquiries_page.update_controls()
        self.completed_page.update_controls()
        self.manual_quote_button.setEnabled(ready)
        self.sale_register_button.setEnabled(ready and not getattr(self, "demo_mode", False))
        self.request_quote_button.setEnabled(ready and self.request_table.currentRow() >= 0)
        self.refresh_request_detail()
        selected_draft = self.draft_table.currentRow()
        self.draft_open.setEnabled(ready and 0 <= selected_draft < len(self.draft_rows))
        self.draft_delete.setEnabled(ready and 0 <= selected_draft < len(self.draft_rows))
        if 0 <= selected_draft < len(self.draft_rows):
            draft = self.draft_rows[selected_draft]
            working = self.draft_statuses[selected_draft] == "작성중"
            self.draft_open.setText("이어서 작성" if working else "견적 결과 확인")
            self.draft_selection_status.setText(f"{draft['customerName']} · " + ("발송 전 작성중 견적" if working else "저장된 견적 결과 확인"))
        else:
            self.draft_selection_status.setText("견적을 선택하면 저장된 결과를 확인할 수 있습니다.")
        selected_shipping = self.selected_shipping()
        exportable = bool(selected_shipping) and all(
            row["metadata"]["status"] == "입금확인" and shipping_prepared(row["private"]["order"])
            and sale_number(row).startswith("SOLD-") for row in selected_shipping)
        self.export_button.setEnabled(paired and exportable)
        self.import_button.setEnabled(paired)
        self.print_button.setEnabled(ready and bool(selected_shipping)
                                     and all(shipping_ready(row["private"]["order"]) for row in selected_shipping))
        self.tracking_save.setEnabled(paired and len(selected_shipping) == 1
                                      and selected_shipping[0]["metadata"]["status"] == "입금확인")
        self.shipping_edit.setEnabled(ready and len(selected_shipping) == 1)
        self.export_button.setToolTip(
            "판매관리의 ‘서버로부터 가져오기’로 SOLD 번호를 발급받아주세요."
            if selected_shipping and any(not sale_number(row).startswith("SOLD-") for row in selected_shipping)
            else "주소를 확인한 입금확인 주문을 선택하세요. 송장 발급 전에도 로젠 XLS로 저장할 수 있습니다.")
        self.shipping_complete.setEnabled(ready and not getattr(self, "demo_mode", False)
                                          and len(selected_shipping) == 1
                                          and selected_shipping[0]["metadata"]["status"] == "입금확인"
                                          and shipping_ready(selected_shipping[0]["private"]["order"]))
        self.customer_open_button.setEnabled(ready and self.selected_sale is not None)
        self.refresh_sale_detail()
        self.sale_delete_button.setEnabled(ready and self.selected_sale is not None)
        self.sale_delete_button.setToolTip(
            "이 PC의 DB에서만 삭제 · 서버 원본 유지" if self.selected_sale is not None
            else "삭제할 판매 주문을 선택하세요.")
        for widget in (self.sales_upload_button, self.sales_download_button,
                       self.sales_export_button, self.sales_import_button):
            widget.setEnabled(ready and not getattr(self, "demo_mode", False))
        if getattr(self, "demo_mode", False):
            for widget in (self.sync_button, self.manual_quote_button, self.request_quote_button,
                           self.draft_open, self.draft_delete, self.customer_open_button, self.sale_delete_button,
                           self.export_button, self.import_button, self.print_button,
                           self.tracking_save, self.open_button, self.connect_button, self.report_button,
                           self.copy_button):
                widget.setEnabled(False)
        self.tracking_input.setReadOnly(not self.tracking_save.isEnabled())
        self.refresh_storage_status()
        self.sync_modern_lists()

    def apply_view(self, value):
        super().apply_view(value)
        if self.workspace_ready:
            self.refresh_nursery()
            self.inquiries_page.refresh_local()
            self.refresh_workspace()
            if self.stack.currentIndex() == self.PAGE_ANALYTICS:
                self.analytics_page.refresh()
            self.refresh_request_notifications()

    def refresh_nursery(self):
        for page in (self.farms_page, self.species_page):
            page.refresh_local()
        self.set_page_count(self.PAGE_FARMS, len(self.farms_page.rows))
        self.set_page_count(self.PAGE_SPECIES, len(self.species_page.rows))

    def refresh_workspace(self):
        # Confirmed quotes, like sales, are loaded from this PC's database.
        draft_pairs = [(draft, "입금확인" if draft.get("paymentRegistered") else "견적확정")
                       for draft in self.data.get("confirmedQuotes", [])]
        confirmed_ids = {d["id"] for d, _ in draft_pairs}
        draft_pairs += [(draft, "작성중") for draft in self.data.get("drafts", [])
                        if draft.get("workingCopy") and draft["id"] not in confirmed_ids]
        draft_pairs.sort(
            key=lambda pair: draft_quote_sort_key(pair[0]),
            reverse=self.draft_sort_descending,
        )
        total_quotes = len(draft_pairs)
        pending_count = sum(status == "견적확정" for _, status in draft_pairs)
        self.pending_quotes_button.setText(f"전체 입금대기 {pending_count:,}건 보기")
        wanted = self.draft_state.currentText()
        if hasattr(self, "draft_cards"):
            drafting_count = sum(status == "작성중" for _, status in draft_pairs)
            pending_total = sum(draft_amounts(d)["total"] for d, status in draft_pairs if status == "견적확정")
            self.draft_cards.set("pending", pending_count, "합계 " + money(pending_total) if pending_count else "입금을 기다리는 견적 없음")
            self.draft_cards.set("drafting", drafting_count)
            self.draft_cards.set("all", total_quotes)
            for value, widget in self.draft_state_buttons.items():
                count = {"입금대기": pending_count, "작성중": drafting_count}.get(value, total_quotes)
                widget.setText(f"{'전체' if value == '전체 상태' else value} {count:,}")
                widget.setChecked(value == wanted)
        draft_pairs = [(draft, status) for draft, status in draft_pairs
                       if (wanted == "전체 상태" or (wanted == "입금대기" and status == "견적확정") or wanted == status)
                       and self.draft_period.matches(first_date(draft.get("confirmedAt"), draft.get("createdAt")))]
        query = self.draft_search.text().strip().casefold()
        phone_query = query.replace("-", "").replace(" ", "")
        if query:
            draft_pairs = [(draft, status) for draft, status in draft_pairs
                           if query in " ".join((
                               draft_quote_number(draft), draft.get("customerName", ""),
                               draft.get("customerPhone", ""), draft.get("customerEmail", ""),
                               draft.get("note", ""),
                               " ".join(str(item.get(key, "")) for item in draft.get("items", [])
                                        for key in ("species", "specification", "remarks")),
                           )).casefold()
                           or (phone_query.isdigit() and phone_query in
                               draft.get("customerPhone", "").replace("-", "").replace(" ", ""))]
        matched_count = len(draft_pairs)
        draft_pairs = draft_pairs[:self._list_limits["draft"]]
        self._list_has_more["draft"] = matched_count > len(draft_pairs)
        self.draft_more.setVisible(self._list_has_more["draft"] and not self.modern_list_active("draft"))
        self.draft_filter_summary.setText(
            f"총 {matched_count:,}건 · 표시 {len(draft_pairs):,}건 · {self.draft_period.description()} · 확정일 기준(이전 자료는 작성일)")
        previous_index = self.draft_table.currentRow()
        previous_rows = getattr(self, "draft_rows", [])
        previous_id = previous_rows[previous_index]["id"] if 0 <= previous_index < len(previous_rows) else None
        self.draft_rows = [draft for draft, _status in draft_pairs]
        self.draft_statuses = [status for _draft, status in draft_pairs]
        self.draft_table.blockSignals(True)
        fill_table(self.draft_table, [(
            draft_quote_number(d),
            (status + f" · {self.data['draftExpiryDays'][d['id']]}일 후 정리"
             if status == "작성중" and self.data.get("draftExpiryDays", {}).get(d["id"], 31) <= 3 else
             status + " · 서버 확인 필요" if d.get("serverConflict") else status),
            timestamp(d["createdAt"]),
            d["customerName"],
            d["customerPhone"],
            d.get("customerEmail") or "—",
            "요청" if d.get("formalQuoteRequested") else "—",
            ", ".join(f"{i['species']} {i['quantity']:,}주" for i in d["items"]),
            "작성 중" if status == "작성중" else money(draft_amounts(d)["total"]),
            "로컬 DB",
        ) for d, status in draft_pairs])
        self.draft_table.set_empty_message(
            "조건에 맞는 견적이 없습니다.\n검색어·기간·상태를 바꾸거나 전체 입금대기를 확인하세요.")
        center_table_columns(self.draft_table, (0, 1, 2, 3, 4, 6, 8))
        customer_reference(self.draft_table, 3, 0)
        self.draft_table.clearSelection()
        self.draft_table.setCurrentCell(-1, -1)
        restored = next((i for i, draft in enumerate(self.draft_rows) if draft["id"] == previous_id), None)
        if restored is not None:
            self.draft_table.selectRow(restored)
        self.draft_table.blockSignals(False)
        self.set_page_count(self.PAGE_QUOTES, total_quotes)
        self.draft_table.horizontalHeaderItem(9).setToolTip("이 PC의 로컬 DB에서 불러온 견적")
        self.refresh_sales()
        self.refresh_shipping()
        self.completed_page.refresh()
        self.refresh_payment_summary()

    def refresh_sales(self):
        if not getattr(self, "workspace_ready", False):
            return super().refresh_sales()

        selected_number = (
            self.selected_sale["metadata"]["orderNumber"]
            if self.selected_sale else None
        )
        query = self.sale_search.text().strip().casefold()
        phone_query = query.replace("-", "").replace(" ", "")
        wanted = self.state_filter.currentText()
        sales, duplicate_orders = self.dashboard_sales_rows(self.data.get("sales", []))
        for value, widget in self.sales_filters.items():
            count = sum(self.dashboard_sale_matches(row, value)
                        for row in sales)
            widget.setText(f"{'전체' if value == '전체 상태' else value} {count:,}")
            widget.setChecked(value == wanted)
            if hasattr(self, "sale_cards") and value in ("입금확인", "배송준비", "송장등록", "판매완료"):
                self.sale_cards.set(value, count)

        status_priority = {"입금확인": 0, "배송완료": 1, "구매취소": 2}
        rows = []
        for row in sales:
            meta = row["metadata"]
            order = row["private"]["order"]
            display_status = order_stage(row)
            if not self.dashboard_sale_matches(row, wanted):
                continue
            if not self.sale_period.matches(first_date(meta.get("paidAt"), meta.get("purchasedAt"), meta.get("orderDate"))):
                continue
            address = " ".join(filter(None, [
                f"({order.get('zipNo')})" if order.get("zipNo") else "",
                order.get("roadAddress", ""),
                order.get("detailAddress", ""),
            ])).strip()
            items_text = ", ".join(
                f"{item['species']} {item['quantity']:,}주"
                for item in meta.get("items", [])
            )
            searchable = " ".join([
                meta["orderNumber"], sale_number(row), display_status,
                order.get("customerName", ""), order.get("customerPhone", ""),
                order.get("customerEmail", ""), order.get("receiverName", ""),
                address, items_text, tracking_number(order),
            ]).casefold()
            if query and query not in searchable and not (phone_query.isdigit() and phone_query in
                    order.get("customerPhone", "").replace("-", "").replace(" ", "")):
                continue
            rows.append(row)

        rows.sort(
            key=lambda row: (
                status_priority.get(customer_status_text(row["metadata"]["status"]), 9),
                -int(row["metadata"].get("purchasedAt", 0) or 0),
                row["metadata"]["orderNumber"],
            )
        )
        matched_count = len(rows)
        rows = rows[:self._list_limits["sale"]]
        self._list_has_more["sale"] = matched_count > len(rows)
        self.sale_more.setVisible(self._list_has_more["sale"] and not self.modern_list_active("sale"))
        self.sale_filter_summary.setText(
            f"총 {matched_count:,}건 · 표시 {len(rows):,}건 · {self.sale_period.description()} · 입금확인일 기준(이전 자료는 주문일)"
            + (" · 주문 연결 중복 확인 필요" if duplicate_orders else "")
            + (" · 일부 자료 읽기 실패" if self.data.get("saleReadError") else ""))
        self.sale_rows = rows
        self.sale_table.set_row_stripe(lambda row: (
            SALES_STAGES.get(order_stage(self.sale_rows[row]), SALES_STAGES["배송완료"])["solid"]
            if 0 <= row < len(self.sale_rows) else None))
        table_rows = []
        for row in rows:
            meta = row["metadata"]
            order = row["private"]["order"]
            address = " ".join(filter(None, [
                f"({order.get('zipNo')})" if order.get("zipNo") else "",
                order.get("roadAddress", ""),
                order.get("detailAddress", ""),
            ])).strip() or "미입력"
            items_text = ", ".join(
                f"{item['species']} {item['quantity']:,}주"
                for item in meta.get("items", [])
            ) or "—"
            table_rows.append((
                sale_number(row) if sale_number(row).startswith("SOLD-") else "번호 발급 대기",
                order_stage(row),
                date_text(time_value(meta.get("paidAt"), meta.get("purchasedAt"), meta.get("orderDate"))),
                order.get("customerName", ""),
                order.get("customerPhone", ""),
                order.get("customerEmail") or "—",
                order.get("receiverName") or "—",
                address,
                items_text,
                money(meta["totalPrice"] + meta.get("taxAmount", 0)),
            ))

        self.sale_table.blockSignals(True)
        self.sale_table.set_empty_message("조건에 맞는 판매 기록이 없습니다.\n검색 조건이나 상태를 바꿔 확인하세요.")
        fill_table(self.sale_table, table_rows)
        for index, row in enumerate(self.sale_rows):
            cell = self.sale_table.item(index, 3)
            cell.setData(Qt.ItemDataRole.UserRole, phone_text(row["private"]["order"].get("customerPhone", "")))
            cell.setToolTip(cell.text() + "\n" + phone_text(row["private"]["order"].get("customerPhone", "")))
            self.sale_table.item(index, 9).setTextAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
            self.sale_table.item(index, 2).setToolTip(timestamp(time_value(row["metadata"].get("paidAt"), row["metadata"].get("purchasedAt"), row["metadata"].get("orderDate"))))
        self.sale_table.clearSelection()
        self.sale_table.setCurrentCell(-1, -1)
        self.sale_table.blockSignals(False)
        self.selected_sale = None

        if selected_number:
            index = next(
                (i for i, row in enumerate(self.sale_rows)
                 if row["metadata"]["orderNumber"] == selected_number),
                None,
            )
            if index is not None:
                self.sale_table.selectRow(index)
                self.selected_sale = self.sale_rows[index]

        self.customer_list_status.setText(
            f"목록 {len(self.sale_rows):,}건 · 입금확인 주문을 우선 표시합니다."
            if self.sale_rows else "조건에 맞는 판매·고객 기록이 없습니다."
        )
        self.set_page_count(self.PAGE_SALES, sum(order_stage(row) not in ("배송완료", "구매취소") for row in self.data.get("sales", [])))
        if self.selected_sale:
            self.select_sale()
        self.refresh_sale_detail()
        self.update_controls()

    def select_sale(self):
        if not getattr(self, "workspace_ready", False):
            return super().select_sale()
        index = self.sale_table.currentRow()
        self.selected_sale = self.sale_rows[index] if 0 <= index < len(self.sale_rows) else None
        if self.selected_sale:
            order = self.selected_sale["private"]["order"]
            number = self.selected_sale["metadata"]["orderNumber"]
            shown_number = sale_number(self.selected_sale)
            self.customer_list_status.setText(
                (f"{shown_number} · " if shown_number else "") +
                f"{order.get('customerName','')} · "
                f"{customer_status_text(self.selected_sale['metadata']['status'])} · "
                + ("다음 작업: 배송정보 · 송장 준비" if customer_status_text(self.selected_sale['metadata']['status']) == "입금확인"
                   else "완료 내역 확인")
            )
        else:
            self.customer_list_status.setText("주문을 선택하세요.")
        self.update_controls()

    def update_sales_menu(self):
        ready = bool(self.manager and not self.task and not getattr(self, "demo_mode", False))
        self.storage_status_action.setEnabled(ready)
        self.local_excel_folder_action.setEnabled(ready)
        self.pending_center_action.setEnabled(ready)
        self.pending_center_action.setText(self.pending_button.text() + " · 복구 기록")
        for action, original in self.sales_data_actions:
            action.setEnabled(original.isEnabled())

    def refresh_sale_detail(self):
        if not hasattr(self, "sale_detail_primary"):
            return
        row = self.selected_sale
        ready = bool(row and self.manager and not self.task and not getattr(self, "demo_mode", False))
        self.sale_detail_primary.setEnabled(False)
        self.sale_quote_button.setEnabled(ready and bool(row["private"].get("quoteDocumentJson")))
        self.sale_cancel_button.setEnabled(ready and row["metadata"]["status"] in ("입금확인", "구매확정"))
        if not row:
            self.sale_detail.reset("목록에서 선택해주세요.")
            self.sale_detail_primary.setText("주문을 선택해주세요")
            return
        order, meta = row["private"]["order"], row["metadata"]
        stage = order_stage(row)
        number = sale_number(row) if sale_number(row).startswith("SOLD-") else "번호 발급 대기"
        self.sale_detail.reset(order.get("customerName", ""), number + " · " + date_text(time_value(meta.get("paidAt"), meta.get("purchasedAt"))), stage)
        steps = ("입금확인", "배송준비", "송장등록", "배송완료")
        current = steps.index(stage) if stage in steps else -1
        progress = self.sale_detail.note(" → ".join(("✓ " if i < current else "◉ " if i == current else "○ ") + value for i, value in enumerate(steps)))
        progress.setStyleSheet(f"color:{TOKENS['primary']};font-size:14px;")
        self.sale_detail.items(meta.get("items", []))
        # Display the existing stored components; do not recompute the business total.
        self.sale_detail.info("묘목 금액", money(meta["totalPrice"] - (meta.get("shippingFee", 0) if meta.get("isPrepaid") else 0)))
        self.sale_detail.info("택배비", SELLER_FREIGHT if seller_pays_freight(meta) else
                              f"선불 {meta.get('shippingFee', 0):,}원" if meta.get("isPrepaid") else "후불")
        self.sale_detail.info("수령인", order.get("receiverName"))
        address = " ".join(filter(None, (order.get("roadAddress"), order.get("detailAddress"))))
        self.sale_detail.info("배송지", address or "입력 필요")
        if not address:
            warning = self.sale_detail.note("배송지를 입력해야 배송 준비를 할 수 있어요")
            warning.setStyleSheet(f"background:{TOKENS['working-bg']};color:{TOKENS['quote-fg']};padding:8px;border-radius:8px;")
        self.sale_detail_primary.setText({"입금확인": "배송 준비 완료", "배송준비": "송장번호 등록", "송장등록": "배송완료 처리", "배송완료": "완료된 주문입니다"}.get(stage, "완료된 주문입니다" if stage == "구매취소" else "고객 · 배송정보 확인"))
        self.sale_detail_primary.setEnabled(ready and stage in ("입금확인", "배송준비", "송장등록"))

    def open_sale_action(self, action):
        self._customer_initial_action = action
        self.open_customer_order()

    def select_sale_shipping(self):
        if not self.selected_sale:
            return False
        return self.show_shipping_order(self.selected_sale["metadata"]["orderNumber"])

    def show_shipping_order(self, number):
        self.shipping_period.set_key("all")
        self.shipping_search.setText(number)
        self.refresh_shipping()
        matches = [index for index, row in enumerate(self.shipping_rows)
                   if row["metadata"]["orderNumber"] == number]
        if len(matches) == 1:
            self.shipping_table.clearSelection()
            self.shipping_table.selectRow(matches[0])
            self.navigate(self.PAGE_SHIPPING)
            if self.modern_list_active("shipping"):
                self.modern_lists["shipping"].focus_tracking()
            else:
                self.tracking_input.setFocus()
            return True
        if len(matches) > 1:
            self.shipping_table.clearSelection()
            self.message.setText("같은 주문번호의 배송자료가 여러 건입니다. 연결을 확인해주세요.")
        return False

    def sale_next_action(self):
        if not self.selected_sale:
            return
        stage = order_stage(self.selected_sale)
        if stage == "입금확인":
            self.open_sale_action("prepare")
        elif stage == "배송준비":
            self.select_sale_shipping()
        elif stage == "송장등록" and self.select_sale_shipping():
            self.complete_shipping()

    def delete_selected_sale(self):
        if getattr(self, "demo_mode", False) or not self.manager or self.task or not self.selected_sale:
            return
        row = self.selected_sale
        order, meta = row["private"]["order"], row["metadata"]
        if QMessageBox.question(
                self, "판매 주문 삭제",
                f"{order.get('customerName', '')} 고객의 주문을 삭제할까요?\n"
                "이 PC의 DB에서만 삭제합니다. 서버 원본은 유지됩니다.\n"
                "이 주문의 미전송 변경도 취소하며, 이후 가져오기에서도 다시 표시하지 않습니다.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.run_job("로컬 주문 삭제 중…", lambda: self.manager.delete_sale(meta["orderNumber"], meta["revision"]),
                     self.local_sale_deleted)

    def local_sale_deleted(self, value):
        self.apply_view(value)
        self.message.setText("이 PC의 판매자료를 삭제했습니다. 서버 원본은 유지됩니다.")

    def sales_transfer_finished(self, value):
        self.apply_view(value)
        self.message.setText(value.get("transferNotice") or "판매자료 처리를 완료했습니다.")

    def upload_sales(self):
        if self.manager and not self.task and self.allow_discard():
            self.run_job("판매자료를 서버에 올리는 중…", self.manager.upload_sales, self.sales_transfer_finished)

    def download_sales(self):
        if self.manager and not self.task and self.allow_discard():
            self.run_job("서버 판매자료를 PC에 반영하는 중…", self.manager.download_sales, self.sales_transfer_finished)

    def refresh_storage_status_from_vault(self):
        if not self.manager:
            return
        info = self.manager.vault.storage_status()
        self.data.update(pendingCounts=info["counts"], pendingSummary=info)
        self.refresh_storage_status()

    def phone_deliveries_confirmed(self, done):
        """발송창을 닫은 뒤 휴대폰에서 끝난 발송을 화면에 반영한다. 입금 등록은 하지 않는다."""
        if not self.manager:
            return
        value = self.manager.view()
        self.auto_synced(value)
        done = [row for row, shown in done if not shown]  # 열려 있던 창에서 이미 보여 준 결과는 다시 알리지 않는다.
        if not done:
            return
        names = {quote["id"]: quote.get("customerName") or "고객" for quote in self.manager._local_quotes()}
        identifier, channel, payment, sent = done[0]
        kind = "입금확인 문자" if payment else "견적 문자" if channel == "sms" else "견적 메일"
        text = f"{names.get(identifier, '고객')}님 {kind} · " + ("휴대폰에서 발송 확인" if sent else "휴대폰에서 취소")
        if len(done) > 1:
            text += f" 외 {len(done) - 1:,}건"
        if payment and sent:
            text += " · 입금확인은 직접 눌러주세요"
        self.message.setText(text)
        from .notice import toast
        toast(self, "휴대폰 발송 결과", text)

    def phone_revoke_notice(self, notices):
        """'보내지 않았어요'로 정한 요청이 휴대폰에서 실제로 진행된 경우에만 알린다."""
        names = {quote["id"]: quote.get("customerName") or "고객" for quote in self.manager._local_quotes()} if self.manager else {}
        lines = []
        for row, answer in notices:
            title = f"{names.get(row['identifier'], '고객')}님 " + ("입금확인 문자" if row["payment"] else "견적 문자" if row["channel"] == "sms" else "견적 메일")
            lines.append(title + (" · 휴대폰에서는 발송한 것으로 기록되어 있습니다." if answer == "sent" else
                                  " · 휴대폰에서 작성 화면을 이미 열었습니다. 보내지 말고 취소해주세요."))
        QMessageBox.warning(self, "이전 발송 요청 확인", "PC에서 '보내지 않았어요'로 정한 요청입니다.\n" + "\n".join(lines) +
                            "\n같은 내용을 다시 보내기 전에 휴대폰의 보낸 내역을 확인해주세요.")

    def open_pending_center(self):
        if not self.manager or self.task or getattr(self, "demo_mode", False):
            return
        from .pending_ui import PendingDialog
        dialog = PendingDialog(self)
        dialog.exec()
        if self.dirty:
            self.auto_synced(self.manager.view())
        else:
            self.apply_view(self.manager.view())

    def local_excel_folder(self):
        saved = self.ui_settings.value("ui/localExcelFolder", "", type=str)
        if saved and Path(saved).is_dir():
            return Path(saved)
        return self.manager.vault.path.parent

    def open_local_excel_folder(self):
        if not self.manager or self.task or getattr(self, "demo_mode", False):
            return
        path = self.local_excel_folder()
        if not QDesktopServices.openUrl(QUrl.fromLocalFile(str(path))):
            QMessageBox.warning(self, "로컬 엑셀 폴더", "폴더를 열지 못했습니다.\n" + str(path))

    def export_local_sales(self):
        if not self.manager or self.task or getattr(self, "demo_mode", False):
            return
        folder = QFileDialog.getExistingDirectory(self, "확정견적·판매관리 엑셀을 저장할 폴더", str(self.local_excel_folder()))
        if not folder:
            return
        targets = [Path(folder) / name for name in ("나무팜-확정견적.xlsx", "나무팜-판매관리.xlsx")]
        if any(path.exists() for path in targets) and QMessageBox.question(
                self, "엑셀 내보내기", "선택한 폴더의 기존 확정견적·판매관리 엑셀을 현재 DB 내용으로 갱신할까요?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.run_job("로컬 엑셀 내보내는 중…", lambda: self.manager.export_local(folder),
                     lambda value: self.local_excel_exported(value, folder))

    def local_excel_exported(self, value, folder):
        self.sales_transfer_finished(value)
        self.ui_settings.setValue("ui/localExcelFolder", str(folder))
        self.message.setToolTip("엑셀 내보내기 위치: " + str(folder) + "\n"
                                "나무팜-확정견적.xlsx · 나무팜-판매관리.xlsx\n"
                                "판매관리 › 자료 관리 › 로컬 엑셀 폴더 열기")

    def import_local_sales(self):
        if not self.manager or self.task or getattr(self, "demo_mode", False) or not self.allow_discard():
            return
        paths, _ = QFileDialog.getOpenFileNames(self, "나피에서 내보낸 확정견적·판매관리 엑셀 선택",
                                               str(self.local_excel_folder()), "나피 엑셀 (*.xlsx)")
        if not paths:
            return
        if len(paths) > 2:
            QMessageBox.information(self, "엑셀 불러오기", "확정견적·판매관리 엑셀을 최대 두 개 선택해주세요.")
            return
        if QMessageBox.question(self, "로컬 엑셀 불러오기",
                "선택한 엑셀의 보관자료를 현재 PC 자료에 합칠까요?\n\n" +
                "\n".join(Path(path).name for path in paths) +
                "\n\n표의 셀을 직접 수정한 내용은 반영하지 않습니다. 기존 자료는 검증 후 병합합니다.",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.run_job("로컬 자료를 주문번호 기준으로 합치는 중…", lambda: self.manager.import_local(paths),
                     self.sales_transfer_finished)

    def open_customer_order(self, *args):
        if getattr(self, "demo_mode", False) or not self.manager or self.task:
            return
        index = self.sale_table.currentRow()
        if not 0 <= index < len(self.sale_rows):
            QMessageBox.information(self, "고객 관리", "관리할 주문을 선택해주세요.")
            return
        self.open_order_dialog(self.sale_rows[index])

    def open_order_dialog(self, row):
        if getattr(self, "demo_mode", False) or not self.manager or self.task:
            return
        dialog = CustomerOrderDialog(row, self)
        self.attach_modern_order(dialog)
        initial_action = getattr(self, "_customer_initial_action", None)
        self._customer_initial_action = None
        if initial_action:
            target_button = dialog.preparation_button if initial_action == "prepare" else dialog.cancel_order_button
            QTimer.singleShot(0, target_button.click)
        self.timer.stop()
        result = dialog.exec()
        self.timer.start()
        if result != QDialog.DialogCode.Accepted or not dialog.mode:
            return

        fields = dialog.collected_fields
        meta = row["metadata"]
        target = {"cancel": "구매취소", "restore": "입금확인"}.get(dialog.mode)
        messages = {
            "save": "고객·배송 정보 저장 중…",
            "prepare": "주소 확인·송장 준비를 저장 중…",
            "cancel": "구매취소 상태 저장 중…",
            "restore": "입금확인 상태로 복원 중…",
        }
        self.run_job(
            messages[dialog.mode],
            lambda: self.manager.save_sale(
                meta["orderNumber"], meta["revision"], fields, target,
                prepare_shipping=dialog.mode == "prepare"
            ),
            lambda value: self.customer_order_saved(value, shipping_prepared=dialog.mode == "prepare",
                                                   number=meta["orderNumber"]),
        )

    def customer_order_saved(self, value, shipping_prepared=False, number=None):
        self.apply_view(value)
        self.message.setText(value.get("transferNotice") or ("주소 확인완료 · 배송·송장에서 로젠 XLS 저장 후 발급받은 송장번호를 등록하세요." if shipping_prepared else
                             "판매 · 고객 관리 내용을 저장했습니다."))
        if shipping_prepared and number and self.show_shipping_order(number):
            return
        if number and self.show_completed_order(number):
            return
        self.navigate(self.PAGE_SHIPPING if shipping_prepared else self.PAGE_SALES)

    def refresh_shipping(self):
        if not hasattr(self, "shipping_table") or not hasattr(self, "tracking_input"):
            return
        previous = self.selected_shipping()
        selected_numbers = {row["metadata"]["orderNumber"] for row in previous}
        typed_tracking = self.tracking_input.text() if len(previous) == 1 else None
        query = self.shipping_search.text().strip().casefold()
        phone_query = query.replace("-", "").replace(" ", "")
        rows, waiting = [], 0
        for row in self.data["sales"]:
            meta = row["metadata"]
            order = row["private"]["order"]
            if meta["status"] != "입금확인" or not shipping_prepared(order):
                continue
            waiting += 1
            searchable = f"{sale_number(row)} {meta['orderNumber']} {order}".casefold()
            if query not in searchable and not (phone_query.isdigit() and phone_query in
                    order.get("customerPhone", "").replace("-", "").replace(" ", "")):
                continue
            if not self.shipping_period.matches(first_date(meta.get("paidAt"), meta.get("purchasedAt"), meta.get("orderDate"))):
                continue
            rows.append(row)
        rows.sort(key=lambda row: row["metadata"].get("paidAt") or 0, reverse=True)
        matched_count = len(rows)
        rows = rows[:self._list_limits["shipping"]]
        self._list_has_more["shipping"] = matched_count > len(rows)
        self.shipping_more.setVisible(self._list_has_more["shipping"] and not self.modern_list_active("shipping"))
        self.shipping_filter_summary.setText(
            f"총 {matched_count:,}건 · 표시 {len(rows):,}건 · {self.shipping_period.description()} · 입금확인일 기준")
        self.set_page_count(self.PAGE_SHIPPING, matched_count, waiting)
        self.shipping_rows = rows
        self.shipping_table.blockSignals(True)
        self.shipping_table.set_empty_message(
            "검색 조건에 맞는 배송 주문이 없습니다. 배송완료된 주문은 판매완료에서 확인하세요." if query else
            "송장을 준비할 주문이 없습니다.\n판매관리에서 주소를 입력하고 ‘주소확인 · 송장 준비’를 눌러주세요. 송장번호는 나중에 등록할 수 있습니다.")
        table_rows = []
        for row in rows:
            meta, order = row["metadata"], row["private"]["order"]
            status = "출고 대기" if shipping_ready(order) else "송장 발급 대기"
            address = " ".join(filter(None, (order.get("roadAddress"), order.get("detailAddress"))))
            table_rows.append((
                sale_number(row), order.get("receiverName", ""), order.get("customerPhone", ""), address,
                meta["totalQty"], status, tracking_number(order) or "발급 대기",
                money(meta["totalPrice"] + meta.get("taxAmount", 0)),
            ))
        fill_table(self.shipping_table, table_rows)
        self.shipping_table.clearSelection()
        self.shipping_table.setCurrentCell(-1, -1)
        selection = self.shipping_table.selectionModel()
        flags = QItemSelectionModel.SelectionFlag.Select | QItemSelectionModel.SelectionFlag.Rows
        first_restored = None
        for index, row in enumerate(rows):
            if row["metadata"]["orderNumber"] in selected_numbers:
                model_index = self.shipping_table.model().index(index, 0)
                selection.select(model_index, flags)
                if first_restored is None:
                    first_restored = model_index
        if first_restored is not None:
            selection.setCurrentIndex(first_restored, QItemSelectionModel.SelectionFlag.NoUpdate)
        self.shipping_table.blockSignals(False)
        self.select_shipping()
        restored = self.selected_shipping()
        if typed_tracking is not None and len(restored) == 1 and len(previous) == 1:
            old, new = previous[0], restored[0]
            same_order = old["metadata"]["orderNumber"] == new["metadata"]["orderNumber"]
            unchanged = old["metadata"]["revision"] == new["metadata"]["revision"]
            if same_order and unchanged and new["metadata"]["status"] == "입금확인":
                self.tracking_input.setText(typed_tracking)
            elif same_order and typed_tracking != tracking_number(old["private"]["order"]):
                actual = tracking_number(new["private"]["order"])
                if "".join(filter(str.isdigit, typed_tracking)) != "".join(filter(str.isdigit, actual)):
                    self.shipping_status.setText(self.shipping_status.text() + " · 주문 변경됨: 입력하던 송장번호를 다시 확인하세요.")
        self.sync_modern_lists()  # 위에서 되살린 송장번호·안내까지 새 화면에 반영

    def selected_shipping(self):
        rows = getattr(self, "shipping_rows", [])
        return [rows[index.row()] for index in self.shipping_table.selectionModel().selectedRows()
                if 0 <= index.row() < len(rows)]

    def select_shipping(self):
        if not hasattr(self, "tracking_input"):
            return
        selected = self.selected_shipping()
        self.tracking_input.setText(tracking_number(selected[0]["private"]["order"]) if len(selected) == 1 else "")
        guidance = "송장을 준비할 주문을 선택하세요. Ctrl·Shift로 여러 건을 선택할 수 있습니다."
        if selected:
            if any(not sale_number(row).startswith("SOLD-") for row in selected):
                guidance = "SOLD 번호 발급 대기 · 판매관리에서 ‘서버로부터 가져오기’를 먼저 눌러주세요."
            elif all(shipping_ready(row["private"]["order"]) for row in selected):
                guidance = "송장 등록됨 · 실제 배송 후 배송완료를 누르면 판매완료로 옮깁니다"
            else:
                guidance = "로젠 XLS 저장 → 송장 발급 → 송장번호 반영"
        self.shipping_status.setText(f"선택 {len(selected)}건 / 목록 {len(self.shipping_rows)}건 · " + guidance)
        self.update_controls()

    def edit_quote(self, checked=False, draft=None, request_status=""):
        if getattr(self, "demo_mode", False) or not self.manager or self.task or not self.allow_discard():
            return
        self.dirty = False
        dialog = QuoteDialog(draft or new_draft(), self, request_status=request_status, manager=self.manager)
        self.attach_modern_workbench(dialog)
        # Modal input is protected from the 10-minute refresh timer as well.
        was_active = self.timer.isActive()
        self.timer.stop()
        try:
            result = dialog.exec()
        finally:
            if was_active:
                self.timer.start()
        if result != QDialog.DialogCode.Accepted:
            if dialog.workbench:
                self.apply_view(self.manager.view())
            return
        draft, mode = dialog.draft, dialog.mode
        if mode == "save_manual":
            self.run_job("직접 작성한 견적을 로컬 DB에 저장 중…", lambda: self.manager.save_draft(draft),
                         lambda view: self.manual_quote_saved(view, draft["id"]), progress_title="견적완료 처리 중")
        elif mode == "confirm":
            self.run_job("입금확인 내역을 저장하고 서버 반영 결과를 확인 중…", lambda: self.manager.confirm_draft(draft),
                         lambda view: self.quote_confirmed(view, draft["id"]), progress_title="입금확인 처리 중")
        elif mode == "finalize":
            self.run_job("견적확정 상태를 서버에 저장하고 결과를 확인 중…", lambda: self.manager.confirm_quote(draft),
                         lambda view: self.quote_finalized(view, draft["id"]), progress_title="견적완료 처리 중")

    def quote_confirmed(self, value, identifier=None):
        self.apply_view(value)
        self.message.setText(value.get("transferNotice") or "입금확인으로 판매 등록했습니다. 배송을 준비하세요.")
        # Select only an order linked by the saved identity, never by matching name/amount.
        matches = [row for row in self.data.get("sales", [])
                   if identifier and (row["metadata"]["orderNumber"] == "PC_" + identifier or
                                      row["private"]["order"].get("sourceDraftId") == identifier)]
        if len(matches) == 1:
            self.show_order(matches[0]["metadata"]["orderNumber"])
        else:
            self.sale_search.clear()
            self.state_filter.setCurrentText("입금확인")
            self.sale_period.set_key("all")
            self.navigate(self.PAGE_SALES)

    def quote_finalized(self, value, identifier=None):
        self.apply_view(value)
        self.message.setText("서버의 견적확정 상태를 PC에 반영했습니다.")
        self.show_pending_quotes()
        self.navigate(self.PAGE_QUOTES)
        if identifier:
            for index, draft in enumerate(self.draft_rows):
                if draft["id"] == identifier:
                    self.draft_table.selectRow(index)
                    break

    def new_manual_quote(self, *args):
        self.edit_quote(draft=new_manual_draft())

    def manual_quote_saved(self, value, identifier):
        self.apply_view(value)
        self.message.setText("직접 작성한 견적을 로컬 DB에 저장했습니다.")
        self.show_pending_quotes()
        self.navigate(self.PAGE_QUOTES)
        for index, draft in enumerate(self.draft_rows):
            if draft["id"] == identifier:
                self.draft_table.selectRow(index)
                break

    def quote_request(self, *args):
        index = self.request_table.currentRow()
        if not 0 <= index < len(self.request_rows):
            return
        request = self.request_rows[index]
        status = request.get("status", "신규")
        if status in ("입금확인", "배송완료", "구매취소"):
            sale = next((r for r in self.data.get("sales", []) if r["private"]["order"].get("sourceRequestId") == request["requestId"]), None)
            if sale:
                self.show_order(sale["metadata"]["orderNumber"])
            else:
                QMessageBox.information(self, "판매 기록 확인", "판매 상태로 진행된 요청입니다. 판매 · 고객 관리에서 확인해주세요.")
            return
        recovery = self.data.get("quoteRecovery")
        existing = recovery["draft"] if recovery and recovery["draft"]["sourceRequestId"] == request["requestId"] else next(
            (d for d in self.data.get("drafts", []) if d["sourceRequestId"] == request["requestId"]), None)
        draft = copy.deepcopy(existing) if existing else new_draft(request)
        draft["requestNote"] = request["personal"].get("message", draft.get("requestNote", ""))
        draft["requestReceiptNumber"] = request.get("receiptNumber") or request["requestId"]
        draft["customerEmail"] = request["personal"].get("customerEmail", "")
        self.edit_quote(draft=draft, request_status=status)

    def open_draft(self, *args):
        index = self.draft_table.currentRow()
        if not 0 <= index < len(self.draft_rows):
            return
        # Preserve the local confirmed snapshot, including its original recipient.
        draft = copy.deepcopy(self.draft_rows[index])
        status = self.draft_statuses[index] if index < len(self.draft_statuses) else ""
        if status == "작성중":
            self.edit_quote(draft=draft, request_status="신규")
        elif draft.get("serverConflict"):
            self.choose_server_quote(draft)
        else:
            self.open_delivery_quote(draft, status)

    def choose_server_quote(self, draft):
        """Another device changed this shared quote while this PC has a different copy."""
        if getattr(self, "demo_mode", False) or not self.manager or self.task:
            return
        clicked = notice.choose(
            self, "다른 기기에서 수정한 견적",
            f"{draft_quote_number(draft)} · {draft.get('customerName', '')}\n"
            "다른 기기에서 이 견적을 수정했고, 이 PC의 내용과 다릅니다.\n"
            "사용할 내용을 선택해주세요. 선택하지 않은 내용은 PC 보관함 백업에 남습니다.",
            (("나중에", None, ""), ("이 PC 수정본 저장", "local", ""), ("서버 내용 사용", "server", "main")), default="server")
        if clicked not in ("server", "local"):
            return
        use_server = clicked == "server"
        identifier = draft["id"]
        self.run_job("서버 확정견적과 맞추는 중…", lambda: self.manager.resolve_quote_conflict(identifier, use_server))

    def delete_selected_draft(self):
        if getattr(self, "demo_mode", False) or not self.manager or self.task:
            return
        index = self.draft_table.currentRow()
        if not 0 <= index < len(self.draft_rows):
            return
        draft = self.draft_rows[index]
        # A modal question runs Qt's event loop. Keep auto-sync from taking the
        # worker slot before the seller confirms, which would silently skip deletion.
        was_active = self.timer.isActive()
        self.timer.stop()
        try:
            if QMessageBox.question(
                    self, "PC 견적 삭제",
                    f"{draft_quote_number(draft)} · {draft['customerName']} 견적을 이 PC에서 삭제할까요?\n"
                    "작성중 초안 또는 이 PC의 확정견적에서만 삭제합니다.\n"
                    "Google Sheets의 견적확정 시트와 판매관리 자료는 그대로 유지합니다.",
                    QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                    QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            identifier = draft["id"]
            self.run_job("PC 확정견적 삭제 중…", lambda: self.manager.delete_draft(identifier), self.local_quote_deleted)
        finally:
            if was_active:
                self.timer.start()

    def local_quote_deleted(self, value):
        self.apply_view(value)
        self.message.setText("이 PC의 확정견적을 삭제했습니다. Google Sheets 원본은 유지됩니다.")

    def open_delivery_quote(self, draft, status):
        if getattr(self, "demo_mode", False) or not self.manager or self.task:
            return
        delivery_state = self.manager.quote_delivery_state(draft["id"])
        sale = next((row for row in self.data.get("sales", [])
                     if row["metadata"]["orderNumber"] == "PC_" + draft["id"] or
                     row["private"]["order"].get("sourceDraftId") == draft["id"] or
                     (draft.get("sourceRequestId") and
                      row["private"]["order"].get("sourceRequestId") == draft["sourceRequestId"])), None)
        dialog = QuoteDeliveryDialog(draft, status, manager=self.manager, delivery_state=delivery_state,
                                     parent=self, payment_order=sale["private"]["order"] if sale else None)
        self.attach_modern_workbench(dialog)
        was_active = self.timer.isActive()
        self.timer.stop()
        try:
            result = dialog.exec()
        finally:
            if was_active:
                self.timer.start()
        if result == QDialog.DialogCode.Accepted and dialog.payment_view is not None:
            self.quote_confirmed(dialog.payment_view, draft["id"])
        elif dialog.local_changed:
            try:
                self.apply_view(self.manager.view())
            except UserError as error:
                self.message.setText(str(error))
        dialog.deleteLater()

    def show_order(self, number):
        if not self.allow_discard():
            return
        self.dirty = False
        if self.show_completed_order(number):
            return
        self.state_filter.setCurrentIndex(0)
        self.sale_period.set_key("all")
        self.sale_search.setText(number)
        self.refresh_sales()
        matches = [i for i, row in enumerate(self.sale_rows)
                   if row["metadata"]["orderNumber"] == number]
        self.sale_table.clearSelection()
        self.sale_table.setCurrentCell(-1, -1)
        if len(matches) == 1:
            self.sale_table.selectRow(matches[0])
        elif len(matches) > 1:
            self.message.setText("같은 주문번호의 판매자료가 여러 건입니다. 연결을 확인해주세요.")
        self.navigate(self.PAGE_SALES)

    def edit_shipping_order(self):
        rows = self.selected_shipping()
        if len(rows) == 1:
            self.show_order(rows[0]["metadata"]["orderNumber"])
        else:
            QMessageBox.information(self, "주문 선택", "수정할 주문을 한 건 선택해주세요.")

    def complete_shipping(self):
        if not self.manager or self.task or getattr(self, "demo_mode", False) or not self.allow_discard():
            return
        rows = self.selected_shipping()
        if len(rows) != 1:
            QMessageBox.information(self, "주문 선택", "배송완료 처리할 주문을 한 건 선택해주세요.")
            return
        row = rows[0]
        if row["metadata"]["status"] != "입금확인" or not shipping_ready(row["private"]["order"]):
            QMessageBox.information(self, "배송 준비", "배송준비완료된 입금확인 주문만 배송완료로 처리할 수 있습니다.")
            return
        answer = QMessageBox.question(
            self, "배송완료", f"{sale_number(row)} · {row['private']['order'].get('receiverName', '')}\n실제 배송이 완료됐나요?\n완료하면 판매완료로 옮기고 매출에 반영합니다.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        meta = row["metadata"]
        self.run_job("배송완료 처리 중…",
                     lambda: self.manager.save_sale(meta["orderNumber"], meta["revision"], {}, "배송완료"),
                     lambda value: self.shipping_completed(value, meta["orderNumber"]))

    def shipping_completed(self, value, number):
        self.apply_view(value)
        self.show_completed_order(number)
        self.message.setText(value.get("transferNotice") or "배송완료 저장 · 판매완료로 옮기고 매출에 반영했습니다.")

    def open_completed_sales(self, period="all"):
        """판매완료 화면을 연다. 검색은 비우고 기간만 지정한다."""
        self.completed_page.reset()
        if period != "all":
            self.completed_page.period.set_key(period)
        self.navigate(self.PAGE_COMPLETED)

    def show_completed_order(self, number):
        """배송완료된 주문이면 판매완료 화면에서 골라 보여 준다. 아니면 False."""
        if not any(row["metadata"]["orderNumber"] == number and is_completed(row) for row in self.data.get("sales", [])):
            return False
        self.navigate(self.PAGE_COMPLETED)
        if not self.completed_page.show_order(number):
            self.message.setText("같은 주문번호의 판매자료가 여러 건입니다. 연결을 확인해주세요.")
        return True

    def save_tracking(self):
        if not self.manager or self.task or getattr(self, "demo_mode", False):
            return
        rows = self.selected_shipping()
        if len(rows) != 1:
            QMessageBox.information(self, "주문 선택", "송장번호를 등록할 주문을 한 건 선택해주세요.")
            return
        if not self.allow_discard():
            return
        row, number = rows[0], self.tracking_input.text()
        if tracking_number(row["private"]["order"]) and QMessageBox.question(self, "송장번호 수정", "등록된 송장번호를 변경할까요? 실제 발급 내역을 확인해주세요.", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
            return
        self.run_job("송장번호 저장 중…", lambda: self.manager.register_tracking(row["metadata"]["orderNumber"], row["metadata"]["revision"], number), self.tracking_saved)

    def tracking_saved(self, value):
        self.apply_view(value)
        self.message.setText(value.get("transferNotice") or "송장번호를 저장했습니다.")

    def export_shipping(self):
        if not self.manager or self.task or getattr(self, "demo_mode", False) or not self.allow_discard():
            return
        try:
            numbers = [r["metadata"]["orderNumber"] for r in export_orders(self.selected_shipping())]
            self.run_job("로컬 출고자료 확인 중…", self.manager.view,
                         lambda view: self.prepare_shipping_export(view, numbers))
        except UserError as error:
            QMessageBox.warning(self, "출고자료 확인", str(error))

    def prepare_shipping_export(self, view, numbers):
        self.apply_view(view)
        self.timer.stop()
        try:
            current = {r["metadata"]["orderNumber"]: r for r in self.data["sales"]}
            require(all(n in current for n in numbers), "일부 주문이 삭제·만료되었습니다. 다시 선택해주세요.")
            rows = export_orders([current[n] for n in numbers])
            preferences = self.manager.shipping_export_preferences()
            repeated = any(tracking_number(r["private"]["order"]) or r["metadata"]["orderNumber"] in preferences.get("history", {}) for r in rows)
            if repeated and QMessageBox.question(self, "중복 출고 확인", "송장이 등록되었거나 이 PC에서 최근 내보낸 주문이 포함되어 있습니다. 로젠 접수 내역을 확인한 뒤 다시 내보낼까요?", QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No) != QMessageBox.StandardButton.Yes:
                return
            dialog = ShippingExportDialog(rows, preferences.get("sender"), self)
            if dialog.exec() != QDialog.DialogCode.Accepted:
                return
            name = datetime.now(SEOUL).strftime("나무팜_로젠출고_%Y%m%d_%H%M%S.xls")
            path, _ = QFileDialog.getSaveFileName(self, "로젠 양식 XLS 저장", name, "Excel 97-2003 (*.xls)")
            if not path:
                return
            if not Path(path).suffix:
                path += ".xls"
            require(Path(path).suffix.lower() == ".xls", "확장자는 .xls로 저장해주세요.")
            target = QSaveFile(path)
            require(target.open(QIODevice.OpenModeFlag.WriteOnly), "파일을 열지 못했습니다. 저장 위치와 Excel 사용 여부를 확인해주세요.")
            if target.write(dialog.xls_data) != len(dialog.xls_data):
                target.cancelWriting()
                raise UserError("파일을 모두 저장하지 못했습니다. 저장 공간을 확인해주세요.")
            require(target.commit(), "파일 저장을 완료하지 못했습니다. Excel에서 파일을 닫고 다시 저장해주세요.")
            self.message.setText(f"{len(rows)}건 XLS 저장 완료 · 로젠에서 '{UPLOAD_SHEET}'의 2행부터 불러오세요. 송장 출력은 로젠에서 진행합니다.")
            try:
                self.manager.remember_shipping_export(dialog.sender, dialog.parcels)
            except Exception:
                QMessageBox.warning(self, "파일 저장 완료", "XLS 파일은 저장됐지만 이 PC의 내보내기 이력을 기록하지 못했습니다. 같은 주문을 다시 내보내지 않도록 로젠 접수 내역을 확인해주세요.")
        except (UserError, OSError) as error:
            QMessageBox.warning(self, "출고자료 확인", str(error))
        finally:
            self.timer.start()

    def import_shipping(self):
        if not self.manager or not self.allow_discard():
            return
        path, _ = QFileDialog.getOpenFileName(self, "송장번호 가져오기", "", "송장 파일 (*.xls *.csv)")
        if not path:
            return
        try:
            with Path(path).open("rb") as source:
                parser = parse_tracking_xls if Path(path).suffix.lower() == ".xls" else parse_tracking_csv
                assignments = parser(source.read(2 * 1024 * 1024 + 1), self.data["sales"])
            dialog = QDialog(self)
            dialog.setWindowTitle("송장번호 가져오기 확인")
            dialog.resize(760, 480)
            layout = QVBoxLayout(dialog)
            layout.setContentsMargins(20, 16, 20, 16)
            layout.setSpacing(12)
            layout.addWidget(work_window_header("송장번호 가져오기", "shipping", f"{len(assignments):,}건 확인"))
            layout.addWidget(label(f"검증한 {len(assignments)}건을 등록합니다. 기존 번호가 다른 주문은 개별 수정이 필요합니다.", "muted", True))
            preview = table(["주문번호", "로젠 송장번호"])
            fill_table(preview, assignments.items())
            polish_table(preview)
            center_table_columns(preview)
            layout.addWidget(preview)
            actions = QHBoxLayout()
            actions.addWidget(set_button_tier(button("취소", dialog.reject), "quiet"))
            actions.addStretch()
            actions.addWidget(set_button_tier(button("확인한 번호 등록", dialog.accept, True), "main"))
            layout.addLayout(actions)
            if dialog.exec() == QDialog.DialogCode.Accepted:
                self.run_job("송장번호를 순서대로 등록 중…", lambda: self.manager.import_tracking(assignments), self.tracking_saved)
        except (UserError, OSError) as error:
            QMessageBox.warning(self, "송장 파일 확인", str(error))

    def print_shipping(self):
        try:
            print_document(self, shipping_html(self.selected_shipping()), "나무팜_송장번호_출고확인서")
        except UserError as error:
            QMessageBox.warning(self, "출력 확인", str(error))

    def print_saved_quote(self):
        if self.selected_sale:
            self.print_order_quote(self.selected_sale)

    def print_order_quote(self, row):
        if row["private"].get("quoteDocumentJson"):
            doc = json.loads(row["private"]["quoteDocumentJson"])
            print_document(self, quote_document_html(doc), "나무팜_" + doc["number"])

    def accept_manager(self, result):
        super().accept_manager(result)
        if self.workspace_ready:
            self.navigate(self.PAGE_REQUESTS)

    def start_server_read(self, scope, work):
        if (getattr(self, "demo_mode", False) or not self.manager or self.task
                or not self.allow_discard()):
            return
        self.run_job(scope + " 중… · 서버 → PC", work)
        if self.task is not None:
            self.task.read_scope = scope
            self.task.read_started = monotonic()

    def manual_sync(self):
        # F5 has one meaning on every page: quotes only, never sales/inquiry reads.
        if self.manager:
            self.start_server_read("새 견적 확인", lambda: self.manager.connect(prefer_quote_delta=True))

    def connect_server(self):
        # The settings action shares the quote-only path and its scoped logs.
        self.manual_sync()

    def full_sync(self):
        if self.manager:
            self.start_server_read("모든 자료 받기", lambda: self.manager.connect(include_management=True))

    def auto_sync(self):
        super().auto_sync()










