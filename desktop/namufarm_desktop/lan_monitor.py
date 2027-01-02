"""Nonblocking background status/read-only discovery for the PC header."""
import queue
import threading
from PySide6.QtCore import QObject, QTimer
from PySide6.QtWidgets import QApplication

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
        self.confirmed = []  # 창을 닫은 뒤 휴대폰에서 끝난 발송. 화면이 한가할 때 한 번에 반영한다.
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

    def idle(self):
        return (QApplication.activeModalWidget() is None and getattr(self.window, "task", None) is None
                and getattr(self.window, "workspace_ready", False))

    @staticmethod
    def check_waiting(manager):
        """결과 조회만 한다. 보내기는 하지 않으며, 못 읽으면 대기를 그대로 둔다."""
        done = []
        for identifier, channel, payment in manager.lan_waiting():
            try:
                state = manager.check_quote_delivery(identifier, channel, payment=payment)
            except Exception:
                continue
            if not state.get("pendingDelivery"):
                done.append((identifier, channel, payment, state.get("deliveryResolution") == "sent"))
        return done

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
        check = self.idle()  # 발송창이 열려 있으면 그 창이 직접 확인한다.
        def work():
            done = []
            try:
                found = discover(config)
            except Exception:
                found = None
            if found and check:
                try:
                    done = self.check_waiting(manager)
                except Exception:
                    done = []
            self.results.put((generation, config, found, done))
        threading.Thread(target=work, name="napi-lan-monitor", daemon=True).start()

    def consume(self):
        if self.confirmed and self.idle():
            done, self.confirmed = self.confirmed, []
            self.window.phone_deliveries_confirmed(done)
        try:
            generation, original, found, done = self.results.get_nowait()
        except queue.Empty:
            return
        self.busy = False
        self.confirmed.extend(done)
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
