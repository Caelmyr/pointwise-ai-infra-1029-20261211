# Reading replies

A publish request carries a `client` and `job` alongside the routing payload. Use `/reply` to read the current revision of a job, `/history` for earlier revisions, and `/positions` or `/reply/slice` for selected positions. Specify an explicit revision to read a historical result; the right bound is exclusive for slice requests.

Duty-desk deliveries (`/desk/deadline`) write the same revision store. Each position's `attribution` records whether the value came from the contracted preferred experts or a deadline fallback, and `/desk/claims` lists the revision that first confirmed each position. Padding positions always read back as `pad` with a null value, even if a packet was sent to their address.
