"""V2 QML 매출 화면. 표시 전용.

금액과 건수는 app.refresh_payment_summary()가 계산한 값을 그대로 쓴다. 그래프는 그 합계를 시간순으로 그리고,
판매가 없던 기간은 0으로 비워 간격이 실제 날짜와 맞게 한다.
"""
from datetime import timedelta

from PySide6.QtCore import QObject, QTimer, Qt, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .app import money
from .modern_ui import QQuickWidget, _load

MAX_BARS = 62  # 막대가 너무 가늘어지지 않도록 그래프는 최근 기간만 그린다. 내역 목록은 전체다.


def previous(day, unit):
    if unit == "month":
        return (day.replace(day=1) - timedelta(days=1)).replace(day=1)
    return day - timedelta(days=7 if unit == "week" else 1)


def timeline(periods, unit):
    """첫 판매부터 마지막 판매까지 빠진 기간을 채운 시간순 목록. 길면 최근 MAX_BARS개만."""
    if not periods:
        return [], False
    first, day, result = min(periods), max(periods), []
    while day >= first and len(result) < MAX_BARS:
        result.append(day)
        day = previous(day, unit)
    return result[::-1], day >= first


def axis(top):
    """0부터 시작하는 눈금. 최대값이 들어가는 가장 작은 1·2·5 단위를 쓴다."""
    if top <= 0:
        return [0]
    step = 1
    while True:
        for factor in (1, 2, 5):
            if step * factor * 4 >= top:
                unit = step * factor
                return [unit * i for i in range(-(-top // unit) + 1)]
        step *= 10


def short_money(value):
    if value >= 100_000_000:
        return f"{value / 100_000_000:g}억"
    return f"{value / 10_000:,.10g}만" if value >= 10_000 else f"{value:,}"


class ReportBridge(QObject):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    @Slot(int)
    def unit(self, index):
        QTimer.singleShot(0, self, lambda: self.view.window_.unit.setCurrentIndex(index))

    @Slot()
    def completed(self):
        QTimer.singleShot(0, self, lambda: self.view.window_.open_completed_sales())

    @Slot()
    def allPeriod(self):
        QTimer.singleShot(0, self, lambda: self.view.window_.report_period.set_key("all"))


class ModernReport(QWidget):
    def __init__(self, window):
        super().__init__(window)
        self.window_, self._shown = window, {}
        self.hide()  # 준비에 실패하면 숨은 채로 남아 기존 화면을 가리지 않는다.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = QQuickWidget(self)
        self.view.setClearColor(QColor("#15171A"))
        self.view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.view.setMinimumHeight(420)
        self.bridge = ReportBridge(self)
        self.view.rootContext().setContextProperty("namufarm", self.bridge)
        self.root = _load(self.view, "Report.qml")
        layout.addWidget(self.view)
        self.setFocusProxy(self.view)

    def page_index(self):
        return self.window_.PAGE_REPORTS

    def sync(self, busy, large):
        w = self.window_
        if not hasattr(w, "report_buckets"):
            return
        buckets, unit, data = w.report_buckets, w.unit.currentData(), w.report_export_data
        days, cut = timeline(list(buckets), unit)
        ticks = axis(max((buckets[day][1] for day in days if day in buckets), default=0))
        top = ticks[-1] or 1
        every = max(1, -(-len(days) // 12))  # 글자가 겹치지 않도록 날짜는 12개 안팎만 적는다.
        bars = []
        for index, day in enumerate(days):
            count, amount = buckets.get(day, (0, 0))
            bars.append({"id": day.isoformat(), "title": w.report_period_title(day, unit), "amount": money(amount), "count": f"{count:,}건",
                         "ratio": amount / top, "tick": (f"{day:%y.%m}" if unit == "month" else f"{day.month}.{day.day}")
                         if (len(days) - 1 - index) % every == 0 else ""})
        peak = max(range(len(bars)), key=lambda i: bars[i]["ratio"], default=-1)
        noun = {"day": "일", "week": "주", "month": "개월"}[unit]
        values = {
            "total": w.report_total.text(), "orders": "—" if w.report_blocked else f"{data['count']:,}", "waiting": "—" if w.report_blocked else f"{w.report_waiting[0]:,}", "waitingAmount": "" if w.report_blocked else money(w.report_waiting[1]),
            "period": data["period"] + (f" · '{data['query']}' 검색" if data["query"] else ""),
            "basis": "판매완료(배송완료)일 기준\n선불 택배비 포함 / 후불 제외" +
                     (" · 월요일~일요일" if unit == "week" else ""),
            "units": [{"key": i, "title": w.unit.itemText(i), "on": i == w.unit.currentIndex()} for i in range(w.unit.count())],
            "bars": bars, "ticks": [{"ratio": value / top, "title": short_money(value)} for value in ticks], "peak": peak,
            "chartNote": f"최근 {MAX_BARS}{noun}만 그렸어요. 전체는 오른쪽 내역에 있습니다." if cut else "",
            "rows": [{"id": day.isoformat(), "title": w.report_period_title(day, unit), "count": f"{count:,}건", "amount": money(amount)}
                     for day, (count, amount) in sorted(buckets.items(), reverse=True)],
            "emptyTitle": w.report_error if w.report_blocked else ("검색 결과가 없습니다" if data["query"] else "이 기간에는 판매완료 주문이 없습니다"),
            "allPeriod": w.report_period.key == "all", "large": large}
        for name, value in values.items():
            if name not in self._shown or self._shown[name] != value:
                self._shown[name] = value
                self.root.setProperty(name, value)

    def set_active(self, active):
        w = self.window_
        for widget in (w.unit, w.report_summary, w.report_summary_card, w.report_table):
            widget.setVisible(not active)
        self.setVisible(active)
