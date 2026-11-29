"""Uploads finished collector files to S3 and deletes uploaded files after 7 days.

A file is finished when its hour is over (plus 5 minutes margin for late writes).
Uploaded files are moved to a separate folder, so every file is uploaded exactly once.
"""

import logging
import os
import shutil
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path

import boto3

SPOOL = Path("/data/spool")
UPLOADED = Path("/data/uploaded")
BUCKET = os.environ["BUCKET"]
KEEP_DAYS = 7

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
logger = logging.getLogger(__name__)


def is_finished(path):
    # path looks like <kind>/<YYYY-MM-DD>/<HH>.jsonl.gz
    hour = datetime.strptime(f"{path.parent.name} {path.name[:2]}", "%Y-%m-%d %H").replace(tzinfo=UTC)
    return datetime.now(UTC) > hour + timedelta(hours=1, minutes=5)


def main():
    s3 = boto3.client("s3")
    uploaded = 0

    for path in sorted(SPOOL.rglob("*.jsonl.gz")):
        if not is_finished(path):
            continue
        relative = path.relative_to(SPOOL)
        s3.upload_file(str(path), BUCKET, f"raw/{relative}")
        target = UPLOADED / relative
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(path, target)
        uploaded += 1

    for path in UPLOADED.rglob("*.jsonl.gz"):
        if time.time() - path.stat().st_mtime > KEEP_DAYS * 86400:
            path.unlink()

    logger.info(f"Uploaded {uploaded} files")


if __name__ == "__main__":
    main()
