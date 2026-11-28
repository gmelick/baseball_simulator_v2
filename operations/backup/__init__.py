"""operations/backup — the backups of the three data stores and their off-site copy.

- ``backup_sets`` lists the backup sets, their ages and the newest restore
  drill. The API imports it, so it is pure standard library.
- ``duckdb_bundle_backup`` backs up, verifies and restores the DuckDB file and
  the engine-artifact bundle.
- ``copy_offsite`` copies the newest complete sets into the owner's OneDrive
  folder. Pure standard library.
- ``backup_drill`` restores the newest sets into a scratch cluster and checks
  them. It runs on the host.
- ``schedule_drill`` registers the two monthly drills as Windows scheduled
  tasks. It runs on the host.
- ``common`` holds the helpers the backup jobs share. Pure standard library.
- ``postgres/`` holds ``pg_backup.sh`` and ``pg_restore.sh``. They run in the
  database container, which has no Python and no copy of the repository.
  Compose mounts this folder there on its own, so the database container sees
  these two scripts and none of the Python code.
"""
