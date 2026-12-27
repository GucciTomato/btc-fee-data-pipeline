"""Records Bitcoin fee data that cannot be reconstructed later.

On every new block: mempool snapshot, fee estimates, block stats and block transactions.
Every minute: mempool info, fee estimates and the ZMQ sequence events, every 5 minutes also a fee histogram.
Every hour: node info.

RPC responses are stored unchanged as gzipped JSON lines in the spool directory,
upload.py moves finished files to S3.
"""

import gzip
import json
import logging
import os
import struct
import time
from datetime import UTC, datetime
from pathlib import Path

import requests
import zmq

VERSION = "0.2.0"

DATADIR = Path("/data/bitcoin")
SPOOL = Path("/data/spool")
RPC_URL = "http://127.0.0.1:8332"
ZMQ_URL = "tcp://127.0.0.1:28332"
MEMPOOL_SPACE_URL = "https://mempool.space/api/v1/fees/recommended"
HEALTHCHECK_URL = os.environ.get("HEALTHCHECK_URL")

CONF_TARGETS = [1, 2, 3, 6, 12, 24]
HISTOGRAM_EVERY_MINUTES = 5
MODES = ["economical", "conservative"]
# lower bounds of the histogram buckets in sat/vB
FEE_BUCKETS = [0, 0.5, 1, 2, 3, 4, 5, 6, 8, 10, 12, 15, 20, 30, 40, 50, 75, 100, 150, 200, 300, 500, 1000]

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def now():
    return datetime.now(UTC)


def rpc(method, *params):
    # the cookie changes on every restart of bitcoind, so it is read on each call
    user, password = (DATADIR / ".cookie").read_text().strip().split(":", 1)
    payload = {"jsonrpc": "2.0", "id": method, "method": method, "params": list(params)}
    response = requests.post(RPC_URL, auth=(user, password), json=payload, timeout=120)
    body = response.json()
    if body.get("error"):
        raise RuntimeError(f"{method}: {body['error']}")
    return body["result"]


def write(kind, data, received_at):
    path = SPOOL / kind / received_at.strftime("%Y-%m-%d") / f"{received_at:%H}.jsonl.gz"
    path.parent.mkdir(parents=True, exist_ok=True)
    record = {
        "type": kind,
        "received_at": received_at.isoformat(),
        "collector_version": VERSION,
        "data": data,
    }
    with gzip.open(path, "at") as f:
        f.write(json.dumps(record) + "\n")


def fee_estimates():
    estimates = []
    for target in CONF_TARGETS:
        for mode in MODES:
            result = rpc("estimatesmartfee", target, mode)
            estimates.append({"conf_target": target, "mode": mode, "result": result})
    return estimates


def mempool_space_fees():
    try:
        response = requests.get(MEMPOOL_SPACE_URL, timeout=5, headers={"User-Agent": "btc-fee-data-pipeline"})
        return response.json()
    except Exception as e:
        return {"error": str(e)}


def fee_histogram(mempool):
    # vsize per fee rate bucket, key is the lower bound of the bucket
    histogram = {str(bucket): 0 for bucket in FEE_BUCKETS}
    for tx in mempool.values():
        feerate = tx["fees"]["base"] * 100_000_000 / tx["vsize"]
        bucket = [b for b in FEE_BUCKETS if feerate >= b][-1]
        histogram[str(bucket)] += tx["vsize"]
    return histogram


def on_block(block_hash, zmq_seq, received_at):
    # mempool first: it should be as close to the block arrival as possible
    mempool = rpc("getrawmempool", True)
    mempool_at = now()
    estimates = fee_estimates()
    header = rpc("getblockheader", block_hash)
    stats = rpc("getblockstats", block_hash)
    block = rpc("getblock", block_hash, 2)
    # coinbase has no fee
    txs = [[tx["txid"], tx.get("fee"), tx["vsize"], tx["weight"]] for tx in block["tx"]]

    write(
        "block",
        {
            "hash": block_hash,
            "zmq_seq": zmq_seq,
            "header": header,
            "stats": stats,
            "txs": txs,
            "estimates": estimates,
            "mempool_space": mempool_space_fees(),
            "mempool_snapshot_at": mempool_at.isoformat(),
        },
        received_at,
    )
    write("mempool_snapshot", {"block_hash": block_hash, "height": header["height"], "mempool": mempool}, received_at)
    logger.info(f"Block {header['height']} written, mempool with {len(mempool)} transactions")


def on_minute(sequence_events, received_at):
    data = {
        "height": rpc("getblockcount"),
        "mempool_info": rpc("getmempoolinfo"),
        "estimates": fee_estimates(),
        "mempool_space": mempool_space_fees(),
    }
    # the full mempool is a very large RPC answer and makes bitcoind use a lot of memory,
    # so the histogram is only computed every few minutes
    if received_at.minute % HISTOGRAM_EVERY_MINUTES == 0:
        data["histogram"] = fee_histogram(rpc("getrawmempool", True))
    write("minute", data, received_at)
    write("sequence", {"events": sequence_events}, received_at)

    if HEALTHCHECK_URL:
        try:
            requests.get(HEALTHCHECK_URL, timeout=5)
        except Exception:
            logger.warning("Healthcheck ping failed")


def on_hour(received_at):
    write(
        "node_info",
        {
            "network": rpc("getnetworkinfo"),
            "blockchain": rpc("getblockchaininfo"),
            "uptime": rpc("uptime"),
        },
        received_at,
    )


def parse_sequence(body, seq, received_at):
    # body: 32 byte hash + label, A/R also have an 8 byte mempool sequence number
    label = chr(body[32])
    mempool_seq = struct.unpack("<Q", body[33:41])[0] if label in ("A", "R") else None
    return {
        "hash": body[:32].hex(),
        "label": label,
        "mempool_seq": mempool_seq,
        "zmq_seq": struct.unpack("<I", seq)[0],
        "received_at": received_at.isoformat(),
    }


def wait_for_sync():
    while True:
        try:
            info = rpc("getblockchaininfo")
            if not info["initialblockdownload"]:
                return
            logger.info(f"Node is syncing: {info['verificationprogress']:.2%}")
        except Exception as e:
            logger.info(f"Node not ready yet: {e}")
        time.sleep(60)


def run(job, *args):
    # one failed job must not stop the collector, the error is stored for the gap log
    try:
        job(*args)
    except Exception as e:
        logger.exception(f"{job.__name__} failed")
        write("error", {"job": job.__name__, "error": str(e)}, now())


def main():
    wait_for_sync()

    socket = zmq.Context().socket(zmq.SUB)
    socket.setsockopt(zmq.RCVHWM, 0)
    socket.setsockopt(zmq.RCVTIMEO, 1000)
    socket.connect(ZMQ_URL)
    socket.setsockopt(zmq.SUBSCRIBE, b"hashblock")
    socket.setsockopt(zmq.SUBSCRIBE, b"sequence")

    conf = (DATADIR / "bitcoin.conf").read_text()
    write("collector_start", {"node": rpc("getnetworkinfo"), "bitcoin_conf": conf}, now())
    logger.info("Collector started")

    last_minute = None
    last_hour = None
    sequence_events = []

    while True:
        try:
            topic, body, seq = socket.recv_multipart()
            received_at = now()
            if topic == b"hashblock":
                run(on_block, body.hex(), struct.unpack("<I", seq)[0], received_at)
            else:
                sequence_events.append(parse_sequence(body, seq, received_at))
        except zmq.Again:
            pass

        current = now()
        minute = current.replace(second=0, microsecond=0)
        if minute != last_minute:
            last_minute = minute
            run(on_minute, sequence_events, current)
            sequence_events = []
        if current.hour != last_hour:
            last_hour = current.hour
            run(on_hour, current)


if __name__ == "__main__":
    main()
