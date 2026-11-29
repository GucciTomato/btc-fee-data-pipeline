# BTC Fee Data Pipeline

This project records Bitcoin fee data that cannot be reconstructed later: the mempool at every new block, the fee estimates of Bitcoin Core (`estimatesmartfee`) and the fee recommendations of mempool.space. The data is the basis for a master's thesis on forecasting Bitcoin transaction fees. Historical block data is not collected here, because it is publicly available (e.g. AWS Public Blockchain Data).

Status: infrastructure foundation (state bucket, data bucket, budget). Node and collector follow.

## Repository structure

```
infra/bootstrap/   S3 bucket for the Terraform state (applied once, local state)
infra/main/        AWS infrastructure of the pipeline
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

AWS sends a confirmation mail for the budget alerts, which has to be accepted.

### 3. Archive data of crypto_cost_monitor

The mempool.space fee recommendations collected by the previous project are copied into the data bucket and checked by object count and size:

```bash
BUCKET=$(terraform -chdir=infra/main output -raw data_bucket)
aws s3 sync s3://<old-bucket> s3://$BUCKET/archive/crypto-cost-monitor/
aws s3 ls s3://$BUCKET/archive/crypto-cost-monitor/ --recursive --summarize | tail -2
```
