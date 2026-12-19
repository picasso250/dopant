# lib/kv — single-file embedded KV (v1, experimental)

An append-only log with an in-memory hash index of key -> record location.
Ordinary Qi, using std/fs, std/path, std/os, std/encoding/binary and
std/hash/crc32. No compiler changes, external database, SQL or daemon.
Import by relative path (this is a companion library, not shipped std).

## API

- `open(filename: str): !DB`: create or scan and recover a log.
- `put(db: DB, key: str, value: view[u8]): !void`: insert or replace.
- `get(db: DB, key: str): !option[list[u8]]`: independent value copy, or none.
- `del(db: DB, key: str): !bool`: true if an existing key was deleted.
- `compact(db: DB): !void`: replace the log with its current live records.
- `sync(db: DB): !void`: request file flush, not directory sync.
- `close(db: DB): !void`: close the owned file (idempotent).

Keys are raw string bytes, including empty strings and embedded NUL; maximum
64 KiB. Values are arbitrary bytes, including empty, maximum 16 MiB.
An empty value is distinct from a missing key. Explicit close is required: each DB owns a persistent read/write File.
Call close before reopening or deleting the database. The DB owns its index;
treat its exposed struct fields as internal and do not mutate them.
Use one active DB object per file, only from one thread/process at a time.
There is **no locking**, even between two opens in the same process.
Reopen replaces the old handle; never use both handles. Relative filenames
are anchored to the cwd at open, without lexical collapsing of symlink paths.
Use an ordinary local filesystem and a trusted, exclusively controlled
directory, with no concurrent renames, modifications, hardlink or symlink
aliases. The open-handle size check detects some external changes, not replacement
of the pathname, file identity or same-size edits. This is not a sandbox or adversarial filesystem API.

## Disk format (all integers little-endian)

File begins with exactly 8 ASCII bytes `QIKV0001`. Each record:

| Offset | Width | Meaning |
|---|---:|---|
| 0 | 4 | ASCII QKR1 |
| 4 | 4 | op: 1 put, 2 delete |
| 8 | 4 | key length |
| 12 | 4 | value length (zero for delete) |
| 16 | 4 | IEEE CRC32 of key bytes followed by value bytes |
| 20 | 4 | IEEE CRC32 of the first 20 header bytes |
| 24 | key length | key |
| 24 + key length | value length | value |

Replay in file order; last put wins, delete removes the key. Deleting an
absent key writes nothing. Opening scans the entire log and retains only
live keys and record offsets/sizes, not values. Reads verify the referenced
record's header and payload. A malformed header, invalid length/op, or
CRC mismatch in a complete record is an error, including at EOF. CRC32
detects accidental damage, not malicious modification.

## Recovery and compaction

A missing file is created exclusively. An existing empty file or exact
prefix of the 8-byte magic is completed; other file headers are rejected.
A short final header whose available magic bytes agree, or a complete
valid header whose body extends beyond EOF, is treated as a torn append.
Open truncates only that suffix, after validating the preceding log.
A damaged partial header cannot be distinguished perfectly from a torn
write. Complete malformed records are never silently discarded.
Open may therefore modify a file: use a copy for read-only inspection.

The index is published after the record append succeeds. If an append or
final rename reports failure, that handle is poisoned; reopen to learn
the actual outcome. A failed call can have written all or some bytes.
No transactional rollback. Filesystem errors propagate with their
original type. An absent key is none, not an error.

Compaction exclusively creates `<filename>.dopant-kv-compact`, writes verified
live records, then replaces the original using same-filesystem rename.
The original is unchanged until rename. Both handles are closed before
rename; the replacement is reopened and the index switched only after
success. Close the poisoned DB before reopening after any uncertain failure. An interrupted/failed compaction may leave the sidecar; never
overwrite it or automatically trust it. After ensuring no active writer
and checking the original database, the caller can remove the known
stale sidecar and retry. Compaction preserves logical data, not log
order, file metadata, or historic versions.

**Durability boundary:** successful writes reach OS file APIs but do not automatically flush.
Explicit `sync(db)` calls fsync/FlushFileBuffers on the live file; parent-directory
sync is not implemented, and compaction does not implicitly flush. No guarantee against power loss, filesystem failure or write
reordering. A simulated torn tail is not a real power-cut test. No
multi-record transactions, locks, concurrent writers, encryption,
snapshots or replication. Reads and writes reuse the persistent descriptor; no per-record open/close.
This is a correctness-first prototype, not a SQLite replacement.

Tests: `python tests/kv/run.py` with DOPANT_TEST_COMPILER set to the built
compiler; also included in the full suite and Linux QEMU guest.


For a repeatable, non-durability benchmark from the repo root:
```
dopant build -o build/kv-bench.exe tests/kv/bench.dp
build/kv-bench.exe
```
It writes 10,000 1 KiB values over 1,000 keys, reopens, verifies 1,000
reads, compacts and reports elapsed wall-clock milliseconds and file sizes.
No forced flush or cold-cache claim; use an idle machine for comparisons.
