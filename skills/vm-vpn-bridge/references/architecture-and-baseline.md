# 架构、实测基线与迁移差异

本页保存 2026-12-13 的初始 Shared 直连基线。2026-12-14 的 SSH 路径已增加独立本机回环桥接，见 [后续加固与故障证据](macos-local-bridge.md) 和 [当前流程与运维](workflow-and-operations.md)；以下历史观测不覆盖后续变更。

## 目录

- 为什么这种连接方式有效
- Chrome 和 Remote-SSH 分别怎么走
- 当前实测基线
- 旧手册哪些部分不能照搬
- 风险与验证边界

## 1. 为什么这种方式有效

核心不是「让 Mac 接管虚拟机的网卡」，而是「让虚拟机替应用建立 TCP 连接」。

```text
Mac 应用
  │ 连接 VM_IP:1080，发送 SOCKS5 CONNECT 目标主机和端口
  ▼
Ubuntu SOCKS5 服务
  │ 使用客体 DNS 解析域名，使用客体路由建立目标 TCP 连接
  ▼
Ubuntu 的飞连 VPN / 常规网络出口
  ▼
目标网站或 SSH 服务
```

当前 UTM 配置为 QEMU 后端、aarch64 架构、Shared 网络。运行参数使用 `vmnet-shared`。Mac 的共享网桥与 Ubuntu 的虚拟网卡在同一个 IPv4 子网，Mac 可直接访问客体 SSH 和 SOCKS5。

验证时，Mac 对企业目标的系统路由仍是普通默认网关；同一目标在 Ubuntu 内的路由则走 `utun`。因此决定企业链路的是「在 Ubuntu 内建立连接」，不是给 Mac 加了一条企业路由。

Shared 网络不应被理解为经过认证的安全边界。需要另外确认其他虚拟机、宿主机应用或网络接口能否访问客体代理。

## 2. Chrome VPN 的实际实现

当前的 `Chrome VPN.app` 是一个本地应用包，其启动脚本执行 Google Chrome，并指定：

| 参数 | 在本方案中的用途 |
| --- | --- |
| `--user-data-dir=.../Chrome-VPN` | 与普通 Chrome 分离配置、Cookie、扩展和浏览器进程 |
| `--proxy-server=socks5://VM_IP:1080` | 给该 Chrome 实例指定客体 SOCKS5 |
| `--host-resolver-rules=MAP * ~NOTFOUND, EXCLUDE VM_IP` | 限制本机常规主机名解析；目标域名应由 SOCKS5 服务侧解析 |
| `--proxy-bypass-list=<-loopback>` | 不沿用浏览器对回环地址的隐式代理绕过规则 |
| `--disable-quic` | 关闭 QUIC，避免把仅支持 TCP 的代理误当成 UDP 通道 |
| `--force-webrtc-ip-handling-policy=disable_non_proxied_udp` | 请求限制非代理 UDP；这是启动器意图，不是已完成的泄漏审计 |
| `--no-first-run`、`--no-default-browser-check` | 减少独立配置目录首次启动提示 |

`<-loopback>` 有一个容易误解的后果：在这份代理浏览器里访问 `localhost`，不能当然理解成 Mac 的本机服务；目标可能被交给客体侧代理。访问 Mac 本地开发服务优先用普通 Chrome。

启动器先检查客体 `1080` 端口。这个检查只证明代理监听端口可达，不能证明飞连已登录或企业网站可用。Chrome 的某些组件、扩展、Secure DNS 与不同版本行为仍应单独核实，不能声称所有流量都经过 VPN 或已做到零泄漏。

当前已观察到 Chrome 网络进程到客体 `1080` 的 TCP 连接，未逐一打开和验证用户的所有企业网站。

## 3. VS Code Remote-SSH 的实际实现

```text
VS Code Remote-SSH
  └── 系统 ssh 读取 ~/.ssh/config
      └── ProxyCommand 执行 socks5-connect.py %h %p
          └── SOCKS5 CONNECT 到目标 SSH 主机和端口
              └── 客体侧建立连接，经 VPN 到目标
```

SSH 桥接脚本把标准输入/输出变成 SOCKS5 TCP 连接。目标主机以 SOCKS5 DOMAINNAME 类型传递，若使用域名，解析发生在客体服务侧。

SSH 身份验证仍由 Mac 的 SSH 客户端与目标 SSH 服务执行；这不等于把目标服务器的 SSH 密钥安装到了虚拟机上，也不意味着虚拟机必须充当 SSH 登录跳板。

当前 Remote-SSH 命令中的 `ssh -D` 又建立了一层本地动态转发，供编辑器连接远程 VS Code Server。它和客体 `1080` 代理是不同用途，不要把 Remote-SSH 的随机本地端口写成固定的虚拟机代理地址。

VS Code 没有设置自定义 `remote.SSH.configFile`，读取默认 SSH 配置。现有两个会话的日志显示远程连接解析成功，并能观察到 SSH 桥接进程持续连接客体代理。其中一个会话日志显示使用密码认证；未读取密码内容。

## 4. 当前实测基线

以下都是 2026-12-13 调查时的安装状态，不是新环境必须锁定的版本，也不是「最新版本」声明。

| 组件 | 当前观察值 |
| --- | --- |
| 宿主机架构 | arm64 |
| macOS / UTM | 使用部署环境认可的版本，公开资料不保留精确宿主机版本清单 |
| 虚拟机后端 | QEMU + HVF，aarch64，`virt` |
| 虚拟机 CPU / 内存 | 4 vCPU / 6144 MiB |
| 虚拟磁盘 | 64 GiB 逻辑容量，调查时 `du` 约 20G |
| Ubuntu | 24.04.5 LTS，aarch64 |
| 飞连安装包版本 | `com.volcengine.feilian` 3.2.16 |
| 客体 Python | 3.12.3 |
| Mac 的脚本运行环境 | `/usr/bin/python3`，3.9.6 |
| Chrome / VS Code / Remote-SSH | 使用兼容的官方版本，不要求锁定参考部署的版本 |
| 客体 SOCKS5 | `0.0.0.0:1080`，无认证，CONNECT only |
| 客体服务 | `pysocks.service`，enabled / active / running |
| 当前服务执行用户 | root；新部署模板改为低权限用户 |
| 客体 SSH | enabled，TCP 22 可达 |
| 客体地址来源 | NetworkManager 配置 `ipv4.method=auto`，即 DHCP |
| 客体默认路由 | Shared 网络网关，经 `enp0s1` |
| 已知企业目标路由 | 经 `utun` |
| 客体 `/etc/resolv.conf` | `nameserver 127.0.0.1` |

当前代理单元：

```ini
[Unit]
Description=Python SOCKS5 Proxy
After=network.target

[Service]
ExecStart=/usr/bin/python3 /usr/local/bin/pysocks5-v2.py 1080
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
```

现用源码 SHA-256：

```text
pysocks5-v2.py
b032e0b76a8d6f42eadbe3e55d5ea9f91ac610d740cfd2092bf1e067a4c567d7
```

工作区保存的代理服务源码与参考部署该文件的哈希相同。公开 SSH 桥接源码移除了个人路径，并将默认入口改为本机回环地址；生成配置始终显式指定 `SOCKS5_ADDR`。它的存档哈希不等于原文件哈希，这不修改参考部署中的已安装脚本。

## 5. 与旧手册的差异

| 旧方案记录 | 当前实测 | 新环境怎么处理 |
| --- | --- | --- |
| Mac `127.0.0.1:11080` 转发到客体 `1080` | 应用直接连接客体 Shared IPv4 的 `1080` | 先确认 Shared 网络直连，不默认依赖旧端口 |
| SSH 通过 Mac `127.0.0.1:12222` | 直连客体 IPv4 的 TCP 22 | 用新客体地址建立管理连接 |
| UTM 中转发目标是 `10.0.2.15` | 当前客体是 Shared 子网 DHCP 地址 | 不把旧地址写进新文档 |
| `microsocks.service` | `pysocks.service` + Python 双向转发源码 | 按当前代理服务检查和部署 |
| Windows VM + `ProxyJump` | `ProxyCommand` 直接经客体 SOCKS5 连接目标 | 不默认恢复已停用跳板机 |
| 飞连下载示例版本 3.4.11 | 安装包查询结果是 3.2.16 | 使用企业批准且适配客体架构的版本 |
| 4 GB 内存、磁盘实占 0 | 6 GiB 内存、磁盘实占约 20G | 区分历史准备状态与运行状态 |
| 安装后弹出 ISO | 当前配置仍挂载 Ubuntu ISO，系统已能运行 | 新部署安装结束后检查启动顺序并弹出安装盘 |

UTM 配置里还保留旧 `PortForward` 条目，但调查时 Mac 的旧端口没有 TCP 监听，运行参数也不是依赖这些端口的用户态转发链路。不能因为 plist 中存在字段，就把旧转发写成现用入口。

## 6. 为什么保存 v2 代理源码

现用脚本说明记录了几个实现选择：两个方向独立转发、握手使用循环读取、建立远端连接后移除临时超时、EOF 使用半关闭。它们与 SSH 需要持续双向传输的特点有关。

这是源码里的设计说明，不是本次重新复现并证明了所有历史故障。此次没有修改代理实现。脚本仍有无认证、无限并发线程、错误处理简单等限制；SSH 桥接脚本也没有完整处理所有短写和中断情况，不应直接宣传为生产级代理。

## 7. 自启动与验证边界

客体的 `pysocks.service` 和 `ssh.service` 已设置 enabled。调查时 `pysocks` active/running，`NRestarts=0`；这不证明睡眠唤醒和断网重连永远正常。

Mac 有 `RunAtLoad=true` 的 UTM 登录启动 plist，但本次没有在当前用户 launchd 任务列表中找到相应任务。只记录「配置文件存在，加载与重新登录效果未验证」。也未证明飞连每次启动后自动登录或自动连接。

SOCKS5 到三个已配置企业 SSH 端口都返回 SSH banner；这是 TCP 链路与服务存在的证据，不等于已重新认证所有目标。`localhost:22` 经 SOCKS5 返回了客体 SSH banner，验证了一个客体侧域名目标，但不替代企业内部域名的 DNS 测试。

没有重新登录飞连、改变企业权限、重启虚拟机、加载 Mac 登录任务、读取浏览器历史或进行网络泄漏审计。调查时客体用户不能无交互执行 sudo，因此没有读取受保护的 VPN 配置或日志。

## 8. 查阅入口

新环境如涉及版本差异，查 UTM 网络设置、Chromium SOCKS 代理说明、VS Code Remote-SSH 与 OpenSSH 手册。此次在线页面读取未返回可用内容，本文的配置事实来自本机文件、运行进程、客体命令与连接实测，不宣称已完成官网逐项复核。

- [UTM 官方文档](https://docs.getutm.app/)
- [Chromium SOCKS 代理说明](https://www.chromium.org/developers/design-documents/network-stack/socks-proxy/)
- [Chromium 代理实现说明](https://chromium.googlesource.com/chromium/src/+/main/net/docs/proxy.md)
- [VS Code Remote-SSH](https://code.visualstudio.com/docs/remote/ssh)
- [OpenSSH ssh_config 手册](https://man.openbsd.org/ssh_config)
