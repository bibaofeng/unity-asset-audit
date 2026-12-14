# unity-asset-audit

[![CI](https://github.com/bibaofeng/unity-asset-audit/actions/workflows/ci.yml/badge.svg)](https://github.com/bibaofeng/unity-asset-audit/actions/workflows/ci.yml)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

Zero-dependency static CLI auditor for Unity `Assets/` folders. Detect **unreferenced assets**, **duplicate files (SHA-256)**, **oversized textures/audio**, and **orphan `.meta` files** directly in CI **without launching Unity Editor**.

## Quick Start

```bash
pip install -e .
unity-asset-audit /path/to/UnityProject/Assets --max-mb 2.0 --format markdown
```

### CI Gate Mode

```bash
unity-asset-audit ./Assets --fail-on-unused --fail-on-orphan-meta
```

## Features

- **Zero Unity Editor Dependency**: Parses `.meta` GUIDs and YAML references (`.unity`, `.prefab`, `.mat`, `.asset`, `.controller`, `.anim`, `.shadergraph`, `.vfx`) purely statically.
- **`Resources/` Aware**: Automatically exempts `Resources/` assets from unused checks by default.
- **Duplicate Detection**: Chunked SHA-256 hashing flags identical assets wasting build size.
- **Markdown & JSON Output**: Ready for GitHub Actions PR comments or dashboards.

## Run Tests

```bash
python -m unittest discover -s tests -v
```
