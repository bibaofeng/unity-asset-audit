"""unity-asset-audit 命令行入口。"""

from __future__ import annotations

import argparse
import json
import pathlib
import sys
from typing import List, Optional

from unity_asset_audit.auditor import audit_unity_assets


def build_parser() -> argparse.ArgumentParser:
    """构建命令行参数解析器。"""
    parser = argparse.ArgumentParser(
        prog="unity-asset-audit",
        description="Static Unity Assets/ auditor for unused, oversized, duplicate assets and orphan .meta files.",
    )
    parser.add_argument(
        "assets_dir",
        type=pathlib.Path,
        help="Path to the Unity project's Assets directory.",
    )
    parser.add_argument(
        "--max-mb",
        type=float,
        default=2.0,
        help="Oversized asset threshold in MB (default: 2.0).",
    )
    parser.add_argument(
        "--format",
        choices=("markdown", "json"),
        default="markdown",
        help="Output report format (default: markdown).",
    )
    parser.add_argument(
        "--fail-on-unused",
        action="store_true",
        help="Exit with code 1 if any unused assets are detected (useful for CI).",
    )
    parser.add_argument(
        "--fail-on-orphan-meta",
        action="store_true",
        help="Exit with code 1 if any orphan .meta files are detected.",
    )
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """CLI 主函数，返回进程退出码。"""
    parser = build_parser()
    args = parser.parse_args(argv)
    threshold_bytes = int(args.max_mb * 1024 * 1024)
    report = audit_unity_assets(
        args.assets_dir,
        oversize_threshold_bytes=threshold_bytes,
    )

    if args.format == "json":
        print(json.dumps(report.to_dict(), indent=2, ensure_ascii=False))
    else:
        print(report.to_markdown())

    if args.fail_on_unused and report.unused_assets:
        return 1
    if args.fail_on_orphan_meta and report.orphan_meta_files:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
