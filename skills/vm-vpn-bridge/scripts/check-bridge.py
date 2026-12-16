#!/usr/bin/env python3
"""Check SOCKS5 and explicitly supplied TCP targets; never perform SSH login."""

import argparse
import socket
import struct
import sys


def port_number(value):
    try:
        port = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("port must be an integer") from error
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def receive_exact(connection, size):
    result = b""
    while len(result) < size:
        chunk = connection.recv(size - len(result))
        if not chunk:
            raise RuntimeError("proxy closed during SOCKS5 handshake")
        result += chunk
    return result


def open_proxy(host, port, timeout):
    connection = socket.create_connection((host, port), timeout=timeout)
    try:
        connection.sendall(b"\x05\x01\x00")
        if receive_exact(connection, 2) != b"\x05\x00":
            raise RuntimeError("proxy did not accept SOCKS5 no-authentication mode")
    except Exception:
        connection.close()
        raise
    return connection


def connect_target(connection, host, port):
    encoded_host = host.encode("idna")
    if not 1 <= len(encoded_host) <= 255:
        raise ValueError("target host must encode to 1..255 bytes")
    connection.sendall(
        b"\x05\x01\x00\x03" + bytes([len(encoded_host)]) + encoded_host + struct.pack("!H", port)
    )
    version, reply_code, reserved, address_type = receive_exact(connection, 4)
    if version != 5 or reserved != 0:
        raise RuntimeError("invalid SOCKS5 reply header")
    if reply_code != 0:
        raise RuntimeError("SOCKS5 CONNECT failed, reply code %d" % reply_code)
    if address_type == 1:
        receive_exact(connection, 4)
    elif address_type == 3:
        receive_exact(connection, receive_exact(connection, 1)[0])
    elif address_type == 4:
        receive_exact(connection, 16)
    else:
        raise RuntimeError("invalid SOCKS5 bound-address type")
    receive_exact(connection, 2)


def ssh_banner(connection):
    received = b""
    while b"\n" not in received and len(received) < 512:
        chunk = connection.recv(min(256, 512 - len(received)))
        if not chunk:
            break
        received += chunk
    banner = received.split(b"\n", 1)[0].rstrip(b"\r").decode("ascii", "replace")
    if not banner.startswith("SSH-"):
        raise RuntimeError("target did not return an SSH identification line")
    return banner


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm-ip", required=True)
    parser.add_argument("--socks-port", type=port_number, default=1080)
    parser.add_argument("--timeout", type=float, default=5)
    parser.add_argument("--target", nargs=2, action="append", default=[], metavar=("HOST", "PORT"))
    parser.add_argument("--ssh-banner", action="store_true")
    arguments = parser.parse_args()
    if not 0 < arguments.timeout <= 60:
        parser.error("timeout must be greater than zero and at most 60 seconds")
    try:
        targets = [(host, port_number(port)) for host, port in arguments.target]
    except argparse.ArgumentTypeError as error:
        parser.error(str(error))

    try:
        with open_proxy(arguments.vm_ip, arguments.socks_port, arguments.timeout):
            print("PASS proxy %s:%d SOCKS5 no-auth handshake" % (arguments.vm_ip, arguments.socks_port))
    except (OSError, RuntimeError, ValueError) as error:
        print("FAIL proxy: %s" % error, file=sys.stderr)
        return 1

    failures = 0
    for host, port in targets:
        try:
            with open_proxy(arguments.vm_ip, arguments.socks_port, arguments.timeout) as connection:
                connect_target(connection, host, port)
                detail = " " + ssh_banner(connection) if arguments.ssh_banner else ""
                print("PASS target %s:%d CONNECT%s" % (host, port, detail))
        except (OSError, RuntimeError, ValueError) as error:
            failures += 1
            print("FAIL target %s:%d: %s" % (host, port, error), file=sys.stderr)
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
