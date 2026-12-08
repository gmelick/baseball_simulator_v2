"""operations/backup — the backups of the three data stores and their off-site copy.

Two Python jobs run the same eight steps. Each step file holds both jobs'
version side by side:

- ``check_roots`` (1, refuse before any write), ``wait_for_quiet`` (2, wait
  until no job writes what the job reads), ``find_sets`` (3, the complete sets
  and the work to do), ``copy_stores`` and ``copy_to_offsite`` (4, copy),
  ``verify_set`` (5, check the copy), ``seal_set`` (6, the manifest last),
  ``prune_sets`` (7, dead folders first, old sets last) and ``report_status``
  (8, each store's newest set and the drills). ``restore_set`` puts a set back.
- ``duckdb_bundle_backup`` is the data backup's run: the DuckDB file and the
  bundle, at 10:00 UTC. ``copy_offsite`` is the off-site copy's run: the newest
  sets into the owner's OneDrive folder, at 10:30 UTC.
- ``common`` holds what both jobs share. The API imports ``report_status``, and
  the off-site copy imports every step file but ``copy_stores`` and
  ``restore_set``, so none of those imports duckdb at its top.
- ``backup_drill`` restores the newest sets into a scratch cluster and checks
  them; ``schedule_drill`` registers it as two monthly Windows tasks. Both run
  on the host with the standard library only, so they import nothing here.
- ``postgres/`` holds ``pg_backup.sh`` and ``pg_restore.sh``. They run in the
  database container, which has no Python and no copy of the repository.
  Compose mounts this folder there on its own, so the database container sees
  these two scripts and none of the Python code.
"""
