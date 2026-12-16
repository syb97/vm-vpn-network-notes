# 当前流程与日常运维

本文描述可复现的参考方案；[架构和实测基线](architecture-and-baseline.md)保留初始直连方案。真实目标、账号和个人路径不在公开文档中；需要记录时保存在自己的本地 `.private/`。

## 1. 要实现什么，不实现什么

- 独立的本地 Chrome 可以访问虚拟机网络可达、且用户获授权的网站。
- 本地系统 SSH 和 VS Code Remote-SSH 可以登录虚拟机网络可达、且用户有登录权限的服务器。
- 普通 Chrome、Mac 默认路由与全局代理保持原样；不是把 Mac 所有流量接入企业 VPN。
- 企业 VPN 的登录、MFA、设备合规与资源授权仍由企业客户端和服务端负责。本方案不绕过这些限制。

SOCKS5 相当于让虚拟机代为建立指定 TCP 连接。它不是远程桌面，也不是把所有 IP 自动变成 Mac 可直连地址。

## 2. 两条入口，共用一个客体出口

```text
本地 Chrome VPN（独立 Chrome 实例）
  └─ SOCKS5 → VM_IP:1080 ──────────────────────────────┐
                                                       │
本地系统 ssh / VS Code Remote-SSH                       │
  └─ ProxyCommand → socks5-connect.py                   │
       └─ SOCKS5 → 127.0.0.1:11080                      │
            └─ launchd 管理的 SSH 本地转发              │
                 └─ SSH → VM_IP:22                     │
                      └─ 客体 127.0.0.1:1080 ──────────┤
                                                       ▼
                                       客体 pysocks.service
                                       解析目标域名、连接目标
                                                       │
                                    客体路由 / DNS / 飞连 VPN
                                                       │
                                               授权网站或 SSH
```

`VM_IP` 是 Shared 网卡地址，不是飞连分配的隧道地址。本机 `11080` 与客体 `1080` 是两层入口，数值只是当前约定，可以按新环境调整。

### 2.1 浏览器链路

`Chrome VPN.app` 是自制启动器，不是 Chrome VPN 扩展。它调用已经安装的 Google Chrome，使用独立目录 `~/Library/Application Support/Google/Chrome-VPN`。当前直接连接客体 SOCKS5，没有经过 Mac 的 SSH 回环桥接。

启动参数的用途：

| 参数 | 用途与边界 |
| --- | --- |
| `--user-data-dir` | 与普通 Chrome 隔离进程和资料；仍须保护该目录中的登录状态 |
| `--proxy-server=socks5://VM_IP:1080` | 需要代理的连接交给客体；不是系统全局代理 |
| `--host-resolver-rules="MAP * ~NOTFOUND, EXCLUDE VM_IP"` | 配合 SOCKS5 让目标域名由代理侧解析，避免普通本地目标解析 |
| `--proxy-bypass-list="<-loopback>"` | 取消浏览器对回环地址的默认绕过；此实例中的 localhost 不应当作 Mac 本地服务 |
| `--disable-quic` | 禁用 QUIC；当前代理只支持 TCP CONNECT |
| `--force-webrtc-ip-handling-policy=disable_non_proxied_udp` | 限制非代理 UDP；不是完整浏览器防泄漏审计 |

启动器的端口预检只证明 `VM_IP:1080` 可建立 TCP 连接。打开企业页面、域名解析和页面认证必须另验。修改参数后要正常关闭并重开这个独立实例，已有进程可能继续使用旧参数。

### 2.2 SSH / Remote-SSH 链路

目标的 `HostName`、`Port`、`User` 仍然是企业目标，不应改成客体账号。`ProxyCommand` 只替 SSH 提供到目标的字节通道：

```sshconfig
Host job
    HostName 10.10.10.10
    Port 10000
    User devuser
    ProxyCommand env SOCKS5_ADDR=127.0.0.1:11080 /path/to/python3 /path/to/socks5-connect.py %h %p
    ForwardAgent no
    StrictHostKeyChecking ask
    ServerAliveInterval 30
    ServerAliveCountMax 3
```

以上路径和目标仅作示意，使用生成器得到可用路径，不直接复制占位路径。企业目标通过自身的 SSH 主机密钥与账号验证；客体管理密钥只用于后台隧道，不能替代企业服务器身份。

独立任务 `local.feilian-socks-bridge` 的关键设置：

- `-L 127.0.0.1:11080:127.0.0.1:1080`：只允许本机访问入口，后面的地址由 SSH 服务端在客体侧连接。
- `-F /dev/null`：不继承用户的代理配置，避免隧道递归使用自己。
- `BatchMode=yes`：后台不弹出密码提示；必须先让管理密钥能够无交互使用。
- 专用 `known_hosts_feilian_bridge`：先核对客体身份；`accept-new` 的首次自动记录不是独立身份验证。
- SSH keepalive 与 launchd `KeepAlive`：检测 SSH 通道长时间无响应、在进程退出后重建；不是企业 VPN 健康检查。

配置更新只影响新连接。VS Code 可能复用旧 SSH 进程，不能以“新开一个窗口”证明新路径已生效。以实际 TCP 连接指向 `127.0.0.1:11080` 为准。

### 2.3 为什么没有配置 Mac 全局 VPN

目标连接在客体里建立，客体的路由决定走企业隧道还是普通出口；Mac 只需要能访问 Shared 网络上的客体。HTTP 代理设置不能代替 SSH 的 `ProxyCommand`，也不能用 `ping` 的结果判断 TCP SOCKS5 链路。

客体 SOCKS5 不做“VPN 是否已登录”的策略检查。VPN 断开时它仍可能走客体普通路由；本方案没有实现全流量 kill switch，不应宣称所有请求必然经过企业隧道。

## 3. 新电脑按什么顺序重建

完整命令见[从零部署手册](new-environment.md)，执行次序如下：

| 阶段 | 在哪里 | 完成标准 |
| --- | --- | --- |
| 1. 条件与参数 | Mac / 企业 IT | ARM64 客户端与虚拟机使用获准，目标资源明确 |
| 2. 创建客体 | UTM / Ubuntu | Shared IPv4 已发现，不复制已登录镜像 |
| 3. 管理连接 | Mac → 客体 | SSH 主机指纹核对、专用公钥登录可用 |
| 4. 生成待审配置 | Mac | `render-configs.py` 输出到新目录，尚未安装 |
| 5. 代理服务 | Ubuntu | 限制来源、低权限运行，SOCKS5 握手通过 |
| 6. 飞连登录 | Ubuntu 桌面 | 用户完成认证，确认授权目标路由与 DNS |
| 7. 浏览器 | Mac | 独立 Chrome 打开一个授权页面并完成页面认证 |
| 8. 回环桥接 | Mac | 验证客体身份后注册 launchd，11080 只监听回环 |
| 9. SSH 配置 | Mac | 合并目标块，系统 SSH 完成企业目标认证 |
| 10. 编辑器 | VS Code | 新连接使用正确入口，远程文件和终端实际可用 |
| 11. 可选自启动 | 两端 | 分别验证 VM、服务、VPN；保存工作后再测重启 |

脚本只自动生成配置和检测指定连接，不自动安装飞连、不输入账号、不整份覆盖 SSH 配置。这样可保留人工确认的安全边界，而不是提供一个未经审查就改变整台电脑的一键安装器。

## 4. 平时启动、检查和收工

### 4.1 启动顺序

1. 在 UTM 启动客体，确认 Shared IPv4 没变。
2. 在 Ubuntu 中打开飞连，由用户确认已连接及授权状态。
3. Mac 检查客体代理和本机桥接；如果 VPN 未登录，不因为端口开放就打开大量企业应用。
4. 打开 Chrome VPN，以及使用企业目标别名的 VS Code Remote-SSH。

launchd 可以在客体尚未启动时重试建立管理连接，但不负责登录 VPN。不要在终端再启动另一个占用相同本机端口的隧道。

### 4.2 每层检查什么

从资料根目录在 Mac 执行，先替换示例参数：

```bash
SKILL_DIR="$PWD/skills/vm-vpn-bridge"
VM_IP="192.168.64.2"
TARGET_HOST="10.10.10.10"
TARGET_PORT="10000"

# 客体 SOCKS5：这是浏览器正在使用的入口
python3 "$SKILL_DIR/scripts/check-bridge.py" \
  --vm-ip "$VM_IP" --socks-port 1080

# 本机入口：这是新 SSH / Remote-SSH 连接使用的入口
python3 "$SKILL_DIR/scripts/check-bridge.py" \
  --vm-ip 127.0.0.1 --socks-port 11080 \
  --target "$TARGET_HOST" "$TARGET_PORT" --ssh-banner

launchctl print "gui/$(id -u)/local.feilian-socks-bridge"
lsof -nP -iTCP:11080 -sTCP:LISTEN
ssh -G job | grep -E '^(hostname|port|user|proxycommand) '
```

只检查用户已知且获授权的目标；banner 成功不等于 SSH 已登录。最后交互执行 `ssh job`，再实际验收 VS Code 的远程目录与终端。

若检查网页，在 Mac 用授权 URL 执行：

```bash
curl --proxy "socks5h://$VM_IP:1080" \
  --connect-timeout 5 --max-time 20 \
  -I "https://internal.example.corp/"
```

占位域名不可直接验收。HTTP 401/403、HEAD 的 405 和证书错误须与连接失败区分；不要永久关闭证书验证。内部域名应在客体用 `getent ahosts` 单独核实。

### 4.3 收工与维护

先保存远程编辑和终端任务，正常断开应用，再断开 VPN 或关闭客体。关闭 VPN / 客体会影响现有目标连接，不能当作无损操作。

修改客体 systemd 服务文件后，必须分清两步：

```bash
# Ubuntu；仅在已授权配置变更的维护窗口执行
sudo systemctl daemon-reload
systemctl show pysocks -p NeedDaemonReload -p ActiveState -p SubState
# 若需要让新的 ExecStart / User 等运行参数生效，保存工作后再执行：
sudo systemctl restart pysocks
```

`daemon-reload` 更新 systemd 对配置的认识，不会自动替换正在运行的代理进程。重启代理会断开现有连接；重启后重新做两个入口及目标连接的检查。

## 5. 故障如何少走弯路

| 现象 | 优先排查 |
| --- | --- |
| 直连客体代理与本机入口都失败 | 客体是否运行、Shared IP、SSH / SOCKS 服务 |
| 客体入口正常，本机入口失败 | launchd、管理密钥、客体主机密钥、本机端口占用 |
| 两个入口握手成功，企业目标失败 | 飞连登录、目标路由、企业 DNS、授权和目标服务 |
| IP 目标正常，内部域名失败 | 客体解析链路，不能只检查 Mac DNS |
| 系统 SSH 正常，VS Code 失败 | 实际 SSH 配置、复用的旧连接、Remote-SSH 日志与 Server |
| SSH banner 正常，登录失败 | 目标账号、认证方式、主机身份；不是更换代理的理由 |
| 页面返回 403 或 HTTPS 证书错误 | 企业页面权限 / 证书信任，不能关闭安全检查掩盖 |
| 睡眠 / 重启后失败 | 重新发现客体地址，分别复查服务、桥接和 VPN 状态 |

详见[分层排障](troubleshooting.md)。未获准的恢复操作、反复身份验证失败或企业合规问题，应停止并由用户或 IT 处理。

### 5.1 一次 Remote-SSH 故障能得出什么结论

2026-12-14 的记录显示，旧 VS Code 进程曾在访问客体代理时报 `No route to host`，但同一时期终端的客体代理和企业 SSH 检查正常；重启编辑器后恢复。旧连接缓存 / askpass 错误也是当时观察到的现象。

这支持“问题位于编辑器侧连接路径或进程状态”，不支持宣布已经证明某个 macOS 权限缺陷；重启和重新启动方式一起变化，无法独立分离原因。新的本机回环入口减少编辑器直接访问客体网络的依赖，后台桥接在进程退出时能重建，但不能保证 VM、VPN、DHCP 和企业服务永不故障。

不要把桥接进程自动重建等同于业务会话不断线。测试重启、结束隧道或清理连接缓存前，先保存工作，并确认不会中断用户正在使用的会话。

## 6. 本次复核：证据与未完成验收

| 项目 | 2026-12-14 状态 |
| --- | --- |
| UTM 客体 | 已启动；Ubuntu 24.04.5 LTS ARM64；飞连包 3.2.16，仅记录实测版本 |
| 客体 SSH / SOCKS5 | enabled / active；当前服务仍以 root 运行，公开的新模板改用低权限身份 |
| 直接客体入口 | SOCKS5 握手和已配置授权目标的 SSH banner 通过 |
| 本机回环入口 | launchd running，只有 `127.0.0.1:11080` 监听；授权目标检查通过 |
| 客体企业路由 | 已知授权目标走飞连隧道；未扩展到其他网段 |
| DNS | `/etc/resolv.conf` 指向本地 stub；未用真实企业域名完成解析验收 |
| Chrome | 启动脚本与实际参数一致；观察到到客体 1080 的 TCP 连接，未重新登录企业网页 |
| 新 SSH 配置 | 目标别名解析到本机 SOCKS5 入口；旧工作连接仍可能使用直接客体入口 |
| 新 Remote-SSH 路径 | 之前已到达目标密码提示；本次未替用户完成企业认证或远程目录验收 |
| 自动恢复 | 此前仅验证空闲桥接进程退出后能重建；睡眠、客体重启和 VPN 自动登录未完整验证 |
| systemd 配置一致性 | `NeedDaemonReload=yes`，磁盘 unit 与已加载定义不一致；未在此次文档任务中重载或重启 |

最后一项是需要维护的真实隐患，但目前代理仍正常，不能把它认定为先前 VS Code 故障的根因。实际来源限制与企业防火墙策略未完成全面审计；无认证代理的暴露面仍需用户确认。

## 7. 发布与安全边界

- 不上传 `.private/`、`generated/`、私钥、完整日志、浏览器 profile、企业安装包或已登录 VM。
- 客体代理无认证、仅 TCP CONNECT；当前源码有简单线程模型、有限错误诊断等限制，不作为生产级多用户网关。
- SSH stdio 客户端是现用快照，不能当作完整健壮性审计：握手后的等待与输出处理仍有改进空间。排障优先使用带超时的检查工具，不让挂起连接无限重试。
- Shared 网络不等于已证明只有 Mac 可访问。新部署必须确认来源限制；本机回环入口也不限制同一 Mac 上其他进程。
- 公共资料使用示例目标；真实配置放本地受限目录。忽略文件不加密数据，也不保护手动强制上传。
- 先使用公开文件白名单导出，再人工复核公开文件内容。具体步骤见资料根目录 `docs/github-publication.md`。

## 8. 官方资料

下列是接口与概念的官方入口，不保证新环境 UI、版本或企业策略与本机一致：

- [Chromium SOCKS 代理说明](https://www.chromium.org/developers/design-documents/network-stack/socks-proxy/)
- [VS Code Remote-SSH](https://code.visualstudio.com/docs/remote/ssh)
- [OpenSSH ssh_config 手册](https://man.openbsd.org/ssh_config)
- [UTM 文档入口](https://docs.getutm.app/)

客户端版本与合规要求以企业认可的渠道为准，不从这里推断“最新”版本。
