#!/usr/bin/env python3
"""Production asyncio HTTP/1.1 + SSE reverse proxy (0.0.0.0:8101 -> 127.0.0.1:8100) injecting core_parameters.steering_scale=1.0."""

import asyncio
import json
import signal
import sys

UPSTREAM_HOST = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
UPSTREAM_PORT = int(sys.argv[2]) if len(sys.argv) > 2 else 8100
LISTEN_HOST = sys.argv[3] if len(sys.argv) > 3 else "0.0.0.0"
LISTEN_PORT = int(sys.argv[4]) if len(sys.argv) > 4 else 8101
SCALE = float(sys.argv[5]) if len(sys.argv) > 5 else 1.0


async def read_chunked(reader: asyncio.StreamReader) -> bytes:
    out = bytearray()
    while True:
        size_line = await reader.readline()
        if not size_line:
            break
        size_str = size_line.split(b";", 1)[0].strip()
        if not size_str:
            continue
        size = int(size_str, 16)
        if size == 0:
            # drain trailing headers + CRLF
            while True:
                tr = await reader.readline()
                if tr in (b"", b"\r\n", b"\n"):
                    break
            break
        out.extend(await reader.readexactly(size))
        await reader.readexactly(2)  # trailing CRLF
    return bytes(out)


async def handle_client(client_reader: asyncio.StreamReader, client_writer: asyncio.StreamWriter):
    up_writer = None
    try:
        req_line = await asyncio.wait_for(client_reader.readline(), timeout=30.0)
        if not req_line:
            return
        parts = req_line.decode("latin-1").strip().split()
        if len(parts) < 3:
            return
        method, path, proto = parts[0], parts[1], parts[2]

        headers: list[tuple[str, str]] = []
        content_length = 0
        is_chunked = False
        while True:
            hl = await asyncio.wait_for(client_reader.readline(), timeout=30.0)
            if hl in (b"", b"\r\n", b"\n"):
                break
            line = hl.decode("latin-1").rstrip("\r\n")
            if ":" in line:
                k, v = line.split(":", 1)
                k_s, v_s = k.strip(), v.strip()
                kl = k_s.lower()
                if kl == "content-length":
                    content_length = int(v_s)
                elif kl == "transfer-encoding" and "chunked" in v_s.lower():
                    is_chunked = True
                elif kl not in ("host", "connection", "keep-alive", "proxy-connection"):
                    headers.append((k_s, v_s))

        if is_chunked:
            body = await read_chunked(client_reader)
        elif content_length > 0:
            body = await client_reader.readexactly(content_length)
        else:
            body = b""

        if method == "POST" and body:
            try:
                payload = json.loads(body)
                if isinstance(payload, dict):
                    cp = dict(payload.get("core_parameters") or {})
                    cp.setdefault("steering_scale", SCALE)
                    payload["core_parameters"] = cp
                    body = json.dumps(payload, separators=(",", ":")).encode("utf-8")
                    headers = [(k, v) for k, v in headers if k.lower() != "content-type"]
                    headers.append(("Content-Type", "application/json"))
            except Exception:
                pass

        up_reader, up_writer = await asyncio.wait_for(
            asyncio.open_connection(UPSTREAM_HOST, UPSTREAM_PORT, limit=64 * 1024 * 1024),
            timeout=15.0,
        )
        req_buf = bytearray()
        req_buf.extend(f"{method} {path} HTTP/1.1\r\n".encode("latin-1"))
        req_buf.extend(f"Host: {UPSTREAM_HOST}:{UPSTREAM_PORT}\r\n".encode("latin-1"))
        for k, v in headers:
            req_buf.extend(f"{k}: {v}\r\n".encode("latin-1"))
        if body or method in ("POST", "PUT", "PATCH"):
            req_buf.extend(f"Content-Length: {len(body)}\r\n".encode("latin-1"))
        req_buf.extend(b"Connection: close\r\n\r\n")
        if body:
            req_buf.extend(body)
        up_writer.write(req_buf)
        await up_writer.drain()

        # Relay response headers + stream body immediately with zero buffering for SSE
        status_line = await up_reader.readline()
        if not status_line:
            return
        resp_head = bytearray(status_line)
        while True:
            hl = await up_reader.readline()
            if hl in (b"", b"\r\n", b"\n"):
                resp_head.extend(f"X-Hyperflare-Steering-Scale: {SCALE}\r\n".encode("latin-1"))
                resp_head.extend(b"Connection: close\r\n\r\n")
                break
            kl = hl.decode("latin-1").split(":", 1)[0].strip().lower()
            if kl != "connection":
                resp_head.extend(hl)
        client_writer.write(resp_head)
        await client_writer.drain()

        while True:
            chunk = await up_reader.read(8192)
            if not chunk:
                break
            client_writer.write(chunk)
            await client_writer.drain()
    except (asyncio.CancelledError, ConnectionResetError, BrokenPipeError):
        pass
    except Exception as exc:
        try:
            err = json.dumps({"error": {"message": f"uncensored proxy error: {exc}", "type": "proxy_error"}}).encode("utf-8")
            client_writer.write(
                f"HTTP/1.1 502 Bad Gateway\r\nContent-Type: application/json\r\nContent-Length: {len(err)}\r\nConnection: close\r\n\r\n".encode("latin-1")
                + err
            )
            await client_writer.drain()
        except Exception:
            pass
    finally:
        if up_writer is not None:
            try:
                up_writer.close()
                await up_writer.wait_closed()
            except Exception:
                pass
        try:
            client_writer.close()
            await client_writer.wait_closed()
        except Exception:
            pass


async def main():
    server = await asyncio.start_server(
        handle_client,
        host=LISTEN_HOST,
        port=LISTEN_PORT,
        backlog=256,
        limit=64 * 1024 * 1024,
        reuse_address=True,
    )
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(sig, stop.set)
    print(f"Hyperflare uncensored proxy listening on {LISTEN_HOST}:{LISTEN_PORT} -> {UPSTREAM_HOST}:{UPSTREAM_PORT} (steering_scale={SCALE})", flush=True)
    async with server:
        await stop.wait()


if __name__ == "__main__":
    asyncio.run(main())
