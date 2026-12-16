# 分层检查与排障

## 目录

- 按链路层定位
- 代理端口与 SOCKS5 错误
- DNS、VPN、HTTP 和 SSH 的区别
- Chrome 与 Remote-SSH 专项问题
- 地址变化、自启动与回滚

## 1. 先判断哪一层失败

不要一遇到错误就重装 UTM、关闭防火墙或绕过代理。先按顺序检查，上一层失败就停在那里。

| 层 | 检查 | 成功只能说明什么 |
| --- | --- | --- |
| 1. 虚拟机 | UTM 显示运行，客体有 Shared IPv4 | 客体已启动、有网络配置 |
| 2. 管理网络 | Mac 到 `VM_IP:22`，核对主机密钥后 SSH | Mac 能访问与管理客体 |
| 3. 代理监听 | Mac 到 `VM_IP:1080` | 端口可达，不代表 VPN 连上 |
| 4. SOCKS5 握手 | `check-bridge.py --vm-ip ...` | 端口是可用的无认证 SOCKS5 服务 |
| 5. 客体侧基础连接 | 经 SOCKS5 到 `localhost:22` | 客体代理能连接一个客体侧域名目标 |
| 6. 企业路由 / DNS | 客体 `ip route get`、`getent ahosts` | 指定目标按预期路由与解析 |
| 7. 企业 TCP | 指定目标的 SOCKS5 CONNECT / SSH banner | 指定目标端口可达 |
| 8. 认证与应用 | SSH 登录、网页授权、远程目录和终端 | 对应应用实际可用 |

检测脚本只检查用户提供的目标，不做 SSH 登录、网段发现或企业资源扫描。

## 2. VM_IP 或 TCP 端口不通

**Ubuntu：**

```bash
ip -4 -brief address
ip route show default
systemctl status ssh --no-pager
systemctl status pysocks --no-pager
ss -lnt | grep -E ':(22|1080)\b'
```

**Mac：**

```bash
route -n get "$VM_IP"
nc -z -G 3 "$VM_IP" 22
nc -z -G 3 "$VM_IP" 1080
```

常见原因：虚拟机未启动、DHCP 地址变化、网络模式不是 Shared、服务没安装/启动、监听错了地址、来源被防火墙阻止。

只监听 `127.0.0.1:1080` 时，Mac 不能通过客体网卡直连。这个方案的现用源码监听 `0.0.0.0`，必须配合限制来源；不要用「开放所有来源」替代排查。

旧 UTM 转发条目中的 `11080`、`12222` 不通时，先确认是不是在使用已过时的入口。当前浏览器直接连接客体；新的 SSH 架构使用独立 SSH 任务真正监听 `127.0.0.1:11080`，不要与旧转发混淆。若客体入口正常而本机入口失败，按 [macOS 本机桥接](macos-local-bridge.md) 检查 launchd、端口占用、管理密钥和客体主机身份。

## 3. 代理服务起不来

**Ubuntu：**

```bash
systemctl cat pysocks
systemctl show pysocks -p ActiveState -p SubState -p User -p NRestarts
sudo journalctl -u pysocks -n 60 --no-pager
ls -l /usr/local/bin/pysocks5-v2.py
getent passwd nobody
getent group nogroup
```

如果 `systemctl cat` 提示磁盘 unit 已变化，检查 `systemctl show pysocks -p NeedDaemonReload`。维护时由用户授权执行 `sudo systemctl daemon-reload`，它更新已加载的服务定义，不会自动让正在运行的代理换用新的 User 或 ExecStart；需要生效时再保存工作并重启服务，重新验证连接。不在纯排障记录任务中擅自重启，不将该提示直接认定为企业连接失败的根因。

确认 Python 路径、脚本路径和端口正确。模板的低权限用户必须能读取脚本，且端口未被其他服务占用。非 Ubuntu 系统可能没有 `nogroup`，不要因此默认改成 root，应选择适当账户。

读取日志只取与本服务相关的有限片段。日志可能含内部地址，不把完整日志上传到公共 GitHub。

## 4. SOCKS5 握手失败

| 现象 | 优先检查 |
| --- | --- |
| TCP 超时 / refused | Shared 通路、监听端口、防火墙 |
| 返回不是 SOCKS5 | 连接了 HTTP 代理、SSH 或其他服务端口 |
| 认证方法被拒绝 | 当前客户端/检测脚本只支持无认证 SOCKS5 |
| CONNECT 超时 | 客体对目标的路由、VPN、目标端口或 DNS |
| SOCKS reply 5 | 现用源码把多种目标连接错误映射为 5；不只表示服务器主动拒绝 |
| SOCKS reply 7 / 8 | 代理命令或地址类型不支持 |

本代理只支持 TCP CONNECT，不支持 UDP ASSOCIATE。不要期待它转发任意 VPN 流量、QUIC、UDP DNS 或其他 UDP 应用。

## 5. 代理正常，企业资源不通

在客体检查飞连界面是否显示已连接、资源是否被授权。随后对用户指定目标检查：

```bash
ip route get TARGET_IP
getent ahosts TARGET_DOMAIN
cat /etc/resolv.conf
resolvectl status
```

`TARGET_IP` / `TARGET_DOMAIN` 必须替换为实际授权目标。只发现 `utun` 网卡或 `nameserver 127.0.0.1` 不足以证明企业 DNS 与路由可用。

不要改写系统 DNS 去绕开企业策略，不因为某个资源未授权就借用别人的设备或会话。合规、SSO 与权限问题由用户或 IT 处理。

若客体能访问而 Mac 代理请求不通，重点检查代理地址、CONNECT 的目标端口和客体服务日志；若客体自己都访问不了，先修 VPN / DNS / 权限，不改 Chrome。

## 6. DNS 与 curl

使用 `socks5h://`，不要误把客户端预先解析的 IP 当作企业 DNS 成功的证据。

```bash
curl --proxy "socks5h://$VM_IP:1080" \
  --connect-timeout 5 --max-time 20 -I "https://TARGET_DOMAIN/"
```

HTTP 401/403、SSO 跳转、证书错误与 TCP 失败是不同问题。HEAD 不被支持时用服务允许的轻量方法测试。不要永久关闭 HTTPS 证书验证。

Mac 的普通 `nslookup` 失败不一定说明代理侧解析失败；反过来，Mac 能解析也不说明企业 DNS 已通过客体使用。

## 7. Chrome VPN 与普通 Chrome 混到一起

打开 `chrome://version/`，确认命令行里有独立 `--user-data-dir` 和当前 `--proxy-server`。

如果只打开普通 Chrome 的新窗口，通常是启动命令或配置目录没分开。只关闭对应独立实例再重新启动，不强制关闭全部浏览器。

修改启动器后，已有 Chrome-VPN 进程可能继续使用旧参数。不要以「脚本里的地址已改」当作浏览器实际参数已更新。

需要检查的其他项目：

- 客体 DHCP 地址是否变化。
- Chrome 实际安装路径是否与启动器一致。
- 扩展、Secure DNS 或版本变化是否改变了代理行为。
- 访问 `localhost` 时，实际想访问的是 Mac 还是客体。

启动参数降低了误走 UDP/本机解析的机会，但并不构成所有浏览器组件的完整泄漏证明。需要安全审计时另行定义测试范围。

## 8. 系统 SSH 登录失败

Mac 终端正常、只有 VS Code 报到客体的 `No route to host` 时，先按 [macOS 本机回环桥接](macos-local-bridge.md) 区分应用进程路径与客体故障。不要因为系统设置看起来已允许就跳过应用状态核对，也不要未经证据断言权限没有开启。

先核对解析后的配置：

```bash
ssh -G job
ssh -v -o ConnectTimeout=10 job
```

查看 `hostname`、`port`、`user` 与 `proxycommand`。若旧 `Host *`、Include 或同名 Host 先设置了代理，后面的片段可能没按预期生效。

| 现象 | 解释 |
| --- | --- |
| 无法执行 ProxyCommand | Python 或脚本路径不对，文件权限问题 |
| 直接连企业 IP 超时 | ProxyCommand 没生效，或用错配置文件 |
| 已得到 SSH banner 但认证失败 | 企业目标用户名、密码、密钥或 MFA 问题 |
| 主机密钥变了 | 先验证目标是否重装/换地址，不直接关闭检查 |
| 一段时间后断线 | VPN 重连、服务中断、空闲策略或源码转发限制 |

SSH 桥接脚本默认 `SOCKS5_ADDR` 是历史地址；新生成的片段显式覆盖它。`ssh -G` 只验证解析，不尝试网络或身份认证。

当前源码的握手在部分阶段没有完整超时保护。直接运行真实 SSH 时可能需要用户中止；分层连通性检查优先用本包带超时的 `check-bridge.py`，不要无限重试。

## 9. SSH 成功但 VS Code Remote-SSH 失败

检查扩展实际读取的配置文件、调用的 SSH 程序，以及目标操作系统是否正确。查看 Remote-SSH 输出中的有限错误片段，不公开完整日志或会话 token。

远程 VS Code Server 的下载、安装、文件权限、磁盘空间和启动都可能独立失败。只有系统 SSH 已经通过，才进入这一层排查。

Remote-SSH 日志中的 `socksPort`、本地转发端口、远端 Server 端口常随会话变化；它们不是客体 `1080`，不要写进 VM 代理配置。

## 10. DHCP、重启与睡眠恢复

新开机或重建客体后重新确认 `VM_IP`。地址变化时，要同时更新 Chrome 启动器与 SSH ProxyCommand，并关闭对应独立浏览器实例后重开。

长期使用可以根据 UTM/宿主机支持方式考虑稳定地址，但不要未经验证就在客体设置一个可能冲突的静态 IP。这个包不自动修改 DHCP 或 macOS 的共享网络配置。

飞连重新连接不保证已存在的 TCP/SSH 会话继续有效；必要时让用户重新打开连接。不要把 `Restart=always` 误认为它能重建已断掉的远程会话。

## 11. 自启动没有发生

客体检查：

```bash
systemctl is-enabled ssh pysocks
systemctl is-active ssh pysocks
```

Mac 检查：

```bash
/Applications/UTM.app/Contents/MacOS/utmctl list
plutil -lint "$HOME/Library/LaunchAgents/local.feilian-vm.autostart.plist"
launchctl print "gui/$(id -u)/local.feilian-vm.autostart"
```

plist 存在不等于已加载。错误的虚拟机名称、UTM 路径、用户会话域和重复任务都需要区分；查看任务执行状态后再决定是否更新。

实际重新登录测试前应让用户保存工作。不要为验证自启动而自行重启宿主机或客体。

## 12. 失败后的处理边界

某层失败时不把代理切成直连，不关闭主机密钥检查，不清空防火墙。按证据做最小变更；企业权限或身份信息不足就停在该层让用户处理。

撤销部署时，只撤销本次新增的服务、SSH 块、应用包和登录任务。具体命令见部署文档的回滚章节，用户已有的数据与网络工具默认保留。
