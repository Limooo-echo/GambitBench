"""Validate the current reviewed Xiangqi data and pinned evidence, without APIs."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[2]
sys.path.insert(0,str(ROOT/"src"))
from gambitbench.datasets.xiangqi.provenance import audit_xiangqi_release

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest",type=Path,default=ROOT/"data/xiangqi/provenance.json")
    parser.add_argument("--technical",action="store_true",help="Check technical validity; licensing limits remain disclosed")
    parser.add_argument("--validation-report",type=Path)
    parser.add_argument("--output",type=Path)
    args=parser.parse_args()
    report=audit_xiangqi_release(args.manifest,validation_report=args.validation_report)
    if args.output:
        args.output.parent.mkdir(parents=True,exist_ok=True)
        args.output.write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n",encoding="utf-8")
    print(json.dumps({key:report[key] for key in ["technical_ready","experiment_ready","release_ready","stored_records","evaluation_conditions","model_calls","independent_validation_problems"]},ensure_ascii=False))
    return 0 if report["technical_ready" if args.technical else "release_ready"] else 1

if __name__=="__main__":
    raise SystemExit(main())
