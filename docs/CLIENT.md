# Reading replies

A publish request carries a `client` and `job` alongside the routing payload. Use `/reply` to read the current revision of a job, `/history` for earlier revisions, and `/positions` or `/reply/slice` for selected positions. Specify an explicit revision to read a historical result; the right bound is exclusive for slice requests.
