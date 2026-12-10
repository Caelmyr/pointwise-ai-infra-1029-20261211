# Harbormoe

Harbormoe aligns sparse expert responses for harbor speech inference. It preserves absolute token positions, runs local experts, and records replies for the client console.

## Run locally with Python 3.11

```bash
export PYTHONPATH=src
python3 -m unittest discover -s tests -v
python3 -m harbormoe --db /tmp/harbormoe-demo.db demo
python3 -m harbormoe bench --size 1200 --passes 6
python3 -m harbormoe fuzz --size 221 --passes 15
```

## Try a quay response

```bash
python3 -m harbormoe --db /tmp/quay-shift.db probe POST /preview fixtures/complete.json
python3 -m harbormoe --db /tmp/quay-shift.db probe POST /publish fixtures/complete.json
python3 -m harbormoe --db /tmp/quay-shift.db probe GET '/reply?client=quay&job=shift-call'
```

The local `probe` command and HTTP server dispatch the same routes. Use `/terms` for a weighted response trace, `/dispatch-groups` to inspect expert-local physical batches and `/reply/slice` to read delivered positions.

## Duty desk: backfill, deadline and continuation

The stateful desk (`/desk/open`, `/desk/packet`, `/desk/deadline`, `/desk/state`,
`/desk/claims`, `/desk/identity`) keeps one fixed dispatch per request, accepts expert
packets in any order or batching, and at the deadline either adopts a usable backup
(`fallback`) or leaves the position open for a preferred reply (`hold`). Deliveries are
content-addressed revisions: identical resends read back the original confirmation, and
adopted values cannot be taken over by late replies. See [docs/DESK.md](docs/DESK.md).

```bash
python3 -I scripts/desk_flow.py fixtures /tmp/harbormoe-e2e
```

## Optional deployment

```bash
docker compose up --build
```
