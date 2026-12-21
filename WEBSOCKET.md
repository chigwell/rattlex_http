# WebSocket handlers and forwarding

Choose the response for each route in `Handler::handle`. The library checks
the opening handshake, including the WebSocket key, version 13 and upgrade
headers. Your application decides who may use the route. Validate the
expected browser Origin and any credentials before returning either
WebSocket response. The example consumer is an unauthenticated local echo
service.

## Handle a message in Rattlex

The [example consumer](examples/consumer/src/main.rt) registers this
callback for `/ws` by returning `Response::websocket(echo)`.

```rattlex
fn echo(_opcode: u8, payload: Vec<u8>) -> Vec<u8> { payload }
```

The server passes one complete message at a time. Opcode 1 means UTF-8 text
and 2 means binary. The returned bytes become one reply with the same
opcode. An empty vector sends an empty message. The function runs on the
event loop, so keep it short and avoid blocking I/O. This API does not
provide a session handle for unsolicited messages or broadcasts.

The server reassembles fragments and handles ping, pong and close frames.
It limits each incoming message and reply to 1 MiB and caps queued replies
at 2 MiB per connection. The server closes a connection on malformed
framing (1002), invalid UTF-8 from a client (1007), oversized messages
(1009), or invalid UTF-8 from the application (1011). It does not negotiate
extensions or subprotocols.

## Forward to an existing service

Return `Response::proxy("ws://127.0.0.1:9000/ws")` to forward an approved
route. Use a fixed, trusted target. Only loopback and private IPv4 addresses
with a port are supported. Public WSS terminates at a reverse proxy such as
Caddy. The connection from this server to its backend uses plain WebSocket.

The proxy sends the configured backend path and host. It forwards Origin,
Authorization and Cookie fields when present. It waits for a valid backend
upgrade before replying with HTTP 101. If that fails, the client receives
HTTP 502. After the handshake, the proxy relays bytes in both directions.
The backend is responsible for frame validation and message limits.

Both modes use `Config::timeout_secs` for idle connections. Use periodic
traffic if a session needs to stay open longer than that interval.

## Run the checks

Use Python 3.11 or later on Linux. Build the consumer first, then run this
from the package root. It starts a temporary loopback process, tests HTTP
and WebSocket behavior and stops the process. The default idle timeout test
takes about 30 seconds.

```sh
python3 tests/http.py examples/consumer/bazel-bin/consumer
```

Add `--static /path/to/rattlex-static` to check forwarding through a
temporary static site. To test only a running echo handler, run
`python3 tests/ws.py 127.0.0.1 9000 /ws`. See `--help` for TLS and Origin
options.
