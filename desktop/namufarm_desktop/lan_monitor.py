"""Nonblocking background status/read-only discovery for the PC header."""
import queue
import threading
from PySide6.QtCore import QObject, QTimer

from .lan_delivery import phone_config, discover, SCOPE


class PhoneMonitor(QObject):
    def __init__(self, window, button):
        super().__init__(window)
        self.window = window
        self.button = button
        self.results = queue.SimpleQueue()
        self.busy = False
        self.generation = 0
        self.last_config = None
        self.timer = QTimer(self)
        self.timer.setInterval(6000)
        self.timer.timeout.connect(self.refresh)
        self.poll = QTimer(self)
        self.poll.setInterval(200)
        self.poll.timeout.connect(self.consume)
        self.timer.start()
        self.poll.start()
        self.refresh()

    def display(self, text, connected=False):
        self.button.setText(text)
        self.button.setStyleSheet("color: #91C9A8;" if connected else "")
        self.button.setToolTip("클릭하여 휴대폰 등록 및 Wi-Fi 연결을 확인합니다.")

    def refresh(self):
        manager = getattr(self.window, "manager", None)
        try:
            config = phone_config(manager.vault) if manager else {}
        except Exception:
            config = {}
        if config != self.last_config:
            self.last_config = config
            self.generation += 1
        if not config:
            self.display("휴대폰 등록")
            return
        if self.busy:
            return
        self.busy = True
        generation = self.generation
        def work():
            try:
                found = discover(config)
            except Exception:
                found = None
            self.results.put((generation, config, found))
        threading.Thread(target=work, name="napi-lan-monitor", daemon=True).start()

    def consume(self):
        try:
            generation, original, found = self.results.get_nowait()
        except queue.Empty:
            return
        self.busy = False
        manager = getattr(self.window, "manager", None)
        try:
            current = phone_config(manager.vault) if manager else {}
            if generation != self.generation or original != current:
                return
            if found:
                if found != current:
                    manager.vault.save_preference(SCOPE, found)
                    self.last_config = found
                self.display("휴대폰 연결됨", connected=True)
            else:
                self.display("휴대폰 연결 대기")
        except Exception:
            self.display("휴대폰 확인 필요")
