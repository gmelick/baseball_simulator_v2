"""The parks. Each file is one small load, run by hand or by its caller:

- ``load_fence_distances``: read each park's five fence distances from the MLB Stats
  API into a JSON file; the park geometry build reads it.
- ``fill_missing_venues``: give ``raw.games`` rows with no venue the venue that the
  league published later (``python -m ingest.parks.fill_missing_venues``).
"""
