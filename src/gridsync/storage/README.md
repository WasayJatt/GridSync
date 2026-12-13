# Local storage

SQLiteStore provides per-node persistence for:

- Regional node snapshots.
- Versioned transaction records and proposal payloads.
- Peer heartbeat status.
- Timestamped lifecycle and monitoring events.

Create one database file per regional node, for example data/ISB.sqlite3 and data/RWP.sqlite3. Do not point multiple machines at the same SQLite file. WAL mode is enabled for file-backed databases. Lower transaction versions cannot overwrite a newer saved version.

The monitoring API reads the local node's database. The database path is configurable through GRIDSYNC_DB_PATH.
