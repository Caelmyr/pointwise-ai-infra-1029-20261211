# Duty desk flow

The duty desk turns the stateless scatter path into a stateful request life cycle:
incremental expert backfill, a deadline delivery with an explicit business policy,
and client continuation that survives process restarts.

## Routes

| Route | Method | Purpose |
| --- | --- | --- |
| `/desk/open` | POST | Freeze the request's dispatch (absolute positions, microbatch masks, stable top-k, gate weights) and reconcile local expert availability. Replaying the same request later models expert recovery. |
| `/desk/packet` | POST | Ingest external expert response packets, in any order and any batching. |
| `/desk/deadline` | POST | Deliver at the reply deadline under `fallback` or `hold` policy. |
| `/desk/state` | GET | Live per-position states (`waiting`, `ready`, `fallback`, `pad`) and delivered positions. |
| `/desk/claims` | GET | Per-position delivery confirmations with revision and quality attribution. |
| `/desk/identity` | GET | Canonical scatter identity of the current ledger under the fixed dispatch. |

Client reads use the existing delivery routes: `/reply`, `/reply/slice`,
`/positions`, `/history`, `/reply/timeline`.

## Ledger rules

* Addresses are `(absolute position, expert)`. Re-sending an identical response is
  deduplicated and never changes a value.
* A conflicting value at an address already holding a valid response is recorded in
  `conflicts` and cannot replace it.
* Packets aimed at padded logical positions land in `padding_rejected`; padding never
  becomes a client value and never reserves a logical position.
* The same valid evidence produces the same dispatch and canonical identity whether it
  arrives piecewise, in one pack, reversed, or alongside dirty padding.

## Deadline policies

* `fallback`: a position missing preferred experts becomes readable using the
  highest-ranked usable expert. An available preferred expert is used before any
  backup; a true backup is marked `status: "fallback"` with attribution naming the
  expert and the still-missing preferred routes. If no expert is usable the position
  stays `waiting`.
* `hold`: missing positions are delivered as `waiting` while the other positions are
  delivered on time, preserving the chance to fill them later with preferred replies.

A complete request whose preferred experts all answered always uses the contracted
preferred outputs regardless of policy.

## Confirmation and continuation

Each deadline snapshot is stored as an immutable, content-addressed revision. Re-sending
the same delivery returns the existing revision (`created: false`) instead of building a
new version. Delivered positions are held in a durable claim table, so once a value is
adopted, late results cannot take it over; they remain in the ledger and appear in
`extras` when they do not participate. Late results can only fill positions that have
never been delivered. Everything is read back from SQLite after restart, and historical
revisions plus `/reply/timeline` distinguish the first delivery from the actual
continuation.

## End-to-end scenario

```bash
python3 -I scripts/desk_flow.py fixtures /tmp/harbormoe-e2e
```
