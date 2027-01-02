"""Choose the phone first; no silently falling back after a dispatch."""
from PySide6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QMessageBox
from .lan_delivery import phone_config, normalized_config, discover, rediscover, SCOPE, device_id
from .errors import UserError
from .notice import CardDialog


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
            config = discover(config)
            if not config:
                status.setText("연결 실패 · 휴대폰 연결 화면과 Wi-Fi 주소를 확인해주세요.")
                return
            if existing and device_id(existing) != device_id(config):
                for scope in ("quote_delivery", "payment_delivery"):
                    records = manager.vault.preference(scope, {}) or {}
                    if any((row.get("pendingDelivery") or {}).get("mode") == "lan" for row in records.values()):
                        status.setText("기존 휴대폰의 발송 결과를 확인한 뒤 연결키를 변경해주세요.")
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
    if not configure_only and existing and rediscover(manager.vault):
        return "lan"
    dlg.exec()
    return selected["route"]
