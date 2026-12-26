"""EvidenceStore（v0.2.3e §3.5）：JSONL append-only + canonical JSON 哈希链（P1-4）。

canonical_json 规则（§3.5 P1-4；v0.2.3e §2.2 同基线）：
- 去顶层 integrity 字段后序列化；键按 UTF-8 字节字典序递归排序；数组保序；
- UTF-8 无 BOM；ensure_ascii=False；separators=(",", ":")；无换行；
- 整数规范字面量；浮点最短往返（repr）；禁止 NaN/Infinity/-0.0；
- record_hash = SHA256(canonical_record)；prev_hash = 上一条 record_hash；genesis seq=1/prev=64 个 0。
"""
from __future__ import annotations

import hashlib
import json
import os
import re
from pathlib import Path

GENESIS_HASH = "0" * 64

_INT_RE = re.compile(r"^-?(0|[1-9][0-9]*)$")


def _check_numbers(obj) -> None:
    if isinstance(obj, float):
        if obj != obj or obj in (float("inf"), float("-inf")):
            raise ValueError("NaN/Infinity forbidden in canonical json")
        if obj == 0.0 and str(obj)[0] == "-":
            raise ValueError("-0.0 forbidden in canonical json")
    elif isinstance(obj, dict):
        for v in obj.values():
            _check_numbers(v)
    elif isinstance(obj, list):
        for v in obj:
            _check_numbers(v)


def canonical_json(obj) -> str:
    """规范 JSON 序列化（单行；键递归 UTF-8 字节字典序）。"""
    _check_numbers(obj)
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def record_hash(record_without_integrity: dict) -> str:
    return hashlib.sha256(canonical_json(record_without_integrity).encode("utf-8")).hexdigest()


class IntegrityError(Exception):
    def __init__(self, message: str, seq: int | None = None, offset: int | None = None):
        super().__init__(message)
        self.seq = seq
        self.offset = offset


class EvidenceStore:
    def __init__(self, path: Path):
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self._seq = self._load_last_seq()

    @staticmethod
    def _parse_row(line: str) -> dict | None:
        """【F6】坏行容错：非 JSON/缺字段 → None，不抛异常。"""
        try:
            row = json.loads(line)
        except (json.JSONDecodeError, ValueError):
            return None
        if not isinstance(row, dict):
            return None
        return row

    def _load_last_seq(self) -> int:
        if not self.path.exists():
            return 0
        last = 0
        with open(self.path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                row = self._parse_row(line)
                if row is None:
                    continue
                seq = row.get("seq")
                if isinstance(seq, int):
                    last = seq
        return last

    def append(self, item: dict) -> dict:
        """幂等追加：同 operation_id+kind 已存在则不重复写（返回已存在行）。"""
        op_id = item.get("operation_id")
        kind = item.get("kind")
        if op_id is not None:
            existing = self.find(op_id, kind)
            if existing is not None:
                return existing
        seq = self._seq + 1
        row = dict(item)
        row["seq"] = seq
        row["evidence_id"] = f"ev-{seq:06d}"
        row.setdefault("status", "recorded")
        without = {k: v for k, v in row.items() if k != "integrity"}
        h = record_hash(without)
        prev = self._last_hash() or GENESIS_HASH
        row["integrity"] = {"sha256": h, "prev_hash": prev}
        line = canonical_json(row) + "\n"
        with open(self.path, "a", encoding="utf-8", newline="") as f:
            f.write(line)
            f.flush()
            os.fsync(f.fileno())
        self._seq = seq
        return row

    def _last_hash(self) -> str | None:
        if not self.path.exists():
            return None
        last_hash = None
        with open(self.path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                row = self._parse_row(line)
                if row is None:
                    continue
                integrity = row.get("integrity")
                # 【F6】只认带 integrity.sha256 的证据行；坏行/缺字段跳过
                if isinstance(integrity, dict) and isinstance(integrity.get("sha256"), str):
                    last_hash = integrity["sha256"]
        return last_hash

    def find(self, operation_id: str, kind: str | None = None) -> dict | None:
        if not self.path.exists():
            return None
        with open(self.path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                row = self._parse_row(line)
                if row is None:
                    continue
                if row.get("operation_id") == operation_id and (kind is None or row.get("kind") == kind):
                    return row
        return None

    def list(self, task_id: str, kind: str | None = None) -> list[dict]:
        out = []
        if not self.path.exists():
            return out
        with open(self.path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                row = self._parse_row(line)
                if row is None:
                    continue
                if row.get("task_id") == task_id and (kind is None or row.get("kind") == kind):
                    out.append(row)
        return out

    def verify_integrity(self) -> dict:
        """五步校验（§3.5）：单条哈希/链式指向/seq 连续/半行/链断裂；不静默修复。

        【F6】坏行/缺 integrity 字段 → 报告位置并返回 IntegrityReport，不抛异常。
        """
        report = {"ok": True, "errors": [], "count": 0}
        if not self.path.exists():
            return report
        prev_hash = GENESIS_HASH
        expect_seq = 1
        with open(self.path, "rb") as f:
            offset = 0
            for raw in f:
                if not raw.endswith(b"\n"):
                    report["ok"] = False
                    report["errors"].append(
                        {"type": "half_line", "offset": offset, "seq": expect_seq}
                    )
                    break
                text = raw.decode("utf-8", errors="replace")
                offset += len(raw)
                try:
                    row = json.loads(text)
                except json.JSONDecodeError:
                    report["ok"] = False
                    report["errors"].append(
                        {"type": "parse_error", "offset": offset, "seq": expect_seq}
                    )
                    break
                if not isinstance(row, dict):
                    report["ok"] = False
                    report["errors"].append(
                        {"type": "bad_row", "offset": offset, "seq": expect_seq}
                    )
                    break
                integrity = row.get("integrity")
                if not isinstance(integrity, dict) or "sha256" not in integrity or "prev_hash" not in integrity:
                    report["ok"] = False
                    report["errors"].append(
                        {"type": "missing_integrity", "offset": offset,
                         "seq": row.get("seq"), "expect_seq": expect_seq}
                    )
                    break
                without = {k: v for k, v in row.items() if k != "integrity"}
                try:
                    h = record_hash(without)
                except (TypeError, ValueError) as e:
                    report["ok"] = False
                    report["errors"].append(
                        {"type": "unhashable_row", "offset": offset,
                         "seq": row.get("seq"), "detail": str(e)}
                    )
                    break
                if h != integrity["sha256"]:
                    report["ok"] = False
                    report["errors"].append({"type": "hash_mismatch", "seq": row.get("seq")})
                if integrity["prev_hash"] != prev_hash:
                    report["ok"] = False
                    report["errors"].append({"type": "chain_break", "seq": row.get("seq")})
                if row.get("seq") != expect_seq:
                    report["ok"] = False
                    report["errors"].append(
                        {"type": "seq_gap", "seq": row.get("seq"), "expect": expect_seq}
                    )
                prev_hash = integrity["sha256"]
                expect_seq = (row.get("seq") or expect_seq) + 1
                report["count"] += 1
        return report
