#!/usr/bin/env python3
"""Minimal but robust SOCKS5 proxy (CONNECT only, no auth).

Design notes / why this version:
  - Two dedicated threads per connection (one per direction) instead of a
    single select() loop. A select loop that also calls sendall() can stall
    when one direction blocks, which is exactly what breaks SSH (both peers
    send a KEXINIT at the same instant).
  - The remote socket is put back into blocking mode with NO timeout before
    relaying, so sendall() never raises a spurious socket.timeout mid-session.
  - Reads are looped so partial recv() on the handshake can't mis-parse.
"""
import socket
import struct
import sys
import threading

BUFSIZE = 65536
CONNECT_TIMEOUT = 20


def recvn(sock, n):
    buf = b""
    while len(buf) < n:
        chunk = sock.recv(n - len(buf))
        if not chunk:
            raise ConnectionError("peer closed during handshake")
        buf += chunk
    return buf


def reply(sock, code, atyp=1, addr=b"\x00\x00\x00\x00", port=0):
    sock.sendall(b"\x05" + bytes([code]) + b"\x00" + bytes([atyp]) + addr + struct.pack("!H", port))


def relay(src, dst):
    """Read from src until EOF, writing everything to dst."""
    try:
        while True:
            data = src.recv(BUFSIZE)
            if not data:
                break
            dst.sendall(data)
    except OSError:
        pass
    finally:
        # Half-close so the peer sees EOF, but leave dst readable for the
        # other thread. shutdown() is safe even if the socket is gone.
        try:
            dst.shutdown(socket.SHUT_WR)
        except OSError:
            pass


def handle(conn):
    remote = None
    try:
        conn.settimeout(30)

        ver, nmethods = recvn(conn, 2)
        if ver != 5:
            return
        methods = recvn(conn, nmethods)
        if 0 not in methods:
            reply(conn, 0xFF)
            return
        conn.sendall(b"\x05\x00")  # no auth

        ver, cmd, _rsv, atyp = recvn(conn, 4)
        if ver != 5 or cmd != 1:
            reply(conn, 0x07)  # command not supported
            return

        if atyp == 1:
            host = socket.inet_ntoa(recvn(conn, 4))
        elif atyp == 3:
            ln = recvn(conn, 1)[0]
            host = recvn(conn, ln).decode("utf-8", "ignore")
        elif atyp == 4:
            host = socket.inet_ntop(socket.AF_INET6, recvn(conn, 16))
        else:
            reply(conn, 0x08)  # address type not supported
            return

        port = struct.unpack("!H", recvn(conn, 2))[0]

        try:
            remote = socket.create_connection((host, port), timeout=CONNECT_TIMEOUT)
        except OSError:
            reply(conn, 0x05)  # connection refused
            return

        remote.settimeout(None)
        conn.settimeout(None)

        try:
            bound_ip, bound_port = remote.getsockname()[:2]
            reply(conn, 0x00, 1, socket.inet_aton(bound_ip), bound_port)
        except OSError:
            reply(conn, 0x00)

        up = threading.Thread(target=relay, args=(conn, remote), daemon=True)
        up.start()
        relay(remote, conn)  # downlink runs on this thread
        up.join(timeout=5)
    except OSError:
        pass
    finally:
        for s in (conn, remote):
            if s is not None:
                try:
                    s.close()
                except OSError:
                    pass


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else 1080
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(64)
    print("SOCKS5 listening on 0.0.0.0:%d" % port, flush=True)
    while True:
        try:
            conn, _ = srv.accept()
        except OSError:
            continue
        threading.Thread(target=handle, args=(conn,), daemon=True).start()


if __name__ == "__main__":
    main()
