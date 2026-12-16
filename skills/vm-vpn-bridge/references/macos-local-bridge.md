# macOS 上的 Remote-SSH 加固：独立后台连接与本机回环入口

更新日期：2026-12-14，Asia/Shanghai。

## 目录

- 故障证据与不能下的结论
- 加固后的链路
- 新环境部署步骤
- 验证、恢复与排障
- 回滚与适用边界

## 1. 这次究竟确认了什么

同一台 Mac 上，旧 VS Code 进程发起的 SSH 连接报 `socks5-connect: [Errno 65] No route to host`，而终端通过同一个客体 SOCKS5 入口能拿到目标 SSH 服务标识、匹配主机密钥并进入身份验证。

客体在运行，代理 active/running，已知企业目标路由经 VPN。旧 VS Code 进程中的新窗口也复现失败；完整退出并通过 CLI 重新启动 VS Code 后，目标 SSH 认证与 Remote-SSH 服务建立成功。

需要区分两件事：首次日志还出现了旧远端连接缓存指向不可用转发端口的错误；之后真正新建 SSH 的尝试，则是在访问客体代理之前就报本机路由错误。不能把整个故障简单归结为远端 VS Code Server 崩溃。

**能够确认的故障范围：旧 VS Code 进程及其子进程访问客体的本地网络路径。**

**尚未独立证明的底层原因：macOS 本地网络权限、进程归属/权限缓存、应用网络状态或启动上下文中的哪一项导致了该错误。** 系统日志当时明确记录 VS Code 的本地网络偏好为允许，因此不能声称用户没有打开权限。完整重启和从 CLI 启动同时发生，也不能把两者的作用强行分开。

读取到的主程序与 helper 网络偏好并不完全相同，但涉及内部策略字段；不能把一个名为 `DenyMulticast` 的字段直接当成已证明的 TCP 拒绝。不要修改受保护的 NetworkExtension 偏好文件或全局重置隐私设置。

## 2. 为什么改为独立后台连接

把 VS Code 必须访问的代理地址，从客体 Shared IPv4 改为 Mac 自己的回环地址：

```text
VS Code / 系统 SSH
  │ ProxyCommand → SOCKS5 127.0.0.1:11080
  ▼
用户级 launchd 任务中的独立 ssh 进程
  │ 加密 SSH 连接到 Ubuntu 的管理端口
  │ -L 127.0.0.1:11080:127.0.0.1:1080
  ▼
Ubuntu 原有 SOCKS5 服务 127.0.0.1:1080
  │ 客体侧解析目标域名、建立目标连接
  ▼
飞连 VPN → 用户已授权的企业资源
```

这没有把 SSH 登录跳板机改成企业服务器，也没有改变企业目标的认证方式。只是把到客体的网络连接，从编辑器进程中移到一个独立管理的连接任务中。企业路由、DNS 和权限仍在客体与飞连侧决定。

不用全局代理，不修改 Mac 默认路由，不停用飞连设备合规，不把代理开放到局域网。监听必须是 `127.0.0.1`，不能为图方便改成 `0.0.0.0`。

Chrome VPN 可以继续使用原来的客体代理；本次实际加固只切换了 SSH / Remote-SSH，没有改变已登录的 Chrome 实例。

两条现用入口、日常启动和最新的验证边界见 [当前流程与运维](workflow-and-operations.md)。

## 3. 新环境如何生成与安装

### 3.1 先满足这些条件

- UTM Shared 网络正常，已发现当前客体 IPv4。
- 客体 TCP 22 与 SOCKS5 端口都可达，用户已核对客体 SSH 主机指纹。
- `~/.ssh/feilian_vm` 是该客体的管理身份；已能无交互完成客体 SSH 身份验证。
- 若私钥有口令，由用户先在终端中解锁并加入本机 SSH agent。后台任务不会收集口令，也不会反复尝试密码。
- 本机所选监听端口未被占用；不要杀掉不认识的进程抢端口。

这里的 `11080` 是**新创建并实际验证过的 SSH 本地转发**，不是旧 UTM plist 中未生效的 `11080` 转发条目。

### 3.2 生成配置

在资料根目录运行，先替换示例参数：

```bash
SKILL_DIR="$PWD/skills/vm-vpn-bridge"
VM_IP="192.168.64.2"
VM_USER="vmuser"
OUT="$PWD/generated/local-bridge"
python3 "$SKILL_DIR/scripts/render-configs.py" \
  --vm-ip "$VM_IP" --vm-user "$VM_USER" \
  --socks-port 1080 --local-bridge-port 11080 \
  --target job 10.10.10.10 10000 devuser \
  --output "$OUT"
```

提供 `--local-bridge-port` 时，额外生成 `local.feilian-socks-bridge.plist`，且 SSH 片段中的 `SOCKS5_ADDR` 指向本机回环入口。省略该参数仍可生成原有直连方案，便于比对或在不需要此层的环境中使用。

Chrome 启动器的代理仍指向客体，不因这个 SSH 专用参数而自动改动。

### 3.3 核对并保存客体主机身份

新环境应先按部署指南的管理连接步骤，在客体控制台核对 SSH 公钥指纹并信任该主机。可以从已经核对过的 `known_hosts` 提取记录：

```bash
ssh-keygen -F "$VM_IP" -f "$HOME/.ssh/known_hosts"
```

核对记录不为空且确实属于当前客体后，保存到专用 `~/.ssh/known_hosts_feilian_bridge`。已有同名文件时先核对，不覆盖。只复制主机公钥记录，不复制或打印管理私钥。

模板使用 `StrictHostKeyChecking=accept-new`：已有记录必须匹配，不接受身份变化；尚无记录时会自动首次记录。新环境仍必须完成首次身份核对，不能把自动记录当成独立的信任证明。本次实际部署先保存了与既有客体管理通道和 SSH 公钥扫描一致的公钥。

模板的 `-F /dev/null` 隔离了其他 SSH 配置，避免全局 `ProxyCommand` 或 `ProxyJump` 导致隧道递归使用自己。

### 3.4 注册后台连接

先检查没有同名任务和需保留的同名文件。以下面向尚未安装该任务的新环境：

```bash
mkdir -p "$HOME/Library/Logs/FeilianBridge" "$HOME/Library/LaunchAgents"
chmod 700 "$HOME/Library/Logs/FeilianBridge"
cp "$OUT/local.feilian-socks-bridge.plist" "$HOME/Library/LaunchAgents/"
chmod 600 "$HOME/Library/LaunchAgents/local.feilian-socks-bridge.plist"
plutil -lint "$HOME/Library/LaunchAgents/local.feilian-socks-bridge.plist"
launchctl bootstrap "gui/$(id -u)" \
  "$HOME/Library/LaunchAgents/local.feilian-socks-bridge.plist"
launchctl print "gui/$(id -u)/local.feilian-socks-bridge"
```

不要同时在终端和 launchd 中启动多个占同一端口的隧道。

任务设置 `RunAtLoad=true`、`KeepAlive=true` 和 15 秒启动节流。SSH 通过 `ServerAliveInterval=20`、`ServerAliveCountMax=3` 检测长期无响应，并通过 `ExitOnForwardFailure=yes` 防止本地端口没成功监听时假装已就绪。

`ExitOnForwardFailure` 不验证最终企业目标，也不保证客体的 SOCKS5 服务已经能处理请求；必须继续做完整 SOCKS5 检查。

### 3.5 先验证，再切换 SSH 片段

```bash
python3 "$SKILL_DIR/scripts/check-bridge.py" \
  --vm-ip 127.0.0.1 --socks-port 11080 \
  --target localhost 22 --ssh-banner
python3 "$SKILL_DIR/scripts/check-bridge.py" \
  --vm-ip 127.0.0.1 --socks-port 11080 \
  --target 10.10.10.10 10000 --ssh-banner
```

第二个目标必须替换为实际授权资源。随后备份并合并生成的 SSH 片段，检查 `ssh -G job` 的 `proxycommand`，确认包含 `SOCKS5_ADDR=127.0.0.1:11080`。

现有 SSH 会话不会因为配置文件变化就重新读取代理设置，可以继续工作；新建立的连接才切换到新路径。

Remote-SSH 可能复用已经运行的旧 SSH 进程，看到新窗口成功不能当成新代理生效的证据。核对新桥接客户端的 TCP 连接是否指向 `127.0.0.1:11080`。必要时只清理目标别名对应的派生连接缓存，让新窗口重新建立连接；不要删除整个用户配置、远端 Server 或终止已有工作会话。

## 4. 已验证与未验证的恢复能力

本次实际验证了本机入口的 SOCKS5 握手和三个原有企业 SSH 目标的服务标识。还在新隧道没有工作客户端时，仅结束它的后台 SSH 进程，观察到 launchd 自动生成新进程并恢复 SOCKS5 入口。

不要在有业务客户端使用隧道时重复这个故障注入测试，否则会中断它们。恢复测试只证明后台进程退出后能重建，不能宣传为虚拟机重启、睡眠唤醒或所有网络故障都已测试通过。

自动重建不会让已经断开的 TCP 会话复活；VPN 或客体重启后，Remote-SSH 仍可能需要重连与重新认证。客体 DHCP 地址变化、主机密钥变化、管理私钥未解锁、目标未授权、代理服务停用都需要单独处理。

## 5. 排障与回滚

```bash
launchctl print "gui/$(id -u)/local.feilian-socks-bridge"
lsof -nP -iTCP:11080 -sTCP:LISTEN
tail -n 40 "$HOME/Library/Logs/FeilianBridge/ssh-bridge.log"
```

只有端口监听但 SOCKS5 不通时，检查客体服务；没有监听时检查任务状态、主机身份、管理密钥、网关与客体 IP。只查看有限日志，内部地址不上传公开 GitHub；长期使用留意日志大小。

回滚时先确认可以中断使用该隧道的连接，然后卸载任务并恢复备份中的 ProxyCommand：

```bash
launchctl bootout "gui/$(id -u)/local.feilian-socks-bridge"
```

若不再需要登录启动，随后移除这个任务自己的 plist；不用删除整个 LaunchAgents、`.ssh` 或普通浏览器数据。保留管理私钥，专用主机公钥文件也不必清空。

这项加固移除了 VS Code 直接访问客体 Shared IPv4 的依赖，但不承诺网络永远不掉线，更不改变企业权限或设备合规要求。

## 6. 外部资料入口

- [Apple：Understanding local network privacy](https://developer.apple.com/documentation/technotes/tn3179-understanding-local-network-privacy)
- [OpenSSH ssh_config 手册](https://man.openbsd.org/ssh_config)
- macOS 本机 `man launchd.plist` 中的 `KeepAlive` 和 `ThrottleInterval`。

外部资料用于核对一般机制，不能替代本机故障证据。本次重建与恢复结论来自实际连接和任务进程检查。
