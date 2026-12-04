import json
from pathlib import Path
import re
import sys
import time

def documents(text):
    decoder = json.JSONDecoder()
    while text.strip():
        data, end = decoder.raw_decode(text.lstrip())
        yield data
        text = text.lstrip()[end:]

def label(value):
    if isinstance(value, str) and re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_: +./<>,()*\[\]~&-]{0,170}", value) and "/" not in value:
        return value
    return "unavailable"

def crash(report, pid, bundle):
    path = Path(report.get("procPath") or "/")
    exact_main = path == bundle / "Contents/MacOS/MrCall Desktop"
    main = exact_main and type(report.get("pid")) is int and (pid is None or report["pid"] == pid)
    helper = pid is not None and pid in (report.get("parentPid"), report.get("responsiblePid")) and path.name.startswith("MrCall Desktop Helper")
    if not (main or helper) or not path.is_relative_to(bundle):
        return None
    cause = report.get("exception", {})
    reason = report.get("termination", {})
    thread = report.get("faultingThread")
    images = report.get("usedImages", [])
    threads = report.get("threads", [])
    frames = []
    if type(thread) is int and 0 <= thread < len(threads):
        for frame in threads[thread].get("frames", [])[:12]:
            idx = frame.get("imageIndex")
            image = images[idx] if type(idx) is int and 0 <= idx < len(images) else {}
            frames.append({"image": label(image.get("name")), "symbol": label(frame.get("symbol")),
                           "imageOffset": frame.get("imageOffset") if type(frame.get("imageOffset")) is int else None})
    return {"process": "main" if main else "signed bundle helper", "pid": report.get("pid"),
            "identity": "PID and bundle path" if pid is not None else "exact new installation path and time", "exception": label(cause.get("type")),
            "signal": label(cause.get("signal")), "namespace": label(reason.get("namespace")),
            "terminationCode": reason.get("code") if type(reason.get("code")) is int else None,
            "faultingThread": thread if type(thread) is int else None, "frames": frames}

def collect(launch, bundle, log, folders, deadline):
    found = {}
    while True:
        for folder in folders:
            for file in folder.glob("MrCall*.ips"):
                try:
                    if file.stat().st_mtime < launch.get("started", float("inf")) or file.stat().st_size > 16_000_000:
                        continue
                    for doc in documents(file.read_text()):
                        hit = crash(doc, launch.get("pid"), bundle)
                        if hit:
                            found[file] = hit
                except (OSError, ValueError):
                    continue
        if time.monotonic() >= deadline or any(hit["process"] == "main" for hit in found.values()):
            break
        time.sleep(1)
    raw = log.read_bytes()[:2_000_000].lower() if log.is_file() else b""
    messages = ["sandbox initialization failed", "code signature invalid", "gpu process isn't usable",
                "failed to initialize", "check failed", "library not loaded", "no usable sandbox"]
    return {"crashes": list(found.values()), "electronLogAvailable": bool(raw),
            "observedStartupMessages": [m for m in messages if m.encode() in raw]}

if __name__ == "__main__":
    launch_path, bundle, log, out = map(Path, sys.argv[1:5])
    launch = json.loads(launch_path.read_text()) if launch_path.exists() else {}
    folders = [Path.home() / "Library/Logs/DiagnosticReports", Path("/Library/Logs/DiagnosticReports")]
    wait = 20 if launch.get("started") and not launch.get("stableVisibleWindow") else 0
    data = collect(launch, bundle.resolve(), log, folders, time.monotonic() + wait)
    out.write_text(json.dumps(data, indent=2))
