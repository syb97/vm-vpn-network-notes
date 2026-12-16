# 安全整理并发布到 GitHub

本文提供安全发布和后续更新的流程。导出脚本不会初始化 Git、创建仓库或上传文件；本机真实网络配置不因导出而改变。

## 1. 哪些内容公开，哪些只留本机

| 内容 | 处理 |
| --- | --- |
| README、脱敏手册、模板、辅助脚本和技能说明 | 可以审查后公开 |
| `.private/` 真实快照 | 只留本机，不进归档 |
| `generated/` 参数化生成结果 | 含个人路径和目标，默认不公开 |
| `dist/` 导出归档 | 本机产物，默认不跟踪 |
| 浏览器 profile、SSH 私钥、完整日志、企业安装包、已登录 VM | 不读取、不导出、不上传 |

不应直接压缩整个工作目录。`.gitignore` 只影响 Git 的部分跟踪行为，压缩工具、文件分享、强制添加或已经跟踪过的文件不会因此受到保护。

## 2. 生成纯公开归档

在原资料根目录执行：

```bash
python3 scripts/export-public.py
unzip -l dist/vm-vpn-network-notes-public.zip
```

默认输出 `dist/vm-vpn-network-notes-public.zip`。再次执行不会覆盖已有归档；需要更新时指定新文件名，例如：

```bash
python3 scripts/export-public.py --output dist/vm-vpn-network-notes-public-v2.zip
```

导出器的行为：

1. 只读取 `PUBLIC_FILES` 明确列出的公开文件，不遍历 `.private/`，不依据 Git 状态猜测文件可否公开。
2. 缺少文件、文件或其目录是符号链接、遇到私钥 PEM 标记时拒绝导出。
3. 不覆盖已有输出，不安装组件，不访问企业目标，也不连接 GitHub。
4. 为公开文件生成 `MANIFEST.sha256`，归档内文件路径固定、没有本机绝对路径。
5. 新增文件默认不被导出；若要发布新的文档，先审查其内容，再更新白名单。

白名单保护“哪些文件被带走”，不保证“允许文件的内容永远没有秘密”。私钥标记检查不是完整秘密扫描器：普通 token、企业地址和账号仍需要人工审查。checksum 用来核对文件一致性，不证明来源可信，也不是签名。

## 3. 解压到一个新目录再审查

以下从原资料根目录执行，`mktemp` 创建全新目录，避免覆盖原文件：

```bash
PUBLISH_PARENT="$(mktemp -d "${TMPDIR:-/tmp}/vm-vpn-public.XXXXXX")"
unzip -q dist/vm-vpn-network-notes-public.zip -d "$PUBLISH_PARENT"
PUBLISH_DIR="$PUBLISH_PARENT/vm-vpn-network-notes"
cd "$PUBLISH_DIR"
shasum -a 256 -c MANIFEST.sha256
find . -type f | sort
```

逐一确认：

- 没有 `.private/`、`generated/`、真实企业目标、企业域名、账号和个人绝对路径。
- 没有私钥、密码、token、SSO Cookie、浏览器资料和完整远程日志。
- Markdown 链接能打开，示例明确标注为占位值，没有宣传“最新版本”“全局 VPN”或“故障永不发生”。
- 两个代理脚本来自现用源码快照；公开它们前确认自己有发布这些代码的权利。
- 许可证尚未选择；需要允许他人使用、修改、再分发时，由仓库所有者决定是否及如何添加许可证。

如果修改了解压后的文件，应重新生成校验清单或重新从审查后的源目录导出，否则原 checksum 会失效。

## 4. 初始化本地公开仓库

确认 `pwd` 是上一节的全新公开目录后，由用户执行：

```bash
git init
git add README.md .gitignore docs scripts skills MANIFEST.sha256
git status --short --ignored
git diff --cached --stat
git diff --cached
```

只在检查全部暂存内容后再提交：

```bash
git commit -m "Document VM-backed browser and SSH network workflow"
```

如 Git 身份未配置，按用户自己的 Git 工作方式处理，不自动更改全局账号。

## 5. 上传前确认仓库与可见性

在 GitHub 由用户创建目标仓库，确认公开 / 私有、仓库名、代码发布权限及许可证。若要按下面命令推送，创建没有 README 或初始提交的空仓库；已有内容的仓库应按正常合并流程处理，不强推覆盖。

```bash
git branch -M main
git remote add origin git@github.com:YOUR_ACCOUNT/YOUR_REPOSITORY.git
git push -u origin main
```

账号与仓库名必须替换为用户自己的值。GitHub 身份验证在用户自己的 SSH / Git 凭据流程中完成，不写入本资料。

## 6. 日后更新

在本地资料源中更新脱敏文档 → 审查白名单 → 导出新的归档 → 校验并比较 → 将公开文件同步到发布仓库 → 审查 diff → 提交和推送。

不要把整个本地资料源同步过去，也不要添加 `.private/`。若秘密曾被上传，仅从最新文件删除是不够的，应先撤销或轮换凭据，再按 GitHub 的敏感数据清理流程处理历史。
