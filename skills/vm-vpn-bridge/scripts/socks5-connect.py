#!/usr/bin/env python3
"""SSH ProxyCommand wrapper: relay stdio over SOCKS5 to %h:%p.

Usage (in ~/.ssh/config):
    ProxyCommand ~/.ssh/socks5-connect.py %h %p

Reads target from argv, SOCKS5 endpoint from $SOCKS5_ADDR
(default 127.0.0.1:11080). Pure stdlib, no dependencies.
"""
import os
import socket
import struct
import sys
import threading

SOCKS_HOST, SOCKS_PORT = os.environ.get(
    "SOCKS5_ADDR", "127.0.0.1:11080"
).rsplit(":", 1)
SOCKS_PORT = int(SOCKS_PORT)


def socks_connect(target_host, target_port):
    s = socket.create_connection((SOCKS_HOST, SOCKS_PORT), timeout=20)
    s.settimeout(None)

    # greeting: version 5, 1 method (no auth)
    s.sendall(b"\x05\x01\x00")
    resp = recvn(s, 2)
    if resp[0] != 5 or resp[1] != 0:
        raise RuntimeError(f"SOCKS5 handshake rejected: {resp!r}")

    # CONNECT request, using DOMAINNAME so remote side resolves
    host_b = target_host.encode()
    req = b"\x05\x01\x00\x03" + bytes([len(host_b)]) + host_b
    req += struct.pack(">H", target_port)
    s.sendall(req)

    head = recvn(s, 4)
    if head[0] != 5:
        raise RuntimeError(f"bad SOCKS version in reply: {head!r}")
    if head[1] != 0:
        raise RuntimeError(f"SOCKS5 connect failed, code={head[1]}")
    atyp = head[3]
    if atyp == 1:
        recvn(s, 4)
    elif atyp == 3:
        recvn(s, recvn(s, 1)[0])
    elif atyp == 4:
        recvn(s, 16)
    recvn(s, 2)  # bound port
    return s


def recvn(s, n):
    buf = b""
    while len(buf) < n:
        chunk = s.recv(n - len(buf))
        if not chunk:
            raise RuntimeError("SOCKS5 peer closed early")
        buf += chunk
    return buf


def pump(src, dst_fd):
    try:
        while True:
            data = src.recv(65536)
            if not data:
                break
            os.write(dst_fd, data)
    except Exception:
        pass
    finally:
        try:
            os.close(dst_fd)
        except Exception:
            pass


def main():
    if len(sys.argv) < 3:
        sys.stderr.write("usage: socks5-connect.py <host> <port>\n")
        return 2
    host, port = sys.argv[1], int(sys.argv[2])
    try:
        sock = socks_connect(host, port)
    except Exception as exc:
        sys.stderr.write(f"socks5-connect: {exc}\n")
        return 1

    stdin_fd = sys.stdin.fileno()
    stdout_fd = sys.stdout.fileno()

    t = threading.Thread(target=pump, args=(sock, stdout_fd), daemon=True)
    t.start()

    try:
        while True:
            data = os.read(stdin_fd, 65536)
            if not data:
                break
            sock.sendall(data)
    except Exception:
        pass
    finally:
        try:
            sock.shutdown(socket.SHUT_WR)
        except Exception:
            pass
    t.join(timeout=3)
    return 0


if __name__ == "__main__":
    sys.exit(main())
