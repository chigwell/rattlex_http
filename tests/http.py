"""Exercise the real HTTP and WebSocket listener from the example consumer.

Run with Python 3.11+ and the path to the built consumer executable.
The timeout check runs alongside the other tests and takes about 30 seconds.
"""

import argparse
import socket
import subprocess
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

import ws

HELLO = b"Hello, Rattlex!\n"
GET = b"GET / HTTP/1.1\r\nHost: example.org\r\n\r\n"
HEAD = b"HEAD / HTTP/1.1\r\nHost: example.org\r\n\r\n"


def start_server(command, address, log):
    server = subprocess.Popen(command, stderr=log)
    try:
        for _ in range(100):
            if server.poll() is not None:
                raise RuntimeError(f"consumer exited during startup: {server.returncode}")
            try:
                with socket.create_connection(address, timeout=1):
                    return server
            except ConnectionRefusedError:
                time.sleep(0.05)
        raise TimeoutError("example consumer did not start")
    except BaseException:
        server.kill()
        server.wait()
        raise


@contextmanager
def consumer(binary):
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        address = probe.getsockname()
    with tempfile.TemporaryFile() as log:
        try:
            server = start_server([binary, f"{address[0]}:{address[1]}"], address, log)
            try:
                yield address
                assert server.poll() is None, f"consumer exited: {server.returncode}"
            finally:
                server.terminate()
                try:
                    server.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    server.kill()
                    server.wait()
        except BaseException:
            log.seek(0)
            print(log.read().decode(errors="replace"))
            raise
        log.seek(0)
        records = log.read().splitlines()
        assert b"GET /events 200" in records, records
        assert b"GET /ws 101" in records, records
        assert not any(b"private-token" in line for line in records), records


def receive(stream, status=200, head=False):
    header = bytearray()
    while not header.endswith(b"\r\n\r\n"):
        header.extend(ws.read(stream, 1))
        assert len(header) < 16384
    first, *lines = bytes(header).strip().split(b"\r\n")
    assert first.split()[:2] == [b"HTTP/1.1", str(status).encode()], first
    fields = {}
    for line in lines:
        name, value = line.split(b":", 1)
        assert name.lower() not in fields
        fields[name.lower()] = value.strip()
    length = int(fields[b"content-length"])
    assert 0 <= length <= 16384
    body = b"" if head else ws.read(stream, length)
    if status == 200:
        assert length == len(HELLO)
        assert body == (b"" if head else HELLO)
    return fields


def framing(address):
    with socket.create_connection(address, timeout=5) as client:
        # Complete each pipelined response before beginning the next one.
        client.sendall(GET + HEAD + GET)
        receive(client)
        receive(client, head=True)
        receive(client)
        client.sendall(b"GET /events?private-token HTTP/1.1\r\nHost: demo\r\n"
                       b"Connection: close\r\nContent-Length: 0\r\n\r\n")
        assert receive(client)[b"connection"].lower() == b"close"
        assert client.recv(1) == b""

    for request, status in (
        (b"GET / HTTP/1.1\r\n\r\n", 400),
        (b"GET / HTTP/1.1\r\nHost: a\r\nHost: b\r\n\r\n", 400),
        (b"GET / HTTP/1.1\r\nHost: a\r\nContent-Length: 5\r\n\r\n", 400),
        (b"GET / HTTP/1.1\r\nHost: a\r\nTransfer-Encoding: chunked\r\n\r\n", 400),
        (b"GET / HTTP/1.1\r\nHost: a\r\nExpect: 100-continue\r\n\r\n", 417),
        (b"GET /ws HTTP/1.1\r\nHost: a\r\n\r\n", 400),
        (b"GET / HTTP/1.1\r\nHost: a\r\nX-Long: ".ljust(16384, b"x"), 431),
    ):
        with socket.create_connection(address, timeout=5) as client:
            client.sendall(request)
            assert receive(client, status)[b"connection"].lower() == b"close"
            assert client.recv(1) == b""


def proxy_test(binary, backend):
    with tempfile.TemporaryDirectory() as root:
        (Path(root) / "index.html").write_bytes(HELLO)
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            address = probe.getsockname()
        host, port = address
        origin = f"https://{host}:{port}"
        command = [binary, "serve", root, "--spa", "--host", host, "--port", str(port),
                   "--ws", f"/chat=ws://{backend[0]}:{backend[1]}/ws"]
        server = start_server(command, address, None)
        try:
            ws.run(argparse.Namespace(host=host, port=port, path="/chat", tls=False, origin=origin))
            with socket.create_connection(address, timeout=5) as client:
                client.sendall(GET)
                receive(client)
        finally:
            server.terminate()
            server.wait(timeout=5)
    print("Proxy path mapping, echo and static responses passed.")


def run(binary, static):
    with consumer(binary) as address:
        with socket.create_connection(address, timeout=40) as idle:
            idle.sendall(b"GET /pending HTTP/1.1\r\n")
            start = time.monotonic()
            with socket.create_connection(address, timeout=5) as partial:
                partial.sendall(GET[:-1])
                framing(address)
                partial.sendall(GET[-1:])
                receive(partial)
            ws.run(argparse.Namespace(host=address[0], port=address[1],
                                      path="/ws", tls=False, origin=None))
            if static:
                proxy_test(static, address)
            assert idle.recv(1) == b"", "the idle connection stayed open"
            assert 29 <= time.monotonic() - start < 42, "unexpected idle timeout"
    print("HTTP framing, keep-alive, concurrency, limits, timeout and access logs passed.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("consumer", type=Path)
    parser.add_argument("--static", type=Path, help="also check a rattlex-static proxy")
    args = parser.parse_args()
    run(args.consumer.resolve(strict=True), args.static and args.static.resolve(strict=True))
