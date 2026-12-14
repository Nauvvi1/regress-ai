#!/usr/bin/env python3
"""Verify all research-file hashes; optional source verification from repository root."""
import argparse
import hashlib
import json
from pathlib import Path

parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--source", action="store_true", help="also compare measured source hashes with current checkout")
args = parser.parse_args()
root = Path(__file__).resolve().parent
errors = []
count = 0
for folder in ("baseline", "diagnostic", "matched", "shortlisting", "final"):
    directory = root / folder
    hashes = json.loads((directory / "SHA256SUMS.json").read_text())
    good = 0
    for name, expected in hashes.items():
        path = directory / name
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected:
            good += 1
        else:
            errors.append(f"{folder}/{name}")
    count += good
    print(f"{folder}: {good}/{len(hashes)} verified")
print(f"Total: {count} evidence files verified")
if args.source:
    source = json.loads((root / "final/manifest.json").read_text())["source_sha256"]
    good = 0
    for name, expected in source.items():
        path = Path(name)
        if path.is_file() and hashlib.sha256(path.read_bytes()).hexdigest() == expected:
            good += 1
        else:
            errors.append(f"source: {name}")
    print(f"Source: {good}/{len(source)} verified")
if errors:
    print("Mismatches:", *errors, sep="\n")
    raise SystemExit(1)
