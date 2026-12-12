# awesome-dot-skill

[English](README.md) · **简体中文**

`v0.1.4` · 预览版 · Apache-2.0

**技能入口**：[`SKILL.md`](SKILL.md) — 什么时候认领、发布前必须满足什么。

认领 Git 任务，验证每次改动，经人工批准后再合并。

---

## 1. 安装

仓库已改名。软件包名 `agent-workflow-kit`、安装和缓存路径、`awfk-*` 命令及 `AWFK_*` 环境变量均保持不变。

下面的一行命令会执行下载的代码；建议先审阅指定 tag 中的安装脚本，或在可信的本地检出中运行。

**macOS / Linux / WSL / Git Bash**

```bash
curl -fsSL https://raw.githubusercontent.com/tomato991/awesome-dot-skill/v0.1.4/install.sh | sh
```

**Windows（PowerShell 5+）**

```powershell
irm 'https://raw.githubusercontent.com/tomato991/awesome-dot-skill/v0.1.4/install.ps1' | iex
```

POSIX shell 安装器支持 `--prefix`、`--bin`、`--version`、`--repo`、`--from`、`--uninstall` 和 `--dry-run`。它不使用 `sudo`，不改 `PATH` 或 shell 配置，不自动安装依赖，不登录，也不创建密钥。

在本地检出中，先预览安装：

```bash
sh install.sh --dry-run
sh install.sh --prefix "$HOME/.local/share/agent-workflow-kit"
```

安装出的命令：`awfk-claim`、`awfk-merge_gate`、`awfk-verify_publish`、`awfk-trusted_runner`、`awfk-regression_gate`、`awfk-artifact_store`。

---

## 2. 快速开始

在仓库根目录运行：

```bash
bash examples/local-bare-demo.sh
```

示例会创建本地裸仓库，让两方竞争认领同一任务，提交改动，生成可信验证回执，最后尝试未经人工批准的发布。预期结果是发布被拒绝。全程无需账号、浏览器或密钥。

```bash
make doctor   # 检查环境
make check    # 跑所有离线检查
```

可从 `examples/config.example.toml` 开始配置。

---

## 3. 包含内容

| 路径 | 用途 |
| --- | --- |
| `scripts/claim.py` | 认领与交接任务，核验认领归属并运行认领门禁。 |
| `scripts/merge_gate.py` | 运行合并前检查。 |
| `scripts/verify_publish.py` | 验证候选提交、批准后发布，或准备回滚预案。 |
| `scripts/trusted_runner.py` | 运行可信测试并生成验证回执。 |
| `scripts/regression_gate.py` | 验证零测试和假绿都会阻止发布。 |
| `scripts/artifact_store.py` | 初始化工作区、登记和列出产物、清理受管文件、盘点文件。 |
| `adapters/base.py` · `adapters/local.py` | 定义 `Channel` 接口（`resolve`、`fetch_once`、带限次重试的 `fetch`），并提供本地适配器。 |
| `adapters/artifact_verify.py` | 定义 `Receipt`；`verify_receipt` 校验文件存在、字节数和 SHA-256。 |

---

## 4. 安全与能力边界

- agent 只写 **staging**；代理侧持有的写凭证只授给 staging。
- 验证器不持有发布凭证；发布器与待审代码分离，且**不执行**待审分支的代码。
- 本地门禁**不替代**服务端分支保护。
- 发布前审查验证回执，并批准这一个确切的候选提交。候选提交或目标分支头变化后，重新验证并重新批准。
- 回滚先生成预案供审查，不强推共享历史：以新提交恢复目标状态，并走同一门禁。
- 只有文件落盘、字节数和 SHA-256 都与回执一致，才算取回成功。**哈希一致不代表文件安全或来源可信。**
- 两阶段清理留出 24 小时宽限期，删除前加锁重查引用。
- 本版**不含**任何 Dot 或网页会话驱动、真实凭证或私有仓库名。不承诺托管服务兼容、账号或额度可用，也不承诺预览期接口稳定。

---

## 5. 测试与发布检查

```bash
make doctor
make test
make regression
make demo
make check
make release-check
```

`tests/test_claim.py`、`tests/test_publish_gate.py`、`tests/test_artifact_store.py` 和 `tests/test_channel_retry.py` 共含 8 个用例，均可离线运行。CI 工作流只跑离线测试，无需凭证。这些测试不验证真实服务集成。 若账号的 GitHub Actions 不可用，可在本地运行 `make check`，与 CI 是同一套离线检查。

| Make 目标 | 用途 |
| --- | --- |
| `doctor` | 检查本机环境。 |
| `test` | 运行离线测试。 |
| `regression` | 运行发布门禁回归。 |
| `demo` | 运行本地裸仓库示例。 |
| `check` | 运行本地检查。 |
| `release-check` | 运行 `check` 加脱敏扫描。 |
| `install` / `uninstall` | 安装或卸载本地工具。 |

打包发布前，运行 `make release-check`，并用 `examples/scan-tree.sh` 检查不应公开的信息。

---

## 6. 贡献与报告

欢迎通过向 `main` 提 PR 贡献；改动尽量小，并附带离线测试。安全问题请按 [SECURITY.md](SECURITY.md) 私下报告，不要开公开 issue。

## 7. 许可证

采用 [Apache-2.0](LICENSE)。

## 多仓库用法

```bash
tomatoctl dispatch <repo> <task>
tomatoctl receive  <repo> <task>
tomatoctl verify   <repo> <task>
tomatoctl publish  <repo> <task> --apply --confirm <sha>
```
