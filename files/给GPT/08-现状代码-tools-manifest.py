"""ANALYSIS_TOOL_MANIFEST — P1 确定性分析工具注册表（R3 §4.5 全字段）。

来源声明：工具本体迁移自 arcanum-spark codeark（master a96626a, MIT）；
PITAX 规则元数据为 Arcanum PITAX taxonomy（Jason Haddix / Arcanum Information
Security，CC BY 4.0）— 见 THIRD_PARTY_NOTICES.md。

P1 预期值（R3 §4.5 / 任务书 §2.3）：
  filesystem="none"（内存输入）/ network="NONE" / subprocess="NONE" /
  side_effects="none" / input_scope="files_dict_only" / mutates=false /
  idempotent=true / timeout_s=30 / output_limit_bytes=1048576（1 MiB）。
不得登记任何目录扫描工具（目录遍历入口按设计排除）。
"""
from __future__ import annotations

__all__ = ["ANALYSIS_TOOL_MANIFEST", "TOOL_IDS", "REQUIRED_FIELDS"]

# R3 §4.5 全部字段
REQUIRED_FIELDS = (
    "tool_id", "version", "entrypoint", "input_schema", "output_schema",
    "filesystem", "network", "subprocess", "side_effects", "timeout_s",
    "output_limit_bytes", "license", "source", "input_scope", "mutates",
    "idempotent",
)

_VERSION = "0.3.0+arcanum-a96626a"
_SOURCE = "arcanum-spark codeark (master a96626a, MIT)"
_FILES_DICT_INPUT = {
    "type": "object",
    "properties": {
        "files": {
            "type": "object",
            "additionalProperties": {"type": "string"},
            "description": "文件路径到文件内容的映射字典（内存输入；key 仅作分类/报告标识）",
        }
    },
    "required": ["files"],
}
_FINDINGS_OUTPUT = {
    "type": "array",
    "items": {"type": "object"},
    "description": "findings/report_dict 列表（可序列化）",
}
# 【P0-2】quarantine_files 返回 (safe_files, stats) 二元组，与 findings 数组不同
_QUARANTINE_OUTPUT = {
    "type": "array",
    "prefixItems": [
        {"type": "object", "description": "safe_files: {path: sanitized_text}"},
        {"type": "object", "description": "stats"},
    ],
    "minItems": 2,
    "maxItems": 2,
    "description": "quarantine_files returns (safe_files, stats) tuple",
}

_COMMON = {
    "version": _VERSION,
    "input_schema": _FILES_DICT_INPUT,
    "output_schema": _FINDINGS_OUTPUT,
    "filesystem": "none",
    "network": "NONE",
    "subprocess": "NONE",
    "side_effects": "none",
    "timeout_s": 30,
    "output_limit_bytes": 1048576,
    "input_scope": "files_dict_only",
    "mutates": False,
    "idempotent": True,
}

ANALYSIS_TOOL_MANIFEST: list[dict] = [
    {
        **_COMMON,
        "tool_id": "pitax_scan",
        "entrypoint": "agent.analysis.tools.pitax_scan:scan_repo",
        "license": "MIT",
        "source": f"{_SOURCE}; PITAX rules metadata CC BY 4.0 (Arcanum) — see THIRD_PARTY_NOTICES.md",
    },
    {
        **_COMMON,
        "tool_id": "static_scan",
        "entrypoint": "agent.analysis.tools.static_scan:scan_repo",
        "license": "MIT",
        "source": _SOURCE,
    },
    {
        **_COMMON,
        "tool_id": "taint_flow",
        "entrypoint": "agent.analysis.tools.taint_flow:scan_repo",
        "license": "MIT",
        "source": _SOURCE,
    },
    {
        **_COMMON,
        "tool_id": "dep_scan",
        "entrypoint": "agent.analysis.tools.dep_scan:scan_deps",
        "license": "MIT",
        "source": _SOURCE,
    },
    {
        **_COMMON,
        "tool_id": "quarantine",
        "entrypoint": "agent.analysis.quarantine:quarantine_files",
        "output_schema": _QUARANTINE_OUTPUT,
        "license": "MIT",
        "source": _SOURCE,
    },
]

TOOL_IDS = [t["tool_id"] for t in ANALYSIS_TOOL_MANIFEST]
