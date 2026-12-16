# Mac 通过 Ubuntu 虚拟机访问企业网络：配置指南与可复用技能包

一套适用于 Apple Silicon Mac、UTM Shared 网络与 Ubuntu ARM64 的应用级接入方案。公开内容使用示例地址和账号，不包含部署者的真实配置或凭据。

这份资料的目标不是只记住「这台电脑现在能用」，而是让另一台电脑上的人或 AI 助手，能够按步骤重建、验证并维护同一类环境。

## 方案概览

```text
Mac
├── Chrome VPN：独立 Chrome 配置目录 + 客体 SOCKS5 代理
└── VS Code Remote-SSH：ProxyCommand → 本机回环入口 → 独立 SSH 隧道
                         │
                         ▼
              Ubuntu 虚拟机的 SOCKS5 TCP 服务
                         │
              由虚拟机解析目标域名并建立连接
                         │
                         ▼
                 飞连 VPN / 企业授权网络
                  ├── 内部网站
                  └── 远程 SSH / 开发环境
```

Mac 不需要把默认路由切换到虚拟机，也不需要把普通 Chrome 或所有应用都设成企业代理。Ubuntu 虚拟机负责运行飞连；需要访问企业网络的应用显式使用虚拟机的 SOCKS5 服务。

**当前浏览器直接连接客体 `VM_IP:1080`，新 SSH 连接先访问 Mac `127.0.0.1:11080`。** 后者是独立 SSH 转发，不是旧 UTM 端口转发，也不会自动改变 Chrome 的入口。

这是应用级网络接入，不是给 Mac 建立了一个全局 VPN。虚拟机内 VPN 的路由策略，决定哪些目标最终走 VPN、哪些走普通出口。

## 从哪里开始

| 需求 | 阅读位置 |
| --- | --- |
| 全面了解当前链路、日常使用、验收与风险 | [当前流程与日常运维](skills/vm-vpn-bridge/references/workflow-and-operations.md) |
| 在新 Mac 上从零搭建 | [详细部署流程](skills/vm-vpn-bridge/references/new-environment.md) |
| 了解初始架构及旧手册差异 | [架构和实测基线](skills/vm-vpn-bridge/references/architecture-and-baseline.md) |
| 防止编辑器直接访问客体时的同类故障 | [macOS SSH 回环桥接加固](skills/vm-vpn-bridge/references/macos-local-bridge.md) |
| 某一层连不上 | [检查和排障](skills/vm-vpn-bridge/references/troubleshooting.md) |
| 让 AI 助手按同一流程配置 | [技能入口](skills/vm-vpn-bridge/SKILL.md) |
| 安全导出并准备 GitHub 仓库 | [发布流程](docs/github-publication.md) |
| 保存自己的真实配置 | 可在本地 `.private/` 记录，不包含凭据，禁止公开提交 |

## 在新环境重建

1. 确认企业允许该虚拟化方式及 ARM64 客户端，准备明确获授权的目标。
2. 建立 Ubuntu Shared 网络，发现客体 IPv4；先完成核对主机指纹的管理 SSH。
3. 生成并审查配置，限制客体代理来源，再部署低权限 SOCKS5 服务。
4. 用户在客体飞连中完成登录，验证指定目标的路由、DNS 和 TCP。
5. 安装独立 Chrome 启动器，实际打开一个授权网站。
6. 注册并验证本机 SSH 桥接，合并目标 SSH 块；系统 SSH 认证通过后，再验收 VS Code 远程目录与终端。

完整命令见详细部署流程。**生成器不是安装器**：不登录 VPN、不替换 SSH 文件、不修改全局网络配置。

从资料根目录生成示例配置；执行前替换客体地址、用户与目标，输出目录必须尚不存在：

```bash
python3 skills/vm-vpn-bridge/scripts/render-configs.py \
  --vm-ip 192.168.64.2 --vm-user vmuser \
  --vm-name FeiLian-Ubuntu \
  --socks-port 1080 --local-bridge-port 11080 \
  --target job 10.10.10.10 10000 devuser \
  --output generated/new-mac
```

| 选项 | 含义 |
| --- | --- |
| `--vm-ip` / `--vm-user` | 新环境实际 Shared IPv4 / 客体用户，必填 |
| `--vm-name` / `--socks-port` | 注册名称 / 客体端口，默认 `FeiLian-Ubuntu` / `1080` |
| `--local-bridge-port` | 可选；生成 SSH 本机桥接，Chrome 仍直接连接客体 |
| `--target ALIAS HOST PORT USER` | 可重复或省略；企业别名、目标地址、端口、用户 |
| `--mac-home` / `--python` | 配置使用的 home / Python 路径，默认本机值 |
| `--output` | 必填；只写入新目录，拒绝覆盖 |

省略 `--local-bridge-port` 可生成历史直连 SSH 方案。在 A 电脑替 B 电脑生成时，必须使用 B 的路径，不复制旧电脑的整份 SSH 配置。

## 分层检查

下面均为示例；先替换客体和授权目标，桥接安装完成后才能检查本机入口：

```bash
# 浏览器使用的客体入口
python3 skills/vm-vpn-bridge/scripts/check-bridge.py \
  --vm-ip 192.168.64.2 --socks-port 1080

# 新 SSH 连接使用的本机入口
python3 skills/vm-vpn-bridge/scripts/check-bridge.py \
  --vm-ip 127.0.0.1 --socks-port 11080 \
  --target 10.10.10.10 10000 --ssh-banner
```

工具有超时，不尝试 SSH 登录，不扫描网段。握手、目标 TCP、企业 DNS、SSH 认证、页面认证与 VS Code 实际打开，必须分别验收。

## 包含什么

```text
vm-vpn-network-notes/
├── README.md
├── .gitignore
├── docs/github-publication.md          安全发布流程
├── scripts/export-public.py            明确白名单的公开归档导出器
├── .private/                          本机真实配置，禁止公开提交
│   ├── local-snapshot.md
│   └── ssh-config.current
└── skills/vm-vpn-bridge/               可独立复制的技能包
    ├── SKILL.md
    ├── agents/openai.yaml
    ├── references/
    │   ├── new-environment.md
    │   ├── workflow-and-operations.md
    │   ├── architecture-and-baseline.md
    │   ├── macos-local-bridge.md
    │   └── troubleshooting.md
    ├── assets/                        参数化配置模板
    └── scripts/
        ├── render-configs.py          只生成到新目录，不改系统配置
        ├── check-bridge.py            有超时的 SOCKS5 / TCP 检查
        ├── socks5-connect.py          SSH 的 SOCKS5 stdio 桥接
        └── pysocks5-v2.py              虚拟机 SOCKS5 服务源码
```

两个代理脚本基于参考部署的源码留存。公开 SSH 桥接脚本移除了个人路径，并将默认入口改为本机 `127.0.0.1:11080`；配置生成器仍显式设置代理地址，不依赖默认值。此变更只发生在资料包，不更改已安装脚本。

## 脱敏参考部署与验收边界

- 当前使用 UTM 的 Shared 网络，Mac 通过共享网桥直接访问虚拟机。
- Chrome VPN 是本地的 Chrome 启动器，不是一个额外安装的 Chrome VPN 扩展。
- 现用虚拟机代理是 `pysocks.service` 启动的 `pysocks5-v2.py`，不是旧手册中的 `microsocks`。
- SSH 通过 `ProxyCommand` 使用虚拟机的 SOCKS5；当前不经过旧 Windows 跳板机。
- 已配置的授权 SSH 目标通过 SOCKS5 返回了 SSH 服务标识；连接检查不替代身份认证。
- 已观察到 Chrome 的客体代理连接和旧 Remote-SSH 连接；新配置指向本机入口，但旧工作会话仍可能使用直接客体连接。
- 虚拟机代理和 SSH 服务已启用自启动；Mac 上的 UTM 登录启动文件存在，但未观察到对应的已加载任务，不能把它记成「已验证登录即自动启动」。
- 遇到服务 `NeedDaemonReload=yes` 时，分清重新加载定义与重启进程，后者会中断连接；不能因此直接认定它是网络故障根因。
- 新入口的完整 Remote-SSH 登录、真实企业域名、代理来源限制、睡眠唤醒、客体重启和飞连自动登录仍需分别验收。

详细证据、验证边界和配置迁移差异见架构文档与本地快照。

## SSH 加固与故障边界

一次故障中，旧 VS Code 进程无法访问客体代理，但终端通过同一入口正常。重启后恢复只能定位到应用侧路径，不能独立证明具体的 macOS 权限或进程缓存原因。

加固后的目标 SSH 新连接先访问 Mac 本机 `127.0.0.1:11080`。独立用户任务 `local.feilian-socks-bridge` 通过 SSH 将该入口转发到客体的原有 SOCKS5，不再让编辑器直接连接客体 IPv4。

- 后台任务登录加载、检测长期无响应并在 SSH 进程退出后重建；实际验证过空闲任务退出后的自动恢复。
- 本机端口只监听回环地址，客体身份使用专用主机公钥记录，管理私钥不复制到文档。
- 授权目标通过本机入口检查；修改配置不自动迁移旧连接，维护时不要主动关闭仍在使用的工作会话。
- 生成器支持 `--local-bridge-port`；新部署步骤已包含安装、验证、缓存区分与回滚。

这降低了编辑器进程网络状态造成的影响，但不能保证 VPN、虚拟机、DHCP 或企业服务永不变化。断掉的既有 SSH 会话仍可能需要重新认证。

## 在新的 AI 助手环境里使用

可以只阅读文档，也可以将完整的 `skills/vm-vpn-bridge` 目录放入目标工具的技能目录。例如，在支持本地 Codex 技能的环境中，复制到 `${CODEX_HOME:-$HOME/.codex}/skills/vm-vpn-bridge`，不要覆盖同名已有技能。

复制后按目标工具的技能发现方式重新加载。技能是否已经被识别，应以目标工具实际显示为准；下载资料本身不会自动安装到全局技能目录。

示例请求：

```text
使用 $vm-vpn-bridge，在这台新 Mac 上配置 UTM + Ubuntu + 飞连。
我希望只有独立 Chrome 和 VS Code Remote-SSH 走虚拟机代理。
请先检查现有配置，列出需要我在飞连客户端中完成的登录步骤，
分层验证后再修改配置，不要覆盖我的现有 SSH 配置。
```

也可以说：

```text
使用 $vm-vpn-bridge，检查现有虚拟机网络并输出脱敏迁移文档。
暂时不要安装软件或修改系统设置。
```

## 本包的验证情况

- 技能规范验证通过；Python 脚本语法、配置生成、plist、启动器语法与 SSH 配置解析通过。
- 验证了路径含空格、XML 特殊字符、无企业目标、非法参数及拒绝覆盖已有输出目录。
- 检查工具通过分片响应、认证方法拒绝、目标 CONNECT 失败和超时测试；测试服务只监听本机回环地址。
- 检查工具在参考部署上验证了 SOCKS5、客体侧 `localhost:22` 及已知授权 SSH 目标，未进行身份认证。
- 检查了本地文档链接、命令语法、公开文件脱敏以及 `.private/`、`generated/` 的忽略规则。
- 本次新增导出工具通过固定白名单、SHA-256 清单、相同输入的确定性归档、拒绝覆盖 / 符号链接 / 私钥标记 / 缺失文件的隔离验证；再次检查 21 个文档链接和 55 段 shell 示例语法。

这些结果验证了资料包与现有链路，不表示已经在另一台新 Mac 上完成真实安装，也不替代企业客户端兼容性、设备合规、网页认证或重启验收。

## 以后放到 GitHub

公开内容包括 README、`.gitignore`、脱敏 `docs/`、导出器 `scripts/` 与自包含 `skills/`；`.private/`、`generated/` 与归档产物 `dist/` 已被忽略。

不要直接压缩整个本地资料目录。先生成只包含明确公开文件和 SHA-256 清单的归档：

```bash
python3 scripts/export-public.py
unzip -l dist/vm-vpn-network-notes-public.zip
```

导出器不读取私有快照、不连接 GitHub、拒绝覆盖和符号链接；新增文件默认不进入归档。这不是完整秘密扫描器，允许文件的内容仍须人工审查。按[发布手册](docs/github-publication.md)解压到新目录、校验后再初始化 Git。

发布前仍要检查暂存区，不能只依赖 `.gitignore`：它不保护被强制添加、曾经跟踪过或被复制到其他位置的文件。

```bash
git status --short --ignored
git diff --cached --stat
git diff --cached
```

不要上传 SSH 私钥、浏览器配置目录、企业识别码、登录凭据、完整远程日志或已登录的虚拟机镜像。`.private/` 不是加密保险箱，分享整个文件夹或压缩包时也应排除它。

资料生成和导出不会更改正在使用的网络配置。安装服务、重启应用和发布仓库是独立操作，需要按实际环境审查。代理源码是参考部署快照，不是生产级网关；本仓库尚未添加许可证，不应将可公开阅读等同于任意再分发授权。
