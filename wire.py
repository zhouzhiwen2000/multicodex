"""WebSocket over Codex's local app-server proxy stdin/stdout (no TCP listener)."""

import base64
import hashlib
import os
import struct


def handshake(proc):
    key = base64.b64encode(os.urandom(16))
    proc.stdin.write(
        b"GET / HTTP/1.1\r\nHost: localhost\r\nUpgrade: websocket\r\nConnection: Upgrade\r\n"
        b"Sec-WebSocket-Version: 13\r\nSec-WebSocket-Key: " + key + b"\r\n\r\n"
    )
    proc.stdin.flush()
    if not proc.stdout.readline(1024).startswith(b"HTTP/1.1 101 "):
        raise ValueError("Codex 未接受 WebSocket 连接")
    headers = {}
    for _ in range(40):
        line = proc.stdout.readline(4096)
        if line == b"\r\n":
            break
        name, _, value = line.partition(b":")
        headers[name.lower()] = value.strip()
    expect = base64.b64encode(
        hashlib.sha1(key + b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11").digest()
    )
    if (
        headers.get(b"sec-websocket-accept") != expect
        or headers.get(b"upgrade", b"").lower() != b"websocket"
    ):
        raise ValueError("Codex WebSocket 握手不匹配")


def frame(data, opcode=1):
    size = len(data)
    length = (
        bytes([size + 128])
        if size < 126
        else (
            b"\xfe" + struct.pack(">H", size)
            if size < 65536
            else b"\xff" + struct.pack(">Q", size)
        )
    )
    mask = os.urandom(4)
    payload = bytearray(data)
    for i, key in enumerate(mask):
        payload[i::4] = data[i::4].translate(bytes(x ^ key for x in range(256)))
    return bytes([128 + opcode]) + length + mask + payload


def messages(stream, pong):
    buf = bytearray()
    while True:
        header = stream.read(2)
        if len(header) != 2:
            return
        a, b = header
        opcode = a & 15
        if opcode == 8:
            return
        if a & 112 or b & 128:
            raise ValueError("Unexpected WebSocket frame")
        size = (
            b if b < 126 else int.from_bytes(stream.read(2 if b == 126 else 8), "big")
        )
        if size + len(buf) > 128 * 1024 * 1024:
            raise ValueError("WebSocket 消息过大")
        data = stream.read(size)
        if len(data) != size:
            return
        if opcode == 9:
            pong(data)
        elif opcode in (0, 1, 2):
            buf.extend(data)
            if a & 128:
                yield bytes(buf)
                buf.clear()
