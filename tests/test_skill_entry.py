"""P1 技能入口契约：SKILL.md 必须存在、frontmatter 合规、六个动作名与真实脚本一致。

回归来源（6.3 astra 审计）：仓库改名叫 skill，但内容仍是 tooling；
若不把入口与真实 wrapper 名字绑定，文档会再次与现实漂移。
"""
from __future__ import annotations

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / "SKILL.md"

ACTIONS = {
    "awfk-claim": "claim.py",
    "awfk-merge_gate": "merge_gate.py",
    "awfk-verify_publish": "verify_publish.py",
    "awfk-trusted_runner": "trusted_runner.py",
    "awfk-regression_gate": "regression_gate.py",
    "awfk-artifact_store": "artifact_store.py",
}


def frontmatter(text: str) -> dict[str, str]:
    m = re.match(r"^---\n(.*?)\n---\n", text, re.S)
    if not m:
        return {}
    out: dict[str, str] = {}
    key = None
    for line in m.group(1).splitlines():
        if re.match(r"^[a-zA-Z_][\w-]*:", line):
            key, _, val = line.partition(":")
            out[key.strip()] = val.strip()
        elif key and line.strip():
            out[key] += " " + line.strip()
    return out


class TestSkillEntry(unittest.TestCase):
    def setUp(self) -> None:
        self.assertTrue(SKILL.is_file(), "根目录缺少 SKILL.md")
        self.text = SKILL.read_text(encoding="utf-8")
        self.fm = frontmatter(self.text)

    def test_frontmatter_has_name_and_description(self) -> None:
        self.assertEqual(self.fm.get("name", "").strip(), "awesome-dot-skill")
        desc = self.fm.get("description", "").strip()
        self.assertGreater(len(desc), 60, "description 过短，无法被检索命中")

    def test_name_matches_repo_slug_and_readme(self) -> None:
        for name in ("README.md", "README.zh-CN.md"):
            text = (ROOT / name).read_text(encoding="utf-8")
            self.assertIn("SKILL.md", text, f"{name} 未链接 SKILL.md")

    def test_six_actions_documented_and_exist(self) -> None:
        for wrapper, script in ACTIONS.items():
            self.assertIn(wrapper, self.text, f"SKILL.md 未登记 {wrapper}")
            self.assertTrue((ROOT / "scripts" / script).is_file(), f"scripts/{script} 不存在")

    def test_publish_boundary_is_stated(self) -> None:
        for phrase in ("--confirm", "protected branch", "never executes candidate code"):
            self.assertIn(phrase, self.text, f"缺少边界声明: {phrase}")

    def test_install_url_uses_pinned_default_version(self) -> None:
        m = re.search(r'DEFAULT_VERSION(?:=| = )"?(v\d+\.\d+\.\d+)"?', (ROOT / "install.sh").read_text(encoding="utf-8"))
        self.assertIsNotNone(m, "install.sh 缺少 AWFK_DEFAULT_VERSION")
        self.assertIn(f"/{m.group(1)}/install.sh", self.text, "SKILL.md 安装命令未使用当前默认版本")


if __name__ == "__main__":
    unittest.main(verbosity=2)
