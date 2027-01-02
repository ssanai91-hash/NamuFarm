"""Phone delivery journal integrated with existing quote/payment protection."""
import base64
import hashlib
import uuid
from pathlib import Path

from .commerce import normalize_sms_recipient, validate_draft, quote_delivery_fingerprint
from .crypto import canonical
from .domain import now_ms, require
from .errors import UserError
from .lan_delivery import call, device_id, phone_config, rediscover
from .server_first import serialized


class LanQuoteDelivery:
    @serialized
    def send_lan_quote(self, draft, channel, body, *, recipient_phone=None, subject="", attachment_path=None, payment=False):
        validate_draft(draft)
        require(channel in ("sms", "email") and (not payment or channel == "sms"))
        identifier = draft["id"]
        self._require_no_pending_delivery(identifier)
        config = rediscover(self.vault)
        require(config, "휴대폰 연결이 끊겼습니다. 다시 연결 후 전송해주세요.")
        for row, answer in self.revoke_lan_requests(connected=config):
            require(answer != "sent" or row["identifier"] != identifier,
                    "'보내지 않았어요'로 정한 이전 요청이 휴대폰에서 이미 발송된 것으로 확인됐습니다. "
                    "고객에게 확인한 뒤, 그래도 다시 보내려면 한 번 더 눌러주세요.")
        limit = 1000 if channel == "sms" else 12000
        require(isinstance(body, str) and 1 <= len(body.strip()) <= limit, "발송 내용을 확인해주세요.")
        if channel == "sms":
            recipient = normalize_sms_recipient(draft["customerPhone"] if recipient_phone is None else recipient_phone)
        else:
            recipient = draft.get("customerEmail", "").strip()
            require(recipient and len(recipient) <= 254 and "@" in recipient and "\n" not in recipient and "\r" not in recipient,
                    "고객 이메일을 확인해주세요.")
            require(1 <= len(subject.strip()) <= 160, "메일 제목을 확인해주세요.")
        fields = {"channel": channel, "recipient": recipient, "body": body.strip(), "subject": subject.strip()}
        if attachment_path:
            path = Path(attachment_path)
            require(channel == "email" and path.is_file() and path.suffix.lower() == ".pdf"
                    and 0 < path.stat().st_size <= 2 * 1024 * 1024, "PDF 첨부파일을 확인해주세요.")
            fields.update(attachmentName=path.name, attachmentBase64=base64.b64encode(path.read_bytes()).decode("ascii"))
        version = None
        if payment:
            self._require_delivery_server()
            self._payment_ready(draft, self._payment_number(draft))
            self._confirmed_source(draft)
        else:
            version = self._prepare_quote_delivery(draft)
            if version and channel == "sms":
                require(recipient == draft["customerPhone"], "공유 견적의 고객 전화번호로만 보낼 수 있습니다.")
        state = self._delivery_state(identifier, channel, payment)
        pending = {"id": str(uuid.uuid4()), "channel": channel, "recipient": recipient,
                   "contentHash": hashlib.sha256(canonical(fields).encode("utf-8")).hexdigest(),
                   "quoteFingerprint": quote_delivery_fingerprint(draft), "startedAt": now_ms(),
                   "mode": "lan", "device": device_id(config), "phase": "reserve",
                   "attachmentName": fields.get("attachmentName", "")}
        if version:
            pending["reservation"] = dict(version)
        state["pendingDelivery"] = pending
        self._save_delivery_state(identifier, channel, state, payment)
        if version:
            try:
                self.api.call("reserve_quote_delivery", **version, deliveryId=pending["id"], channel=channel,
                              mode="external", payloadFingerprint=pending["contentHash"])
            except UserError as error:
                if getattr(error, "code", None) in ("INVALID", "NOT_READY", "CONFLICT", "UNAUTHORIZED", "BUSY", "UPGRADE_REQUIRED", "INVALID_ACTION"):
                    state.pop("pendingDelivery", None)
                    self._save_delivery_state(identifier, channel, state, payment)
                raise
        pending["phase"] = "handoff"
        self._save_delivery_state(identifier, channel, state, payment)
        reply = call(config, "send", id=pending["id"], fingerprint=pending["contentHash"], **fields)
        if reply.get("id") == pending["id"] and reply.get("state") == "busy":
            # 휴대폰이 접수 기록을 남기지 않고 거절했으므로 보내지지 않은 것이 확실하다.
            if version:
                self.api.call("cancel_quote_delivery", **version, deliveryId=pending["id"], notSent=True)
            state.pop("pendingDelivery", None)
            self._save_delivery_state(identifier, channel, state, payment)
            raise UserError("휴대폰에 먼저 보낸 요청이 남아 있습니다. 휴대폰에서 그 요청부터 마무리해주세요. 같은 내용이면 다시 보내지 마세요.")
        require(reply.get("id") == pending["id"] and reply.get("state") in ("waiting", "opened", "sent", "cancelled"),
                "휴대폰 접수 상태를 확인하지 못했습니다. 결과 확인을 눌러주세요.")
        return {"delivery": state}

    @serialized
    def check_lan_delivery(self, identifier, channel, *, payment=False):
        state = self._delivery_state(identifier, channel, payment)
        pending = state.get("pendingDelivery") or {}
        require(pending.get("mode") == "lan" and pending.get("channel") == channel, "휴대폰 발송 기록을 확인해주세요.")
        config = phone_config(self.vault)
        require(config and device_id(config) == pending["device"],
                "이 요청을 받은 휴대폰과 지금 등록된 휴대폰이 다릅니다.")
        reservation = pending.get("reservation")
        if pending.get("phase") == "reserve":
            # No customer data was handed off before this persisted phase.
            if reservation:
                self.api.call("reserve_quote_delivery", **reservation, deliveryId=pending["id"], channel=channel,
                              mode="external", payloadFingerprint=pending["contentHash"])
                self.api.call("cancel_quote_delivery", **reservation, deliveryId=pending["id"], notSent=True)
            outcome = "cancelled"
        else:
            config = rediscover(self.vault)
            require(config and device_id(config) == pending["device"], "처음 연결했던 휴대폰의 Wi-Fi를 확인해주세요.")
            reply = call(config, "status", id=pending["id"], fingerprint=pending["contentHash"])
            require(reply.get("id") == pending["id"], "휴대폰 발송 결과가 일치하지 않습니다.")
            outcome = reply.get("state")
            if outcome not in ("sent", "cancelled"):
                return {**state, "deliveryResolution": "unknown"}
            self._settle_lan_reservation(pending, outcome)
        return self._finish_lan(identifier, channel, state, outcome, payment)

    def lan_waiting(self, *, older_than=5000):
        """지금 등록된 휴대폰에서 결과를 기다리는 발송: [(견적 id, 경로, 입금 안내 여부)]."""
        config = phone_config(self.vault)
        if not config:
            return []
        device, found = device_id(config), []
        for scope, payment in (("quote_delivery", False), ("payment_delivery", True)):
            states = self.vault.preference(scope, {}) or {}
            for identifier, state in states.items():
                pending = state.get("pendingDelivery") or {}
                if (pending.get("mode") == "lan" and pending.get("phase") == "handoff" and pending.get("device") == device
                        and now_ms() - pending.get("startedAt", 0) >= older_than):
                    found.append((identifier, pending["channel"], payment))
        return found

    @serialized
    def resolve_lan_delivery(self, identifier, channel, outcome, *, payment=False):
        """휴대폰에 연결할 수 없을 때만 사용자가 직접 확인한 발송 여부로 마친다. 다시 보내지 않는다."""
        require(outcome in ("sent", "cancelled"))
        state = self._delivery_state(identifier, channel, payment)
        pending = state.get("pendingDelivery") or {}
        require(pending.get("mode") == "lan" and pending.get("channel") == channel, "휴대폰 발송 기록을 확인해주세요.")
        if pending.get("phase") == "reserve":
            return self.check_lan_delivery(identifier, channel, payment=payment)
        config, answer = phone_config(self.vault), None
        if config and device_id(config) == pending["device"]:
            config = rediscover(self.vault)
            if config:
                try:
                    answer = call(config, "status", id=pending["id"], fingerprint=pending["contentHash"]).get("state")
                except UserError:
                    answer = None
        # 휴대폰이 연결되어 있으면 휴대폰의 기록이 우선이다.
        require(answer not in ("waiting", "opened"),
                "휴대폰이 연결되어 있습니다. 휴대폰 화면에서 발송 또는 취소를 눌러주세요.")
        manual = answer not in ("sent", "cancelled")
        outcome = outcome if manual else answer
        self._settle_lan_reservation(pending, outcome)
        if manual:
            self.vault.archive_and_update("휴대폰 연결 불가 · 사용자가 발송 여부 확인",
                                          {"scope": "payment_delivery" if payment else "quote_delivery", "identifier": identifier,
                                           "outcome": outcome, "pendingDelivery": pending})
            if outcome == "cancelled":
                # 다시 연결되면 휴대폰에 남은 같은 요청을 거둬 뒤늦은 중복 발송을 막는다.
                rows = [row for row in self.vault.preference("lan_revoked", []) or [] if row["id"] != pending["id"]]
                rows.append({"id": pending["id"], "contentHash": pending["contentHash"], "device": pending["device"],
                             "identifier": identifier, "channel": channel, "payment": payment})
                self.vault.save_preference("lan_revoked", rows[-50:])
        return self._finish_lan(identifier, channel, state, outcome, payment, manual=manual)

    def has_lan_revocations(self):
        config = phone_config(self.vault)
        return bool(config) and any(row["device"] == device_id(config) for row in self.vault.preference("lan_revoked", []) or [])

    @serialized
    def revoke_lan_requests(self, *, connected=None):
        """PC에서 '보내지 않았어요'로 정한 요청을 휴대폰에서도 거둔다: [(기록, opened/sent)]만 알린다."""
        rows = self.vault.preference("lan_revoked", []) or []
        config = connected or phone_config(self.vault)
        if not rows or not config:
            return []
        device, kept, notices = device_id(config), [], []
        for row in rows:
            if row["device"] != device:
                kept.append(row)
                continue
            answer = None
            for action in ("cancel", "status"):  # 이전 Android는 cancel을 모르므로 상태만 확인한다.
                try:
                    reply = call(config, action, id=row["id"], fingerprint=row["contentHash"])
                except UserError:
                    continue
                if reply.get("id") == row["id"]:
                    answer = reply.get("state")
                    break
            if answer == "cancelled":
                continue
            if answer == "sent":
                notices.append((row, answer))
                continue
            if answer == "opened" and not row.get("warned"):
                row = {**row, "warned": True}
                notices.append((row, answer))
            kept.append(row)
        if kept != rows:
            self.vault.save_preference("lan_revoked", kept)
        return notices

    def _settle_lan_reservation(self, pending, outcome):
        reservation = pending.get("reservation")
        if not reservation:
            return
        if outcome == "sent":
            result = self.api.call("confirm_quote_delivery", **reservation, deliveryId=pending["id"], confirmed=True)
            quote = result.get("quote") or {}
            require(quote.get("requestId") == reservation["requestId"] and quote.get("status") == "견적발송완료",
                    "서버 견적 발송확인을 확인하지 못했습니다.")
        else:
            self.api.call("cancel_quote_delivery", **reservation, deliveryId=pending["id"], notSent=True)

    def _finish_lan(self, identifier, channel, state, outcome, payment, *, manual=False):
        pending = state.pop("pendingDelivery")
        state["deliveryResolution"] = "sent" if outcome == "sent" else "not_found"
        # 다시 보내려다 취소해도 앞서 보낸 문자의 결과는 지우지 않는다.
        if channel == "sms" and (outcome == "sent" or state.get("smsState") not in ("success", "pending")):
            state.update(smsSentAt=now_ms() if outcome == "sent" else 0,
                         smsState="success" if outcome == "sent" else "failed",
                         smsTo=pending["recipient"], senderPhone="연결 휴대폰",
                         smsMessageId="", smsQuoteFingerprint=pending["quoteFingerprint"],
                         smsStatusMessage=("PC에서 직접 확인" if manual else "휴대폰 사용자 확인") if outcome == "sent" else "휴대폰 발송 취소",
                         smsUpdatedAt=now_ms(), smsDeliveryId=pending["id"], smsRequestId="")
        elif channel == "email" and outcome == "sent":
            state.update(emailSentAt=now_ms(), emailTo=pending["recipient"], senderEmail="연결 휴대폰",
                         emailQuoteFingerprint=pending["quoteFingerprint"], lanAttachmentName=pending["attachmentName"])
        return self._save_delivery_state(identifier, channel, state, payment)
