#!/usr/bin/env python3
"""Check that the files in public/data/ agree with each other (they refer to videos by row position)."""
import json, os, re, sys

from build_data import shard_of

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "public", "data")
errors = []


def load(name):
    with open(os.path.join(DATA, name), encoding="utf-8") as f:
        return json.load(f)


def check(ok, msg):
    if not ok:
        errors.append(msg)


index, search, similar = load("index.json"), load("search.json"), load("similar.json")
fields, rows = index["fields"], index["videos"]
n = len(rows)
check(n > 0, "index.json has no videos")
check(all(len(r) == len(fields) for r in rows), "index.json: a row's length differs from fields")
vids = [r[fields.index("vid")] for r in rows]
known = set(vids)
check(len(known) == n, "index.json: duplicate video ids")
check(all(re.fullmatch(r"[A-Za-z0-9_-]{11}", v) for v in vids), "index.json: malformed video id")
check(all(0 <= c < len(index["cats"]) for r in rows for c in r[fields.index("cats")]), "index.json: category out of range")

cat_ids = {c["id"] for a in load("taxonomy.json") for c in a["categories"]}
check(set(index["cats"]) <= cat_ids, "taxonomy.json lacks a category used in index.json")
check(len(search) == n, f"search.json has {len(search)} rows, index.json has {n}")
for key in ("emb", "corec"):
    check(len(similar[key]) == n, f"similar.json {key} has {len(similar[key])} rows, index.json has {n}")
    check(all(0 <= j < n for row in similar[key] for j in row), f"similar.json {key}: row number out of range")
check(load("stats.json")["videos"] == n, "stats.json: video count differs from index.json")
for p in load("playlists.json"):
    check(set(p["vids"]) <= known, f"playlists.json: {p['slug']} has an unknown video")

found = set()
for name in os.listdir(os.path.join(DATA, "v")):
    shard = load(f"v/{name}")
    found |= shard.keys()
    check(all(f"{shard_of(v)}.json" == name for v in shard), f"v/{name}: video in the wrong shard")
check(found == known, f"v/: {len(known - found)} videos missing, {len(found - known)} unknown")

if errors:
    sys.exit("\n".join(errors))
print(f"OK: {n} videos")
