"""unity-asset-audit 单元测试集。"""

from __future__ import annotations

import pathlib
import tempfile
import unittest

from unity_asset_audit.auditor import audit_unity_assets
from unity_asset_audit.cli import main


class UnityAssetAuditTests(unittest.TestCase):
    """验证未引用资源、重复哈希、大文件与孤儿 .meta 检测逻辑。"""

    def _create_asset(
        self,
        root: pathlib.Path,
        rel_path: str,
        guid: str,
        content: bytes,
    ) -> pathlib.Path:
        """在临时 Assets 目录创建资源文件及配套 .meta 文件。"""
        target = root / rel_path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(content)
        meta = root / f"{rel_path}.meta"
        meta.write_text(f"fileFormatVersion: 2\nguid: {guid}\n", encoding="utf-8")
        return target

    def test_detects_unused_duplicates_oversized_and_orphan_meta(self) -> None:
        """综合验证四大核心审计指标。"""
        with tempfile.TemporaryDirectory() as tmp:
            assets = pathlib.Path(tmp) / "Assets"
            assets.mkdir()

            used_guid = "11111111111111111111111111111111"
            unused_guid = "22222222222222222222222222222222"
            dup_guid = "33333333333333333333333333333333"
            res_guid = "44444444444444444444444444444444"

            self._create_asset(assets, "Textures/hero.png", used_guid, b"A" * 2048)
            self._create_asset(assets, "Textures/unused.png", unused_guid, b"B" * 4096)
            self._create_asset(assets, "Textures/hero_copy.png", dup_guid, b"A" * 2048)
            # Resources 目录下的资产默认豁免未引用检查
            self._create_asset(assets, "Resources/dynamic.png", res_guid, b"C" * 512)

            # 场景文件仅引用 hero.png
            scene = assets / "Scenes/Main.unity"
            scene.parent.mkdir(parents=True, exist_ok=True)
            scene.write_text(
                f"m_Texture: {{fileID: 2800000, guid: {used_guid}, type: 3}}\n",
                encoding="utf-8",
            )

            # 孤儿 .meta 文件（对应资源已被删）
            (assets / "Textures/deleted.png.meta").write_text(
                "fileFormatVersion: 2\nguid: 55555555555555555555555555555555\n",
                encoding="utf-8",
            )

            report = audit_unity_assets(assets, oversize_threshold_bytes=3000)

            self.assertEqual(report.total_assets, 4)
            unused_paths = {a.rel_path for a in report.unused_assets}
            self.assertEqual(unused_paths, {"Textures/unused.png", "Textures/hero_copy.png"})
            self.assertEqual([a.rel_path for a in report.oversized_assets], ["Textures/unused.png"])
            self.assertEqual(len(report.duplicate_groups), 1)
            self.assertEqual(report.orphan_meta_files, ["Textures/deleted.png.meta"])

            # 验证 CLI 门禁返回码
            self.assertEqual(main([str(assets), "--fail-on-unused"]), 1)
            self.assertEqual(main([str(assets), "--format", "json"]), 0)


if __name__ == "__main__":
    unittest.main()
