import base64
import copy
import hashlib
import json
import re
import uuid
import threading
from time import monotonic
from datetime import datetime, timezone
from pathlib import Path

from .api import DEFAULT_URL, ScriptApi
from .crypto import canonical, digest, customer_digest, SellerKey
from .domain import (changed, integer, metadata, now_ms, require, valid_id, validate_metadata, validate_request, sale_expired)
from .errors import AuthenticationError, UserError, ConflictError, NetworkError, UncertainDeliveryError, ENROLLMENT_NOTICE
from .commerce import (validate_draft, order_from_draft, quote_document, tracking_fields,
                       tracking_number, normalize_tracking, quote_delivery_fingerprint, seller_note_draft,
                       shipping_problem, shipping_fingerprint, shipping_prepared, shipping_ready, normalize_sms_recipient, validate_working_draft)
from .sales_workspace import SalesWorkspace
from .sold_numbers import SoldNumbers
from .quote_versions import QuoteVersions, quote_version
from .server_first import ServerFirst, serialized
from .lan_quote import LanQuoteDelivery
from .quote_receive import QuoteReceive, ReceivedRequests


class Manager(ServerFirst, QuoteReceive, QuoteVersions, SoldNumbers, SalesWorkspace, LanQuoteDelivery):
    def __init__(self, vault, api=None):
        self._server_lock = threading.RLock()
        self.vault = vault
        self._expire_quote_receive_v2()
        self.credentials = vault.credentials()
        # Keep both legacy credentials and the negotiated common key in the
        # existing Windows-protected vault, without replacing business records.
        self.seller = SellerKey(self.credentials["privateKey"], self.credentials["publicKey"]) if self.credentials.get("privateKey") else None
        self.api = api or ScriptApi(self.credentials.get("url", DEFAULT_URL), self.credentials["deviceToken"],
                                   connection_key=self.credentials.get("connectionKey", "")
                                   if self.credentials.get("authMode") == "shared-key-v1"
                                   and self.credentials.get("connectionKeyUrl") == self.credentials.get("url", DEFAULT_URL) else "")
        self.request_snapshot = False
        self.quote_sync_v2 = False
        self._quote_deleted_v2 = set()
        self._quote_rebased_v2 = False
        self.quote_read_mode = None
        self.copy_error = ""
        self._copy_signatures = {}
        self._copy_errors = {}
        self._server_info_cache = None
        self.progress_callback = None
        self.sales_snapshot_verified = False
        self._last_head_check = None
        self.inbox_requests = [r for r in vault.rows("requests") if r.get("status", "신규") == "신규"]
        self.purge_expired_drafts()

    @property
    def using_default_server(self):
        return self.api.url == DEFAULT_URL

    @property
    def request_copy_path(self):
        return self.vault.path.with_name("나무팜-견적요청.xlsx")

    @property
    def confirmed_quotes_path(self):
        return self.vault.path.with_name("나무팜-확정견적.xlsx")

    @property
    def sale_copy_path(self):
        return self.vault.path.with_name("나무팜-판매관리.xlsx")

    @property
    def completed_copy_path(self):
        return self.vault.path.with_name("나무팜-판매완료.xlsx")

    def _local_quotes(self):
        from .confirmed_excel import read_confirmed_quotes, write_confirmed_quotes
        saved = self.vault.preference("confirmed_quotes")
        if saved is not None:
            return [seller_note_draft(draft) for draft in saved]
        self.vault.backup("confirmed_excel_conversion")
        if not self.confirmed_quotes_path.exists():
            require(not self.vault.preference("confirmed_excel_initialized", False),
                    "확정 견적 엑셀을 찾을 수 없습니다. 기존 파일을 원래 위치로 복원해주세요.")
            # One-time migration only of this PC's already confirmed drafts.
            # Never manufacture quotes from server-only rows or unconfirmed drafts.
            states = {r["requestId"]: r.get("status") for r in self.vault.rows("requests")}
            quotes = []
            for draft in self.vault.preference("drafts", []):
                status = states.get(draft.get("sourceRequestId")) if draft.get("sourceRequestId") else draft.get("manualStatus")
                if status in ("견적확정", "견적발송완료"):
                    quotes.append({**copy.deepcopy(draft), "quoteStatus": status})
            write_confirmed_quotes(self.confirmed_quotes_path, quotes)
        quotes = read_confirmed_quotes(self.confirmed_quotes_path)
        self.vault.save_preference("confirmed_quotes", quotes)
        self.vault.save_preference("confirmed_excel_initialized", True)
        return [seller_note_draft(draft) for draft in quotes]

    def _store_local_quote(self, draft, status):
        quotes = self._local_quotes()
        updated = {**copy.deepcopy(draft), "quoteStatus": status}
        previous = next((d for d in quotes if d["id"] == draft["id"] or
                         (draft.get("sourceRequestId") and d.get("sourceRequestId") == draft["sourceRequestId"])), None)
        # Keep the original confirmation day when the seller edits a quote.
        updated["confirmedAt"] = (previous.get("confirmedAt") or previous["createdAt"]) if previous else now_ms()
        updated.pop("workingCopy", None)
        quotes = [d for d in quotes if d["id"] != draft["id"] and
                  not (draft.get("sourceRequestId") and d.get("sourceRequestId") == draft["sourceRequestId"])]
        self.vault.save_preference("confirmed_quotes", [updated, *quotes])
        self.vault.save_preference("drafts", [d for d in self.vault.preference("drafts", [])
            if d["id"] != draft["id"] and not (draft.get("sourceRequestId") and
                                                d.get("sourceRequestId") == draft["sourceRequestId"])])

    def _finish_quote_write(self):
        """An acknowledged server write survives a locked Excel file or a restart."""
        pending = self.vault.preference("quote_write_pending")
        if pending and pending.get("acknowledged"):
            self._store_local_quote(pending["draft"], pending["status"])
            self.vault.save_preference("quote_write_pending", None)

    def _resume_quote_write(self):
        pending = self.vault.preference("quote_write_pending")
        if not pending:
            return
        if not pending.get("acknowledged"):
            # Retry the very same operation ID and body; a lost reply never creates a second revision.
            try:
                response = self.api.call(pending["action"], **pending["payload"])
            except ConflictError:
                if pending["action"] == "revise_confirmed_quote":
                    # Keep the seller's edit in the archive; the server copy is shown after the next download.
                    self._archive_conflict(pending)
                self.vault.save_preference("quote_write_pending", None)
                raise UserError("서버의 견적 상태가 변경되어 저장하지 못했습니다. 이 PC의 수정본은 보관했습니다. "
                                "가져오기로 서버 최신 견적을 확인해주세요.") from None
            source = pending["draft"]["sourceRequestId"]
            if pending["action"] == "revise_confirmed_quote":
                pending["draft"], pending["status"] = self._accept_revision(pending, response)
            else:
                require(response.get("updated") is True and response.get("requestId") == source
                        and response.get("status") == pending["status"],
                        "견적 상태 저장을 확인하지 못했습니다. 가져오기로 같은 견적을 다시 확인해주세요.")
            pending["acknowledged"] = True
            self.vault.save_preference("quote_write_pending", pending)
            self.inbox_requests = [r for r in self.inbox_requests if r["requestId"] != source]
            marker = self.vault.snapshot_marker()
            rows = [r for r in self.vault.rows("requests") if r["requestId"] != source]
            quote = response.get("quote") if pending["action"] == "revise_confirmed_quote" else None
            if isinstance(quote, dict) and quote_version(quote) is not None:
                rows.append(copy.deepcopy(quote))  # Keep the shared copy; its sequence is newer.
            self.vault.replace_requests(rows, marker["requests"], marker["deletedRequests"],
                                        quote_read_mode=self.quote_read_mode)
        self._finish_quote_write()

    @serialized
    def _write_quote_state(self, draft, status, action, payload):
        require(self.credentials.get("paired") is True, "PC를 먼저 연결해주세요.")
        # Check that the existing book is readable before changing the server.
        self._local_quotes()
        self.verify_server()
        pending = self.vault.preference("quote_write_pending")
        if pending:
            previous = pending.get("draft") or {}
            if previous.get("id") != draft["id"] and previous.get("sourceRequestId") != draft.get("sourceRequestId"):
                self._park_quote_write("다른 견적 저장 계속 · 이전 작업은 복구 기록에 보관")
                pending = None
        if pending:
            require(pending.get("action") == action and pending.get("payload") == payload,
                    "확인 대기 중인 견적이 있습니다. 먼저 가져오기로 저장을 완료해주세요.")
        else:
            self.vault.save_preference("quote_write_pending", {
                "draft": copy.deepcopy(draft), "status": status,
                "action": action, "payload": payload, "acknowledged": False})
        try:
            self._resume_quote_write()
        except OSError:
            # Server acknowledgement is already durable; view exposes the Excel warning.
            pass
        except UserError as error:
            pending = self.vault.preference("quote_write_pending")
            if pending and (pending.get("draft") or {}).get("id") == draft["id"]:
                pending["lastError"] = str(error)
                pending["errorAt"] = now_ms()
                self.vault.save_preference("quote_write_pending", pending)
            raise
        return self.local_copy_view()

    def _confirmed_source(self, draft):
        quote = next((d for d in self._local_quotes() if d["id"] == draft["id"] and
                      d["sourceRequestId"] == draft.get("sourceRequestId")), None)
        require(quote is not None and quote["quoteStatus"] in ("견적확정", "견적발송완료"),
                "로컬 DB의 확정 견적을 선택해주세요.")
        return quote

    def connect(self, include_sales=False, *, sales_only=False, include_management=False, prefer_quote_delta=False):
        """Enroll this PC with the configured server without asking for a key or file."""
        pull = ((lambda: self.server_sync(include_management=True)) if include_management else
                (lambda: self.sync(sales_only=True)) if sales_only else self.sync if include_sales else
                (lambda: self.sync_requests(prefer_delta=prefer_quote_delta)))
        if self.credentials.get("paired") is True:
            try:
                return pull()
            except AuthenticationError:
                # A restored vault can outlive the server's device registry.
                # Reuse its token and pending event IDs on this same server.
                self._server_info_cache = None
        info = self.verify_server()
        require(info.get("connectionAuth") == "auto-v1",
                "운영 Apps Script 배포가 이전 인증 방식입니다. 기존 서버의 Code.gs와 SecureCommerce.gs를 최신 main 코드로 교체하고, 동일 배포 ID의 새 버전으로 업데이트해주세요. 기존 자료는 유지됩니다.")
        try:
            result = self.api.call("connect_app", authMode="auto-v1", label="나무팜 PC")
        except AuthenticationError as error:
            raise AuthenticationError(ENROLLMENT_NOTICE, code=error.code) from None
        require(result.get("paired") is True and result.get("authMode") == "auto-v1",
                "서버에 자동 연결 기능을 배포해주세요.")
        credentials = {**self.credentials, "paired": True, "url": self.api.url}
        credentials.pop("connectionKey", None)
        credentials.pop("connectionKeyUrl", None)
        credentials.pop("authMode", None)
        self.vault.save_credentials(credentials)
        self.credentials = credentials
        self.api.connection_key = ""
        return pull()

    def connect_key(self, password, url=None, api_factory=ScriptApi):
        from .connection import connection_input
        url, key = connection_input(self.api.url if url is None else url, password)
        require(url == self.api.url or not (self.credentials.get("paired") or self.vault.rows("requests")
                or self.vault.rows("sales") or self.vault.pending() or self.vault.preference("drafts", [])),
                "기존 자료가 있는 보관함은 다른 서버로 바꿀 수 없습니다.")
        previous = self.api
        previous_snapshot = self.request_snapshot
        previous_read_mode = self.quote_read_mode
        self.api = api_factory(url, self.credentials["deviceToken"])
        try:
            self.verify_server()
            result = self.api.call("connect_app", authMode="shared-key-v1", connectionKey=key, label="나무팜 PC")
            require(result.get("paired") is True, "연결 암호를 확인해주세요.")
            require(result.get("authMode") == "shared-key-v1", "공통 연결 암호를 지원하는 서버 버전으로 업데이트해주세요.")
            credentials = {**self.credentials, "paired":True, "url":url}
            credentials.pop("connectionKey", None)
            credentials.pop("authMode", None)
            credentials.pop("connectionKeyUrl", None)
            credentials.update(connectionKey=key, connectionKeyUrl=url, authMode="shared-key-v1")
            self.vault.save_credentials(credentials)
            self.credentials = credentials
            self.api.connection_key = credentials.get("connectionKey", "")
        except Exception:
            self.api = previous
            self.request_snapshot = previous_snapshot
            self.quote_read_mode = previous_read_mode
            raise
        return self.sync()

    def report_progress(self, message):
        callback = self.progress_callback
        if callback is not None:
            callback(message)

    def _write_copy_if_changed(self, path, payload, write):
        """Skip identical exports only while the same on-disk copy still exists."""
        signature = hashlib.sha256(canonical(payload).encode("utf-8")).hexdigest()
        try:
            stat = path.stat()
            unchanged = self._copy_signatures.get(path) == (signature, stat.st_mtime_ns, stat.st_size)
        except FileNotFoundError:
            unchanged = False
        if not unchanged:
            self.report_progress(f"로컬 엑셀 저장 중… · {path.name}")
            write()
            stat = path.stat()
            self._copy_signatures[path] = (signature, stat.st_mtime_ns, stat.st_size)

    def analytics_snapshot(self, value, *, persist=False):
        """Derive from current decoded DB rows; only new catalogue links are saved encrypted."""
        from .nursery import NurseryStore
        from .sales_analytics import build_snapshot, checked_sales
        rows = checked_sales(value)
        masters = NurseryStore(self).read().get("species", [])
        saved = self.vault.preference("analytics-species-links-v1", {})
        orders, links = build_snapshot(rows, masters, saved)
        if persist and links != saved:
            self.vault.save_preference("analytics-species-links-v1", links)
        return orders

    def local_copy_view(self, *, copies=("requests", "sales", "completed", "species_analytics", "customers", "quotes")):
        from .presentation import is_completed
        from .request_excel import write_completed_copy, write_request_copy
        from .sales_excel import write_sales
        from .confirmed_excel import write_confirmed_quotes
        from .sales_analytics import checked_sales, write_species_excel, write_customer_excel
        value = self.view()
        analytics = None
        # Excel is an export/restore file; DB remains authoritative if Excel is locked.
        for name in copies:
            try:
                if name == "requests":
                    self._write_copy_if_changed(self.request_copy_path, value["requests"],
                        lambda: write_request_copy(self.request_copy_path, value["requests"]))
                elif name == "sales":
                    rows, pending = self.vault.rows("sales"), self.vault.pending()
                    self._write_copy_if_changed(self.sale_copy_path, [rows, pending, self.api.url, value["sales"]],
                        lambda: write_sales(self.sale_copy_path, rows, pending, self.api.url, value["sales"]))
                elif name == "completed":
                    done = [row for row in checked_sales(value) if is_completed(row)]
                    self._write_copy_if_changed(self.completed_copy_path, done,
                        lambda: write_completed_copy(self.completed_copy_path, done))
                elif name in ("species_analytics", "customers"):
                    if analytics is None:
                        analytics = self.analytics_snapshot(value, persist=True)
                    path = self.vault.path.with_name(
                        "나무팜-묘목판매통계.xlsx" if name == "species_analytics" else "나무팜-고객관리.xlsx")
                    writer = write_species_excel if name == "species_analytics" else write_customer_excel
                    self._write_copy_if_changed(path, analytics, lambda: writer(path, analytics))
                elif name == "quotes":
                    quotes = self._local_quotes()
                    self._write_copy_if_changed(self.confirmed_quotes_path, quotes,
                        lambda: write_confirmed_quotes(self.confirmed_quotes_path, quotes))
                self._copy_errors.pop(name, None)
            except OSError:
                self._copy_errors[name] = "DB에 저장했습니다. 열린 엑셀을 닫고 로컬 내보내기로 사본을 갱신해주세요."
            except (UserError, ValueError, TypeError, KeyError):
                if name not in ("completed", "species_analytics", "customers"):
                    raise
                self._copy_errors[name] = "판매자료 확인 필요 · 판매완료/분석 엑셀의 이전 사본을 보존했습니다."
        if analytics is not None:
            value["analyticsOrders"] = analytics
        self.copy_error = " · ".join(dict.fromkeys(self._copy_errors.values()))
        value["copyError"] = " · ".join(filter(None, (value.get("copyError"), self.copy_error)))
        return value

    def server_info(self, *, force=False):
        """Cache capabilities, never business records or authorization results."""
        cached = self._server_info_cache
        if not force and cached and cached[0] is self.api and cached[1] == self.api.url and monotonic() - cached[2] < 300:
            return copy.deepcopy(cached[3])
        self._server_info_cache = None
        self.report_progress("서버 연결 확인 중…")
        info = self.api.info()
        if info.get("customerDataReady") is True and info.get("requestDeletionSync") is True:
            self._server_info_cache = (self.api, self.api.url, monotonic(), copy.deepcopy(info))
        return info

    def verify_server(self):
        info = self.server_info()
        require(info.get("version") == 5 and info.get("connectionMode") == "device-auth"
                and info.get("customerDataReady") is True,
                "서버를 API v5로 업데이트해주세요. 기존 자료는 보존됩니다.")
        require(info.get("requestDeletionSync") is True,
                "PC 삭제 동기화를 지원하는 서버 코드로 Apps Script 배포를 업데이트해주세요.")
        self.request_snapshot = info.get("requestSnapshot") is True
        self.quote_sync_v2 = info.get("quoteSyncVersion") == 2
        mode = info.get("quoteReadMode")
        self.quote_read_mode = mode if mode in ("annual-two-tabs", "legacy-storage") else None
        self.sold_reservation_supported = info.get("soldNumberReservation") == 1
        self.sold_labels_supported = info.get("soldDisplayNumbers") == 1
        self.sync_head_supported = info.get("syncHead") == 1
        # Shared confirmed quotes exist only in the current annual two-tab storage.
        self.quote_versions = (info.get("confirmedQuoteVersion") == 1 and info.get("confirmedQuotePayment") == 1
                               and self.quote_read_mode == "annual-two-tabs")
        return info

    def pair(self, invite):
        require(isinstance(invite, str) and len(invite) == 64 and all(c in "0123456789abcdef" for c in invite),
                "관리자가 발급한 PC용 일회용 연결 코드를 입력해주세요.")
        self.verify_server()
        result = self.api.call("pair_device", invite=invite, label="나무팜 PC 관리")
        require(result.get("paired") is True, "PC 연결을 확인하지 못했습니다.")
        credentials = self.vault.credentials()
        credentials.update(paired=True, url=self.api.url)
        credentials.pop("connectionKey", None)
        credentials.pop("authMode", None)
        credentials.pop("connectionKeyUrl", None)
        self.vault.save_credentials(credentials)
        self.credentials = credentials
        self.api.connection_key = ""
        return self.sync()

    def view(self):
        self.vault.purge()
        requests = self.inbox_requests
        sales = self.vault.rows("sales")
        decoded_requests = [{**r, "personal": self.decode_request(r)} for r in requests]
        decoded_sales = []
        sold_labels = self.vault.preference("sold_display_labels", {})
        sale_error = ""
        for row in sales:
            try:
                private = copy.deepcopy(self.decode_sale(row))
                number = row["metadata"]["orderNumber"]
                display = number if number.startswith("SOLD-") else sold_labels.get(number, "")
                private["order"]["saleNumber"] = display
                decoded_sales.append({**row, "private": private, "displayNumber": display})
            except UserError:
                sale_error = "일부 로컬 판매자료를 읽지 못했습니다. 판매관리에서 가져오기 또는 이전 자료 복원을 확인해주세요."
        quote_error = ""
        quotes = []
        try:
            quotes = self._local_quotes()
        except (UserError, OSError) as error:
            quote_error = (str(error) if isinstance(error, UserError) else
                           "서버 저장 확인 후 확정 견적 엑셀 갱신 대기 중입니다. 열린 엑셀을 닫고 가져오기를 눌러주세요.")
            try:
                quotes = self._local_quotes()
            except (UserError, OSError):
                pass
        quote_read_error = quote_error
        registered = ({r["metadata"]["orderNumber"] for r in sales}
                      | set(self.vault.snapshot_marker().get("deletedSales", []))
                      | set(self.vault.preference("hidden_sales", [])))
        registered_sources = {r["private"]["order"].get("sourceRequestId") for r in decoded_sales
                              if r["private"]["order"].get("sourceRequestId")}
        registered_drafts = {r["private"]["order"].get("sourceDraftId") for r in decoded_sales}
        # Keep paid quote history in the DB, but show the order only in sales.
        active = [{**copy.deepcopy(d), "paymentRegistered": d["quoteStatus"] == "입금확인" or
                   "PC_" + d["id"] in registered or d.get("sourceRequestId") in registered_sources}
                  for d in quotes if d["quoteStatus"] != "입금확인" and
                   "PC_" + d["id"] not in registered and d.get("sourceRequestId") not in registered_sources and
                   d["id"] not in registered_drafts]
        drafts = self.vault.preference("drafts", [])
        drafts = [d for d in drafts if d["id"] not in registered_drafts
                  and not any(r["metadata"]["orderNumber"] == "PC_" + d["id"] for r in sales)]
        expiry_days = {d["id"]: max(0, (d["createdAt"] + 30 * 86400000 - now_ms() + 86400000 - 1) // 86400000)
                       for d in drafts}
        pending = self.vault.pending()
        recovery = self.vault.preference("quote_write_pending")
        if recovery:
            pending = [*pending, {"id": recovery["draft"]["id"], "action": "quote_write"}]
        pending_counts = None
        pending_summary = None
        try:
            pending_summary = self.vault.storage_status()
            pending_counts = pending_summary["counts"]
        except (UserError, OSError):
            quote_error = " · ".join(filter(None, (quote_error, "전송·확인 대기 내역을 확인하지 못했습니다. 자료 보관 상태를 확인해주세요.")))
        return {"requests": sorted(decoded_requests, key=lambda r: r["sequence"], reverse=True),
                "sales": sorted(decoded_sales, key=lambda r: r["sequence"], reverse=True),
                "drafts": drafts, "draftExpiryDays": expiry_days, "confirmedQuotes": active, "quoteRecovery": recovery,
                "quoteReadError": quote_read_error, "saleReadError": sale_error,
                "copyError": " · ".join(filter(None, (quote_error, sale_error))), "pending": pending, "pendingCounts": pending_counts,
                "pendingSummary": pending_summary,
                "paired": self.credentials.get("paired") is True,
                "transferNotice": " · ".join(filter(None, (getattr(self, "_draft_purge_notice", ""), getattr(self, "transfer_notice", "")))),
                "salesSyncConflict": bool(getattr(self, "sales_conflict_number", None))}

    def purge_expired_drafts(self):
        """Run only on startup or an explicit/automatic download, never on repaint."""
        drafts = self.vault.preference("drafts", [])
        confirmed = {d["id"] for d in (self.vault.preference("confirmed_quotes", []) or [])}
        # Protect legacy confirmed drafts until their one-time Excel migration completes.
        statuses = {r["requestId"]: r.get("status") for r in self.vault.rows("requests")}
        keep = [d for d in drafts if not isinstance(d, dict) or d.get("sourceRequestId") or d.get("id") in confirmed or
                d.get("manualStatus") in ("견적확정", "견적발송완료", "입금확인") or
                statuses.get(d.get("sourceRequestId")) in ("견적확정", "견적발송완료", "입금확인") or
                d.get("createdAt", now_ms()) > now_ms() - 30 * 86400000]
        count = len(drafts) - len(keep)
        if count:
            self.vault.save_preference("drafts", keep)
            self._draft_purge_notice = f"30일 지난 작성중 견적 {count:,}건 정리"
        return count

    @serialized
    def save_draft(self, draft):
        try:
            return self._save_draft(draft)
        except OSError:
            raise UserError("확정 견적 엑셀을 갱신하지 못했습니다. 열린 엑셀을 닫고 다시 저장해주세요.") from None

    def _save_draft(self, draft):
        validate_draft(draft)
        require(self._sale_for_draft(draft) is None, "구매 확정된 견적은 수정할 수 없습니다.")
        local = next((d for d in self._local_quotes() if d["id"] == draft["id"]), None)
        if local:
            link = local.get("serverQuote") or {}
            # quote_versions reflects the last server check. An offline edit before any check
            # stays local and is offered as a choice on the next download, never overwritten.
            if self._versioned(draft) and local["quoteStatus"] in ("견적확정", "견적발송완료"):
                from .quote_versions import local_key
                if link.get("fingerprint") and link.get("localKey") == local_key(draft) and not local.get("serverConflict"):
                    # Cost-only or local-only fields: no shared content changed.
                    self._store_local_quote({**draft, "serverQuote": link}, local["quoteStatus"])
                    return self.view()
                require(not local.get("serverConflict"),
                        "다른 기기에서 수정한 견적입니다. 목록에서 ‘서버 내용 사용’ 또는 ‘이 PC 수정본 저장’을 먼저 선택해주세요.")
                # Customer-facing content is shared: save it as a new server version.
                return self._revise_quote(draft, local["quoteStatus"])
            self._store_local_quote(draft, local["quoteStatus"])
            return self.view()
        if not draft.get("sourceRequestId") and draft.get("manualStatus") in ("견적확정", "견적발송완료"):
            self._store_local_quote(draft, draft["manualStatus"])
            return self.view()
        drafts = self.view()["drafts"]
        require(draft["createdAt"] > now_ms() - 30 * 86400000, "30일이 지난 견적은 새로 작성해주세요.")
        drafts = [d for d in drafts if d["id"] != draft["id"]]
        require(len(drafts) < 500, "보관 중인 초안을 정리해주세요.")
        self.vault.save_preference("drafts", [copy.deepcopy(draft), *drafts])
        return self.view()

    @serialized
    def save_working_draft(self, draft):
        validate_working_draft(draft)
        require(self._sale_for_draft(draft) is None, "판매 등록한 견적은 작성중으로 저장할 수 없습니다.")
        require(not any(q["id"] == draft["id"] for q in self._local_quotes()),
                "확정견적은 묘목정보 수정에서 저장해주세요.")
        require(draft["createdAt"] > now_ms() - 30 * 86400000, "30일이 지난 견적은 새로 작성해주세요.")
        saved = copy.deepcopy(draft)
        saved["workingCopy"] = True
        if not saved.get("sourceRequestId"):
            saved["manualStatus"] = "작성중"
        drafts = [d for d in self.vault.preference("drafts", []) if d["id"] != saved["id"] and
                  not (saved.get("sourceRequestId") and d.get("sourceRequestId") == saved["sourceRequestId"])]
        require(len(drafts) < 500, "보관 중인 초안을 정리해주세요.")
        self.vault.save_preference("drafts", [saved, *drafts])
        return self.view()

    def confirmed_working_draft(self, identifier):
        """A PC-only edit copy; never substitutes for the server's confirmed quote."""
        return copy.deepcopy((self.vault.preference("confirmed_quote_edits", {}) or {}).get(identifier))

    @serialized
    def save_confirmed_working_draft(self, original, draft):
        validate_working_draft(draft)
        require(original["id"] == draft["id"], "수정할 견적을 다시 선택해주세요.")
        require(self._sale_for_draft(draft) is None, "판매 등록한 견적은 수정할 수 없습니다.")
        edits = dict(self.vault.preference("confirmed_quote_edits", {}) or {})
        require(draft["id"] in edits or len(edits) < 500, "보관 중인 확정견적 수정본을 정리해주세요.")
        edits[draft["id"]] = {"base": copy.deepcopy(original), "draft": copy.deepcopy(draft)}
        self.vault.save_preference("confirmed_quote_edits", edits)

    @serialized
    def clear_confirmed_working_draft(self, original):
        edits = dict(self.vault.preference("confirmed_quote_edits", {}) or {})
        if edits.get(original["id"], {}).get("base") == original:
            edits.pop(original["id"])
            self.vault.save_preference("confirmed_quote_edits", edits)

    def confirm_quote(self, draft):
        validate_draft(draft)
        self._require_no_pending_delivery(draft["id"])
        source = draft.get("sourceRequestId", "")
        require(valid_id(source), "홈페이지 견적 요청에서 작성한 견적만 견적확정으로 처리할 수 있습니다.")
        pending = self.vault.preference("quote_write_pending")
        request = next((r for r in self.inbox_requests if r["requestId"] == source), None)
        # With shared versions the send step already moved this request to 견적확정.
        linked = self.quote_versions and any(q.get("sourceRequestId") == source and q.get("serverQuote")
                                             for q in self._local_quotes())
        require((request is not None and request.get("status", "신규") == "신규") or linked or
                (pending is not None and pending["draft"]["sourceRequestId"] == source),
                "가져오기로 서버의 견적요청을 다시 확인해주세요.")
        pricing = {"items": [{"species": item["species"], "specification": item.get("specification", ""),
                              "quantity": item["quantity"], "unitPrice": item["unitPrice"]}
                             for item in draft["items"]],
                   "isPrepaid": draft["isPrepaid"], "shippingFee": draft["shippingFee"], "taxAmount": draft["taxAmount"]}
        require(len(pricing["items"]) <= 50 and all(i["quantity"] <= 1000000 for i in pricing["items"]),
                "견적은 최대 50품목, 품목별 수량은 1,000,000주까지 입력해주세요.")
        require(sum(i["quantity"] * i["unitPrice"] for i in pricing["items"]) +
                (draft["shippingFee"] if draft["isPrepaid"] else 0) + draft["taxAmount"] <= 2147483647,
                "세액을 포함한 견적 총액이 저장 범위를 초과합니다.")
        require(len(canonical(pricing).encode("utf-8")) <= 60000, "견적 품목이나 규격을 줄여주세요.")
        self.verify_server()
        if self._versioned(draft):
            # The shared version may already exist from the send step; same content only links.
            return self._revise_quote(draft, "견적확정")
        return self._write_quote_state(draft, "견적확정", "save_quote_pricing",
                                       {"requestId": source, "quotePricing": pricing})

    def mark_quote_sent(self, draft):
        validate_draft(draft)
        self._require_no_pending_delivery(draft["id"])
        local = self._confirmed_source(draft)
        source = draft.get("sourceRequestId", "")
        if not source:
            updated = {**copy.deepcopy(draft), "manualStatus": "견적발송완료"}
            self._store_local_quote(updated, "견적발송완료")
            return self.view()
        require(local["quoteStatus"] in ("견적확정", "견적발송완료"))
        return self._write_quote_state(draft, "견적발송완료", "update_request_status",
                                       {"requestId": source, "status": "견적발송완료"})

    def quote_delivery_state(self, identifier):
        require(valid_id(identifier), "견적 식별자를 확인해주세요.")
        states = self.vault.preference("quote_delivery", {})
        value = states.get(identifier, {}) if isinstance(states, dict) else {}
        sms_message_id = str(value.get("smsMessageId", "") or "")
        sms_state = str(value.get("smsState", "") or "")
        if not sms_state and sms_message_id:
            # Older builds marked 2000 (accepted) as sent. Treat those records as
            # needing a final result check instead of assuming delivery success.
            sms_state = "pending"
        return {**copy.deepcopy(value), "smsSentAt": int(value.get("smsSentAt", 0) or 0),
                "emailSentAt": int(value.get("emailSentAt", 0) or 0),
                "smsTo": str(value.get("smsTo", "") or ""),
                "senderPhone": str(value.get("senderPhone", "") or ""),
                "smsMessageId": sms_message_id,
                "smsState": sms_state,
                "smsStatusCode": str(value.get("smsStatusCode", "") or ""),
                "smsStatusMessage": str(value.get("smsStatusMessage", "") or ""),
                "smsUpdatedAt": int(value.get("smsUpdatedAt", 0) or 0),
                "emailTo": str(value.get("emailTo", "") or ""),
                "senderEmail": str(value.get("senderEmail", "") or ""),
                "smsQuoteFingerprint": str(value.get("smsQuoteFingerprint", "") or ""),
                "emailQuoteFingerprint": str(value.get("emailQuoteFingerprint", "") or "")}

    def _save_quote_delivery_state(self, identifier, state):
        require(valid_id(identifier), "견적 식별자를 확인해주세요.")
        states = self.vault.preference("quote_delivery", {})
        states = copy.deepcopy(states) if isinstance(states, dict) else {}
        states[identifier] = copy.deepcopy(state)
        if len(states) > 1000:
            states = {**dict([(key, value) for key, value in states.items() if not value.get("pendingDelivery")][-1000:]),
                      **{key: value for key, value in states.items() if value.get("pendingDelivery")}}
        self.vault.save_preference("quote_delivery", states)
        return self.quote_delivery_state(identifier)

    def _mark_quote_channel_sent(self, identifier, channel, **extra):
        require(valid_id(identifier) and channel in ("sms", "email"))
        state = self.quote_delivery_state(identifier)
        state[channel + "SentAt"] = now_ms()
        state.update(extra)
        return self._save_quote_delivery_state(identifier, state)

    def sms_profile(self):
        require(self.credentials.get("paired") is True, "PC를 먼저 연결해주세요.")
        info = self._require_delivery_server()
        require(info.get("quoteSms") is True,
                "현재 PC가 연결된 Apps Script 웹앱은 문자 기능 이전 버전입니다. 기존 /exec 배포를 최신 코드로 새 버전 배포해주세요.")
        result = self.api.call("sms_profile")
        return {"provider": str(result.get("provider") or "SOLAPI"),
                "configured": result.get("configured") is True,
                "senderPhone": str(result.get("senderPhone") or "")}

    def _prepare_quote_delivery(self, draft):
        """Allow delivery from a current request without advancing its quote state."""
        source = draft.get("sourceRequestId", "")
        if not source:
            return None
        self.verify_server()
        local = next((q for q in self._local_quotes() if q["id"] == draft["id"]), None)
        if local:
            self._confirmed_source(draft)
        else:
            request = next((r for r in self.inbox_requests if r["requestId"] == source), None)
            require(request is not None and request.get("status", "신규") == "신규",
                    "가져오기로 서버의 견적요청을 다시 확인해주세요.")
        if self._versioned(draft):
            # Shared quotes: the server copy must equal what is sent. This also moves a new
            # request to 견적확정, so another device cannot quote it with a different price.
            return self._delivery_version(draft)
        if not local:
            # Keep the sent input/identifier recoverable on reopen, even if sending fails.
            # Confirmed Excel and server status are changed only by confirm_quote().
            self.save_draft(draft)
        return None

    def payment_delivery_state(self, identifier):
        require(valid_id(identifier), "견적 식별자를 확인해주세요.")
        states = self.vault.preference("payment_delivery", {})
        return copy.deepcopy(states.get(identifier, {})) if isinstance(states, dict) else {}

    def _save_payment_delivery_state(self, identifier, state):
        require(valid_id(identifier), "견적 식별자를 확인해주세요.")
        states = self.vault.preference("payment_delivery", {})
        states = copy.deepcopy(states) if isinstance(states, dict) else {}
        states[identifier] = copy.deepcopy(state)
        kept = {**dict([(key, value) for key, value in states.items() if not value.get("pendingDelivery")][-1000:]),
                **{key: value for key, value in states.items() if value.get("pendingDelivery")}}
        self.vault.save_preference("payment_delivery", kept)
        return self.payment_delivery_state(identifier)

    def send_payment_sms(self, draft, text, *, recipient_phone=None):
        self._require_delivery_server()
        normalize_sms_recipient(draft.get("customerPhone", "") if recipient_phone is None else recipient_phone)
        # Reserve before sending the notice; unsupported servers must not fail only
        # after the customer was already told their payment was received.
        number = self._payment_number(draft)
        # Shared web quote: never tell the customer about a payment another device already registered.
        self._payment_ready(draft, number)
        return self.send_quote_sms(draft, text, payment=True, recipient_phone=recipient_phone)

    def refresh_payment_sms_status(self, identifier):
        return self.refresh_quote_sms_status(identifier, payment=True)

    def send_quote_sms(self, draft, text, *, payment=False, recipient_phone=None):
        validate_draft(draft)
        require(isinstance(text, str) and 1 <= len(text.strip()) <= 1000, "문자 내용을 1~1,000자로 입력해주세요.")
        recipient_digits = normalize_sms_recipient(
            draft.get("customerPhone", "") if recipient_phone is None else recipient_phone)
        recipient = recipient_digits
        source = draft.get("sourceRequestId", "")
        version = None
        if payment:
            self._confirmed_source(draft)
            # A payment notice is not a quote delivery; shared quotes keep it out of the quote version.
            if self.quote_versions:
                source = ""
        else:
            version = self._prepare_quote_delivery(draft)
        fields = dict(requestId=source, recipientPhone=recipient, text=text.strip())
        if version:
            require(recipient == draft["customerPhone"],
                    "공유 견적은 견적의 고객 전화번호로만 보낼 수 있습니다. 번호가 다르면 견적의 전화번호를 먼저 수정해주세요.")
            fields.update(expectedRevision=version["expectedRevision"], quoteFingerprint=version["quoteFingerprint"])
        result, delivery = self._dispatch_delivery(draft["id"], "sms", recipient, fields,
                                                   quote_delivery_fingerprint(draft), payment=payment,
                                                   reservation=version)
        return {**result, "delivery": delivery}

    def refresh_quote_sms_status(self, identifier, *, payment=False):
        state = self.payment_delivery_state(identifier) if payment else self.quote_delivery_state(identifier)
        message_id = state.get("smsMessageId", "")
        require(message_id, "확인할 문자 발송 기록이 없습니다.")
        linked = {"requestId": state.get("smsRequestId", ""), "deliveryId": state.get("smsDeliveryId", "")}
        if linked["requestId"] and linked["deliveryId"] and not payment:
            try:
                result = self.api.call("quote_sms_status", messageId=message_id, **linked)
            except ConflictError:
                # A newer delivery replaced this one on the shared quote; read the carrier result only.
                result = self.api.call("quote_sms_status", messageId=message_id)
        else:
            result = self.api.call("quote_sms_status", messageId=message_id)
        require(result.get("checked") is True and result.get("messageId") == message_id,
                "문자 발송 결과를 확인하지 못했습니다.")
        sms_state = str(result.get("state") or "pending")
        status_code = str(result.get("statusCode") or "")
        status_message = str(result.get("statusMessage") or "문자 발송 결과를 확인하고 있습니다.")
        state.update({"smsState": sms_state, "smsStatusCode": status_code,
                      "smsStatusMessage": status_message, "smsUpdatedAt": now_ms()})
        if sms_state == "success":
            if not state.get("smsSentAt"):
                state["smsSentAt"] = now_ms()
        elif sms_state == "failed":
            state["smsSentAt"] = 0
        return (self._save_payment_delivery_state if payment else self._save_quote_delivery_state)(identifier, state)

    def email_profile(self):
        require(self.credentials.get("paired") is True, "PC를 먼저 연결해주세요.")
        info = self._require_delivery_server()
        require(info.get("quoteEmail") is True,
                "현재 PC가 연결된 Apps Script 웹앱은 메일 기능 이전 버전입니다. 기존 /exec 배포를 최신 코드로 새 버전 배포해주세요.")
        # Newer servers no longer publish the sender in the public info; email_profile still reports it.
        require(info.get("quoteEmailSender") in (None, "ssanai91@gmail.com"),
                "Apps Script 메일 발신 계정을 ssanai91@gmail.com으로 배포해주세요.")
        result = self.api.call("email_profile")
        email = result.get("senderEmail", "")
        require(isinstance(email, str) and "@" in email and "." in email, "메일 발신 계정을 확인하지 못했습니다.")
        return {"senderName": result.get("senderName") or "나무팜농원",
                "senderEmail": email,
                "remainingDailyQuota": int(result.get("remainingDailyQuota", 0) or 0)}

    def send_quote_email(self, draft, subject, body_text, body_html, attachment_path=None):
        validate_draft(draft)
        recipient = draft.get("customerEmail", "").strip()
        require(recipient, "고객 이메일이 입력되지 않았습니다.")
        require(isinstance(subject, str) and 1 <= len(subject.strip()) <= 160, "메일 제목을 확인해주세요.")
        require(isinstance(body_text, str) and 1 <= len(body_text.strip()) <= 12000, "메일 내용을 확인해주세요.")
        require(isinstance(body_html, str) and 1 <= len(body_html.strip()) <= 24000, "메일 내용을 확인해주세요.")

        attachment_name = ""
        attachment_base64 = ""
        if attachment_path:
            path = Path(attachment_path)
            require(path.is_file() and path.suffix.lower() == ".pdf", "첨부할 공식견적서 PDF를 찾지 못했습니다.")
            size = path.stat().st_size
            require(0 < size <= 2 * 1024 * 1024, "공식견적서 PDF 첨부 용량은 2MB 이하여야 합니다.")
            attachment_name = path.name
            attachment_base64 = base64.b64encode(path.read_bytes()).decode("ascii")

        source = draft.get("sourceRequestId", "")
        version = self._prepare_quote_delivery(draft)
        fields = dict(requestId=source, recipientEmail=recipient,
                      senderName=draft.get("issuer", {}).get("businessName") or "나무팜농원",
                      quoteNumber=draft.get("requestReceiptNumber") or ("PCQ_" + draft["id"][:8]),
                      subject=subject.strip(), bodyText=body_text.strip(), bodyHtml=body_html.strip(),
                      attachmentName=attachment_name, attachmentBase64=attachment_base64)
        if version:
            fields.update(expectedRevision=version["expectedRevision"], quoteFingerprint=version["quoteFingerprint"])
        result, delivery = self._dispatch_delivery(draft["id"], "email", recipient, fields,
                                                   quote_delivery_fingerprint(draft), reservation=version)
        return {**result, "delivery": delivery}

    def send_sales_report_email(self, recipient, attachment_name, attachment_data, subject, body_text):
        recipient = recipient.strip()
        require(len(recipient) <= 254 and re.fullmatch(r"[^\s@,;<>]+@[^\s@,;<>]+\.[^\s@,;<>]+", recipient),
                "판매자 이메일 주소를 확인해주세요.")
        require(isinstance(attachment_name, str) and len(attachment_name) <= 180 and
                re.fullmatch(r'[^\\/:*?"<>|\r\n]+\.xlsx', attachment_name, re.IGNORECASE), "첨부할 매출 엑셀 파일명을 확인해주세요.")
        require(isinstance(attachment_data, bytes) and 0 < len(attachment_data) <= 2 * 1024 * 1024
                and attachment_data.startswith(b"PK\x03\x04"), "메일에 첨부할 매출 엑셀은 2MB 이하여야 합니다.")
        require(isinstance(subject, str) and 1 <= len(subject.strip()) <= 160, "메일 제목을 확인해주세요.")
        require(isinstance(body_text, str) and 1 <= len(body_text.strip()) <= 12000, "메일 내용을 확인해주세요.")
        info = self._require_delivery_server()
        require(info.get("salesReportEmail") is True,
                "엑셀은 저장했습니다. Apps Script를 최신 코드로 새 버전 배포해주세요.")
        fields = dict(recipientEmail=recipient, subject=subject.strip(), bodyText=body_text.strip(),
                      attachmentName=attachment_name, attachmentBase64=base64.b64encode(attachment_data).decode("ascii"))
        result, _ = self._dispatch_delivery("report", "report_email", recipient, fields, "")
        return result

    def _require_delivery_server(self):
        info = self.verify_server()
        require(info.get("quoteDeliveryIdempotency") == 1,
                "Apps Script를 최신 코드로 새 버전 배포해주세요.")
        return info

    def _delivery_state(self, identifier, channel, payment=False):
        if channel == "report_email":
            return self.vault.preference("sales_report_delivery", {})
        return (self.payment_delivery_state if payment else self.quote_delivery_state)(identifier)

    def _save_delivery_state(self, identifier, channel, state, payment=False):
        if channel == "report_email":
            self.vault.save_preference("sales_report_delivery", state)
            return copy.deepcopy(state)
        return (self._save_payment_delivery_state if payment else self._save_quote_delivery_state)(identifier, state)

    def _require_no_pending_delivery(self, identifier):
        require(not self.quote_delivery_state(identifier).get("pendingDelivery") and
                not self.payment_delivery_state(identifier).get("pendingDelivery"),
                "이전 발송 결과를 먼저 확인해주세요.")

    @serialized
    def _dispatch_delivery(self, identifier, channel, recipient, fields, fingerprint, *, payment=False, reservation=None):
        self._require_delivery_server()
        state = self._delivery_state(identifier, channel, payment)
        content_hash = hashlib.sha256(canonical(fields).encode("utf-8")).hexdigest()
        pending = state.get("pendingDelivery")
        if pending:
            require(pending.get("mode") != "lan", "휴대폰 발송 결과를 먼저 확인해주세요.")
            require((pending.get("channel"), pending.get("recipient"), pending.get("contentHash")) ==
                    (channel, recipient, content_hash), "이전 발송 결과를 먼저 확인해주세요.")
            require(pending.get("startedAt", 0) > now_ms() - 30 * 86400000,
                    "서버 발송 기록 보관기한이 지났습니다. 발송내역을 직접 확인한 뒤 결과 불명을 해제해주세요.")
        else:
            pending = {"id": str(uuid.uuid4()), "channel": channel, "recipient": recipient,
                       "contentHash": content_hash, "quoteFingerprint": fingerprint, "startedAt": now_ms()}
            if reservation:
                pending["reservation"] = dict(reservation)
            state["pendingDelivery"] = pending
            self._save_delivery_state(identifier, channel, state, payment)  # Commit BEFORE network.
        if reservation:
            # One delivery per shared quote at a time; the same delivery ID makes a retry idempotent.
            try:
                self._reserve_delivery(pending.get("reservation") or reservation, pending["id"], channel)
            except NetworkError:
                raise UserError("발송 예약 결과를 확인하지 못했습니다. 아직 보내지 않았습니다. "
                                "같은 내용으로 다시 보내거나 ‘결과 확인’을 눌러주세요.") from None
            except UserError:
                state.pop("pendingDelivery", None)
                self._save_delivery_state(identifier, channel, state, payment)
                raise
        try:
            result = self.api.call({"sms": "send_quote_sms", "email": "send_quote_email",
                                    "report_email": "send_sales_report_email"}[channel],
                                   **fields, deliveryId=pending["id"])
        except UserError as error:
            if getattr(error, "code", None) in {"INVALID", "NOT_READY", "CONFLICT", "UNAUTHORIZED", "BUSY", "UPGRADE_REQUIRED", "INVALID_ACTION"}:
                # Rejected before the server's send journal: release this PC's reservation.
                try:
                    self._cancel_unsent_reservation(pending)
                except UserError:
                    pass
                state.pop("pendingDelivery", None)
                self._save_delivery_state(identifier, channel, state, payment)
                raise
            raise UncertainDeliveryError("결과를 확인하지 못했습니다. 이미 발송됐을 수 있으니 '결과 확인'을 눌러주세요. "
                                         "같은 내용은 다시 보내도 중복 발송되지 않습니다.", code=getattr(error, "code", None)) from error
        if result.get("state") == "rejected":
            self._resolve_delivery(identifier, channel, state, "rejected", result, payment=payment)
            raise UserError(result.get("statusMessage") or "서버가 발송을 거절했습니다. 설정과 수신 정보를 확인해주세요.")
        expected = result.get("recipientPhone" if channel == "sms" else "recipientEmail")
        accepted = (result.get("sent") is True and expected == recipient and
                    (channel != "sms" or bool(result.get("messageId"))) and
                    (channel == "sms" or result.get("attachmentName", "") == fields.get("attachmentName", "")))
        if not accepted:
            raise UncertainDeliveryError("결과 불명 · 결과 확인 필요. 이미 발송됐을 수 있으니 '결과 확인'을 눌러주세요.")
        delivery = self._resolve_delivery(identifier, channel, state, "sent", result, payment=payment)
        return result, delivery

    def _resolve_delivery(self, identifier, channel, state, outcome, result=None, *, payment=False):
        result = result or {}
        pending = state.pop("pendingDelivery")
        if outcome == "sent":
            if channel == "sms":
                state.update(smsSentAt=0, smsTo=pending["recipient"], senderPhone=result.get("senderPhone", ""),
                             smsMessageId=result["messageId"], smsState="pending", smsQuoteFingerprint=pending["quoteFingerprint"],
                             smsStatusCode=str(result.get("statusCode", "2000")), smsStatusMessage="문자 발송을 접수했습니다.", smsUpdatedAt=now_ms(),
                             # The shared quote records final carrier success only for this exact delivery.
                             smsDeliveryId=pending["id"], smsRequestId=(pending.get("reservation") or {}).get("requestId", ""))
            else:
                state.update(emailSentAt=now_ms(), emailTo=pending["recipient"], senderEmail=result.get("senderEmail", "ssanai91@gmail.com"),
                             emailQuoteFingerprint=pending["quoteFingerprint"])
        elif channel == "sms":
            state.update(smsState="failed", smsSentAt=0, smsStatusCode=str(result.get("statusCode") or ""),
                         smsStatusMessage=result.get("statusMessage") or "발송이 거절되었거나 서버가 받지 못했습니다.")
        state["deliveryResolution"] = outcome
        return self._save_delivery_state(identifier, channel, state, payment)

    def check_quote_delivery(self, identifier, channel, *, payment=False):
        state = self._delivery_state(identifier, channel, payment)
        pending = state.get("pendingDelivery")
        if pending and pending.get("mode") == "lan":
            return self.check_lan_delivery(identifier, channel, payment=payment)
        self._require_delivery_server()
        require(pending and pending.get("channel") == channel, "확인할 발송 번호가 없습니다.")
        result = self.api.call("quote_delivery_status", deliveryId=pending["id"])
        if result.get("found") is False:
            # No send journal: nothing was sent. Release a shared-quote reservation; never resend here.
            self._cancel_unsent_reservation(pending)
            return self._resolve_delivery(identifier, channel, state, "not_found", payment=payment)
        require(result.get("found") is True and result.get("channel") == channel, "발송 결과를 확인하지 못했습니다.")
        outcome = result.get("state")
        if outcome in ("sent", "rejected"):
            if outcome == "sent" and channel == "sms":
                require(bool(result.get("messageId")), "서버가 문자 접수 번호를 확인하지 못했습니다. 결과 불명을 유지합니다.")
            state = self._resolve_delivery(identifier, channel, state, outcome, result, payment=payment)
            if outcome == "sent" and channel == "sms":
                # Acceptance and carrier success remain separate. Persist the message ID first.
                return self.refresh_quote_sms_status(identifier, payment=payment)
            return state
        require(outcome == "sending", "발송 결과를 확인하지 못했습니다.")
        return {**state, "deliveryResolution": "unknown"}

    def dismiss_uncertain_delivery(self, identifier, channel, *, payment=False):
        state = self._delivery_state(identifier, channel, payment)
        pending = state.get("pendingDelivery")
        require(pending and pending.get("channel") == channel, "해제할 발송 번호가 없습니다.")
        require(pending.get("mode") != "lan", "휴대폰에서 발송 여부를 확인하고 결과 확인을 눌러주세요.")
        scope = "sales_report_delivery" if channel == "report_email" else "payment_delivery" if payment else "quote_delivery"
        item = next((r for r in self.pending_items() if r["kind"] == "delivery" and r["scope"] == scope
                     and r["identifier"] == identifier), None)
        require(item is not None, "대기 내역을 다시 확인해주세요.")
        self.release_pending_item(item)
        return self._delivery_state(identifier, channel, payment)

    def request_notification_state(self):
        state = self.vault.preference("request_notifications")
        if not isinstance(state, dict):
            return None
        seen = state.get("seenSequence", 0)
        notified = state.get("notifiedSequence", 0)
        if not isinstance(seen, int) or seen < 0 or not isinstance(notified, int) or notified < 0:
            return None
        return {"seenSequence": seen, "notifiedSequence": notified}

    def save_request_notification_state(self, seen_sequence, notified_sequence):
        require(isinstance(seen_sequence, int) and seen_sequence >= 0)
        require(isinstance(notified_sequence, int) and notified_sequence >= 0)
        state = {
            "seenSequence": seen_sequence,
            "notifiedSequence": max(seen_sequence, notified_sequence),
        }
        self.vault.save_preference("request_notifications", state)
        return state

    def shipping_export_preferences(self):
        return self.vault.preference("shipping_export", {"sender": {}, "history": {}})

    def remember_shipping_export(self, sender, parcels):
        """Called only after the XLS file is committed. Does not change sale state."""
        from .shipping_excel import sender_settings
        preferences = self.shipping_export_preferences()
        clock = now_ms()
        history = {k: v for k, v in preferences.get("history", {}).items()
                   if v > clock - 30 * 86400000}
        history.update({number: clock for number in parcels})
        history = dict(sorted(history.items(), key=lambda p: p[1], reverse=True)[:2000])
        self.vault.save_preference("shipping_export", {"sender": sender_settings(sender), "history": history})

    @serialized
    def delete_draft(self, identifier):
        require(valid_id(identifier))
        pending = self.vault.preference("quote_write_pending") or {}
        if (pending.get("draft") or {}).get("id") == identifier:
            self._park_quote_write("로컬 견적 삭제 · 미확인 저장 기록 별도 보관")
        # Local history only: never call close_request or alter the quote ledger.
        quotes = self._local_quotes()
        working = self.vault.preference("drafts", [])
        require(any(d["id"] == identifier for d in quotes) or
                any(d["id"] == identifier and d.get("workingCopy") for d in working),
                "삭제할 견적을 다시 선택해주세요.")
        removed = next((d for d in quotes if d["id"] == identifier), None)
        dismissed = list(self.vault.preference("dismissed_server_quotes", []) or [])
        if removed and removed.get("sourceRequestId"):
            # A shared confirmed copy must not reappear from the server after this local delete.
            dismissed.append(removed["sourceRequestId"])
        self.vault.backup("quote_local_delete")
        self.vault.save_quote_deletion(
            [d for d in quotes if d["id"] != identifier],
            [d for d in working if d["id"] != identifier], dismissed)
        # The DB deletion is authoritative even when the workbook is open in Excel.
        return self.local_copy_view(copies=("quotes",))

    def confirm_draft(self, draft):
        validate_draft(draft)
        self._require_no_pending_delivery(draft["id"])
        # Retain the original draft link while assigning a reserved SOLD number.
        snapshot = self.view()
        require(self._sale_for_draft(draft) is None,
                "이미 판매 · 고객 관리로 이동한 견적입니다.")
        source = draft["sourceRequestId"]
        local = self._confirmed_source(draft)
        require(local["quoteStatus"] == "견적발송완료",
                "먼저 고객에게 견적을 발송하고 견적발송완료로 처리해주세요.")
        if source:
            require(not any(r["private"]["order"].get("sourceRequestId") == source for r in snapshot["sales"]),
                    "이미 판매 · 고객 관리로 이동한 문의입니다.")

        self.save_draft(draft)
        number = self._payment_number(draft)
        # Shared web quote: claim it online first; a claim by another device stops here.
        shared, paid_at = self._claim_quote_payment(draft, number)
        order = order_from_draft(draft, number, paid_at=paid_at)
        private = {"order": order, "quoteDocumentJson": canonical(quote_document(draft))}
        meta, event_id = metadata(order), str(uuid.uuid4())
        payload = {"eventId": event_id, "metadata": meta, "personalData": private,
                   "fingerprint": customer_digest(meta, private), "protocolVersion": 5, "sourceRequestId": source,
                   **shared}
        require(len(canonical(payload).encode("utf-8")) <= 63000, "견적 품목이나 메모를 줄여주세요.")
        return self._save_paid_sale(draft, payload)

    def prepare_received_payment(self, draft):
        validate_draft(draft)
        # Local validation only; SMS delivery is the separate network-dependent step.
        view = self.view()
        number = self._sold_state()["assignments"].get(draft["id"], "PC_" + draft["id"])
        require(number not in self.vault.snapshot_marker().get("deletedSales", []),
                "이미 판매자료에서 삭제한 주문입니다. 같은 견적으로 다시 등록할 수 없습니다.")
        require(number not in self.vault.preference("hidden_sales", []), "이 PC에서 삭제한 주문입니다.")
        existing = self._sale_for_draft(draft)
        if existing:
            return {"alreadyRegistered": True, "view": view}
        local = self._confirmed_source(draft)
        require(canonical(local["items"]) == canonical(draft["items"]),
                "확정 품목이 변경되었습니다. 묘목정보 수정에서 먼저 저장해주세요.")
        for field in ("customerName", "customerPhone", "customerEmail", "requestReceiptNumber", "note", "taxAmount",
                      "isPrepaid", "shippingFee"):
            require(local.get(field) == draft.get(field), "확정 견적이 변경되었습니다. 창을 다시 열어주세요.")
        return {"alreadyRegistered": False, "view": view}

    def confirm_received_payment(self, draft, *, sms_required):
        self._require_no_pending_delivery(draft["id"])
        prepared = self.prepare_received_payment(draft)
        if prepared["alreadyRegistered"]:
            return prepared["view"]
        if sms_required:
            state = self.payment_delivery_state(draft["id"])
            require(state.get("smsState") == "success" and
                    state.get("smsQuoteFingerprint") == quote_delivery_fingerprint(draft),
                    "현재 주문·입금 금액의 문자 전송 성공을 확인한 뒤 판매 등록할 수 있습니다.")
        number = self._payment_number(draft)
        # Online only for shared web quotes: the server claim prevents a second device's order.
        shared, paid_at = self._claim_quote_payment(draft, number)
        order = order_from_draft(draft, number, paid_at=paid_at)
        private = {"order": order, "quoteDocumentJson": canonical(quote_document(draft))}
        meta, event_id = metadata(order), str(uuid.uuid4())
        payload = {"eventId": event_id, "metadata": meta, "personalData": private,
                   "fingerprint": customer_digest(meta, private), "protocolVersion": 5,
                   "sourceRequestId": draft.get("sourceRequestId", ""), **shared}
        require(len(canonical(payload).encode("utf-8")) <= 63000, "주문 품목이나 메모를 줄여주세요.")
        return self._save_paid_sale(draft, payload)

    def register_tracking(self, number, expected_revision, tracking):
        value = normalize_tracking(tracking)
        view = self.view()
        row = next((r for r in view["sales"] if r["metadata"]["orderNumber"] == number), None)
        require(row is not None and row["metadata"]["revision"] == expected_revision, "판매 기록을 다시 조회해주세요.")
        require(all(r["metadata"]["orderNumber"] == number or tracking_number(r["private"]["order"]) != value for r in view["sales"]), "다른 주문에 등록된 송장번호입니다.")
        order = row["private"]["order"]
        # Issuing a waybill after XLS export must not undo an unchanged address check.
        return self.save_sale(number, expected_revision, tracking_fields(order, value),
                              prepare_shipping=shipping_prepared(order))

    def import_tracking(self, assignments):
        view = self.view()
        # Revalidate the entire preview against the current local records before writing.
        seen = set()
        for number, value in assignments.items():
            value = normalize_tracking(value)
            require(value not in seen, "중복 송장번호를 확인해주세요.")
            seen.add(value)
            row = next((r for r in view["sales"] if r["metadata"]["orderNumber"] == number), None)
            require(row is not None, "주문이 변경되었습니다. 파일을 다시 확인해주세요.")
            tracking_fields(row["private"]["order"], value)
            old = tracking_number(row["private"]["order"])
            require(not old or old == value, "기존 송장과 다릅니다. 개별 주문에서 확인해주세요.")
            require(all(r["metadata"]["orderNumber"] == number or tracking_number(r["private"]["order"]) != value for r in view["sales"]), "다른 주문에 등록된 송장번호입니다.")
        done = 0
        for number, value in assignments.items():
            row = next(r for r in view["sales"] if r["metadata"]["orderNumber"] == number)
            if tracking_number(row["private"]["order"]) == value:
                done += 1
                continue
            try:
                view = self.register_tracking(number, row["metadata"]["revision"], value)
            except ConflictError:
                raise
            except UserError as error:
                raise UserError(f"{done}건 저장 확인 후 중단했습니다. 전송 대기를 동기화한 뒤 같은 파일로 재시도하세요. {error}") from None
            done += 1
        return view

    def restore_legacy(self, raw, password):
        seller = SellerKey.from_backup(raw, password)
        info = self.verify_server()
        require((info.get("sellerKey") or {}).get("keyId") == seller.key_id, "서버의 이전 자료와 다른 백업입니다.")
        credentials = self.vault.credentials()
        credentials.update(seller.material())
        self.vault.save_credentials(credentials)
        self.credentials, self.seller = credentials, seller
        return self.view()

    def open_legacy(self, envelope, kind, reference):
        require(self.seller is not None and envelope.get("keyId") == self.seller.key_id,
                "이전 버전 자료가 있습니다. 연결 · 설정의 ‘이전 자료 복원’에서 기존 백업을 선택해주세요.")
        return self.seller.open(envelope, kind, reference)

    def decode_request(self, row):
        if "encryptedRequest" in row:
            require("customerName" not in row, "고객 요청 형식이 중복되어 확인이 필요합니다.")
            plain = self.open_legacy(row["encryptedRequest"], "quote", row["requestId"])
        else:
            plain = row
        return validate_request(row, plain)

    def decode_sale(self, row):
        meta = validate_metadata(row["metadata"])
        require(valid_id(row["eventId"]))
        require(("personalData" in row) != ("encryptedPersonal" in row))
        if "personalData" in row:
            private = row["personalData"]
            require(customer_digest(meta, private) == row["fingerprint"])
        else:
            require(digest(meta, row["encryptedPersonal"]) == row["fingerprint"])
            private = self.open_legacy(row["encryptedPersonal"], "order", row["eventId"])
        require(isinstance(private, dict) and isinstance(private.get("order"), dict))
        require(canonical(metadata(private["order"])) == canonical(meta), "판매 기록과 고객정보가 일치하지 않습니다.")
        document = private.get("quoteDocumentJson")
        if document:
            require(isinstance(document, str))
            doc = json.loads(document)
            require(isinstance(doc, dict))
            require(doc.get("sourceQuoteNumber") == private["order"].get("sourceQuoteNumber")
                    and doc.get("customerPhone") == private["order"].get("customerPhone")
                    and doc.get("supplyAmount") == meta["totalPrice"] and doc.get("taxAmount") == meta["taxAmount"],
                    "발행 견적서와 판매 기록이 일치하지 않습니다.")
        return private

    def _pages(self, action, field, inbox_only=False, *, start=0, snapshot=None):
        """Full snapshot from 0, or an incremental page set after ``start`` (snapshot=False)."""
        if field == "requests" and self.quote_sync_v2:
            return self._quote_pages_v2(start=start, snapshot=snapshot is not False)
        rows, cursor, references, deleted = [], start, set(), set()
        snapshot_id, total, watermark, received = None, None, None, 0
        snapshot = (field == "requests" and self.request_snapshot) if snapshot is None else snapshot
        for _ in range(100):
            label = "견적요청·확정견적" if field == "requests" else "판매자료"
            self.report_progress(f"{label} 가져오는 중… · {_ + 1}번째")
            extra = ({"snapshot":True, **({"snapshotId":snapshot_id} if snapshot_id else {})} if snapshot else
                     {"snapshot": False} if field == "requests" else {})
            response = self.api.call(action, afterSequence=cursor, **extra)
            page = response.get(field)
            require(isinstance(page, list) and len(page) <= 100 and type(response.get("hasMore")) is bool
                    and (page or response["hasMore"] is False))
            if snapshot:
                token = response.get("snapshotId")
                require(isinstance(token, str) and len(token) == 64 and all(c in "0123456789abcdef" for c in token))
                integer(response.get("total"), 0)
                integer(response.get("watermark"), 0)
                if snapshot_id is None:
                    snapshot_id, total, watermark = token, response["total"], response["watermark"]
                require((token, response["total"], response["watermark"]) == (snapshot_id,total,watermark),
                        "동기화 도중 시트가 변경되었습니다. 다시 동기화해주세요.")
                received += len(page)
                require(received <= total)
            for row in page:
                require(isinstance(row, dict))
                integer(row.get("sequence"), 1)
                require(row["sequence"] > cursor)
                cursor = row["sequence"]
                require(type(row.get("expired", False)) is bool)
                if field == "requests":
                    require(valid_id(row.get("requestId")))
                    reference = row["requestId"]
                    try:
                        created = datetime.fromisoformat(row["createdAt"].replace("Z", "+00:00"))
                        require(created.tzinfo is not None and created.utcoffset().total_seconds() == 0)
                        require(0 < created.timestamp() * 1000 <= now_ms() + 300000)
                        integer(row.get("expiresAt"), 1)
                        require(abs(row["expiresAt"] - (int(created.timestamp() * 1000) + 30 * 86400000)) <= 1)
                    except (ValueError, KeyError, AttributeError):
                        raise UserError("접수 날짜를 확인할 수 없습니다.") from None
                    require(reference not in references)
                    references.add(reference)
                    if inbox_only and row.get("status", "신규") != "신규":
                        continue
                    if row.get("expired") or row["expiresAt"] <= now_ms():
                        deleted.add(reference)
                        continue
                    self.decode_request(row)
                else:
                    if row.get("expired"):
                        if row.get("deleted") is True:
                            number = row.get("orderNumber", "")
                            require(isinstance(number, str) and re.fullmatch(r"[A-Za-z0-9_-]{1,120}", number),
                                    "주문 삭제 기록을 확인할 수 없습니다.")
                            integer(row.get("revision"), 1)
                            deleted.add(number)
                        continue
                    self.decode_sale(row)
                    reference = row["metadata"]["orderNumber"]
                    require(reference not in references)
                    references.add(reference)
                rows.append(copy.deepcopy(row))
            if not response["hasMore"]:
                if snapshot:
                    require(received == total and cursor <= watermark, "시트 자료를 전부 받지 못해 기존 기록을 유지합니다.")
                    cursor = watermark
                return rows, cursor, deleted
        raise UserError("서버 기록이 너무 많아 나누어 조회해야 합니다. 기존 기록을 유지합니다.")

    def fetch_snapshot(self):
        self.verify_server()
        return self._fetch_verified_snapshot()

    def _fetch_verified_snapshot(self):
        requests, request_cursor, deleted = self._pages("list_requests", "requests")
        sales, sale_cursor, deleted_sales = self._fetch_verified_sales()
        marker = {"requests": request_cursor, "sales": sale_cursor,
                  "deletedRequests": sorted(deleted), "deletedSales": sorted(deleted_sales), "quoteReadMode": self.quote_read_mode}
        return requests, sales, marker

    def _fetch_verified_sales(self):
        sales, sale_cursor, deleted_sales = self._pages("list_sales", "sales")
        old = self.vault.snapshot_marker()
        require(sale_cursor >= old["sales"], "서버 판매 순번이 이전보다 작아 기존 기록을 유지합니다.")
        sale_ids = {r["metadata"]["orderNumber"] for r in sales}
        require(set(old.get("deletedSales", [])) <= deleted_sales and not sale_ids.intersection(deleted_sales),
                "서버 주문 삭제 이력이 이전 상태여서 기존 자료를 유지합니다.")
        require(all(r["metadata"]["orderNumber"] in sale_ids or r["metadata"]["orderNumber"] in deleted_sales or sale_expired(r["metadata"], now_ms())
                    for r in self.vault.rows("sales")), "서버 판매 목록 일부가 누락되어 기존 기록을 유지합니다.")
        return sales, sale_cursor, deleted_sales

    def flush(self, actions=None, identifiers=None):
        for operation in self.vault.pending():
            if identifiers is not None and operation["id"] not in identifiers:
                continue
            if actions is not None and operation["action"] not in actions:
                continue
            payload = operation["payload"]
            response = self.api.call(operation["action"], **payload)
            if operation["action"] == "save_sale":
                require(response.get("saved") is True and response.get("orderNumber") == payload["metadata"]["orderNumber"]
                        and response.get("revision") == payload["metadata"]["revision"]
                        and response.get("fingerprint") == payload["fingerprint"],
                        "판매 저장 응답이 일치하지 않습니다. 전송 대기를 유지합니다.")
            elif operation["action"] == "delete_sale":
                require(response.get("deleted") is True and response.get("orderNumber") == payload["orderNumber"]
                        and response.get("revision") == payload["revision"],
                        "주문 삭제 성공을 확인하지 못해 로컬 자료와 전송 대기를 유지합니다.")
                integer(response.get("sequence"), 1)
            else:
                require(response.get("closed") is True and response.get("requestId") == payload["requestId"],
                        "문의 삭제 응답을 확인하지 못했습니다. 전송 대기를 유지합니다.")
            if operation["action"] == "save_sale":
                number = payload["metadata"]["orderNumber"]
                quote = next((d for d in self._local_quotes() if number == "PC_" + d["id"]), None) if number.startswith("PC_") else None
                if quote and quote["quoteStatus"] != "입금확인" and not operation.get("preserveQuote"):
                    self.vault.save_preference("quote_write_pending", {
                        "draft": quote, "status": "입금확인", "acknowledged": True})
            elif operation["action"] == "close_request":
                self.inbox_requests = [r for r in self.inbox_requests if r["requestId"] != payload["requestId"]]
            self.vault.acknowledge(operation["id"])

    @serialized
    def sync_requests(self, *, delta=False, settle_pending=True, prefer_delta=False):
        require(self.credentials.get("paired") is True, "PC를 먼저 연결해주세요.")
        self.verify_server()
        recovery_error = ""
        if self.quote_sync_v2:
            self._apply_quote_deleted_v2()
            # A v1 marker has no bounded-delta contract; rebase once into v2.
            if prefer_delta:
                delta = self._delta_ready()
            elif self.vault.snapshot_marker().get("quoteSyncVersion") != 2:
                delta = False
            self._quote_rebased_v2 = False
        # Pull first. Neither an old write nor a failed deletion may block new requests.
        if delta:
            # Changed rows only. Merged by UUID with the cursor in one transaction; failure keeps the old list.
            marker = self.vault.snapshot_marker()
            requests, cursor, expired = self._pages("list_requests", "requests", start=marker["requests"], snapshot=False)
            self.report_progress("바뀐 견적요청을 PC에 저장하는 중…")
            if self.quote_sync_v2:
                self._apply_quote_deleted_v2(self._quote_deleted_v2)
            if self.quote_sync_v2 and self._quote_rebased_v2:
                self.vault.replace_requests(requests, cursor, expired, quote_read_mode=self.quote_read_mode,
                                            authoritative=True, quote_sync_version=2)
                self.vault.save_preference("request_full_sync_at", now_ms())
                delta = False
            else:
                self.vault.merge_requests(requests, cursor, expired, quote_read_mode=self.quote_read_mode,
                                          quote_sync_version=2 if self.quote_sync_v2 else None)
        else:
            # Confirmed rows are kept too, so quotes confirmed on a phone reach this PC's list.
            requests, cursor, expired = self._pages("list_requests", "requests")
            self.report_progress("받은 견적요청을 PC에 저장하는 중…")
            if self.quote_sync_v2:
                self._apply_quote_deleted_v2(self._quote_deleted_v2)
            self.vault.replace_requests(requests, cursor, expired,
                                        quote_read_mode=self.quote_read_mode, authoritative=True,
                                        quote_sync_version=2 if self.quote_sync_v2 else None)
            self.vault.save_preference("request_full_sync_at", now_ms())
        if isinstance(requests, ReceivedRequests):
            requests.discard()
            self.vault.save_preference("quote_receive_rebase_v2", False)
        if settle_pending and not self.quote_sync_v2:
            self._park_quote_write("서버 견적 우선 반영 · 미확인 PC 저장은 별도 보관")
            if not delta:
                closed = [op for op in self.vault.pending() if op["action"] == "close_request"]
                if closed:
                    self.vault.archive_and_update("서버 접수 목록 우선 반영 · 미반영 삭제 요청 보관",
                                                  {"operations": closed}, operations=closed)
        self.inbox_requests = [r for r in self.vault.rows("requests") if r.get("status", "신규") == "신규"]
        self.purge_expired_drafts()
        try:
            recovery_error = " · ".join(filter(None, (recovery_error, self._merge_server_quotes(authoritative=settle_pending and not delta and not self.quote_sync_v2))))
        except OSError:
            recovery_error = " · ".join(filter(None, (recovery_error, "확정견적 엑셀 갱신 대기 · 열린 엑셀을 닫아주세요.")))
        except AuthenticationError:
            raise
        except UserError as error:
            recovery_error = " · ".join(filter(None, (recovery_error, str(error))))
        # Sale numbering is prepared by sales/payment actions, not inbox reads.
        self.report_progress("견적 목록 반영 완료 · 견적 엑셀 사본을 갱신하는 중…")
        self.transfer_notice = (f"새 견적 확인 완료 · 서버 → PC · 요청 {len(self.inbox_requests):,}건 · "
                                f"확정 {sum(r.get('status') in ('견적확정', '견적발송완료') for r in self.vault.rows('requests')):,}건")
        value = self.local_copy_view(copies=("requests", "quotes"))
        value["copyError"] = " · ".join(filter(None, (value.get("copyError"), recovery_error)))
        return value

    def _delta_ready(self):
        marker = self.vault.snapshot_marker()
        last = self.vault.preference("request_full_sync_at", 0) or 0
        return (self.request_snapshot and (not self.quote_sync_v2 or marker.get("quoteSyncVersion") == 2)
                and marker.get("quoteReadMode") == self.quote_read_mode
                and marker["requests"] > 0 and 0 <= now_ms() - last < 86400000)

    @serialized
    def auto_sync(self):
        """Read server counters and changed areas; never replay an old local write."""
        self.verify_server()
        head = self.check_sync_head() if self.sync_head_supported else None
        changed, errors = False, []
        marker = self.vault.snapshot_marker()
        if not self._delta_ready() or head is None or head["requestSequence"] > marker["requests"]:
            try:
                self.sync_requests(delta=self._delta_ready(), settle_pending=False)
                changed = True
            except AuthenticationError:
                raise
            except (UserError, OSError) as error:
                errors.append("견적: " + str(error))
        if not self.sales_snapshot_verified or (head is not None and head["saleSequence"] > marker.get("sales", 0)):
            try:
                self.download_sales()
                changed = True
            except AuthenticationError:
                raise
            except (UserError, OSError) as error:
                errors.append("판매: " + str(error))
        if head is not None and head["inquirySequence"] > getattr(self, "_last_inquiry_head", 0):
            from .inquiries import InquiryService
            try:
                InquiryService(self).sync()
                self._last_inquiry_head = head["inquirySequence"]
                changed = True
            except AuthenticationError:
                raise
            except (UserError, OSError) as error:
                errors.append("문의: " + str(error))
        if not changed and not errors:
            return None
        self.transfer_notice = " / ".join(errors) if errors else "서버 최신 자료를 PC에 반영했습니다."
        result = self.local_copy_view()
        result["syncErrors"] = errors
        return result

    def _auto_upload_sales(self, *, raise_conflict=False, order_number=None):
        pending = [op for op in self.vault.pending() if op["action"] == "save_sale"
                   and (order_number is None or self._operation_number(op) == order_number)]
        if not pending:
            return self.local_copy_view()
        if getattr(self, "sales_conflict_number", None) and self.sales_conflict_number == order_number:
            self.transfer_notice = "판매자료 충돌 해결 필요 · 자동 업로드 중단 · 양쪽 자료 유지"
            return self.local_copy_view()
        try:
            return self.upload_sales(numbers={order_number} if order_number else None)
        except ConflictError:
            self.transfer_notice = "판매자료 충돌 해결 필요 · 자동 업로드 중단 · 양쪽 자료 유지"
            if raise_conflict:
                raise
        except (UserError, OSError) as error:
            # Local payment/save is committed. Retain each event ID for safe later retry.
            count = sum(op["action"] == "save_sale" for op in self.vault.pending())
            self.transfer_notice = (f"판매자료 서버 반영 대기 {count:,}건" if count else
                                    "판매자료 서버 반영 완료 · 추가 조회는 다음 가져오기에서 확인해주세요.")
            self.transfer_notice += " · " + str(error)
        return self.local_copy_view()

    def sync(self, *, sales_only=False):
        require(self.credentials.get("paired") is True, "PC를 먼저 연결해주세요.")
        return self.download_sales() if sales_only else self.server_sync()

    @serialized
    def save_sale(self, number, expected_revision, fields, target=None, *, prepare_shipping=False):
        row = next((r for r in self.vault.rows("sales") if r["metadata"]["orderNumber"] == number), None)
        require(row is not None and row["metadata"]["revision"] == expected_revision, "선택한 판매 기록을 새로 조회해주세요.")
        require(not any(op["action"] == "delete_sale" and self._operation_number(op) == number
                        for op in self.vault.pending()), "삭제 결과 확인 대기 중인 주문입니다.")
        private = changed(self.decode_sale(row), fields, target)
        order = private["order"]
        tracking = tracking_number(order)
        require(not tracking or all(r["metadata"]["orderNumber"] == number or
                    tracking_number(self.decode_sale(r)["order"]) != tracking for r in self.vault.rows("sales")),
                "다른 주문에 등록된 송장번호입니다.")
        if prepare_shipping:
            require(order["status"] == "입금확인", "입금확인 주문만 배송준비완료로 처리할 수 있습니다.")
            problem = shipping_problem(order)
            require(not problem, problem)
            order.update(shippingReadyAt=now_ms(), shippingReadyFingerprint=shipping_fingerprint(order))
        elif target == "입금확인":
            order.update(shippingReadyAt=0, shippingReadyFingerprint="")
        elif order.get("shippingReadyFingerprint") != shipping_fingerprint(order):
            order.update(shippingReadyAt=0, shippingReadyFingerprint="")
        if target == "배송완료":
            require(shipping_ready(order), "배송정보와 송장번호를 확인하고 배송준비완료를 먼저 눌러주세요.")
        meta = metadata(private["order"])
        event_id = str(uuid.uuid4())
        payload = {"eventId": event_id, "metadata": meta, "personalData": private,
                   "fingerprint": customer_digest(meta, private), "protocolVersion": 5, "sourceRequestId": private["order"].get("sourceRequestId", "")}
        require(len(canonical(payload).encode("utf-8")) <= 63000, "전송할 기록이 너무 큽니다.")
        optimistic = {**row, "eventId": event_id, "metadata": meta, "personalData": private,
                      "fingerprint": payload["fingerprint"]}
        optimistic.pop("encryptedPersonal", None)
        self.vault.queue({"id": event_id, "action": "save_sale", "payload": payload,
                          "baseFingerprint": row["fingerprint"], "preserveQuote": True}, optimistic)
        return self._auto_upload_sales(order_number=number)

    def close_request(self, request_id):
        require(valid_id(request_id))
        require(any(r["requestId"] == request_id for r in self.inbox_requests), "먼저 문의를 다시 조회해주세요.")
        require(self.credentials.get("paired") is True, "PC를 먼저 연결해주세요.")
        operation = {"id": str(uuid.uuid4()), "action": "close_request", "payload": {"requestId": request_id}}
        self.vault.queue(operation)
        self.verify_server()
        self.flush(actions={"close_request"}, identifiers={operation["id"]})
        # A verified deletion acknowledgement is sufficient. A later list pull
        # must not turn a completed deletion into an apparent save failure.
        return self.local_copy_view()

    def _keep_quotes_paid(self, rows):
        """주문이 지워져도 연결된 견적이 입금 대기로 되살아나지 않게 입금확인 이력을 남긴다."""
        orders = [(row["metadata"]["orderNumber"], self.decode_sale(row)["order"]) for row in rows]
        quotes, changed = self._local_quotes(), False
        for quote in quotes:
            if quote["quoteStatus"] != "입금확인" and any(
                    "PC_" + quote["id"] == number or order.get("sourceDraftId") == quote["id"]
                    or (quote.get("sourceRequestId") and order.get("sourceRequestId") == quote["sourceRequestId"])
                    for number, order in orders):
                quote["quoteStatus"], changed = "입금확인", True
        if changed:
            self.vault.save_preference("confirmed_quotes", quotes)

    @serialized
    def delete_completed_sale_everywhere(self, number, expected_revision):
        """Use the existing server delete journal; never remove a live row before verified ACK."""
        from .presentation import is_completed
        row = next((r for r in self.vault.rows("sales") if r["metadata"]["orderNumber"] == number), None)
        require(row is not None and row["metadata"]["revision"] == expected_revision and is_completed(row),
                "선택한 판매완료 주문을 다시 조회해주세요.")
        pending = [op for op in self.vault.pending() if self._operation_number(op) == number]
        require(not any(op["action"] != "delete_sale" for op in pending),
                "이 주문의 서버 반영 대기가 있습니다. 먼저 판매 동기화로 반영을 확인해주세요.")
        require(len(pending) <= 1, "삭제 요청이 중복되어 있습니다. 대기 내역에서 확인해주세요.")
        self._sales_connection()
        rows, _, deleted = self._pages("list_sales", "sales")
        remote = next((r for r in rows if r["metadata"]["orderNumber"] == number), None)
        operation = pending[0] if pending else None
        if number not in deleted:
            require(remote is not None and remote["metadata"]["revision"] == expected_revision
                    and remote["fingerprint"] == row["fingerprint"] and is_completed(remote),
                    "서버의 주문 내용이 다르거나 아직 저장되지 않았습니다. 판매자료를 동기화한 뒤 다시 확인해주세요.")
            if operation and operation["payload"]["revision"] != expected_revision:
                require(operation["payload"]["revision"] < expected_revision,
                        "기존 삭제 대기와 서버 revision을 확인해주세요.")
                # An explicitly re-confirmed newer server version replaces an obsolete intent only.
                self.vault.archive_and_update("최신 서버 주문 재확인 · 이전 삭제 요청 보관", operation,
                                              operations=[operation])
                operation = None
        if operation is None:
            event = str(uuid.uuid4())
            operation = {"id": event, "action": "delete_sale",
                         "payload": {"eventId": event, "orderNumber": number, "revision": expected_revision}}
            self.vault.backup("delete_completed_sale")
            self.vault.queue(operation)
        self._keep_quotes_paid([row])  # 삭제가 실패해도 이미 입금된 견적이라는 사실은 같다.
        if number in deleted:
            # The exact server tombstone is already visible, for example after a lost ACK.
            self.vault.acknowledge(operation["id"])
        else:
            self.flush(actions={"delete_sale"}, identifiers={operation["id"]})
        self.transfer_notice = "서버 주문 삭제 확인 · PC 판매·매출·고객/묘목 통계에 반영 · Android는 매매 동기화 시 반영"
        return self.local_copy_view()

    def delete_sale(self, number, expected_revision):
        row = next((r for r in self.vault.rows("sales") if r["metadata"]["orderNumber"] == number), None)
        require(row is not None and row["metadata"]["revision"] == expected_revision,
                "선택한 판매 기록을 다시 조회해주세요.")
        require(not any(op["action"] == "save_sale" and self._operation_number(op) == number
                        and op.get("baseFingerprint") is None for op in self.vault.pending()),
                "아직 서버에 올리지 않은 신규 판매입니다. 판매관리에서 ‘서버에 올리기’ 후 삭제하거나, "
                "주문을 취소하려면 ‘구매 취소’로 처리해주세요.")
        self.vault.backup("delete_sale")
        remaining = [r for r in self.vault.rows("sales") if r["metadata"]["orderNumber"] != number]
        operations = [op for op in self.vault.pending() if self._operation_number(op) != number]
        quotes = self._local_quotes()
        source = self.decode_sale(row)["order"].get("sourceRequestId")
        for quote in quotes:
            if ("PC_" + quote["id"] == number or self.decode_sale(row)["order"].get("sourceDraftId") == quote["id"]
                    or (source and quote.get("sourceRequestId") == source)):
                quote["quoteStatus"] = "입금확인"
        self.vault.save_local_sales(remaining, operations,
                                   [*self.vault.preference("hidden_sales", []), number], quotes=quotes)
        return self.view()

    def conflict_preview(self):
        pending = [op for op in self.vault.pending() if op["action"] == "save_sale"]
        require(pending, "판매 수정 충돌이 없습니다.")
        self._sales_connection()
        sales, _, _ = self._pages("list_sales", "sales")
        number = getattr(self, "sales_conflict_number", None) or self._operation_number(pending[0])
        matching = [op for op in pending if self._operation_number(op) == number]
        require(matching, "충돌 주문의 전송 대기가 변경되었습니다.")
        operation = matching[-1]
        remote = next((r for r in sales if r["metadata"]["orderNumber"] == number), None)
        require(remote is not None, "서버 기록이 만료되었거나 없습니다. 관리자 확인이 필요합니다.")
        return {"operation": operation, "remote": remote, "operations": matching}

    def use_server_version(self, preview):
        pending = self.vault.pending()
        number = self._operation_number(preview["operation"])
        require([op for op in pending if self._operation_number(op) == number] == preview["operations"],
                "전송 대기가 변경되었습니다. 다시 확인해주세요.")
        # Re-read before discarding so another device's newer change is not replaced by an old preview.
        fresh = self.conflict_preview()
        require(fresh["remote"]["fingerprint"] == preview["remote"]["fingerprint"], "서버 기록이 다시 변경되었습니다. 충돌 내용을 새로 확인해주세요.")
        self.vault.backup("resolve_conflict")
        sales = [r for r in self.vault.rows("sales") if r["metadata"]["orderNumber"] != number]
        self.vault.save_local_sales([*sales, fresh["remote"]],
                                   [op for op in pending if self._operation_number(op) != number],
                                   self.vault.preference("hidden_sales", []))
        self.sales_conflict_number = None
        return self.local_copy_view()

    def report(self, unit, start, end):
        require(unit in ("day", "month", "year"))
        try:
            require(datetime.strptime(start, "%Y-%m-%d").strftime("%Y-%m-%d") == start
                    and datetime.strptime(end, "%Y-%m-%d").strftime("%Y-%m-%d") == end and start <= end,
                    "조회 기간을 확인해주세요.")
        except ValueError:
            raise UserError("조회 기간을 확인해주세요.") from None
        self.verify_server()
        report = self.api.call("sales_report", granularity=unit, **{"from": start, "to": end}).get("report")
        require(isinstance(report, dict) and report.get("granularity") == unit and report.get("from") == start
                and report.get("to") == end and isinstance(report.get("buckets"), list))
        seen = set()
        for bucket in report["buckets"]:
            period = bucket.get("period")
            require(isinstance(period, str) and len(period) == {"day": 10, "month": 7, "year": 4}[unit] and period not in seen)
            require(start[:len(period)] <= period <= end[:len(period)])
            seen.add(period)
            for name in ("orders", "quantity", "sales", "tax", "cost", "expenses", "unknownProfitOrders"):
                integer(bucket.get(name))
            integer(bucket.get("knownProfit"), -9007199254740991)
            require(bucket["unknownProfitOrders"] <= bucket["orders"])
        return report






