"""V2 QML 연결·설정 화면. 표시 전용.

스위치는 기존 체크 칸을 바꾸고 버튼은 기존 버튼을 누른다. 서버 주소·인증 정보는 여기서 바꾸지 않는다.
"""
from PySide6.QtCore import QObject, QTimer, Qt, Slot
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QVBoxLayout, QWidget

from .modern_ui import QQuickWidget, _load


class SettingsBridge(QObject):
    def __init__(self, view):
        super().__init__(view)
        self.view = view

    @Slot(str)
    def toggle(self, key):
        widget = {**self.view.switches(), "advanced": self.view.window_.connection_toggle}.get(key)
        if widget is not None:
            QTimer.singleShot(0, self, widget.toggle)

    @Slot(str)
    def run(self, name):
        button = self.view.buttons().get(name)
        if button is not None:
            QTimer.singleShot(0, self, button.click)


class ModernSettings(QWidget):
    NOTES = {
        "auto": ("10초마다 서버 변경 확인", "바뀐 견적·판매·문의를 받아옵니다. 문자·메일을 다시 보내지는 않아요."),
        "large": ("큰 글씨로 보기", "모든 화면의 글씨와 버튼을 크게 합니다."),
        "modern": ("새 화면 사용 (시범)", "화면이 이상하면 꺼주세요. 바로 기존 화면으로 돌아갑니다.")}

    def __init__(self, window):
        super().__init__(window)
        self.window_, self._shown = window, {}
        self.hide()  # 준비에 실패하면 숨은 채로 남아 기존 화면을 가리지 않는다.
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.view = QQuickWidget(self)
        self.view.setClearColor(QColor("#15171A"))
        self.view.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.bridge = SettingsBridge(self)
        self.view.rootContext().setContextProperty("namufarm", self.bridge)
        self.root = _load(self.view, "Settings.qml")
        layout.addWidget(self.view)
        self.setFocusProxy(self.view)
        for widget in (window.auto_check, window.large_font_check, window.connection_toggle):
            widget.toggled.connect(window.sync_modern_lists)
        window.auto_check.toggled.connect(lambda _on: window.refresh_storage_status())  # 아래 상태줄 문구도 바로 맞춘다.

    def page_index(self):
        return self.window_.PAGE_SETTINGS

    def switches(self):
        w = self.window_
        return {"auto": w.auto_check, "large": w.large_font_check, "modern": w.modern_ui_check}

    def buttons(self):
        w = self.window_
        return {"connect": w.connect_button, "open": w.open_button, "copy": w.copy_button,
                "resolve": w.resolve_button, "legacy": w.legacy_button}

    def sync(self, busy, large):
        w = self.window_
        values = {
            "connection": w.connection_status.text(), "connected": bool(w.data.get("paired")),
            "lastSync": w.last_sync_label.text(), "pending": w.pending_status.text(), "waiting": bool(w.data.get("pending")),
            "actions": {name: {"text": button.text(), "enabled": button.isEnabled()} for name, button in self.buttons().items()},
            "switches": [{"key": key, "title": self.NOTES[key][0], "note": self.NOTES[key][1], "on": box.isChecked()}
                         for key, box in self.switches().items()],
            "copyNote": w.connection_note.text(), "url": w.url.text(),
            "copyPath": w.connection_copy_path.text().removeprefix("엑셀 사본 위치: "),
            "advanced": w.connection_toggle.isChecked(), "busy": busy, "large": large}
        for name, value in values.items():
            if name not in self._shown or self._shown[name] != value:
                self._shown[name] = value
                self.root.setProperty(name, value)

    def set_active(self, active):
        self.window_.connection_scroll.setVisible(not active)
        self.setVisible(active)
