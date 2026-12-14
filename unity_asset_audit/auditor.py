"""Unity 静态资源审计核心引擎（unity-asset-audit）。

无需启动 Unity Editor，静态解析 Assets/ 目录下的 .meta GUID、场景/预制体引用、
重复文件哈希以及大体积资源，生成结构化审计报告以辅助工程瘦身与 CI 门禁。
"""

from __future__ import annotations

import dataclasses
import hashlib
import json
import pathlib
import re
from typing import Dict, Iterable, List, Set

# 匹配 Unity .meta 文件中的 32 位十六进制 GUID
_META_GUID_RE = re.compile(r"^guid:\s*([0-9a-fA-F]{32})\s*$", re.MULTILINE)
# 匹配 YAML 文本资产（.unity/.prefab/.mat/.asset/.controller 等）中的 guid 引用
_REF_GUID_RE = re.compile(r"guid:\s*([0-9a-fA-F]{32})")

# 常见需要扫描引用的 Unity 文本序列化文件后缀
_REFERENCE_SCAN_EXTS: Set[str] = {
    ".unity",
    ".prefab",
    ".mat",
    ".asset",
    ".controller",
    ".overrideController",
    ".anim",
    ".playable",
    ".shadergraph",
    ".vfx",
}

# 常见的媒体/资源文件后缀（用于未引用检测）
_AUDITABLE_ASSET_EXTS: Set[str] = {
    ".png",
    ".jpg",
    ".jpeg",
    ".tga",
    ".psd",
    ".exr",
    ".wav",
    ".mp3",
    ".ogg",
    ".fbx",
    ".obj",
    ".mat",
    ".prefab",
    ".shader",
}


@dataclasses.dataclass(frozen=True)
class AssetEntry:
    """单个 Unity 资产元数据记录。"""

    rel_path: str
    guid: str
    size_bytes: int
    sha256: str


@dataclasses.dataclass(frozen=True)
class AuditReport:
    """Unity 项目静态资源审计报告。"""

    assets_root: str
    total_assets: int
    total_size_bytes: int
    unused_assets: List[AssetEntry]
    oversized_assets: List[AssetEntry]
    duplicate_groups: List[List[AssetEntry]]
    orphan_meta_files: List[str]

    def to_dict(self) -> Dict[str, object]:
        """将报告转换为可 JSON 序列化的字典结构。"""
        return {
            "assets_root": self.assets_root,
            "total_assets": self.total_assets,
            "total_size_bytes": self.total_size_bytes,
            "unused_count": len(self.unused_assets),
            "oversized_count": len(self.oversized_assets),
            "duplicate_group_count": len(self.duplicate_groups),
            "orphan_meta_count": len(self.orphan_meta_files),
            "unused_assets": [dataclasses.asdict(a) for a in self.unused_assets],
            "oversized_assets": [dataclasses.asdict(a) for a in self.oversized_assets],
            "duplicate_groups": [
                [dataclasses.asdict(a) for a in group]
                for group in self.duplicate_groups
            ],
            "orphan_meta_files": self.orphan_meta_files,
        }

    def to_markdown(self) -> str:
        """渲染人类可读的 Markdown 审计报告，便于在 GitHub PR 中展示。"""
        total_mb = self.total_size_bytes / (1024 * 1024)
        unused_mb = sum(a.size_bytes for a in self.unused_assets) / (1024 * 1024)
        lines = [
            "# Unity Asset Audit Report",
            "",
            f"- **Assets Root**: `{self.assets_root}`",
            f"- **Total Tracked Assets**: {self.total_assets} ({total_mb:.2f} MB)",
            f"- **Potentially Unused Assets**: {len(self.unused_assets)} ({unused_mb:.2f} MB)",
            f"- **Oversized Assets**: {len(self.oversized_assets)}",
            f"- **Duplicate Content Groups**: {len(self.duplicate_groups)}",
            f"- **Orphan `.meta` Files**: {len(self.orphan_meta_files)}",
        ]
        if self.unused_assets:
            lines.extend(["", "## Potentially Unused Assets", ""])
            for item in self.unused_assets[:20]:
                lines.append(
                    f"- `{item.rel_path}` ({item.size_bytes / 1024:.1f} KB)"
                )
        if self.duplicate_groups:
            lines.extend(["", "## Duplicate Assets (Same SHA-256)", ""])
            for group in self.duplicate_groups[:10]:
                paths = ", ".join(f"`{a.rel_path}`" for a in group)
                lines.append(f"- {paths}")
        return "\n".join(lines) + "\n"


def _compute_sha256(file_path: pathlib.Path) -> str:
    """分块计算文件 SHA-256，避免大文件一次性读入内存。"""
    digest = hashlib.sha256()
    with file_path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(65536), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _parse_meta_guid(meta_path: pathlib.Path) -> str | None:
    """从 .meta 文件提取 Unity GUID。"""
    try:
        content = meta_path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return None
    match = _META_GUID_RE.search(content)
    return match.group(1).lower() if match else None


def _collect_referenced_guids(assets_dir: pathlib.Path) -> Set[str]:
    """扫描场景、预制体、材质等 YAML 资产中出现的所有 GUID 引用。"""
    referenced: Set[str] = set()
    for path in assets_dir.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in _REFERENCE_SCAN_EXTS:
            continue
        try:
            content = path.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        for match in _REF_GUID_RE.finditer(content):
            referenced.add(match.group(1).lower())
    return referenced


def audit_unity_assets(
    assets_dir: pathlib.Path,
    oversize_threshold_bytes: int = 2 * 1024 * 1024,
    ignore_resources_folder: bool = True,
) -> AuditReport:
    """执行 Unity Assets 目录全量静态审计。

    Args:
      assets_dir: Unity 项目的 Assets 根目录路径。
      oversize_threshold_bytes: 大文件告警阈值（默认 2 MB）。
      ignore_resources_folder: 是否排除 Resources/ 下的动态加载资产。

    Returns:
      结构化的 AuditReport 实例。
    """
    root = assets_dir.resolve()
    if not root.is_dir():
        raise FileNotFoundError(f"Assets directory not found: {root}")

    referenced_guids = _collect_referenced_guids(root)
    entries: List[AssetEntry] = []
    orphan_metas: List[str] = []
    hash_buckets: Dict[str, List[AssetEntry]] = {}

    for meta_path in sorted(root.rglob("*.meta")):
        if not meta_path.is_file():
            continue
        target_path = meta_path.with_suffix("")
        rel_meta = meta_path.relative_to(root).as_posix()
        if not target_path.exists():
            orphan_metas.append(rel_meta)
            continue
        if target_path.is_dir():
            continue

        guid = _parse_meta_guid(meta_path)
        if not guid:
            continue

        size_bytes = target_path.stat().st_size
        rel_path = target_path.relative_to(root).as_posix()
        sha256 = _compute_sha256(target_path)
        entry = AssetEntry(
            rel_path=rel_path,
            guid=guid,
            size_bytes=size_bytes,
            sha256=sha256,
        )
        entries.append(entry)
        hash_buckets.setdefault(sha256, []).append(entry)

    unused: List[AssetEntry] = []
    oversized: List[AssetEntry] = []
    for entry in entries:
        ext = pathlib.Path(entry.rel_path).suffix.lower()
        in_resources = "/resources/" in f"/{entry.rel_path.lower()}"
        if entry.size_bytes >= oversize_threshold_bytes:
            oversized.append(entry)
        if ext in _AUDITABLE_ASSET_EXTS and entry.guid not in referenced_guids:
            if ignore_resources_folder and in_resources:
                continue
            unused.append(entry)

    duplicates = [
        group for group in hash_buckets.values() if len(group) > 1
    ]
    unused.sort(key=lambda item: item.size_bytes, reverse=True)
    oversized.sort(key=lambda item: item.size_bytes, reverse=True)

    return AuditReport(
        assets_root=str(root),
        total_assets=len(entries),
        total_size_bytes=sum(a.size_bytes for a in entries),
        unused_assets=unused,
        oversized_assets=oversized,
        duplicate_groups=duplicates,
        orphan_meta_files=orphan_metas,
    )
