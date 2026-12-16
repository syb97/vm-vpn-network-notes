---
name: vm-vpn-bridge
description: 在 Mac 上搭建、迁移或检查 UTM + Ubuntu + 飞连的应用级网络接入，让独立 Chrome 和 VS Code Remote-SSH 通过虚拟机 SOCKS5 访问授权企业网络。适用于复现此架构或记录现有配置，不用于配置 Mac 全局 VPN。
---

# 虚拟机 VPN 应用桥接

## 工作模式

先区分用户是要检查现状、从零部署，还是排障。只有「记录/检查」时，不安装客户端、变更代理、启用服务或替换 SSH 配置。

- 新部署或迁移：读取 [new-environment.md](references/new-environment.md)。
- 整理当前两条链路、日常运维与验收边界：读取 [workflow-and-operations.md](references/workflow-and-operations.md)。
- 理解已有配置、比对历史方案：读取 [architecture-and-baseline.md](references/architecture-and-baseline.md)。
- 某一层失败：读取 [troubleshooting.md](references/troubleshooting.md)，从失败层开始，不重复重建所有组件。
- macOS 上只有 VS Code 访问客体失败，或用户要求自动恢复加固：读取 [macos-local-bridge.md](references/macos-local-bridge.md)。

## 必须保留的架构约束

1. 飞连运行在 Ubuntu 虚拟机内；Chrome 和 SSH 显式使用客体 SOCKS5，SSH 可经独立后台隧道的本机回环入口转发。不要擅自改成系统全局代理或修改 Mac 默认路由。
2. 先发现新环境的虚拟机地址、网桥地址与实际网络模式。历史地址和端口转发不是通用常量。
3. Chrome 用独立 `--user-data-dir`，否则启动参数可能被普通 Chrome 的已有进程接管；SSH 用 `ProxyCommand`，不是 HTTP 代理设置。
4. 域名应交给虚拟机侧解析；代理端口可达不等于 VPN 已登录、企业 DNS 正常或目标已授权。
5. 仅使用企业允许的客户端、虚拟化方式和资源权限。不处理绕过设备合规、登录限制或未授权网络访问的请求。

## 实施顺序

建立参数清单，检查已有 UTM、SSH、Chrome 与代理配置。新建虚拟机时先确认 Mac 到客体的 SSH 通路，再配置客体 SOCKS5，随后由用户在飞连客户端完成登录。先测已授权目标，再接入独立 Chrome 与 Remote-SSH。

使用 `scripts/render-configs.py` 从 `assets/` 生成待审查配置；它只写入一个尚不存在的输出目录。不要把生成文件视为已安装，也不要整份覆盖 `~/.ssh/config`。

新 Mac 的 Remote-SSH 可以使用 `--local-bridge-port` 生成独立用户任务；先验证本机 SOCKS5 入口再切换目标 SSH 块。不要让新后台隧道继承会递归指向自己的全局 SSH 代理，也不要误把复用的旧连接当成新入口已生效。

使用 `scripts/check-bridge.py` 验证指定代理和用户明确提供的目标；该脚本不尝试 SSH 登录。不要发现或扫描用户未指定的企业资源。

## 安全与完成标准

- 真实目标地址、用户名与个人路径只保存在本地私有快照；不读取私钥、浏览器 Cookie 或飞连凭据。登录由用户操作，不把密码写入脚本。
- 现用源码是一个无认证、仅 CONNECT 的 TCP SOCKS5 服务。部署前明确限制可访问的网络范围；不要暴露到公网。它不是生产级 VPN 网关。
- 新模板使用 SSH 主机密钥确认、默认关闭 agent 转发，并用低权限用户运行代理。必须说明这与旧环境的宽松配置不同，不擅自修改旧环境。
- 遇到代理失败不自动切到直连、关闭主机密钥校验或清空防火墙规则。重复失败时定位原因，涉及权限、合规或凭据就停在该步骤请用户处理。
- 软件版本和登录方式以目标环境及企业要求为准；需要外部资料时查产品官方文档，不把实测版本称为最新版本。

交付时分别列出：生成的文件、实际安装的组件、通过的检查、未验证的项目和回滚入口。代理、域名解析、目标 TCP、SSH 身份验证、Chrome 页面与 Remote-SSH 实际打开必须分层记录，不能把其中一层的成功替代其他层。

检查现用服务时区分磁盘 unit、systemd 已加载定义与正在运行的进程。`NeedDaemonReload=yes` 应记录为一致性风险，不直接归因于企业连接故障；重载定义与重启代理是不同操作，后者会影响现有会话，不能在纯记录任务中擅自执行。
