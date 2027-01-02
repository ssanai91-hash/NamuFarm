"""Authenticated phone handoff over local Wi-Fi; never dispatches SMS/email itself."""
import hashlib
import ipaddress
import json
import os
import socket
import struct
import uuid
import time
import select

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from .errors import UserError

PORT = 38761
MAX_FRAME = 3_100_000
SCOPE = "phone_lan_v1"


def phone_config(vault):
    value = vault.preference(SCOPE, {})
    return value if isinstance(value, dict) else {}


def normalized_config(host, secret):
    try:
        addr = ipaddress.IPv4Address(host.strip())
        allowed = any(addr in ipaddress.IPv4Network(n) for n in
                      ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"))
        key = bytes.fromhex(secret.strip())
        if not allowed or len(key) != 32:
            raise ValueError()
    except (TypeError, ValueError, AttributeError):
        raise UserError("휴대폰의 Wi-Fi IPv4 주소와 64자리 연결키를 확인해주세요.") from None
    return {"host": str(addr), "secret": key.hex()}


def device_id(config):
    return hashlib.sha256(bytes.fromhex(config["secret"])).hexdigest()


def _read(sock, length):
    out = bytearray()
    while len(out) < length:
        part = sock.recv(length - len(out))
        if not part:
            raise OSError("incomplete response")
        out.extend(part)
    return bytes(out)


def call(config, op, **fields):
    cfg = normalized_config(config.get("host", ""), config.get("secret", ""))
    cipher = AESGCM(bytes.fromhex(cfg["secret"]))
    challenge = uuid.uuid4().hex
    payload = json.dumps({"op": op, "challenge": challenge, **fields}, ensure_ascii=False,
                         separators=(",", ":")).encode("utf-8")
    nonce = os.urandom(12)
    frame = nonce + cipher.encrypt(nonce, payload, b"NAPI-LAN-v1/request")
    if len(frame) > MAX_FRAME:
        raise UserError("휴대폰 전송 자료의 크기가 너무 큽니다.")
    try:
        with socket.create_connection((cfg["host"], PORT), timeout=0.7 if op == "ping" else 1.0) as conn:
            conn.settimeout(0.8 if op == "ping" else 5.0)
            conn.sendall(struct.pack(">I", len(frame)) + frame)
            length = struct.unpack(">I", _read(conn, 4))[0]
            if not 28 <= length <= MAX_FRAME:
                raise ValueError("invalid frame")
            response = _read(conn, length)
        result = json.loads(cipher.decrypt(response[:12], response[12:], b"NAPI-LAN-v1/response"))
        if not isinstance(result, dict) or result.get("challenge") != challenge:
            raise ValueError("invalid response")
        return result
    except Exception:
        raise UserError("휴대폰 연결 또는 응답을 확인하지 못했습니다. 연결 화면과 Wi-Fi를 확인해주세요.") from None


def ping(config):
    try:
        return call(config, "ping").get("state") == "ready"
    except UserError:
        return False


def discover(config, *, timeout=1.2):
    """Read-only, authenticated lookup. No LAN port enumeration or customer data."""
    try:
        cfg = normalized_config(config.get("host", ""), config.get("secret", ""))
    except UserError:
        return None
    if ping(cfg):
        return cfg
    cipher = AESGCM(bytes.fromhex(cfg["secret"]))
    challenge = uuid.uuid4().hex
    data = json.dumps({"op": "discover", "challenge": challenge}, separators=(",", ":")).encode()
    nonce = os.urandom(12)
    wire = nonce + cipher.encrypt(nonce, data, b"NAPI-LAN-v1/discover-request")
    sockets = []
    try:
        # Global broadcast plus the local /24 broadcast for common office routers.
        # Use one socket per known local IPv4 interface, not just the default route.
        hosts = {None}
        try:
            hosts.update(info[4][0] for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET)
                         if ipaddress.IPv4Address(info[4][0]).is_private and
                         not ipaddress.IPv4Address(info[4][0]).is_loopback)
        except OSError:
            pass
        for host in hosts:
            sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            try:
                sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
                sock.bind((host or "", 0))
                sock.setblocking(False)
                targets = {"255.255.255.255"}
                if host:
                    targets.add(str(ipaddress.IPv4Network(host + "/24", strict=False).broadcast_address))
                success = False
                for target in targets:
                    try:
                        sock.sendto(wire, (target, PORT))
                        success = True
                    except OSError:
                        pass
                if success:
                    sockets.append(sock)
                else:
                    sock.close()
            except OSError:
                sock.close()
        end = time.monotonic() + timeout
        found = set()
        while sockets and time.monotonic() < end:
            ready, _, _ = select.select(sockets, [], [], max(0.0, end - time.monotonic()))
            for sock in ready:
                try:
                    frame, peer = sock.recvfrom(1024)
                    if not 28 <= len(frame) <= 1024:
                        continue
                    answer = json.loads(cipher.decrypt(frame[:12], frame[12:], b"NAPI-LAN-v1/discover-response"))
                    if (answer.get("state") == "ready" and answer.get("challenge") == challenge and
                            answer.get("host") == peer[0] and peer[1] == PORT):
                        found.add(normalized_config(peer[0], cfg["secret"])["host"])
                except Exception:
                    continue
            if len(found) > 1:
                return None  # Do not guess between ambiguous authenticated responders.
        if len(found) == 1:
            candidate = normalized_config(found.pop(), cfg["secret"])
            return candidate if ping(candidate) else None
        return None
    except OSError:
        return None
    finally:
        for sock in sockets:
            sock.close()


def rediscover(vault):
    """Update the saved IP only for the already paired key."""
    before = phone_config(vault)
    found = discover(before) if before else None
    if found:
        current = phone_config(vault)
        if current and device_id(current) == device_id(found):
            if current != found:
                vault.save_preference(SCOPE, found)
            return found
    return None
