# Operations log

Everything that can affect the recorded data: outages, restarts, config and version changes.
All times in UTC.

| Date | Time | Event | Effect on data |
|---|---|---|---|
| 2026-11-29 | 10:21 | Instance and node set up, initial sync started (Bitcoin Core 32.1, `dbcache=2000`) | no data yet |
| 2026-12-10 | ~10:00 | Initial sync finished, collector started recording | start of recording; first 1-2 weeks are warm-up (mempool filling, `estimatesmartfee` collecting statistics) |
| 2026-12-13 | 09:34 | bitcoind killed by the kernel (out of memory, ~3.4 GB with `dbcache=2000`), restarted by systemd within seconds | short gap; one failed RPC call stored as `error` record; node mempool was rebuilt after the restart |
| 2026-12-13 | 12:29 | `dbcache` set to 450, bitcoind restarted | gap of about one minute |
| 2026-12-13 | ~12:30 | Healthcheck (healthchecks.io, period 1 min, grace 10 min) enabled, CPU credits set to standard | none |
| 2026-12-13 | | Old project `crypto_cost_monitor` torn down; its mempool.space data (7,643 files, 2026-11-03 to 2026-12-13) archived under `archive/crypto-cost-monitor/` | mempool.space recommendations continue in the `block` and `minute` files of this pipeline |
| 2026-12-19 | 15:23 | bitcoind killed by the kernel again (out of memory, ~3.2 GB with `dbcache=450`), restarted by systemd | short gap; cause under investigation (memory use of verbose `getrawmempool` calls) |
| 2026-12-22 | | `MALLOC_ARENA_MAX=1` set for bitcoind (memory fragmentation from large RPC answers), bitcoind restarted | gap of about one minute |
| 2026-12-25 | 06:23 | bitcoind restarted automatically by unattended-upgrades/needrestart after a security update of libc6 (no out of memory) | gap of about one minute |
| 2026-12-27 | | Collector 0.2.0: fee histogram in `minute` files only every 5 minutes (was every minute), to reduce memory use of bitcoind; bitcoind restarted | gap of about one minute; raw data unchanged (full mempool at every block, ZMQ sequence events) |
| 2027-01-01 | | Check after 5 days: no restart since 2026-12-27, 0 collector errors; bitcoind at ~2.5 GB RAM + ~0.7 GB swap (plateau). Second 2 GB swap file added (4 GB swap in total), no restart | none |
| 2027-01-01 | 09:28 | EC2 Instance Savings Plan bought for t4g in eu-central-1 (1 year, no upfront, 0.0242 $/h, ends 2028-01-01, id 175aa8c5). A duplicate purchased by mistake (id 13b9bd1a) was returned the same day | none |
