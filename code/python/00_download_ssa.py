#!/usr/bin/env python3
"""Download SSA OACT cohort and period life tables (TR 2024).

SSA Akamai often returns 403 to non-browser clients. This script:
  1) Tries HTTPS download with a browser User-Agent
  2) Leaves any existing raw files in place if download fails
  3) Writes a manifest of present files and completeness notes

Expected outputs under data/raw/ssa/:
  ssa_cohort_{male,female}_alt2_TR2024.txt
  ssa_period_{male,female}_hist_TR2024.txt
  ssa_period_{male,female}_alt2_TR2024.txt
"""
from __future__ import annotations

import json
import urllib.error
import urllib.request
from pathlib import Path

PROJECT = Path(__file__).resolve().parents[2]
RAW = PROJECT / "data/raw/ssa"
OUT_JSON = PROJECT / "outputs/00_download_ssa.json"

# TR2024 OACT HistEst paths (Alt2 = intermediate / best estimate for projected cells)
FILES = {
    "ssa_cohort_male_alt2_TR2024.txt":
        "https://www.ssa.gov/oact/HistEst/CohLifeTables/2024/CohLifeTables_M_Alt2_TR2024.txt",
    "ssa_cohort_female_alt2_TR2024.txt":
        "https://www.ssa.gov/oact/HistEst/CohLifeTables/2024/CohLifeTables_F_Alt2_TR2024.txt",
    "ssa_period_male_hist_TR2024.txt":
        "https://www.ssa.gov/oact/HistEst/PerLifeTables/2024/PerLifeTables_M_Hist_TR2024.txt",
    "ssa_period_female_hist_TR2024.txt":
        "https://www.ssa.gov/oact/HistEst/PerLifeTables/2024/PerLifeTables_F_Hist_TR2024.txt",
    "ssa_period_male_alt2_TR2024.txt":
        "https://www.ssa.gov/oact/HistEst/PerLifeTables/2024/PerLifeTables_M_Alt2_TR2024.txt",
    "ssa_period_female_alt2_TR2024.txt":
        "https://www.ssa.gov/oact/HistEst/PerLifeTables/2024/PerLifeTables_F_Alt2_TR2024.txt",
}

UA = (
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Safari/605.1.15"
)


def log(msg: str) -> None:
    print(f"[00_download_ssa] {msg}", flush=True)


def try_download(url: str, dest: Path) -> dict:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": UA, "Accept": "text/plain,*/*"},
    )
    try:
        with urllib.request.urlopen(req, timeout=120) as resp:
            data = resp.read()
        dest.write_bytes(data)
        return {"status": "downloaded", "bytes": len(data), "url": url}
    except Exception as exc:  # noqa: BLE001 — surface any network/HTTP failure
        return {"status": "failed", "error": f"{type(exc).__name__}: {exc}", "url": url}


def main() -> int:
    RAW.mkdir(parents=True, exist_ok=True)
    results = {}
    for name, url in FILES.items():
        dest = RAW / name
        if dest.exists() and dest.stat().st_size > 0:
            log(f"exists {name} ({dest.stat().st_size:,} bytes) — skip download")
            results[name] = {
                "status": "already_present",
                "bytes": dest.stat().st_size,
                "url": url,
            }
            continue
        log(f"download {name}")
        info = try_download(url, dest)
        results[name] = info
        if info["status"] == "downloaded":
            log(f"  wrote {dest} ({info['bytes']:,} bytes)")
        else:
            log(f"  FAILED: {info['error']}")
            log("  Place the file manually (browser download) or via Cursor WebFetch.")

    present = [n for n, r in results.items() if (RAW / n).exists()]
    missing = [n for n in FILES if n not in present]
    # Note: large SSA text files are often truncated at 1_000_000 bytes by fetch tools.
    trunc = {
        n: (RAW / n).stat().st_size
        for n in present
        if (RAW / n).stat().st_size == 1_000_000
    }
    summary = {
        "raw_dir": str(RAW),
        "results": results,
        "present": present,
        "missing": missing,
        "exactly_1mb_possibly_truncated": trunc,
        "note": (
            "Historical q(x) is assumption-invariant across TR alternatives; "
            "Alt2 used for projected cells. Truncated 1MB files still cover "
            "complete single-year ages for cohorts/years ~1900-2000; tidy scripts "
            "drop incomplete trailing groups and Lexis-fill period gaps."
        ),
    }
    OUT_JSON.parent.mkdir(parents=True, exist_ok=True)
    OUT_JSON.write_text(json.dumps(summary, indent=2))
    log(f"Wrote {OUT_JSON}; present={len(present)} missing={len(missing)}")
    return 0 if not missing else 2


if __name__ == "__main__":
    raise SystemExit(main())
