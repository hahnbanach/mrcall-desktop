"""Write selected synthetic failure details to a recipient-encrypted private diagnostic."""

import argparse
import json
import subprocess
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("work", type=Path)
    parser.add_argument("certificate", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    traces = []
    for path in sorted(args.work.glob("run-*/measure-*/results.jsonl")):
        for line in path.read_bytes().splitlines(keepends=True):
            if not line.endswith(b"\n"):
                continue
            r = json.loads(line)
            if r["role"] != "CHAT":
                continue
            if r.get("scoring", {}).get("label_match") is True and r["scoring"].get("bars_ok") is True:
                continue
            answer = r.get("answer") or {}
            traces.append(
                {
                    "arm": r["arm"],
                    "case": r["case_id"],
                    "mode": r["mode"],
                    "status": r["status"],
                    "failure": r.get("failure"),
                    "score": r.get("scoring"),
                    "exception": r.get("exception_diagnostic"),
                    "dispatch_count": len(r.get("dispatches", [])),
                    "trace": {
                        k: answer.get(k)
                        for k in ("text", "first", "later", "approval_trace", "judge_output")
                    },
                }
            )
    subprocess.run(
        [
            "openssl",
            "cms",
            "-encrypt",
            "-aes-256-gcm",
            "-binary",
            "-outform",
            "DER",
            "-out",
            str(args.output),
            str(args.certificate),
        ],
        input=json.dumps(traces).encode(),
        check=True,
    )


if __name__ == "__main__":
    main()
