"""Choose the phone first; no silently falling back after a dispatch."""
from PySide6.QtCore import QEventLoop, Qt, QThread
from PySide6.QtWidgets import QApplication, QHBoxLayout, QLineEdit, QPushButton, QMessageBox
from .lan_delivery import phone_config, normalized_config, discover, rediscover, SCOPE, device_id
from .errors import UserError
from .notice import CardDialog, NoticeDialog


class _Probe(QThread):
    def __init__(self, work):
        super().__init__()
        self.work, self.value = work, None

    def run(self):
        try:
            self.value = self.work()
        except Exception:
            self.value = None  # 연결 실패와 같게 다룬다.


def probe(work):
    """휴대폰을 찾는 동안에도 화면은 계속 그린다. 그 사이의 클릭·키 입력은 받지 않는다."""
    thread, loop = _Probe(work), QEventLoop()
    thread.finished.connect(loop.quit)
    QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
    try:
        thread.start()
        loop.exec(QEventLoop.ProcessEventsFlag.ExcludeUserInputEvents)
        thread.wait()
    finally:
        QApplication.restoreOverrideCursor()
    return thread.value


def ask_phone_result(parent):
    """휴대폰에 연결할 수 없을 때 사용자가 확인한 결과: sent / cancelled / None(돌아가기)."""
    dialog = NoticeDialog(parent, "휴대폰 발송 여부 확인",
                          "휴대폰의 문자·메일 보낸 내역을 먼저 확인해주세요.\n"
                          "휴대폰을 바꿨거나 연결할 수 없을 때만 사용합니다. 여기서 다시 보내지는 않습니다.\n"
                          "보낸 것을 '보내지 않았어요'로 고르면 고객이 같은 내용을 두 번 받을 수 있습니다.",
                          "warn", (("돌아가기", None, ""), ("보내지 않았어요", "cancelled", ""), ("보냈어요", "sent", "main")))
    dialog.exec()
    return dialog.value


def choose_phone_route(parent, manager, channel, *, configure_only=False):
    fallback = "SOLAPI" if channel == "sms" else "기존 Gmail 서버"
    dlg = CardDialog(parent, "휴대폰 연결 설정" if configure_only else "휴대폰 Wi-Fi 발송", 560)
    layout = dlg.body
    dlg.heading(dlg.windowTitle(), "info")
    instruction = dlg.text("휴대폰 나무팜 홈 → PC 문자·메일 연결에서 자동 Wi-Fi 연결을 켜주세요. 최초 한 번만 등록하면 이후 자동 연결됩니다.")
    layout.addWidget(instruction)
    existing = phone_config(manager.vault)
    host = QLineEdit(existing.get("host", ""))
    host.setPlaceholderText("휴대폰 Wi-Fi IP 주소")
    secret = QLineEdit(existing.get("secret", ""))
    secret.setPlaceholderText("휴대폰 연결키 64자리")
    secret.setEchoMode(QLineEdit.EchoMode.Password)
    for caption, field in (("휴대폰 IP 주소", host), ("연결키", secret)):
        layout.addWidget(dlg.text(caption))
        layout.addWidget(field)
    status = dlg.text("Wi-Fi 연결을 확인해주세요.", "noticeLead")
    layout.addWidget(status)
    connect_button = QPushButton("휴대폰 등록 및 연결 확인" if configure_only else "휴대폰 연결 확인 후 보내기")
    connect_button.setProperty("tone", "main")
    layout.addWidget(connect_button)
    row = QHBoxLayout()
    row.setSpacing(10)
    backup = QPushButton(f"{fallback}로 대신 보내기")
    row.addWidget(backup, 2)
    backup.setVisible(not configure_only)
    cancel = QPushButton("취소")
    row.insertWidget(0, cancel, 1)
    layout.addLayout(row)
    for button in (connect_button, backup, cancel):
        button.setAutoDefault(False)  # 입력칸에서 Enter를 눌러도 발송 방법이 정해지지 않게 한다.
    selected = {"route": None}

    def connect():
        try:
            config = normalized_config(host.text(), secret.text())
            status.setText("휴대폰을 찾는 중…")
            config = probe(lambda: discover(config))
            if not config:
                status.setText("연결 실패 · 휴대폰 연결 화면과 Wi-Fi 주소를 확인해주세요.")
                return
            if existing and device_id(existing) != device_id(config):
                for scope in ("quote_delivery", "payment_delivery"):
                    records = manager.vault.preference(scope, {}) or {}
                    if any((row.get("pendingDelivery") or {}).get("mode") == "lan" for row in records.values()):
                        status.setText("이전 휴대폰으로 보낸 요청의 결과가 남아 있습니다. 판매관리 › 자료 관리 › 대기 내역에서 "
                                       "'기록 보관 후 대기 해제'로 발송 여부를 정한 뒤 등록해주세요.")
                        return
            manager.vault.save_preference(SCOPE, config)
        except UserError as error:
            status.setText(str(error))
            return
        selected["route"] = "lan"
        dlg.accept()

    def backup_send():
        if QMessageBox.question(dlg, "대체 발송", f"휴대폰 연결 대신 {fallback}를 사용하시겠어요?",
                                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                                QMessageBox.StandardButton.No) == QMessageBox.StandardButton.Yes:
            selected["route"] = "server"
            dlg.accept()

    connect_button.clicked.connect(connect)
    backup.clicked.connect(backup_send)
    cancel.clicked.connect(dlg.reject)
    if not configure_only and existing:
        line = getattr(parent, "status", None)
        before = line.text() if line is not None else ""
        if line is not None:
            line.setText("휴대폰을 찾는 중…")
        found = probe(lambda: rediscover(manager.vault))
        if line is not None:
            line.setText(before)
        if found:
            return "lan"
    dlg.exec()
    return selected["route"]
