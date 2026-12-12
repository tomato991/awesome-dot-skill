"""P0-1 发布版本一致性：默认版本只允许一个真相来源。

回归来源（6.3 astra 审计）：v0.1.3 的 installer 默认仍取 v0.1.2，
所以「远端脚本内容 == 检出内容」通过，并不证明装出来的是 v0.1.3。
本测试把「README 徽标 / README 安装命令 / install.sh / install.ps1」四处默认版本
钉在一起，任何一处漂移即失败。
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def read(rel: str) -> str:
    return (ROOT / rel).read_text(encoding="utf-8")


def versions() -> dict[str, set[str]]:
    """各处声明的默认版本集合。"""
    out: dict[str, set[str]] = {}

    for name in ("README.md", "README.zh-CN.md"):
        text = read(name)
        found: set[str] = set()
        # 徽标行：`v0.1.3` · Preview
        found |= set(re.findall(r"`(v\d+\.\d+\.\d+)`\s*·\s*(?:Preview|预览版)", text))
        # 安装命令里的 raw tag
        found |= set(re.findall(r"raw\.githubusercontent\.com/[^/\s]+/[^/\s]+/(v\d+\.\d+\.\d+)/install\.", text))
        out[name] = found

    sh = read("install.sh")
    m = re.search(r'AWFK_DEFAULT_VERSION="(v\d+\.\d+\.\d+)"', sh)
    out["install.sh"] = {m.group(1)} if m else set()

    ps = read("install.ps1")
    m = re.search(r'\$env:AWFK_DEFAULT_VERSION\s*=\s*"(v\d+\.\d+\.\d+)"', ps)
    out["install.ps1"] = {m.group(1)} if m else set()

    return out


class TestReleasePin(unittest.TestCase):
    def test_every_surface_declares_exactly_one_version(self) -> None:
        for name, found in versions().items():
            self.assertEqual(len(found), 1, f"{name} 应有且仅有一个默认版本，实际: {sorted(found)}")

    def test_all_surfaces_agree(self) -> None:
        declared = versions()
        all_versions = set().union(*declared.values())
        self.assertEqual(
            len(all_versions), 1,
            "默认版本不一致：" + repr({k: sorted(v) for k, v in declared.items()}),
        )

    def test_default_version_matches_pyproject(self) -> None:
        pyproject = read("pyproject.toml")
        m = re.search(r'^version\s*=\s*"(\d+\.\d+\.\d+)"', pyproject, re.M)
        self.assertIsNotNone(m, "pyproject.toml 缺少 version")
        declared = set().union(*versions().values())
        self.assertEqual({f"v{m.group(1)}"}, declared)

    def test_no_stale_version_references(self) -> None:
        """README/两安装器里不得残留任何比默认版本更旧的 tag 引用。"""
        default = set().union(*versions().values()).pop()
        stale = []
        for name in ("README.md", "README.zh-CN.md", "install.sh", "install.ps1"):
            for found in re.findall(r"v\d+\.\d+\.\d+", read(name)):
                if found != default:
                    stale.append(f"{name}: {found}")
        self.assertEqual(stale, [], f"存在过期版本引用（默认 {default}）: {stale}")


if __name__ == "__main__":
    unittest.main(verbosity=2)
