"""CLI entrypoint for running the Multi-Source Candidate Data Transformer.

Usage:
    python cli.py --inputs sample_data/ --config configs/default.json
"""
from __future__ import annotations

import argparse
import json
import logging
import sys

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

from src.pipeline import load_default_config, run_pipeline_on_dir


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Multi-Source Candidate Profile Merger & Transformer")
    parser.add_argument("--inputs", required=True, help="Directory containing input files or a single input file")
    parser.add_argument("--config", help="Path to a projection config JSON (default: configs/default.json)")
    parser.add_argument("--github", help="Optional GitHub username to include")
    parser.add_argument("--output", help="Write result JSON here instead of stdout")
    parser.add_argument("--canonical", action="store_true",
                        help="Print the full canonical profiles instead of projected shapes")
    parser.add_argument("--access-level", dest="access_level", default="recruiter",
                        choices=["recruiter", "recruiter_lead", "admin"],
                        help="Caller access level. 'admin'/'recruiter_lead' can view full provenance. (default: recruiter)")
    parser.add_argument("-v", "--verbose", action="store_true", help="Enable debug logging")
    args = parser.parse_args(argv)

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(levelname)s %(name)s: %(message)s",
    )

    if args.config:
        with open(args.config, "r", encoding="utf-8") as fh:
            config = json.load(fh)
    else:
        config = load_default_config()

    result = run_pipeline_on_dir(
        args.inputs,
        config=config,
        github_username=args.github,
        access_level=args.access_level,
    )

    print(f"\n=== {result['candidate_count']} candidate(s) from "
          f"{len(result['sources'])} source(s) "
          f"(LLM {'on' if result['llm_enabled'] else 'off'}) ===", file=sys.stderr)
    for s in result["sources"]:
        line = f"  [{s['status']}] {s['source']} ({s['type']}) -> {s['records']} record(s)"
        if s.get("warnings"):
            line += f"  warnings: {'; '.join(s['warnings'][:3])}"
        print(line, file=sys.stderr)
    for v in result["validations"]:
        flag = "OK " if v["ok"] else "BAD"
        print(f"  validate[{flag}] {v['candidate_id']}"
              + (f": {v['errors']}" if v["errors"] else ""), file=sys.stderr)

    payload = result["canonical"] if args.canonical else result["profiles"]
    text = json.dumps(payload, indent=2, ensure_ascii=False)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as fh:
            fh.write(text)
        print(f"\nWrote results to {args.output}", file=sys.stderr)
    else:
        print(text)

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
