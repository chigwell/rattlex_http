"""Test a running echo handler using only Python's standard library.

    python3 tests/ws.py 127.0.0.1 8080 /ws

For a reverse proxy, point this at the public listener with --tls where
needed. The backend should run the example consumer's echo route.
"""

import argparse
import base64
import hashlib
import os
import socket
import ssl
import struct

GUID = b"258EAFA5-E914-47DA-95CA-C5AB0DC85B11"


def connect(args):
    stream = socket.create_connection((args.host, args.port), timeout=10)
    if args.tls:
        stream = ssl.create_default_context().wrap_socket(stream, server_hostname=args.host)
    return stream


def upgrade(stream, args):
    key = base64.b64encode(os.urandom(16))
    request = (
        f"GET {args.path} HTTP/1.1\r\n"
        f"Host: {args.host}:{args.port}\r\n"
        "Connection: keep-alive, Upgrade\r\n"
        "Upgrade: websocket\r\n"
        "Sec-WebSocket-Version: 13\r\n"
        f"Sec-WebSocket-Key: {key.decode('ascii')}\r\n"
    )
    if args.origin:
        request += f"Origin: {args.origin}\r\n"
    stream.sendall((request + "\r\n").encode("ascii"))
    data = bytearray()
    while not data.endswith(b"\r\n\r\n"):
        data.extend(read(stream, 1))
        assert len(data) < 16384
    status, *headers = bytes(data).strip().split(b"\r\n")
    assert status.startswith(b"HTTP/1.1 101 "), status
    fields = {k.lower(): v.strip() for k, v in (h.split(b":", 1) for h in headers)}
    expected = base64.b64encode(hashlib.sha1(key + GUID, usedforsecurity=False).digest())
    assert fields[b"sec-websocket-accept"] == expected
    assert fields[b"upgrade"].lower() == b"websocket"
    assert b"upgrade" in fields[b"connection"].lower()


def read(stream, count):
    data = bytearray()
    while len(data) < count:
        chunk = stream.recv(count - len(data))
        if not chunk:
            raise EOFError(f"server disconnected after {len(data)} of {count} bytes")
        data.extend(chunk)
    return bytes(data)


def masked(opcode, body, final=True):
    key = os.urandom(4)
    header = bytes([opcode | (128 if final else 0)])
    n = len(body)
    if n < 126:
        header += bytes([128 | n])
    elif n < 65536:
        header += b"\xfe" + struct.pack("!H", n)
    else:
        header += b"\xff" + struct.pack("!Q", n)
    return header + key + bytes(b ^ key[i % 4] for i, b in enumerate(body))


def expect(stream, opcode, body):
    flags, size = read(stream, 2)
    assert flags == 128 | opcode, (flags, opcode)
    assert size < 128, "a server must not mask frames"
    if size == 126:
        size, = struct.unpack("!H", read(stream, 2))
        assert size >= 126
    elif size == 127:
        size, = struct.unpack("!Q", read(stream, 8))
        assert size >= 65536
    assert size == len(body), (size, len(body))
    assert read(stream, size) == body


def run(args):
    with connect(args) as stream:
        upgrade(stream, args)
        # Fragments can split a Unicode character. Control frames in
        # between must be processed before the whole message arrives.
        stream.sendall(masked(1, b"caf\xc3", False) + masked(9, b"hello"))
        expect(stream, 10, b"hello")
        stream.sendall(masked(0, b"\xa9"))
        expect(stream, 1, b"caf\xc3\xa9")
        for size in (0, 125, 126, 65535, 65536, 1048576):
            payload = os.urandom(size)
            frame = masked(2, payload)
            stream.sendall(frame[:1])
            stream.sendall(frame[1:])
            expect(stream, 2, payload)
        stream.sendall(masked(8, b"\x03\xe8done"))
        expect(stream, 8, b"\x03\xe8done")

    for invalid, code in (
        (b"\x81\x00", 1002),  # missing mask
        (masked(0, b"orphan"), 1002),
        (masked(9, b"ping", False), 1002),
        (masked(1, b"\xff"), 1007),  # invalid UTF-8
        (masked(8, b"\x03\xed"), 1002),  # reserved close status
        (b"\x82\xff" + struct.pack("!Q", 1048577), 1009),
    ):
        with connect(args) as stream:
            upgrade(stream, args)
            stream.sendall(invalid)
            expect(stream, 8, struct.pack("!H", code))

    print("WebSocket upgrade, framing, limits, ping and close passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("host")
    parser.add_argument("port", type=int)
    parser.add_argument("path", nargs="?", default="/ws")
    parser.add_argument("--tls", action="store_true")
    parser.add_argument("--origin")
    run(parser.parse_args())
