"""Package the pools and the score tables into the versioned bundle, and load it in each worker.

The bundle (the engine-artifact bundle) is a folder of .npy, .npz, .parquet and .json files
behind a versioned link. The files, by step:

- ``build_bundle``: the nightly build (``python -m bundle.build_bundle --what all``). It
  runs build steps 1 to 4 in order.
- ``find_version``: the bundle link, the version folders and the in-use marks. The build
  steps and the app's boot read it.
- Build 1 stage: ``stage_version``: copy the current version into a new folder, or discard
  a failed one.
- Build 2 export: one module per artifact, in run order: ``export_pitch_pool``,
  ``export_batted_ball_pool`` (after the pitch pool: it joins each pitch to its ball),
  ``export_steal_pool``, ``export_advancement_pool``, ``export_actor_embeddings``,
  ``export_park_geometry``, ``export_pitching_change_pool``, ``export_catcher_receiving``,
  ``export_reference_tables``; then ``similarity.build_pitcher_scores`` and
  ``similarity.build_actor_scores`` write the score matrices. ``select_columns`` (the
  shared column readers) and ``write_files`` (the npz and JSON writers) serve them all.
- Build 3 publish: ``publish_version``: point the link at the new version in one step.
- Build 4 prune: ``prune_versions``: delete the old versions; keep the newest three and
  every version in use.
- ``load_bundle``: ``EngineArtifacts.load``, run in the app's parent process and in every
  worker. It runs load steps 1 to 3.
- Load 1 share: ``take_shared_views``: take each array from the parent's shared view, else
  from the file.
- Load 2 read: ``read_pools`` (the five pools), ``read_scores`` (the score matrices and the
  actor embeddings), ``read_documents`` (the reference tables, the park geometry lookups
  and the receiving zone cells).
- Load 3 hold: ``worker_pools``: the pool classes a worker draws from, and the arrays the
  workers share.

``synthetic_bundle`` builds a small in-memory bundle for the tests.

The steps before are ``pools/`` and ``similarity/``; the step after is ``simulation/``.
"""
