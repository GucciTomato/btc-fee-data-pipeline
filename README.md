# BTC Fee Data Pipeline

This project records Bitcoin fee data that cannot be reconstructed later: the mempool at every new block, the fee estimates of Bitcoin Core (`estimatesmartfee`) and the fee recommendations of mempool.space. The data is the basis for a master's thesis on forecasting Bitcoin transaction fees. Historical block data is not collected here, because it is publicly available (e.g. AWS Public Blockchain Data).

## Recorded data

| File type | When | Content |
|---|---|---|
| `block` | every new block (ZMQ) | local arrival time, header, `getblockstats`, transactions (txid, fee, vsize, weight), `estimatesmartfee` for 1, 2, 3, 6, 12, 24 blocks in both modes, mempool.space recommended fees |
| `mempool_snapshot` | every new block | full `getrawmempool true` right after the block, i.e. the transactions that were waiting and not included |
| `minute` | every minute | `getmempoolinfo`, `estimatesmartfee`, mempool.space recommended fees; every 5 minutes also a fee rate histogram (vsize per bucket) |
| `sequence` | collected continuously, written every minute | ZMQ mempool events (added, removed, block connected) |
| `node_info` | every hour | `getnetworkinfo`, `getblockchaininfo`, uptime |
| `collector_start` / `error` | on start / on failed jobs | node version, `bitcoin.conf`, error messages (gap log) |

RPC responses are stored unchanged as gzipped JSON lines under `raw/<type>/<YYYY-MM-DD>/<HH>.jsonl.gz`. Files are uploaded to S3 once their hour is over.

## Infrastructure

| Component | Details |
|---|---|
| EC2 | t4g.medium (ARM, 4 GiB), Ubuntu 24.04, no inbound ports, access via Session Manager |
| EBS | 20 GB root volume, separate 40 GB data volume for the node and the local spool (`prevent_destroy`) |
| Snapshots | weekly snapshot of the data volume, last two are kept |
| S3 | raw data and archive, versioning, older files move to Standard-IA after 30 days |
| Budget | mail at 80 % of the monthly budget (actual) and 100 % (forecast) |

Connecting to the instance requires the [Session Manager plugin](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-working-with-install-plugin.html) for the AWS CLI:

```bash
aws ssm start-session --target $(terraform -chdir=infra/main output -raw instance_id)
```

## Repository structure

```
infra/bootstrap/   S3 bucket for the Terraform state (applied once, local state)
infra/main/        AWS infrastructure of the pipeline
node/              Bitcoin Core config, systemd units and setup script for the instance
collector/         collector and S3 upload (Python)
docs/              operations log (outages, restarts, config changes)
analysis/          first quick statistics on the recorded data
```

## Setup

Requires Terraform >= 1.11 and an AWS CLI with a configured profile (`~/.aws/config`).

Create an `.env` in the project root from the `.env.example`, set the AWS profile and load it into the shell before running Terraform or the AWS CLI:

```bash
set -a; source .env; set +a
```

### 1. State bucket

```bash
cd infra/bootstrap
terraform init && terraform apply
```

### 2. Main infrastructure

```bash
cd infra/main
cp terraform.tfvars.example terraform.tfvars   # set alert_email
terraform init -backend-config="bucket=$(terraform -chdir=../bootstrap output -raw state_bucket)"
terraform apply
```

Budget alerts are sent directly to `alert_email` once a threshold is crossed, no confirmation is needed.

### 3. Archive data of crypto_cost_monitor

The mempool.space fee recommendations collected by the previous project are copied into the data bucket and checked by object count and size:

```bash
BUCKET=$(terraform -chdir=infra/main output -raw data_bucket)
aws s3 sync s3://<old-bucket> s3://$BUCKET/archive/crypto-cost-monitor/
aws s3 ls s3://$BUCKET/archive/crypto-cost-monitor/ --recursive --summarize | tail -2
```

### 4. Node and collector

Connect to the instance via Session Manager and run the setup script from a clone of this repository:

```bash
sudo apt-get install -y git
git clone https://github.com/GucciTomato/btc-fee-data-pipeline.git && cd btc-fee-data-pipeline
sudo bash node/setup_node.sh <data-bucket> [healthcheck-url]
```

The script mounts the data volume, installs Bitcoin Core, the collector and the systemd units. It can be run again after `git pull` to update the collector. The collector waits until the initial sync of the node is finished (a few days) and only records data afterwards.

Useful commands on the instance:

```bash
systemctl status bitcoind collector upload.timer
journalctl -u collector -f
sudo -u bitcoin bitcoin-cli -datadir=/data/bitcoin getblockchaininfo
```

After the initial sync:

1. Set `dbcache=450` in `node/bitcoin.conf`, run the setup script again and `sudo systemctl restart bitcoind`.
2. Set `cpu_credits = "standard"` in `terraform.tfvars` and run `terraform apply` again to avoid extra costs.
