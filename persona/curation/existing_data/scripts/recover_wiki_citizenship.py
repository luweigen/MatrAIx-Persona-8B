#!/usr/bin/env python3
"""Recover country of citizenship (Wikidata P27) for the wiki rows of the 1M release.

The wiki pipeline fetched P27 but only used it to derive `region`
(fetch_wikipedia_persona_seeds.py); the country itself was dropped. The release
still carries each wiki row's QID in `metadata_json`, so citizenship can be
re-joined from Wikidata.

Phases (each resumable, all state under --out-dir):
  1. extract  — scan release parquet for source=wiki rows, write qids.jsonl
  2. fetch    — batch SPARQL `wdt:P27` lookups, append to p27_pairs.jsonl
  3. labels   — resolve country QID -> English label, write country_labels.json
  4. join     — write wiki_country.jsonl.gz (row_index, qid, countries) and
                summary.json with the distribution

Usage:
  python recover_wiki_citizenship.py --release persona/datasets/matraix-persona-1m/release \
      --out-dir persona/datasets/matraix-persona-1m/release/derived
"""

from __future__ import annotations

import argparse
import gzip
import json
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

SPARQL_ENDPOINT = "https://query.wikidata.org/sparql"
USER_AGENT = "MatrAIx-wiki-citizenship-recovery/0.1 (research; wei.lu@careliaforest.fi)"
BATCH_SIZE = 400
ENTITY_PREFIX = "http://www.wikidata.org/entity/"


def log(message: str) -> None:
    print(f"[recover_wiki_citizenship] {message}", file=sys.stderr, flush=True)


def sparql(query: str, *, retries: int = 6) -> dict:
    data = urllib.parse.urlencode({"query": query}).encode("ascii")
    delay = 2.0
    last_error: Exception | None = None
    for _ in range(retries):
        request = urllib.request.Request(
            SPARQL_ENDPOINT,
            data=data,
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/sparql-results+json",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=120) as response:
                return json.load(response)
        except (urllib.error.HTTPError, urllib.error.URLError, TimeoutError, OSError) as err:
            last_error = err
            retry_after = getattr(err, "headers", None)
            wait = delay
            if retry_after is not None:
                value = retry_after.get("Retry-After")
                if value and value.isdigit():
                    wait = float(value)
            log(f"SPARQL error ({err}); retrying in {wait:.0f}s")
            time.sleep(wait)
            delay = min(delay * 2, 120)
    raise RuntimeError(f"SPARQL failed after {retries} retries: {last_error}")


def extract_qids(release: Path, out_path: Path) -> list[tuple[int, str]]:
    if out_path.exists():
        rows = [json.loads(line) for line in out_path.read_text(encoding="utf-8").splitlines()]
        log(f"extract: reusing {out_path} ({len(rows)} rows)")
        return [(row["row"], row["qid"]) for row in rows]

    import pyarrow.parquet as pq

    rows: list[tuple[int, str]] = []
    offset = 0
    for path in sorted((release / "data").glob("*.parquet")):
        parquet = pq.ParquetFile(path)
        found_wiki = False
        for batch in parquet.iter_batches(batch_size=65_536, columns=["source", "metadata_json"]):
            sources = batch.column("source").to_pylist()
            metas = batch.column("metadata_json").to_pylist()
            for i, (source, meta) in enumerate(zip(sources, metas)):
                if source != "wiki":
                    continue
                found_wiki = True
                qid = json.loads(meta).get("qid") if meta else None
                if qid:
                    rows.append((offset + i, qid))
            offset += len(batch)
        log(f"extract: {path.name} scanned, {len(rows)} wiki rows so far")
        if not found_wiki and rows:
            break  # wiki rows are contiguous at the front of the release
    tmp = out_path.with_suffix(".tmp")
    with tmp.open("w", encoding="utf-8") as out:
        for row, qid in rows:
            out.write(json.dumps({"row": row, "qid": qid}) + "\n")
    tmp.replace(out_path)
    log(f"extract: wrote {out_path} ({len(rows)} rows)")
    return rows


def fetch_p27(qids: list[str], pairs_path: Path, *, sleep_seconds: float) -> dict[str, list[str]]:
    done_batches: set[int] = set()
    pairs: dict[str, list[str]] = {}
    if pairs_path.exists():
        with pairs_path.open("r", encoding="utf-8") as source:
            for line in source:
                record = json.loads(line)
                done_batches.add(record["batch"])
                for qid, country in record["pairs"]:
                    pairs.setdefault(qid, []).append(country)

    batches = [qids[i : i + BATCH_SIZE] for i in range(0, len(qids), BATCH_SIZE)]
    todo = [i for i in range(len(batches)) if i not in done_batches]
    log(f"fetch: {len(batches)} batches total, {len(todo)} to go")
    with pairs_path.open("a", encoding="utf-8") as out:
        for count, index in enumerate(todo, 1):
            values = " ".join(f"wd:{qid}" for qid in batches[index])
            payload = sparql(
                "SELECT ?item ?country WHERE { VALUES ?item { " + values + " } ?item wdt:P27 ?country }"
            )
            batch_pairs = []
            for binding in payload["results"]["bindings"]:
                qid = binding["item"]["value"].removeprefix(ENTITY_PREFIX)
                country = binding["country"]["value"].removeprefix(ENTITY_PREFIX)
                batch_pairs.append((qid, country))
                pairs.setdefault(qid, []).append(country)
            out.write(json.dumps({"batch": index, "pairs": batch_pairs}) + "\n")
            out.flush()
            if count % 25 == 0 or count == len(todo):
                log(f"fetch: {count}/{len(todo)} batches this run")
            time.sleep(sleep_seconds)
    return pairs


def fetch_labels(country_qids: list[str], labels_path: Path) -> dict[str, str]:
    labels: dict[str, str] = {}
    if labels_path.exists():
        labels = json.loads(labels_path.read_text(encoding="utf-8"))
    missing = [qid for qid in country_qids if qid not in labels]
    for start in range(0, len(missing), BATCH_SIZE):
        values = " ".join(f"wd:{qid}" for qid in missing[start : start + BATCH_SIZE])
        payload = sparql(
            "SELECT ?item ?itemLabel WHERE { VALUES ?item { " + values + " } "
            'SERVICE wikibase:label { bd:serviceParam wikibase:language "en". } }'
        )
        for binding in payload["results"]["bindings"]:
            qid = binding["item"]["value"].removeprefix(ENTITY_PREFIX)
            labels[qid] = binding["itemLabel"]["value"]
        time.sleep(1.0)
    labels_path.write_text(json.dumps(labels, indent=2, ensure_ascii=False), encoding="utf-8")
    log(f"labels: {len(labels)} country labels resolved")
    return labels


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--release", type=Path, required=True)
    parser.add_argument("--out-dir", type=Path, required=True)
    parser.add_argument("--sleep-seconds", type=float, default=1.0)
    args = parser.parse_args()
    args.out_dir.mkdir(parents=True, exist_ok=True)

    rows = extract_qids(args.release, args.out_dir / "qids.jsonl")
    unique_qids = sorted({qid for _, qid in rows}, key=lambda q: int(q[1:]))
    log(f"{len(rows)} wiki rows, {len(unique_qids)} unique QIDs")

    pairs = fetch_p27(unique_qids, args.out_dir / "p27_pairs.jsonl", sleep_seconds=args.sleep_seconds)
    # P27 "unknown value" statements come back as blank-node genid URIs, not Q-ids.
    qid_re = re.compile(r"^Q\d+$")
    pairs = {
        qid: [value for value in values if qid_re.match(value)]
        for qid, values in pairs.items()
    }
    country_qids = sorted({qid for values in pairs.values() for qid in values}, key=lambda q: int(q[1:]))
    labels = fetch_labels(country_qids, args.out_dir / "country_labels.json")

    out_path = args.out_dir / "wiki_country.jsonl.gz"
    row_counter: Counter[str] = Counter()
    multi = 0
    with_country = 0
    with gzip.open(out_path, "wt", encoding="utf-8") as out:
        for row, qid in rows:
            countries = [labels.get(c, c) for c in dict.fromkeys(pairs.get(qid, []))]
            if countries:
                with_country += 1
                if len(countries) > 1:
                    multi += 1
                row_counter[countries[0]] += 1  # first truthy statement as primary
            out.write(json.dumps({"row": row, "qid": qid, "countries": countries}, ensure_ascii=False) + "\n")

    summary = {
        "wiki_rows": len(rows),
        "unique_qids": len(unique_qids),
        "rows_with_country": with_country,
        "rows_multi_citizenship": multi,
        "distinct_countries": len(row_counter),
        "primary_country_rows": dict(row_counter.most_common()),
    }
    (args.out_dir / "summary.json").write_text(
        json.dumps(summary, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    log(f"done: {with_country}/{len(rows)} rows with citizenship, {len(row_counter)} countries")
    print(json.dumps({k: v for k, v in summary.items() if k != "primary_country_rows"}, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
