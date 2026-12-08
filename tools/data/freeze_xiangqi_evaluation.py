"""Freeze paired smoke/formal rosters and refresh reviewable evaluation manifests."""
from __future__ import annotations
import argparse
import hashlib
import json
from pathlib import Path
import sys
import yaml
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
from gambitbench.datasets.xiangqi.schema import load_records, sample_records

TASKS = {
    "d3": ("mate_in_one", "xiangqi-direct", "xiangqi_direct"),
    "c2": ("rule_variants", "xiangqi-rule", "xiangqi_rules"),
    "h2": ("history", "xiangqi-history", "xiangqi_history"),
    "m2": ("multimodal", "xiangqi-visual", "xiangqi_multimodal"),
}
RELEASE_ID = "xiangqi-2026-09-19-r1"
PROTOCOL_VERSION = "xiangqi-reasoning-v2"

def sha(path): return hashlib.sha256(path.read_bytes()).hexdigest()

def write(path, content, replace=False):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.exists() and path.read_text(encoding="utf-8") != content and not replace:
        raise FileExistsError(f"frozen content differs: {path}; use a new release or --replace after review")
    path.write_text(content, encoding="utf-8", newline="\n")

def main():
    """Current release rosters are immutable; validate them instead of sampling the retired pools."""
    from gambitbench.datasets.xiangqi.provenance import audit_xiangqi_release
    parser=argparse.ArgumentParser(description="Verify the accepted Xiangqi formal/smoke roster hashes without resampling")
    parser.add_argument("--replace",action="store_true",help="Rejected: accepted rosters require a separately reviewed release")
    args=parser.parse_args()
    if args.replace:
        parser.error("Accepted rosters are immutable; prepare and audit a new release instead of overwriting them")
    report=audit_xiangqi_release(ROOT/"data/xiangqi/provenance.json")
    print(json.dumps({"valid":report["technical_ready"],"records":report["stored_records"],"conditions":report["evaluation_conditions"],"model_calls":0}))
    return 0 if report["technical_ready"] else 1

if __name__ == "__main__": raise SystemExit(main())
