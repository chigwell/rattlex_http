# rattlex_http

A native HTTP/1.1 and WebSocket server library for Rattlex on Linux x86-64 with AVX2. For a ready-to-run site server, use [rattlex_static](https://github.com/chigwell/rattlex_static).

## Installation

In a [rpack 0.2.0](https://github.com/chigwell/rpack) project with [Rattlex v0.0.1](https://github.com/chigwell/rattlex/releases/tag/v0.0.1) and Bazel 9.3.1, run

```sh
rpack add rattlex_http --git https://github.com/chigwell/rattlex_http.git --tag v0.1.0
```

Add `"@rattlex_http//:rattlex_http"` and `"@rattlex//library/std"` to the Bazel target's `deps`. The [standalone consumer](examples/consumer) shows the full structure.

## First server

```rattlex
#![dialect(Rust)]
use rattlex_http::{Config, Handler, Request, Response, serve};

struct Hello;

impl Handler for Hello {
    fn handle(&self, request: &Request) -> Response {
        let mut response = Response::new(200, b"Hello, Rattlex!\n".to_vec());
        response.header("Content-Type", "text/plain; charset=utf-8");
        response
    }
}

fn main() {
    serve(Config::new("127.0.0.1:8080"), Hello).unwrap();
}
```

The request exposes `method`, the original `target` including any query, and a vector of header pairs. Use `request.header("Host")` for a case-insensitive lookup. A missing field returns an empty string. Applications decide routing and allowed methods. The transport sets Content-Length and omits HEAD bodies.

## Scope and limits

- The server accepts bodyless HTTP/1.1 requests with a Host field. It rejects transfers with bodies, Transfer-Encoding, duplicate headers except Cookie, and more than 100 headers. It closes malformed requests. Keep-alive and pipelining preserve response order.
- Linux epoll handles nonblocking reads and writes. Four workers each accept up to eight queued requests. A full queue returns 503. A slow handler occupies one worker. Response bodies are buffered in memory. Plan for concurrent copies of the largest asset.
- Config defaults to 256 connections, 16 KiB of headers and 30 seconds of inactivity. Set `max_connections`, `max_header_bytes`, `timeout_secs` and `access_log` before calling `serve`. Access logs omit query strings.
- [WebSocket handlers and forwarding](WEBSOCKET.md) support text, binary, control frames and internal IPv4 upstreams. Use a TLS reverse proxy such as Caddy for public HTTPS and WSS.
- AnTT checks the header budget against mathematical addition and checks the syscall wrappers and program safety through the Rattlex toolchain. The protocol semantics are tested separately. This is an early release on a research compiler. Use trusted handlers and a separate unprivileged process.

## Build and test

Clone into a fresh parent directory. Bootstrap installs the compiler at `../rattlex` and local tools under `target/tools/bin`. Use Linux x86-64 with AVX2, Python 3.11+, Bash, GCC, curl, Git, tar and GNU coreutils. Allow at least 16 GiB RAM and 15 GB disk for the initial proof build.

```sh
bash scripts/bootstrap.sh
bash scripts/check.sh
examples/consumer/bazel-bin/consumer 127.0.0.1:8080
```

The consumer replies to ordinary requests with a greeting and echoes messages at `/ws`. Checks include AnTT, unit tests, an independent rpack consumer and a loopback HTTP and WebSocket integration suite. Version tags trigger installation checks and a source release on GitHub.

MIT licensed.
