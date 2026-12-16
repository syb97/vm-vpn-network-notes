# 新环境从零部署：Mac → Ubuntu → 飞连 → 企业网络

## 目录

1. 确认适用条件并填写参数
2. 安装 UTM 与创建 Ubuntu 虚拟机
3. 建立 Mac 到客体的 SSH 管理连接
4. 生成配置，但先不覆盖系统文件
5. 部署客体 SOCKS5 服务
6. 在客体内安装与登录飞连
7. 验证 VPN 路由、DNS 与目标连接
8. 安装独立 Chrome VPN 启动器
9. 接入 SSH 与 VS Code Remote-SSH
10. 配置可选自启动
11. 验收、记录与回滚

本文默认在 Apple Silicon Mac 上使用 UTM Shared 网络与 Ubuntu ARM64。若是 Intel Mac、Windows、其他虚拟化工具或非 Shared 网络，应先重新确认产品支持和网络通路，不能照搬架构参数与地址。

每一阶段都写明在哪里执行、预期结果和失败时该停在哪一层。安装与配置变更由用户明确执行或授权；这不是一个未经确认就替换整台电脑设置的脚本。

## 1. 适用条件与参数清单

### 1.1 开始前确认

- 企业允许在虚拟机中使用飞连，且提供适配该 Ubuntu 版本与 ARM64 架构的客户端。
- 用户拥有所需企业资源的访问权限；设备合规、SSO、MFA 和登录由用户在客户端中完成。
- Mac 有足够内存与磁盘空间。实测环境用 4 vCPU、6 GiB 内存与 64 GiB 虚拟磁盘，仅作容量参考。
- 已有虚拟机时先检查，不要为了复现流程克隆一个已登录的企业客户端镜像。
- 不需要修改 Mac 的全局代理、VPN、DNS 或默认路由。Clash 等已有网络工具先保留，不擅自关闭。

**Mac 执行：**

```bash
uname -m
sw_vers
command -v ssh
command -v python3
command -v nc
scutil --proxy
```

若 Python 不可用，先按新 Mac 的既有工具管理方式准备 Python 3，再继续运行本包的辅助脚本。不能假定每台 Mac 都已安装 `/usr/bin/python3` 所需的开发工具。

### 1.2 记录这些参数

| 参数 | 怎么确定 | 示例，不能当成新环境实值 |
| --- | --- | --- |
| `VM_NAME` | UTM 中的虚拟机显示名 | `FeiLian-Ubuntu` |
| `VM_USER` | 安装 Ubuntu 时创建的用户名 | `vmuser` |
| `VM_IP` | 客体 `ip -4 -brief address` | `192.168.64.2` |
| `MAC_BRIDGE_IP` | Mac Shared 网桥的 IPv4 | `192.168.64.1` |
| `GUEST_INTERFACE` | 客体连接 Shared 网络的网卡 | `enp0s1` |
| `SOCKS_PORT` | 选定的客体代理端口 | `1080` |
| SSH 目标 | 企业提供的主机、端口、用户名 | `job` / `10.10.10.10` / `10000` / `devuser` |
| 内部域名与测试 URL | 用户明确提供的授权资源 | 不在公共资料中填写真实域名 |

新环境的虚拟机地址可能不同，而且 DHCP 地址可能变化。必须先发现地址，再生成配置；不要直接从旧电脑复制 `192.168.64.2`。

下面命令中的值都是示例，执行前替换为实际参数。真实参数只保存在本地，不提交到公开仓库。

## 2. 创建 Ubuntu 虚拟机

### 2.1 安装与准备镜像

通过 UTM 的官方发布渠道安装 UTM；获取 Ubuntu 官方 ARM64 Desktop 安装镜像，版本以企业客户端支持范围为准。实测客体是 Ubuntu 24.04.5 LTS，不要求新环境必须使用这个历史版本。

不要使用另一台机器已经完成企业登录的 VM 镜像。新建安装可以避免把企业登录状态、设备标识和密钥带到其他机器，但也不能保证企业一定允许该虚拟机，需要以 IT 的要求为准。

### 2.2 UTM 界面设置

在 UTM 新建 Linux 虚拟机，Apple Silicon 上优先使用适配 ARM64 的硬件虚拟化选项。向导和设置名称可能随版本变化，最终确认：

| 设置 | 目标 |
| --- | --- |
| 客体架构 | `aarch64` / ARM64，不是 x86_64 模拟 |
| CPU / 内存 | 可先按 4 vCPU / 6 GiB 分配，再按宿主机资源调整 |
| 磁盘 | 可先用 64 GiB；选择空白虚拟磁盘 |
| 网络模式 | Shared / 共享网络，允许宿主机访问客体 |
| 安装镜像 | 正确的 Ubuntu ARM64 ISO |
| 网络端口转发 | 本文的 Shared 直连方案不依赖旧 `11080` / `12222` |

现有基线是 QEMU + HVF、`virt` 机器类型。若新 UTM 使用其他后端，先验证 Shared 网络和客户端兼容性，不因 UI 选项不同就改用旧的地址或转发方案。

启动虚拟机，完成 Ubuntu 安装，记录用户名与主机名。「清空磁盘并安装」只应对新建的空白虚拟磁盘操作。安装结束后重启，弹出安装 ISO，并确认后续从系统磁盘启动。

### 2.3 发现 Shared 网络地址

**Ubuntu 终端执行：**

```bash
ip -4 -brief address
ip route show default
```

记录虚拟网卡的 IPv4 和网关。不要把后续 VPN 的 `utun` 地址当成 `VM_IP`。

**Mac 执行：**

```bash
VM_IP="192.168.64.2"
route -n get "$VM_IP"
ifconfig
```

预期客体地址经 Shared 网桥可达；共享网桥不一定永远叫 `bridge100`。如果没有到客体的通路，先检查 UTM 网络模式、客体网卡和防火墙，不先配置浏览器或企业服务器。

## 3. 建立 SSH 管理通路

### 3.1 安装客体 SSH

**Ubuntu 执行：**

```bash
sudo apt update
sudo apt install openssh-server python3
sudo systemctl enable --now ssh
systemctl is-active ssh
ss -lnt | grep ':22'
```

预期 SSH active，TCP 22 监听。企业对补丁、软件源或安全软件有要求时遵从企业要求，不运行旧脚本去无条件替换 apt 源、关锁屏或禁用系统休眠。

### 3.2 Mac 第一次连接

**Mac 执行：**

```bash
VM_USER="vmuser"
nc -z -G 3 "$VM_IP" 22
ssh "$VM_USER@$VM_IP"
```

首次主机密钥提示应与客体控制台中的公钥指纹核对：

```bash
ssh-keygen -lf /etc/ssh/ssh_host_ed25519_key.pub
```

不要为了解决提示就关闭 `StrictHostKeyChecking` 或删除整份 `known_hosts`。密码在 SSH 的交互提示中输入，不放进命令或文档。

### 3.3 可选：专用 SSH 密钥

建议使用专门的客体管理密钥，避免混用企业服务器的身份。已有同名密钥时先停止并选择复用或其他文件名，不覆盖。

**Mac 执行：**

```bash
test -e "$HOME/.ssh/feilian_vm"
```

仅在确认不存在时创建：

```bash
ssh-keygen -t ed25519 -f "$HOME/.ssh/feilian_vm"
cat "$HOME/.ssh/feilian_vm.pub" | ssh "$VM_USER@$VM_IP" \
  'umask 077; mkdir -p "$HOME/.ssh"; cat >> "$HOME/.ssh/authorized_keys"'
ssh -i "$HOME/.ssh/feilian_vm" "$VM_USER@$VM_IP"
```

可为密钥设置口令，并通过本机 SSH agent 使用。这里传输的是公钥，私钥必须留在 Mac。将来只用密码登录时，删除生成的客体配置中不适用的 `IdentityFile` 行。

## 4. 生成配置：此时不修改系统文件

从资料根目录执行。若技能安装在其他位置，修改 `SKILL_DIR` 指向包含 `SKILL.md` 的技能目录。

```bash
SKILL_DIR="$PWD/skills/vm-vpn-bridge"
OUT="$PWD/generated/new-mac"
python3 "$SKILL_DIR/scripts/render-configs.py" \
  --vm-ip "$VM_IP" \
  --vm-user "$VM_USER" \
  --vm-name "FeiLian-Ubuntu" \
  --socks-port 1080 \
  --local-bridge-port 11080 \
  --target job 10.10.10.10 10000 devuser \
  --output "$OUT"
```

`--target` 可以重复多次，每次依次给出别名、主机、端口和用户名；没有提供企业目标时可以省略，之后按已授权目标重新生成到另一个新目录。

本指南推荐 Mac 上的 SSH 使用 `--local-bridge-port 11080`，避免编辑器直接连接客体 Shared IPv4。生成后要按第 9 节先注册并验证独立后台隧道，才能使用 SSH 片段。省略该参数则生成原来的直连客体方案。

生成器默认使用当前 Mac 的 home 路径和运行它的 Python 路径；也支持 `--mac-home` 与 `--python` 显式指定。若在 A 电脑替 B 电脑生成，必须填写 B 的路径，不能把 A 的个人路径带过去。

输出：

```text
generated/new-mac/
├── ssh-config.fragment
├── socks5-connect.py
├── pysocks5-v2.py
├── pysocks.service
├── local.feilian-vm.autostart.plist
├── local.feilian-socks-bridge.plist
└── Chrome VPN.app/
    └── Contents/
        ├── Info.plist
        └── MacOS/launch
```

生成器拒绝覆盖已存在的输出目录，也不会安装软件、运行 launchctl、修改 SSH 或启动代理。检查生成的地址、用户名、文件路径和目标端口后，再执行后续安装。

## 5. 部署客体 SOCKS5 服务

### 5.1 先确认访问边界

代理无认证，监听 `0.0.0.0`。Shared 网络不是「只能我自己访问」的证明。正式运行前，确认它不会经其他网卡、桥接、转发或公网暴露，并按本机/企业安全策略限制来源。

**Ubuntu 检查：**

```bash
ip -brief address
sudo ufw status verbose
```

若使用 UFW，可由用户按实际网卡与 Mac 网桥地址增加来源受限的允许规则，例如：

```bash
sudo ufw allow in on enp0s1 from 192.168.64.1 to any port 22 proto tcp
sudo ufw allow in on enp0s1 from 192.168.64.1 to any port 1080 proto tcp
```

这两条规则本身不保证其他来源被拒绝。必须检查 UFW 是否启用、默认策略和已有广泛放行规则；不能在不知道现有规则时直接启用、重置或清空防火墙，避免锁死 SSH 或影响飞连。不能确认访问边界时先不要启动代理。

### 5.2 传输文件

**Mac 执行：**

```bash
scp "$OUT/pysocks5-v2.py" "$OUT/pysocks.service" "$VM_USER@$VM_IP:~/"
```

如果设置了专用密钥且未加入 agent，可给 scp 加 `-i "$HOME/.ssh/feilian_vm"`。

### 5.3 安装服务

在覆盖客体已有同名文件前备份并确认其用途。以下面向尚未安装这些文件的新客体。

**Ubuntu 执行：**

```bash
sudo install -m 0755 "$HOME/pysocks5-v2.py" /usr/local/bin/pysocks5-v2.py
sudo install -m 0644 "$HOME/pysocks.service" /etc/systemd/system/pysocks.service
sudo systemctl daemon-reload
sudo systemctl enable --now pysocks
systemctl is-active pysocks
systemctl is-enabled pysocks
ss -lnt | grep ':1080'
```

新模板以 `nobody:nogroup` 运行，而不是实测旧环境的 root。Ubuntu 上应确认该用户和组存在；换发行版时重新选择低权限账户。脚本文件应由 root 拥有且其他用户不可写，服务账户只需读和执行。

代理开机启动不代表 VPN 自动登录。它可以先监听端口，再等待飞连建立企业路由；也可能在 VPN 断开时走客体普通路由，所以「目标不会直连」不能靠服务启动顺序保证。

### 5.4 先验证代理本身

**Mac 执行：**

```bash
python3 "$SKILL_DIR/scripts/check-bridge.py" --vm-ip "$VM_IP"
python3 "$SKILL_DIR/scripts/check-bridge.py" \
  --vm-ip "$VM_IP" --target localhost 22 --ssh-banner
```

第一条检查 TCP 与 SOCKS5 无认证握手；第二条检查由客体代理连接客体侧 `localhost:22`。这只是基础通路，不证明企业 VPN 或企业域名正常。

## 6. 在 Ubuntu 内安装与登录飞连

从企业提供的官方渠道取得 ARM64 Linux deb，并核对企业支持的 Ubuntu 版本。不要以历史文档中的包名或版本当作最新客户端，也不要从不明镜像下载企业客户端。

可以在 Mac 下载后 scp 到客体，或通过已配置的共享目录传入。不要公开上传安装包、企业标识或登录后的镜像。

**Ubuntu 执行，替换为实际包路径：**

```bash
sudo apt install ./FeiLian_Linux_arm64_approved.deb
dpkg-query -W com.volcengine.feilian
```

依赖、签名或兼容性失败时根据该客户端官方要求处理，不盲目运行旧环境的依赖列表。

在 Ubuntu 桌面启动飞连，由用户填写企业识别码、SSO、账号及 MFA。确认客户端显示已连接且目标资源获授权。不要把这些值交给配置生成器，也不要写入技能或脚本。

若企业不允许虚拟机、设备合规失败或目标资源未授权，停在这里联系 IT；不要修改设备标识、复用别人的会话或绕过检测。

## 7. 分层验证企业链路

### 7.1 客体路由与 DNS

**Ubuntu 执行，目标来自用户授权清单：**

```bash
ip -brief address
ip route get 10.10.10.10
cat /etc/resolv.conf
resolvectl status
getent ahosts internal.example.corp
```

这里的 IP 和域名是占位示例。路由应符合企业 VPN 策略；不要求所有版本都用同一隧道名字。DNS 能解析一个内部域名，才算验证了那个域名，不因为存在 `utun` 或本地 DNS stub 就推断全部 DNS 正常。

### 7.2 从 Mac 验证指定 TCP 目标

```bash
python3 "$SKILL_DIR/scripts/check-bridge.py" \
  --vm-ip "$VM_IP" --target 10.10.10.10 10000 --ssh-banner
```

预期 SOCKS5 CONNECT 成功，并返回 SSH 服务标识。该脚本不使用密码或密钥，不尝试认证。可以重复提供已授权目标；不要用它扫描网段。

### 7.3 验证内部 HTTP(S) 与域名

**Mac 执行，替换 URL：**

```bash
curl --proxy "socks5h://$VM_IP:1080" \
  --connect-timeout 5 --max-time 20 \
  -I "https://internal.example.corp/"
```

`socks5h` 让代理侧解析目标域名。`-I` 的 HEAD 请求可能不被目标网站支持；收到 HTTP 405 不等于代理断开，可改用该服务允许的轻量请求。HTTP 401/403 说明应检查认证与权限，不直接判定为 TCP 不通。

遇到企业 HTTPS 证书错误，按企业要求安装与信任证书，不能把永久 `-k` 当作配置方案。

## 8. 安装独立 Chrome VPN

### 8.1 安装前检查

Mac 需要已有 `/Applications/Google Chrome.app`。如果安装路径不同，修改生成的启动脚本中 `CHROME` 路径，并重新做语法检查。

生成的启动器会使用独立配置目录 `~/Library/Application Support/Google/Chrome-VPN`。已有同名目录时，确认是要复用还是改一个新的目录名；不要删除用户的浏览器数据。

### 8.2 安装应用包

新 Mac 尚无同名应用时，可以执行：

```bash
cp -R "$OUT/Chrome VPN.app" /Applications/
```

无权限时也可以放到 `~/Applications`，路径与后续启动命令对应即可。已有同名 app 时先备份并审查，不直接覆盖。

若 macOS 阻止打开，检查文件来源并按系统的正常安全流程允许，不全局关闭安全检查。

### 8.3 第一次启动与检查

```bash
open "/Applications/Chrome VPN.app"
```

默认打开 `chrome://version/`，检查命令行中的代理地址与独立配置目录是否正确。随后手动打开用户明确提供的企业网站，完成其必要的登录。

当这个独立 Chrome 已经运行时，修改命令行后应只关闭该实例并重新启动；不要为了让参数生效强制关闭所有普通 Chrome 窗口。

代理未就绪时启动器会提示，但代理就绪后企业网站仍可能不可达。普通 Chrome 用于 Mac 本地开发与普通上网；这个独立实例中的 `localhost` 可能指向客体，不用于证明 Mac 的本地端口可用。

## 9. SSH 与 VS Code Remote-SSH

### 9.0 先准备独立本机入口

若生成时使用了 `--local-bridge-port`，按 [macOS 本机回环桥接](macos-local-bridge.md) 第 3 节完成客体主机身份核对、后台任务注册与指定目标检查，然后再安装或合并 SSH 片段。

独立任务负责到客体的连接与退出后的重建，SSH 片段指向 `127.0.0.1:11080`。不要把仅能访问的客体 TCP 1080 当成该本机入口已安装；没有完成这一步时，新 SSH 片段会因本机端口未监听而失败。

### 9.1 安装 SSH 桥接脚本

生成文件中的 `ProxyCommand` 显式设置 `SOCKS5_ADDR`。复制新电脑上生成的文件，不能复制旧电脑含个人绝对路径的整份 SSH 配置。

**Mac 执行：**

```bash
mkdir -p "$HOME/.ssh"
chmod 700 "$HOME/.ssh"
```

确认没有需要保留的同名桥接脚本后：

```bash
install -m 0700 "$OUT/socks5-connect.py" "$HOME/.ssh/socks5-connect.py"
```

### 9.2 合并 SSH 配置，不整份替换

有现有配置时先备份，检查是否有同名 `Host`、`Host *`、`Include`、`ProxyJump` 或 `ProxyCommand`。SSH 多数配置取先获得的值，因此文件顺序会影响结果；尤其不要把新片段无脑追加到一个已经设置全局代理的 `Host *` 后面。

将 `ssh-config.fragment` 中合适的块合并到 `~/.ssh/config`，再执行：

```bash
chmod 600 "$HOME/.ssh/config"
ssh -G feilian-vm
ssh -G job
```

确认 `hostname`、`port`、`user`、`proxycommand` 与预期一致。生成的目标块默认 `ForwardAgent no`，只有明确需要 agent 转发并确认信任边界时才开启；正常 ProxyCommand 连接不依赖 agent 转发。

新模板保留主机密钥检查，而旧客体管理配置关闭了它。新环境第一次连接应核对指纹；换客体或重装后出现密钥变化，先确认身份，不复制旧环境的关闭检查选项。

### 9.3 先用系统 SSH 认证

```bash
ssh feilian-vm
ssh job
```

分别确认客体管理连接与企业目标登录。企业目标用该目标允许的密码或 SSH 身份；专用客体管理私钥不是企业服务器通用身份。

### 9.4 再接入 VS Code

安装官方 Remote-SSH 扩展，打开命令面板，选择 `Remote-SSH: Connect to Host...`，选择已验证的 `job` 等别名。

默认可以使用 `~/.ssh/config`。只有实际使用其他配置文件时才调整 `remote.SSH.configFile`，并确认扩展调用的是预期 SSH 可执行文件。

第一次连接时，确认远程操作系统、主机指纹并完成身份验证。扩展需要在远端安装/启动 VS Code Server；如果其下载被网络策略阻止，按照该版本官方配置排查，不能把所有问题归咎于虚拟机代理。

最后实际打开远程目录、读取一个文件并启动远程终端。只看到 SSH 登录成功或 Remote-SSH 的临时本地端口，不算完整验收。

## 10. 可选自启动

使用本机回环桥接时，其用户任务已经由 launchd 管理，并设置登录加载与进程退出后重建。它不负责创建虚拟机、登录飞连或改变目标资源权限；状态与恢复范围见桥接文档。

### 10.1 客体服务

SSH 与 SOCKS5 已通过 `systemctl enable` 设置开机启动。重启测试前先保存工作，并由用户确认可以中断连接。

飞连是否自启动、自登录、自连接取决于客户端和企业策略，需由用户在客户端核对。不能把 SOCKS5 enabled 记成「打开电脑就自动获得企业访问」。

### 10.2 Mac 登录时启动 UTM 虚拟机

先确认 UTM 虚拟机名称：

```bash
/Applications/UTM.app/Contents/MacOS/utmctl list
```

生成器使用的 `--vm-name` 必须与注册名称一致。Mac 登录启动任务只负责调用 `utmctl start`，不负责创建虚拟机或登录飞连。

先检查没有同名已有文件和任务，再将生成的 plist 复制到用户 LaunchAgents：

```bash
mkdir -p "$HOME/Library/LaunchAgents"
cp "$OUT/local.feilian-vm.autostart.plist" "$HOME/Library/LaunchAgents/"
plutil -lint "$HOME/Library/LaunchAgents/local.feilian-vm.autostart.plist"
launchctl bootstrap "gui/$(id -u)" \
  "$HOME/Library/LaunchAgents/local.feilian-vm.autostart.plist"
launchctl print "gui/$(id -u)/local.feilian-vm.autostart"
```

已经加载的同名任务不能反复 bootstrap；先检查是否需要更新，并按用户意图处理旧任务。虚拟机已启动时 `utmctl start` 可能报告已运行，应与「找不到虚拟机」区分。

确认任务注册和执行状态之后，再由用户在合适时间测试重新登录。plist 文件存在、bootstrap 成功、实际重新登录启动和 VPN 自动连上，是不同的验收项。

## 11. 验收、记录与回滚

### 11.1 完成清单

- Mac 能按核对过的主机身份 SSH 到客体。
- 客体 SOCKS5 低权限运行、enabled / active，来源访问范围已确认。
- 飞连在客体显示已连接；授权目标的路由与内部域名解析已核实。
- Mac 经代理连接到指定 TCP 目标；企业 SSH 身份验证通过。
- 独立 Chrome 实际打开授权网站，普通 Chrome 没被改动。
- VS Code 实际打开远程目录和终端，而不是只生成临时端口。
- 若要求自启动，分别验证 UTM 启动、客体服务启动和飞连连接；未验证项明确标记。

记录实际路径、版本、客体 DHCP 地址、网桥地址、目标别名、检查结果和日期。公开文档泛化企业地址与个人路径；本机真实快照单独保存，不包含凭据。

### 11.2 只回滚本方案的变更

使用本机回环桥接时，先按桥接文档的回滚步骤停用其独立任务；不要先关客体代理导致仍在使用的隧道连接突然中断。

有必要停用代理时，在客体执行：

```bash
sudo systemctl disable --now pysocks
```

若设置了 UTM 登录任务，在 Mac 停用它：

```bash
launchctl bootout "gui/$(id -u)/local.feilian-vm.autostart"
```

然后按备份恢复这次修改的 SSH 块或代理脚本；移除新安装的 Chrome VPN 应用包。独立 Chrome 用户数据是否删除由用户决定，默认保留。

不要删除整份 `.ssh`、清空 `known_hosts`、移除普通 Chrome 数据或重置全局网络工具。飞连客户端和虚拟机也只在用户明确要求时卸载或删除。
