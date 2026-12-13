#!/bin/bash
# Sets up the Bitcoin node and the collector on the EC2 instance.
# Can be run again to update the collector code or the config.
# Usage: sudo bash node/setup_node.sh <data-bucket> [healthcheck-url]
set -euo pipefail

BUCKET=$1
HEALTHCHECK_URL=${2:-}
BITCOIN_VERSION=32.1
DEVICE=/dev/nvme1n1   # the separate data volume (/dev/sdf in Terraform)
REPO_DIR=$(cd "$(dirname "$0")/.." && pwd)

echo "== packages"
apt-get update
apt-get install -y python3-venv

echo "== swap"
# safety net, the AWS Ubuntu image has no swap and the initial sync needs a lot of memory
if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile
  chmod 600 /swapfile
  mkswap /swapfile
  echo "/swapfile none swap sw 0 0" >> /etc/fstab
fi
swapon -a

echo "== data volume"
if [ ! -b "$DEVICE" ]; then
  echo "Data volume $DEVICE not found"
  exit 1
fi
# only format if the volume is still empty, never overwrite existing data
if ! blkid "$DEVICE"; then
  mkfs.ext4 "$DEVICE"
fi
mkdir -p /data
UUID=$(blkid -s UUID -o value "$DEVICE")
grep -q "$UUID" /etc/fstab || echo "UUID=$UUID /data ext4 defaults,nofail 0 2" >> /etc/fstab
mount -a

id bitcoin || useradd --system --home-dir /data/bitcoin --shell /usr/sbin/nologin bitcoin
mkdir -p /data/bitcoin /data/spool /data/uploaded
cp "$REPO_DIR/node/bitcoin.conf" /data/bitcoin/bitcoin.conf
chown -R bitcoin:bitcoin /data/bitcoin /data/spool /data/uploaded

echo "== bitcoin core $BITCOIN_VERSION"
if [ ! -x /usr/local/bin/bitcoind ]; then
  cd /tmp
  FILE=bitcoin-$BITCOIN_VERSION-aarch64-linux-gnu.tar.gz
  curl -fLO "https://bitcoincore.org/bin/bitcoin-core-$BITCOIN_VERSION/$FILE"
  curl -fLO "https://bitcoincore.org/bin/bitcoin-core-$BITCOIN_VERSION/SHA256SUMS"
  sha256sum --check --ignore-missing SHA256SUMS
  tar -xzf "$FILE"
  install -m 0755 "bitcoin-$BITCOIN_VERSION/bin/bitcoind" "bitcoin-$BITCOIN_VERSION/bin/bitcoin-cli" /usr/local/bin/
  cd "$REPO_DIR"
fi

echo "== collector"
mkdir -p /opt/btc-collector
python3 -m venv /opt/btc-collector/venv
/opt/btc-collector/venv/bin/pip install -r "$REPO_DIR/collector/requirements.txt"
cp "$REPO_DIR/collector/collector.py" "$REPO_DIR/collector/upload.py" /opt/btc-collector/
cat > /etc/btc-collector.env <<EOF
BUCKET=$BUCKET
HEALTHCHECK_URL=$HEALTHCHECK_URL
EOF

echo "== systemd"
cp "$REPO_DIR"/node/*.service "$REPO_DIR"/node/*.timer /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now bitcoind collector upload.timer
# load new collector code when the script is run again
systemctl restart collector

echo "Done. Check with: systemctl status bitcoind collector"
