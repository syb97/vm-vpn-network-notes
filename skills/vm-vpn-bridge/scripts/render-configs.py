#!/usr/bin/env python3
"""Render reviewable VM VPN configs into a new directory, without installing."""

import argparse
import ipaddress
from pathlib import Path
import re
import shlex
import shutil
import sys
from xml.sax.saxutils import escape


def port_number(value):
    try:
        port = int(value)
    except ValueError as error:
        raise argparse.ArgumentTypeError("port must be an integer") from error
    if not 1 <= port <= 65535:
        raise argparse.ArgumentTypeError("port must be between 1 and 65535")
    return port


def validate_name(value, label):
    if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", value):
        raise ValueError("%s must be a simple name without spaces or shell syntax" % label)
    return value


def validate_host(value):
    try:
        ipaddress.ip_address(value)
    except ValueError:
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.-]*", value):
            raise ValueError("target host must be an IP address or a simple DNS name")
    if len(value.encode("ascii")) > 255:
        raise ValueError("target host is too long for SOCKS5")
    return value


def command_path(value, label):
    resolved = str(Path(value).expanduser().absolute())
    if any(character in resolved for character in ("\n", "\r", "\x00", "%")):
        raise ValueError("%s contains unsupported path characters" % label)
    return shlex.quote(resolved)


def render_configs(arguments):
    address = ipaddress.ip_address(arguments.vm_ip)
    if address.version != 4:
        raise ValueError("this Shared-network recipe expects the VM IPv4 address")
    validate_name(arguments.vm_user, "VM user")
    if not arguments.vm_name.strip() or any(character in arguments.vm_name for character in ("\x00", "\n", "\r")):
        raise ValueError("VM name must be a nonempty single-line name")

    mac_home = Path(arguments.mac_home).expanduser().absolute()
    bridge_command = command_path(mac_home / ".ssh/socks5-connect.py", "Mac home")
    python_command = command_path(arguments.python, "Python interpreter")
    socks_host = "127.0.0.1" if arguments.local_bridge_port else str(address)
    socks_port = arguments.local_bridge_port or arguments.socks_port
    proxy_command = "env SOCKS5_ADDR=%s:%d %s %s %%h %%p" % (
        socks_host,
        socks_port,
        python_command,
        bridge_command,
    )
    target_blocks = []
    aliases = {"feilian-vm", "feilian"}
    for alias, host, port_text, user in arguments.target:
        validate_name(alias, "SSH alias")
        validate_name(user, "SSH user")
        validate_host(host)
        port = port_number(port_text)
        if alias in aliases:
            raise ValueError("duplicate or reserved SSH alias: %s" % alias)
        aliases.add(alias)
        target_blocks.append(
            "Host %s\n"
            "    HostName %s\n"
            "    Port %d\n"
            "    User %s\n"
            "    ProxyCommand %s\n"
            "    ForwardAgent no\n"
            "    StrictHostKeyChecking ask\n"
            "    ServerAliveInterval 30\n"
            "    ServerAliveCountMax 3\n"
            % (alias, host, port, user, proxy_command)
        )

    skill_dir = Path(__file__).resolve().parent.parent
    replacements = {
        "__VM_IP__": str(address),
        "__VM_USER__": arguments.vm_user,
        "__VM_NAME_XML__": escape(arguments.vm_name),
        "__MAC_HOME_XML__": escape(str(mac_home)),
        "__LOCAL_BRIDGE_PORT__": str(arguments.local_bridge_port or ""),
        "__BRIDGE_KNOWN_HOSTS_OPTION_XML__": escape(
            "UserKnownHostsFile=" + shlex.quote(str(mac_home / ".ssh/known_hosts_feilian_bridge"))
        ),
        "__SOCKS_PORT__": str(arguments.socks_port),
        "__TARGET_BLOCKS__": "\n".join(target_blocks),
    }
    templates = {
        "ssh-config.fragment": "ssh-config.template",
        "pysocks.service": "pysocks.template.service",
        "local.feilian-vm.autostart.plist": "autostart.template.plist",
        "Chrome VPN.app/Contents/Info.plist": "Chrome-VPN-Info.template.plist",
        "Chrome VPN.app/Contents/MacOS/launch": "chrome-vpn-launch.template.zsh",
    }
    if arguments.local_bridge_port:
        templates["local.feilian-socks-bridge.plist"] = "ssh-socks-bridge.template.plist"
    rendered_files = {}
    for destination, template_name in templates.items():
        content = (skill_dir / "assets" / template_name).read_text(encoding="utf-8")
        for token, replacement in replacements.items():
            content = content.replace(token, replacement)
        if re.search(r"__[A-Z][A-Z_]*__", content):
            raise ValueError("unresolved template token in %s" % template_name)
        rendered_files[destination] = content

    output = Path(arguments.output).expanduser().absolute()
    output.mkdir(mode=0o700, parents=True, exist_ok=False)
    for relative_path, content in rendered_files.items():
        destination = output / relative_path
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")
    for script_name in ("socks5-connect.py", "pysocks5-v2.py"):
        shutil.copyfile(skill_dir / "scripts" / script_name, output / script_name)
        (output / script_name).chmod(0o755)
    (output / "Chrome VPN.app/Contents/MacOS/launch").chmod(0o755)
    (output / "ssh-config.fragment").chmod(0o600)
    print("Generated review-only configs in %s" % output)
    print("No system settings, SSH files, services or applications were installed.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vm-ip", required=True)
    parser.add_argument("--vm-user", required=True)
    parser.add_argument("--vm-name", default="FeiLian-Ubuntu")
    parser.add_argument("--socks-port", type=port_number, default=1080)
    parser.add_argument("--local-bridge-port", type=port_number, help="route SSH through a managed loopback forwarder on this port")
    parser.add_argument("--mac-home", default=str(Path.home()))
    parser.add_argument("--python", default=sys.executable)
    parser.add_argument("--target", nargs=4, action="append", default=[], metavar=("ALIAS", "HOST", "PORT", "USER"))
    parser.add_argument("--output", required=True)
    arguments = parser.parse_args()
    try:
        render_configs(arguments)
    except (OSError, ValueError, argparse.ArgumentTypeError) as error:
        parser.exit(1, "render-configs: %s\n" % error)
    return 0


if __name__ == "__main__":
    sys.exit(main())
