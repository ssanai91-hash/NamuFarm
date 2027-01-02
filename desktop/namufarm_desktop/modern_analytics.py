"""QML read-only sales and customer analytics page, backed by existing sales."""
from datetime import datetime
from PySide6.QtCore import QObject, Slot, QTimer, Qt
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QLabel, QVBoxLayout, QWidget, QApplication
from .domain import SEOUL
from .errors import UserError
from .sales_analytics import build_snapshot, checked_sales, summaries
from .modern_ui import QQuickWidget, _load


def won(value):
    return f"{value:,}원"


class AnalyticsBridge(QObject):
    def __init__(self, page):
        super().__init__(page)
        self.page = page

    @Slot(str)
    def mode(self, mode):
        self.page.set_mode(mode)

    @Slot(str)
    def period(self, value):
        self.page.period = value
        self.page.selected = ""
        self.page.render()

    @Slot(str)
    def search(self, value):
        self.page.query = value
        self.page.limit = 100
        self.page.render()

    @Slot(str)
    def select(self, key):
        self.page.selected = key
        self.page.render()

    @Slot()
    def more(self):
        self.page.limit += 100
        self.page.render()

    @Slot()
    def export(self):
        QTimer.singleShot(0, self.page, self.page.export)

    @Slot(str)
    def showOrder(self, key):
        QTimer.singleShot(0, self.page, lambda: self.page.owner.show_completed_order(key))


class AnalyticsPage(QWidget):
    def __init__(self, owner):
        super().__init__(owner)
        self.owner = owner
        self.mode, self.period, self.query = "customers", "all", ""
        self.selected, self.limit, self.orders = "", 100, []
        self.error = ""
        self.root = None
        self.layout_ = QVBoxLayout(self)
        self.layout_.setContentsMargins(0, 0, 0, 0)
        self.fallback = QLabel("고객정보와 묘목 판매분석을 불러오는 중…")
        self.fallback.setWordWrap(True)
        self.layout_.addWidget(self.fallback)

    def ensure_view(self):
        if self.root is not None:
            return True
        if QQuickWidget is None:
            self.fallback.setText("QML 구성 요소가 설치되어 있지 않습니다. 기존 업무 화면을 사용해주세요.")
            return False
        view = QQuickWidget(self)
        view.setClearColor(QColor("#15171A"))
        view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.bridge = AnalyticsBridge(self)
        view.rootContext().setContextProperty("analytics", self.bridge)
        try:
            self.root = _load(view, "Analytics.qml")
        except RuntimeError:
            view.deleteLater()
            self.fallback.setText("분석 화면을 불러오지 못했습니다. 기존 업무 화면과 데이터는 유지됩니다.")
            return False
        self.layout_.addWidget(view, 1)
        self.fallback.hide()
        self.view = view
        self.setFocusProxy(view)
        return True

    def set_mode(self, mode):
        if mode not in ("customers", "species"):
            return
        self.mode, self.query, self.selected, self.limit = mode, "", "", 100
        self.render()

    def refresh(self):
        if not self.ensure_view():
            return
        try:
            data = self.owner.data
            checked_sales(data)
            if self.owner.manager:
                self.orders = data.get("analyticsOrders")
                if self.orders is None:
                    self.orders = self.owner.manager.analytics_snapshot(data)
            else:
                self.orders, _ = build_snapshot(checked_sales(data))
            self.error = ""
        except (UserError, OSError, ValueError, TypeError, KeyError):
            self.orders = []
            self.error = "판매자료를 확인해주세요. 집계와 엑셀 갱신을 보류합니다."
        self.render()

    def render(self):
        if self.root is None:
            return
        today = datetime.now(SEOUL).date().isoformat()
        years = sorted({o["day"][:4] for o in self.orders if o["day"]}, reverse=True)
        periods = [{"key": "all", "title": "전체"}, {"key": "month", "title": "이번 달"},
                   {"key": "year", "title": "올해"}] + [
                   {"key": year, "title": year + "년"} for year in years if year != today[:4]]
        if self.period not in {p["key"] for p in periods}:
            self.period = "all"
        prefix = today[:7] if self.period == "month" else today[:4] if self.period == "year" else self.period
        orders = [o for o in self.orders if self.period == "all" or
                  (o["day"].startswith(prefix) and o["day"] <= today)]
        species, customers = summaries(orders)
        query = self.query.strip().casefold()
        phone_query = "".join(c for c in query if c.isdigit())
        is_species = self.mode == "species"
        if is_species:
            records = [s for s in species if not query or query in s["name"].casefold()
                       or any(query in spec.casefold() for spec in s["specs"])]
            rows = [{"key": s["key"], "name": s["name"], "sub": f"{len(s['orders']):,}건 · " +
                     ("묘목 ID " + str(s["speciesId"]) if s["speciesId"] else "묘목 ID 미연결"),
                     "qty": f"{s['quantity']:,}주", "amount": won(s["amount"])} for s in records[:self.limit]]
        else:
            records = [c for c in customers if not query or query in c["name"].casefold()
                       or query in c["email"].casefold() or phone_query and phone_query in c["phone"]
                       or any(query in name.casefold() for name in c["species"])]
            rows = [{"key": c["key"], "name": c["name"], "sub": c["phone"] or "전화번호 없음",
                     "qty": f"{c['orders']:,}건", "amount": won(c["amount"])} for c in records[:self.limit]]
        selected = next((r for r in records[:self.limit] if r["key"] == self.selected), None)
        if selected is None:
            selected = records[0] if records else None
        self.selected = selected["key"] if selected else ""
        detail, history, chart, metrics = "", [], [], []
        if selected and is_species:
            detail = selected["name"] + (" · ID " + str(selected["speciesId"]) if selected["speciesId"] else " · 묘목 ID 미연결")
            metrics = [{"title": "평균 판매 단가", "value": won(selected["amount"] // max(1, selected["quantity"]))},
                       {"title": "판매 수량", "value": f"{selected['quantity']:,}주"}]
            monthly = [(month, values) for month, values in sorted(selected["months"].items()) if month != "날짜 없음"][-12:]
            top = max((v[0] for _, v in monthly), default=1) or 1
            chart = [{"title": month, "value": f"{v[0]:,}주", "ratio": v[0] / top} for month, v in monthly]
            history = [{"key": "", "title": spec, "sub": f"{v[0]:,}주", "amount": won(v[1])}
                       for spec, v in sorted(selected["specs"].items(), key=lambda t: -t[1][0])]
        elif selected:
            detail = selected["name"] + " · " + (selected["phone"] or "번호 없음")
            metrics = [{"title": "최근 구매", "value": selected["last"] or "날짜 없음"},
                       {"title": "구매 수량", "value": f"{selected['quantity']:,}주"}]
            top = max(selected["species"].values(), default=1) or 1
            chart = [{"title": name, "value": f"{qty:,}주", "ratio": qty / top}
                     for name, qty in selected["species"].most_common(8)]
            history = [{"key": o["number"], "title": o["display"] if o["display"].startswith("SOLD-") else o["number"],
                        "sub": (o["day"] or "날짜 없음") + " · " + ", ".join(i["original"] for i in o["items"]),
                        "amount": won(o["amount"])} for o in selected["history"]]
        self.root.setProperty("mode", self.mode)
        self.root.setProperty("period", self.period)
        self.root.setProperty("periods", periods)
        self.root.setProperty("query", self.query)
        self.root.setProperty("rows", rows)
        self.root.setProperty("selectedKey", self.selected)
        self.root.setProperty("detailTitle", detail)
        self.root.setProperty("metrics", metrics)
        self.root.setProperty("chartRows", chart)
        self.root.setProperty("history", history)
        self.root.setProperty("totalCount", "—" if self.error else f"{len(records):,}")
        self.root.setProperty("totalQty", "—" if self.error else (f"{sum(r['quantity'] for r in records):,}주" if is_species else f"{sum(r['orders'] > 1 for r in records):,}명"))
        self.root.setProperty("totalAmount", "—" if self.error else won(sum(r["amount"] for r in records)))
        self.root.setProperty("error", self.error)
        self.root.setProperty("hasMore", len(records) > self.limit)
        self.root.setProperty("exportReady", bool(self.owner.manager and not self.owner.task and not self.error))
        self.root.setProperty("large", bool(QApplication.instance().property("namufarmLargeFont")))
        self.owner.set_page_count(self.owner.PAGE_ANALYTICS, len(records))

    def export(self):
        owner = self.owner
        if owner.task or not owner.manager or getattr(owner, "demo_mode", False) or self.error:
            return
        # Fresh DB snapshot, not filtered/possibly stale GUI data. Never sends data to the server.
        owner.run_job("묘목·고객 엑셀 갱신 중…", lambda: owner.manager.local_copy_view(
            copies=("completed", "species_analytics", "customers")), lambda value: self.exported(value))

    def exported(self, value):
        self.owner.apply_view(value)
        self.owner.message.setText(value.get("copyError") or "판매완료·묘목판매통계·고객관리 엑셀 저장 완료")
