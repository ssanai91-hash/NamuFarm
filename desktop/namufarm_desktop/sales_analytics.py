"""Read-only sales analytics from the encrypted order ledger.

Only completed, unique orders contribute. The optional encrypted per-line link keeps
a catalogue ID stable when a species name changes; unknown names remain separate.
No order, stock, customer or synchronization state is modified.
"""
import json
import re
import unicodedata
from collections import Counter, defaultdict

from .commerce import sale_number, sale_specifications
from .errors import UserError
from .presentation import completed_day, is_completed


def text_key(value):
    return unicodedata.normalize("NFC", str(value or "").strip()).casefold()


def checked_sales(value):
    if value.get("saleReadError"):
        raise UserError("판매자료 일부 읽기 실패 · 집계 및 엑셀 갱신 보류")
    by_order, by_sold, by_source = {}, {}, {}
    for row in value.get("sales", []):
        number = row["metadata"]["orderNumber"]
        if number in by_order:
            if by_order[number] == row:
                continue
            raise UserError("같은 주문번호의 자료가 충돌합니다 · 집계 및 엑셀 갱신 보류")
        by_order[number] = row
        sold = sale_number(row)
        if sold.startswith("SOLD-") and by_sold.setdefault(sold, number) != number:
            raise UserError("같은 판매번호에 여러 주문이 있습니다 · 집계 및 엑셀 갱신 보류")
        if is_completed(row):
            source = row["private"]["order"].get("sourceRequestId")
            if source and by_source.setdefault(source, number) != number:
                raise UserError("같은 견적에 여러 판매완료 주문이 있습니다 · 집계 및 엑셀 갱신 보류")
    return list(by_order.values())


def customer_identity(order, number):
    name = str(order.get("customerName") or "").strip()
    phone = re.sub(r"[\s()-]", "", str(order.get("customerPhone") or ""))
    if phone.startswith("+82"):
        phone = "0" + phone[3:].lstrip("0")
    valid = bool(re.fullmatch(r"0[0-9]{8,10}", phone))
    # Do not join solely by a phone number or a name. Missing identity stays per order.
    key = json.dumps([text_key(name), phone], ensure_ascii=False) if name and valid else "order:" + number
    return key, name or "이름 미등록", phone if valid else str(order.get("customerPhone") or "")


def build_snapshot(sales, species=(), saved_links=None):
    masters = defaultdict(list)
    by_id = {}
    for row in species:
        identity = row.get("speciesId")
        if type(identity) is int and identity > 0:
            name = str(row.get("speciesName") or "").strip()
            if name:
                masters[text_key(name)].append(identity)
                by_id[identity] = name
    links = dict(saved_links or {})
    orders = []
    for row in sales:
        if not is_completed(row):
            continue
        meta, order = row["metadata"], row["private"]["order"]
        number = meta["orderNumber"]
        day = completed_day(meta)
        customer, name, phone = customer_identity(order, number)
        specifications = sale_specifications(row)
        items = []
        for index, item in enumerate(meta.get("items", [])):
            original = str(item["species"]).strip()
            # An order-line link is never changed automatically after creation.
            line = json.dumps([number, index, original], ensure_ascii=False)
            identity = links.get(line)
            if identity is None:
                candidates = set(masters.get(text_key(original), ()))
                if len(candidates) == 1:
                    identity = next(iter(candidates))
                    links[line] = identity
            key = "id:" + str(identity) if identity is not None else "name:" + text_key(original)
            quantity, price = item["quantity"], item["unitPrice"]
            items.append({"key": key, "speciesId": identity or "", "name": by_id.get(identity, original),
                          "original": original, "spec": specifications[index], "quantity": quantity,
                          "price": price, "amount": quantity * price})
        orders.append({"number": number, "display": sale_number(row), "day": str(day or ""),
                       "customer": customer, "name": name, "phone": phone,
                       "email": str(order.get("customerEmail") or ""),
                       "amount": meta["totalPrice"] + meta.get("taxAmount", 0),
                       "items": items, "quantity": sum(i["quantity"] for i in items)})
    return sorted(orders, key=lambda o: (o["day"], o["number"]), reverse=True), links


def summaries(orders):
    species, customers = {}, {}
    for order in orders:
        key = order["customer"]
        c = customers.setdefault(key, {"key": key, "name": order["name"], "phone": order["phone"],
            "email": order["email"], "orders": 0, "quantity": 0, "amount": 0, "last": order["day"],
            "history": [], "species": Counter()})
        c["orders"] += 1
        c["quantity"] += order["quantity"]
        c["amount"] += order["amount"]
        c["history"].append(order)
        for item in order["items"]:
            key = item["key"]
            s = species.setdefault(key, {"key": key, "name": item["name"], "speciesId": item["speciesId"],
                "quantity": 0, "amount": 0, "orders": set(), "months": defaultdict(lambda: [0, 0]),
                "specs": defaultdict(lambda: [0, 0]), "years": defaultdict(lambda: [0, 0])})
            quantity, amount = item["quantity"], item["amount"]
            s["quantity"] += quantity
            s["amount"] += amount
            s["orders"].add(order["number"])
            for bucket, label in ((s["months"], order["day"][:7] or "날짜 없음"),
                                  (s["years"], order["day"][:4] or "날짜 없음"),
                                  (s["specs"], item["spec"] or "미등록")):
                bucket[label][0] += quantity
                bucket[label][1] += amount
            c["species"][item["name"]] += quantity
    return (sorted(species.values(), key=lambda s: (-s["quantity"], s["name"])),
            sorted(customers.values(), key=lambda c: (-c["amount"], c["name"])))


def write_species_excel(path, orders):
    from .request_excel import _write_copy
    species, _ = summaries(orders)
    rows = [["묘목 ID", "묘목명", "판매 수량", "묘목 매출액(세액·택배비 제외)", "판매 주문 수"]]
    months = [["묘목 ID", "묘목명", "월", "수량", "묘목 매출액"]]
    specs = [["묘목 ID", "묘목명", "규격", "수량", "묘목 매출액"]]
    years = [["묘목 ID", "묘목명", "연도", "수량", "묘목 매출액"]]
    lines = [["주문번호", "판매완료일", "묘목 ID", "구매 당시 묘목명", "규격", "수량", "판매단가", "묘목 매출액"]]
    for s in species:
        head = [s["speciesId"], s["name"]]
        rows.append(head + [s["quantity"], s["amount"], len(s["orders"])])
        for target, data in ((months, s["months"]), (specs, s["specs"]), (years, s["years"])):
            target.extend(head + [label, *v] for label, v in sorted(data.items()))
    for o in orders:
        lines.extend([o["display"] if o["display"].startswith("SOLD-") else o["number"], o["day"],
                      i["speciesId"], i["original"], i["spec"], i["quantity"], i["price"], i["amount"]] for i in o["items"])
    _write_copy(path, rows, "묘목별 판매", ("월별", months), ("규격별", specs), ("연도별", years), ("품목 이력", lines))


def write_customer_excel(path, orders):
    from .request_excel import _write_copy
    _, customers = summaries(orders)
    rows = [["고객명", "전화번호", "이메일", "완료 주문 수", "구매수량", "누적 주문금액(세액 포함)", "최근 구매일"]]
    history = [["고객명", "전화번호", "주문번호", "판매완료일", "묘목", "수량", "주문금액(세액 포함)"]]
    for c in customers:
        rows.append([c["name"], c["phone"], c["email"], c["orders"], c["quantity"], c["amount"], c["last"]])
        for o in c["history"]:
            history.append([c["name"], c["phone"], o["display"] if o["display"].startswith("SOLD-") else o["number"],
                            o["day"], ", ".join(i["original"] for i in o["items"]), o["quantity"], o["amount"]])
    _write_copy(path, rows, "고객 목록", ("구매이력", history))
