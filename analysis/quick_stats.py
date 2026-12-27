"""First look at the recorded data: are fees diverse or does everything sit at the minimum?

Download the small files first (blocks and minutes, not the mempool snapshots):
    aws s3 sync s3://<data-bucket>/raw/block data/raw/block
    aws s3 sync s3://<data-bucket>/raw/minute data/raw/minute

Then run:
    python analysis/quick_stats.py
"""

import gzip
import json
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

DATA = Path("data/raw")
OUT = Path("data/quick_stats")
BTC_PER_KVB_TO_SAT_PER_VB = 100_000


def read_records(kind):
    records = []
    for path in sorted((DATA / kind).rglob("*.jsonl.gz")):
        with gzip.open(path, "rt") as f:
            for line in f:
                records.append(json.loads(line))
    return records


def estimate(estimates, target, mode="economical"):
    for e in estimates:
        if e["conf_target"] == target and e["mode"] == mode:
            feerate = e["result"].get("feerate")
            return feerate * BTC_PER_KVB_TO_SAT_PER_VB if feerate else None
    return None


def load_blocks():
    rows = []
    for r in read_records("block"):
        d = r["data"]
        stats = d["stats"]
        # getblockstats rounds fee rates to whole sat/vB, which hides everything below 1 sat/vB,
        # so the percentiles are computed from the transactions instead (coinbase has no fee)
        feerates = [fee * 100_000_000 / vsize for _, fee, vsize, _ in d["txs"] if fee is not None]
        p5, p10, p50, p90 = np.quantile(feerates, [0.05, 0.1, 0.5, 0.9]) if feerates else [None] * 4
        mempool_space = d["mempool_space"] if "error" not in d["mempool_space"] else {}
        rows.append({
            "received_at": r["received_at"],
            "height": stats["height"],
            "txs": stats["txs"],
            "fullness": stats["total_weight"] / 4_000_000,
            "p5": p5,
            "p10": p10,
            "p50": p50,
            "p90": p90,
            "total_fee_sat": stats["totalfee"],
            "core_n1": estimate(d["estimates"], 1),
            "core_n3": estimate(d["estimates"], 3),
            "core_n6": estimate(d["estimates"], 6),
            "mempool_space_fastest": mempool_space.get("fastestFee"),
            "mempool_space_hour": mempool_space.get("hourFee"),
        })
    df = pd.DataFrame(rows)
    df["received_at"] = pd.to_datetime(df["received_at"])
    return df.drop_duplicates("height").sort_values("height")


def load_minutes():
    rows = []
    for r in read_records("minute"):
        info = r["data"]["mempool_info"]
        rows.append({
            "received_at": r["received_at"],
            "mempool_txs": info["size"],
            "mempool_vbytes": info["bytes"],
            "mempool_min_fee": info["mempoolminfee"] * BTC_PER_KVB_TO_SAT_PER_VB,
        })
    df = pd.DataFrame(rows)
    df["received_at"] = pd.to_datetime(df["received_at"])
    return df.sort_values("received_at")


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    blocks = load_blocks()
    minutes = load_minutes()

    print(f"Blocks: {len(blocks)} ({blocks['height'].min()} to {blocks['height'].max()})")
    print(f"Period: {blocks['received_at'].min()} to {blocks['received_at'].max()}")
    missing = blocks["height"].max() - blocks["height"].min() + 1 - len(blocks)
    print(f"Missing blocks in this range: {missing}")
    print(f"Minute records: {len(minutes)}\n")

    print("Fee rates in blocks and estimates (sat/vB):")
    columns = ["p5", "p10", "p50", "p90", "core_n1", "core_n3", "core_n6", "mempool_space_fastest", "mempool_space_hour"]
    print(blocks[columns].describe(percentiles=[0.1, 0.5, 0.9]).round(3).to_string(), "\n")

    print("Share of blocks where ...")
    print(f"  p10 <= 0.2 sat/vB:          {(blocks['p10'] <= 0.2).mean():.1%}")
    print(f"  p10 <= 1 sat/vB:            {(blocks['p10'] <= 1).mean():.1%}")
    print(f"  median <= 1 sat/vB:         {(blocks['p50'] <= 1).mean():.1%}")
    print(f"  block is less than 95% full: {(blocks['fullness'] < 0.95).mean():.1%}")
    print(f"  Core estimate N=1 is missing: {blocks['core_n1'].isna().mean():.1%}")
    print(f"  Core estimate N=1 >= block p10: {(blocks['core_n1'] >= blocks['p10']).mean():.1%} (rough hit rate, N=1 only)\n")

    print("Mempool (every minute):")
    print(minutes[["mempool_txs", "mempool_vbytes", "mempool_min_fee"]].describe(percentiles=[0.1, 0.5, 0.9]).round(3).to_string(), "\n")

    print("Median fee rate (p50) by hour of the day, UTC:")
    print(blocks.groupby(blocks["received_at"].dt.hour)["p50"].median().round(3).to_string(), "\n")

    print("Daily overview:")
    daily = blocks.groupby(blocks["received_at"].dt.date).agg(
        blocks=("height", "count"), p10=("p10", "median"), p50=("p50", "median"), p90=("p90", "median"), core_n1=("core_n1", "median")
    )
    print(daily.round(3).to_string())

    fig, ax = plt.subplots(figsize=(12, 5))
    ax.plot(blocks["received_at"], blocks["p10"], label="block p10", linewidth=0.8)
    ax.plot(blocks["received_at"], blocks["p50"], label="block median", linewidth=0.8)
    ax.plot(blocks["received_at"], blocks["core_n1"], label="estimatesmartfee N=1", linewidth=0.8)
    ax.plot(blocks["received_at"], blocks["core_n6"], label="estimatesmartfee N=6", linewidth=0.8)
    ax.set_yscale("log")
    ax.set_ylabel("sat/vB (log scale)")
    ax.legend()
    fig.tight_layout()
    fig.savefig(OUT / "fees_over_time.png")

    fig, ax = plt.subplots(figsize=(12, 4))
    ax.plot(minutes["received_at"], minutes["mempool_vbytes"] / 1_000_000, linewidth=0.8)
    ax.set_ylabel("mempool size (MvB)")
    fig.tight_layout()
    fig.savefig(OUT / "mempool_size.png")

    print(f"\nPlots saved in {OUT}/")


if __name__ == "__main__":
    main()
