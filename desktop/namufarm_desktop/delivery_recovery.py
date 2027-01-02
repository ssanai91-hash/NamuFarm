"""Shared recovery controls for quote/payment/report sends; no automatic resend."""
from PySide6.QtCore import Slot, QTimer
from PySide6.QtWidgets import QMessageBox, QPushButton

from .lan_delivery_ui import ask_phone_result


class DeliveryRecoveryTools:
    def setup_delivery_recovery(self, actions, channel):
        self.delivery_channel = channel
        self.status_task = None
        self.lan_status_timer = QTimer(self)
        self.lan_status_timer.setSingleShot(True)
        self.lan_status_timer.setInterval(3000)
        self.lan_status_timer.timeout.connect(self.poll_lan_delivery)
        self.lan_poll_id = ""
        self.lan_poll_count = 0
        self.lan_choice = None
        if not hasattr(self, 'check_button'):
            self.check_button = QPushButton('결과 확인')
            self.check_button.setEnabled(False)
            self.check_button.clicked.connect(self.check_uncertain_delivery)
            actions.addWidget(self.check_button)
        self.dismiss_button = QPushButton('발송되지 않았음을 확인했어요')
        self.dismiss_button.clicked.connect(self.dismiss_delivery)
        self.dismiss_button.hide()
        if hasattr(self.layout(), "addRow"):
            self.layout().addRow(self.dismiss_button)
        else:
            self.layout().addWidget(self.dismiss_button)
        self.restore_uncertain_delivery()

    def recovery_identifier(self):
        return 'report' if self.delivery_channel == 'report_email' else self.draft['id']

    def recovery_state(self):
        if not self.manager:
            return {}
        if self.delivery_channel == 'report_email':
            return self.manager.vault.preference('sales_report_delivery', {})
        getter = getattr(self.manager, "payment_delivery_state" if getattr(self, "payment_notice", False) else "quote_delivery_state", None)
        value = getter(self.recovery_identifier()) if callable(getter) else {}
        return value if isinstance(value, dict) else {}

    def restore_uncertain_delivery(self, *, allow_dismiss=False):
        self.delivery_state = self.recovery_state()
        pending = self.delivery_state.get('pendingDelivery')
        if not pending:
            self.lan_status_timer.stop()
            return False
        self.send_button.setEnabled(False)
        self.message.setEnabled(False)
        if hasattr(self, 'subject'):
            self.subject.setEnabled(False)
        if getattr(self, 'attachment_check', None) is not None:
            self.attachment_check.setEnabled(False)
        if hasattr(self, 'recipient_phone'):
            self.recipient_phone.setReadOnly(True)
            if pending.get('channel') == 'sms':
                self.recipient_phone.setText(pending.get('recipient', ''))
        if hasattr(self, 'recipient'):
            self.recipient.setReadOnly(True)
        if hasattr(self, 'payment_confirm_button'):
            self.payment_confirm_button.setEnabled(False)
        self.cancel_button.setEnabled(True)
        same_channel = pending.get('channel') == self.delivery_channel
        self.check_button.setEnabled(same_channel and not self.profile_task and not self.send_task and not self.status_task)
        lan = pending.get("mode") == "lan"
        self.dismiss_button.setText("휴대폰에 연결할 수 없어요 · 발송 여부 직접 확인" if lan else "발송되지 않았음을 확인했어요")
        self.dismiss_button.setVisible(allow_dismiss and same_channel and not lan)
        if lan and same_channel and pending.get("phase") == "handoff":
            if pending.get("id") != self.lan_poll_id:
                self.lan_poll_id = pending.get("id")
                self.lan_poll_count = 0
            if not self.lan_status_timer.isActive():
                # 상태 조회일 뿐 재발송이 아니다. 1분이 지나면 간격만 늘려 창이 열린 동안 계속 확인한다.
                self.lan_status_timer.start(3000 if self.lan_poll_count < 20 else 10000)
        else:
            self.lan_status_timer.stop()
        self.status.setText(('휴대폰에서 실제 발송 확인 · 결과 자동 확인 중' if lan else '결과 불명 · 결과 확인 필요') if same_channel else
                            '이전 발송 결과를 먼저 확인해주세요. 해당 문자/메일 창에서 결과 확인을 눌러주세요.')
        return True

    def poll_lan_delivery(self):
        if not self.isVisible():
            return  # 닫힌 창은 확인하지 않는다. 이후에는 PhoneMonitor가 확인한다.
        state = self.recovery_state()
        pending = state.get("pendingDelivery") or {}
        if not pending and self.lan_poll_id and not (self.profile_task or self.send_task or self.status_task):
            self.lan_poll_id, self.delivery_state = "", state
            self.dismiss_button.hide()
            self.delivery_recovered(state)
            return
        if (pending.get("mode"), pending.get("phase"), pending.get("id"), pending.get("channel")) != (
                "lan", "handoff", self.lan_poll_id, self.delivery_channel):
            return
        if self.profile_task or self.send_task or self.status_task:
            self.lan_status_timer.start()
            return
        self.lan_poll_count += 1
        self.check_uncertain_delivery()

    def check_uncertain_delivery(self, checked=False):
        if not self.manager or self.profile_task or self.send_task or self.status_task:
            return
        pending = self.recovery_state().get('pendingDelivery')
        if not pending or pending.get('channel') != self.delivery_channel:
            return
        from .app import Task
        self.lan_status_timer.stop()
        self.check_button.setEnabled(False)
        lan, choice, self.lan_choice = pending.get("mode") == "lan", self.lan_choice, None
        self.dismiss_button.setEnabled(lan and not choice)
        if not lan or choice:
            self.status.setText('발송 결과 확인 중')
        identifier, payment = self.recovery_identifier(), getattr(self, 'payment_notice', False)
        task = Task((lambda: self.manager.resolve_lan_delivery(identifier, self.delivery_channel, choice, payment=payment)) if lan and choice
                    else lambda: self.manager.check_quote_delivery(identifier, self.delivery_channel, payment=payment), None, self)
        self.status_task = task
        task.completed.connect(self.uncertain_delivery_checked)
        task.start()

    @Slot(object, str, bool)
    def uncertain_delivery_checked(self, value, error, conflict):
        task = self.status_task
        if task is not None:
            task.wait()
            self.status_task = None
            task.deleteLater()
        self.dismiss_button.setEnabled(True)
        if not (self.recovery_state().get('pendingDelivery')):
            self.lan_choice = None
        if self.restore_uncertain_delivery(allow_dismiss=not error):
            if (self.recovery_state().get('pendingDelivery') or {}).get('mode') == 'lan':
                self.status.setText('휴대폰에서 발송 여부를 확인해주세요. ' + (error or '· 자동 확인 중'))
                self.dismiss_button.setVisible(bool(error))
                if self.lan_choice:
                    self.check_uncertain_delivery()
            else:
                self.status.setText('서버 처리 결과를 확인하지 못했습니다.' + (' ' + error if error else
                                    ' SOLAPI 발송내역/보낸편지함을 확인해주세요.'))
            return
        if error:
            # The journal may have resolved SENT before a carrier-status lookup failed.
            self.delivery_state = self.recovery_state()
            self.delivery_recovered(self.delivery_state)
            self.status.setText('발송 접수 기록을 복구했습니다. 최종 결과 확인 필요 · ' + error)
            return
        self.delivery_state = value or self.recovery_state()
        self.dismiss_button.hide()
        self.delivery_recovered(self.delivery_state)

    def dismiss_delivery(self, checked=False):
        if ((self.recovery_state().get("pendingDelivery") or {}).get("mode")) == "lan":
            choice = ask_phone_result(self)
            # 창을 읽는 동안 자동 확인으로 이미 끝났을 수 있다.
            if choice and self.recovery_state().get("pendingDelivery"):
                self.lan_choice = choice
                self.check_uncertain_delivery()  # 확인 중이면 그 확인이 끝난 뒤 이어서 처리한다.
            return
        if self.profile_task or self.send_task or self.status_task:
            return
        answer = QMessageBox.question(self, '발송내역 확인',
            'SOLAPI 발송내역 또는 보낸편지함에서 발송되지 않았음을 직접 확인했나요?\n'
            '실제로 발송된 요청을 해제하고 다시 보내면 중복 발송될 수 있습니다.',
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No, QMessageBox.StandardButton.No)
        if answer != QMessageBox.StandardButton.Yes:
            return
        self.delivery_state = self.manager.dismiss_uncertain_delivery(self.recovery_identifier(), self.delivery_channel,
                                payment=getattr(self, 'payment_notice', False))
        self.dismiss_button.hide()
        self.delivery_recovered(self.delivery_state)

    def delivery_recovered(self, state):
        raise NotImplementedError
