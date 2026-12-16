#!/bin/zsh
set -eu
CHROME="/Applications/Google Chrome.app/Contents/MacOS/Google Chrome"
PROFILE="$HOME/Library/Application Support/Google/Chrome-VPN"
VM_HOST="__VM_IP__"
VM_PORT="__SOCKS_PORT__"
if ! /usr/bin/nc -z -G 3 "$VM_HOST" "$VM_PORT" >/dev/null 2>&1; then
  /usr/bin/osascript -e 'display alert "虚拟机代理未就绪" message "请先启动 Ubuntu 虚拟机，并确认代理服务和飞连 VPN 的状态。" as warning'
  exit 1
fi
if (( $# == 0 )); then
  set -- chrome://version/
fi
exec "$CHROME" --user-data-dir="$PROFILE" --proxy-server="socks5://$VM_HOST:$VM_PORT" --host-resolver-rules="MAP * ~NOTFOUND, EXCLUDE $VM_HOST" --proxy-bypass-list="<-loopback>" --disable-quic --force-webrtc-ip-handling-policy=disable_non_proxied_udp --no-first-run --no-default-browser-check "$@"
