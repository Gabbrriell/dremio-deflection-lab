---
url: https://example.test/sql/vacuum
title: VACUUM TABLE
---

# VACUUM TABLE

## Expire snapshots

Run VACUUM TABLE with EXPIRE SNAPSHOTS to delete old Iceberg snapshots. By default it removes snapshots older than five days.

## Orphan files

Use REMOVE ORPHAN FILES to clean up files left behind by failed jobs.
