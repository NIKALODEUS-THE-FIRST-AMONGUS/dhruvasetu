"""The buoy's report: 42 bytes of measurements and an 8-byte authentication tag.

The layout is not written here. It is read from contract/report.v*.json, the one
definition shared by the buoy, the receiver, the server and the web page. Version 1
is the original layout; version 2 is the same 50 bytes with the backlog in one byte
and the dissolved oxygen of the last winch cycle in byte 41. A frame is decoded by
the version in its first byte; encode() writes version 1 unless told otherwise.
"""
from __future__ import annotations

import hmac
import json
import struct
from pathlib import Path
from typing import Any

from .cmac import aes_cmac

CONTRACT_DIR = Path(__file__).resolve().parents[2] / "contract"
CONTRACTS: dict[int, dict[str, Any]] = {}
for _path in sorted(CONTRACT_DIR.glob("report.v*.json")):
    _contract = json.loads(_path.read_text(encoding="utf-8"))
    CONTRACTS[int(_contract["version"])] = _contract
CONTRACT_PATH = CONTRACT_DIR / "report.v1.json"
CONTRACT: dict[str, Any] = CONTRACTS[1]

_STRUCT_CODES = {"u8": "B", "i8": "b", "u16": "H", "i16": "h", "u32": "I", "i32": "i"}
_RANGES = {
    "u8": (0, 0xFF), "i8": (-0x80, 0x7F), "u16": (0, 0xFFFF),
    "i16": (-0x8000, 0x7FFF), "u32": (0, 0xFFFFFFFF), "i32": (-0x80000000, 0x7FFFFFFF),
}
FIELDS: list[dict[str, Any]] = CONTRACT["fields"]
STATES: list[str] = CONTRACT["states"]
FLAG_BITS: dict[str, int] = CONTRACT["flag_bits"]
VERSION: int = CONTRACT["version"]
PAYLOAD_BYTES: int = CONTRACT["payload_bytes"]
TAG_BYTES: int = CONTRACT["tag_bytes"]
FRAME_BYTES = PAYLOAD_BYTES + TAG_BYTES
MESSAGE_TYPES = ["report"]
_FIXED = ("header", "buoy", "seq", "flags", "backlog")


class _Layout:
    """One contract version: its fields in order, their packer and the measured ones."""

    def __init__(self, contract: dict[str, Any]) -> None:
        self.contract = contract
        self.version = int(contract["version"])
        self.fields: list[dict[str, Any]] = contract["fields"]
        self.states: list[str] = contract["states"]
        self.flag_bits: dict[str, int] = contract["flag_bits"]
        self.payload_bytes = int(contract["payload_bytes"])
        self.tag_bytes = int(contract["tag_bytes"])
        self.packer = struct.Struct("<" + "".join(_STRUCT_CODES[field["type"]] for field in self.fields))
        if self.packer.size != self.payload_bytes:
            raise RuntimeError(f"contract version {self.version} lists {self.packer.size} payload bytes, not {self.payload_bytes}")
        if self.payload_bytes + self.tag_bytes != FRAME_BYTES:
            raise RuntimeError(f"contract version {self.version} is not {FRAME_BYTES} bytes long")
        self.measured = [field for field in self.fields if field["name"] not in _FIXED]
        self.backlog_max = _RANGES[next(field["type"] for field in self.fields if field["name"] == "backlog")][1]


LAYOUTS: dict[int, _Layout] = {version: _Layout(contract) for version, contract in CONTRACTS.items()}
_PACKER = LAYOUTS[1].packer
_MEASURED = LAYOUTS[1].measured


def _to_raw(field: dict[str, Any], value: float | None) -> int:
    low, high = _RANGES[field["type"]]
    if value is None:
        if "invalid" not in field:
            raise ValueError(f"{field['name']} is required")
        return int(field["invalid"])
    raw = round((value - field.get("offset", 0)) / field.get("scale", 1))
    if not low <= raw <= high or raw == field.get("invalid"):
        raise ValueError(f"{field['name']} = {value} does not fit a {field['type']}")
    return raw


def _from_raw(field: dict[str, Any], raw: int) -> float | int | None:
    if raw == field.get("invalid"):
        return None
    if "scale" not in field and "offset" not in field:
        return raw
    value = raw * field.get("scale", 1) + field.get("offset", 0)
    digits = max(0, len(f"{field.get('scale', 1):.7f}".rstrip("0").split(".")[1]))
    return round(value, digits)


def encode(report: dict[str, Any], key: bytes, version: int = 1) -> bytes:
    """Pack a report into its 50 bytes. `key` is the buoy's 16-byte AES key."""
    layout = LAYOUTS.get(version)
    if layout is None:
        raise ValueError(f"no contract for format version {version}")
    flags = layout.states.index(report["state"])
    for name, bit in layout.flag_bits.items():
        if report.get(name):
            flags |= 1 << bit
    values = {
        "header": (layout.version << 4) | MESSAGE_TYPES.index(report.get("type", "report")),
        "buoy": report["buoy"],
        "seq": report["seq"] & 0xFFFF,
        "flags": flags,
        "backlog": min(report.get("backlog", 0), layout.backlog_max),
    }
    for field in layout.measured:
        values[field["name"]] = _to_raw(field, report.get(field["name"]))
    payload = layout.packer.pack(*(values[field["name"]] for field in layout.fields))
    return payload + aes_cmac(key, payload)[: layout.tag_bytes]


def decode(frame: bytes, key: bytes | None = None) -> dict[str, Any]:
    """Unpack 50 bytes of any known version. With a key, `tag_ok` says whether the tag is the buoy's."""
    if len(frame) != FRAME_BYTES:
        raise ValueError(f"a report is {FRAME_BYTES} bytes, not {len(frame)}")
    version, kind = frame[0] >> 4, frame[0] & 0x0F
    layout = LAYOUTS.get(version)
    if layout is None or kind >= len(MESSAGE_TYPES):
        raise ValueError(f"unknown format version {version} or message type {kind}")
    payload, tag = frame[: layout.payload_bytes], frame[layout.payload_bytes:]
    raw = dict(zip((field["name"] for field in layout.fields), layout.packer.unpack(payload)))
    report: dict[str, Any] = {
        "version": version,
        "type": MESSAGE_TYPES[kind],
        "buoy": raw["buoy"],
        "seq": raw["seq"],
    }
    for field in layout.measured:
        report[field["name"]] = _from_raw(field, raw[field["name"]])
    state_index = raw["flags"] & 0b11
    if state_index >= len(layout.states):
        raise ValueError(f"unknown state {state_index}")
    report["state"] = layout.states[state_index]
    for name, bit in layout.flag_bits.items():
        report[name] = bool(raw["flags"] >> bit & 1)
    report["backlog"] = raw["backlog"]
    report["tag_ok"] = None if key is None else hmac.compare_digest(aes_cmac(key, payload)[: layout.tag_bytes], tag)
    return report
