# Qi standard-library source root (M9.1)

`import "std/bytes"`, `import "std/fs"`, `import "std/os"`, `import "std/process"`, `import "std/net"`, `import "std/flag"`,
`import "std/encoding/csv"`, `import "std/encoding/base64"` and
`import "std/encoding/json"` load ordinary Qi packages from `std/` next to the
compiler installation root (`build/dopant.exe` -> `../std/`).
These APIs remain experimental. M9.3 introduces checked `fs.read_all` and
`fs.list_names` on both targets without changing frozen Stage 1.

The `std/` namespace is reserved: it never resolves to a project's own
`./std` folder. Use `--std-root PATH` to select a custom standard-library root.
The default is `../std` relative to the compiler executable's directory (or
`./std` relative to that executable directory if installed side by side).

A folder package may contain common `*.dp` files and target files named
`*_windows.dp` / `*_linux.dp`. `--target` selects which variant loads;
non-target files are not parsed, checked, emitted, or linked. The same logic
applies to root directory packages and imported relative packages. `dopant fmt`
operates on source files independently, without target filtering. Explicitly
named individual root source files are compiled as requested.

An extensionless import `path/name` resolves either `path/name.dp` or a directory `path/name/`. Both present is an ambiguity error, even if the directory is empty. The same rule applies to relative imports, the std namespace, cached dependency submodules and logical paths passed to `dopant doc`. A directory package owns its immediate selected source files; do not import one of those files as another module in the same compilation. Use a single entry file when importing sibling file modules.

## API design: Standard Library Convergence

Follow principle 8 in [`DESIGN.md`](../DESIGN.md). Common capabilities shared by mature standard libraries belong in Qi's standard library. Before designing an API, compare established names, parameter order, types and behavior; choose the most reasonable familiar convention rather than inventing a new one. If a better design is warranted, retain at least one conventional entry point and expose the improvement as an additional `pub` API, sharing implementation wherever possible. Adapt to Qi's explicit types and error model; document necessary semantic differences instead of silently inheriting unsafe behavior or changing a familiar contract. Record justified gaps rather than treating omissions as a design goal.

## `dopant doc`: standard library index and public API signatures

`dopant doc builtin` lists predeclared identifiers and builtin operations. It is a compiler documentation topic, not an importable package. It works without a std installation and can be combined with package queries.

Run `dopant doc std` to list installed packages, one import path per line, sorted by path, followed by the first physical source line verbatim if it starts with `#`. The index respects `--std-root` and `--target`. Prefer a single `#` comment on the first physical line of each package's main source (`<package>.dp`); leave a blank line before further implementation notes. A blank or non-comment first line supplies no summary. `#!` is not special to the index; no interpreter or argument parsing is performed. For directory packages without the conventional main source, the first target-selected source in sorted order supplies the summary. Test files and namespace-only directories are not listed as packages; standalone file modules at the standard library root are listed. The index is source-derived, not a second documentation database.


Run `dopant doc std/net` or `dopant doc --target linux std/os` to list exported
functions, methods, enums and types from the target-selected package files.
Multiple inputs (e.g. `dopant doc std/fs std/os std/process`) are documented independently in argument order, with a `# <input>` heading before each section. Single-input output is unchanged.
The output is derived from source declarations (including generic templates),
not a separate documentation database. Function bodies and private declarations
are omitted. `dopant doc` is a parse-level API view, not a substitute for `dopant check`
or runtime tests. For details, read the shipped `std/` source directly.

## Testing convention

- Pure-Qi in-package unit tests live in `*_test.dp` inside the package directory (e.g. `std/sort/sort_test.dp`, `std/gc/gc_test.dp`, `std/crypto/sha256/sha256_test.dp`). `dopant build` and `dopant doc` skip them automatically; `dopant test std/<pkg>` and `python test.py` discover and run them automatically.
- Black-box `pub`-boundary unit tests, cross-target PE/ELF checks, and Python/RFC differential suites live under `tests/`.

## `std/io`: synchronous byte streams

`Reader { read: fun(list[u8]): !i64 }` and
`Writer { write: fun(view[u8]): !i64 }` use ordinary Dopant function values;
no implicit conversion, interface, trait, or new language type is involved.

Nonempty reads return 0 at EOF, or a count within the buffer length. A short
read is not necessarily EOF. Writers may short-write; `write_all` rejects zero
progress. `read_exact` reports `UnexpectedEof`. `read_all` requires a byte limit
and consumes at most one byte beyond it to detect oversize input. `copy` uses a
64 KiB buffer. Errors propagate unchanged; partially completed I/O is not
rolled back. A reader/writer must not retain buffers or change their lengths.

Adapters: `memory_reader` (snapshot), `memory_writer` (append to caller's
list), `stdin`, `tcp_reader`/`tcp_writer` (borrow an existing stream), and
`file_reader`/`file_appender` (path-based, reopen per operation, no snapshot or
durability guarantee). Adapters do not close resources. Do not use a borrowed
TCP adapter after closing the underlying stream. No concurrency guarantees.

## `std/fs`: incremental file I/O

| API | Result | Notes |
| --- | --- | --- |
| `stat(path)` | `!Stat` | `size`, `modified_ms` (Unix UTC milliseconds), `is_dir`, `is_file`; final symlinks/reparse points rejected |
| `read_all(path)` | `!list[u8]` | Open, read to EOF into memory, close; no snapshot guarantee |
| `read_to_string(path)` | `!str` | Read all bytes, no UTF-8 validation or newline translation |
| `copy(source, destination)` | `!i64` | Copy contents into an exclusively created new file, return byte count; never overwrite; failure may leave a partial file |
| `create_dir_all(path)` | `!void` | Create missing parents; existing directories succeed; empty path rejected; lexical normalization, not symlink resolution |
| `create_temp(dir, prefix)` | `!TempFile` | Exclusively create a new writable file; returns path and open File |
| `mkdir_temp(dir, prefix)` | `!str` | Exclusively create a new directory |
| `remove_dir(path)` | `!void` | Nonrecursive directory removal; fails for ordinary nonempty directories |
| `write_all(path, data)` | `!i64` | Open/create with read-write access, truncate, write all, close; not atomic replacement |
| `append(path, data)` | `!i64` | OS append mode; create if absent, never truncate |
| `rename(source, destination)` | `!void` | Same-filesystem replacement where supported; no copy fallback or power-loss durability guarantee |

All byte I/O shares the File implementation; read_all/write_all/append
close the handle even on ordinary I/O errors. Primary operation errors
take precedence over cleanup errors. Windows paths use UTF-16; final
symlinks/reparse points are rejected. Concurrent append calls can
interleave across native writes. `list_names` returns entry names.

Temporary paths use a 128-bit OS-random suffix encoded as lowercase hex,
with at most 16 exclusive-create attempts, retrying only collisions.
The caller must supply an existing trusted parent and an ASCII alphanumeric,
underscore or hyphen prefix (empty allowed). Linux requests mode 0600 for
files and 0700 for directories, subject to umask; Windows inherits parent
ACLs and lexically normalizes paths. This is not a symlink-safe containment
primitive. Callers own closing and removing paths; no automatic cleanup.
`remove_dir` never recursively deletes contents. Linux rejects a final
symlink; Windows may remove a directory junction/link itself.

### Persistent file handles

`fs.open(path, mode: fs.Mode): !File` starts at byte zero. Modes Read and
ReadWrite require an existing file; Create opens or creates without
truncation; CreateNew exclusively creates. Regular files only, final symlink
or reparse point rejected. Explicit owner, no GC finalizer; aliases share
the same state. Treat fields as internal.

- `f.read(buf: list[u8]): !i64`: read up to buffer length, advance cursor,
  no resize. Nonempty read returning zero means EOF; short reads are legal.
- `f.write(data: view[u8]): !i64`: all bytes or error, advances cursor;
  failure may leave a partial write. Not atomic append.
- `f.seek(offset: i64): !void`: absolute nonnegative byte offset, may seek
  beyond EOF without extending. A subsequent write may extend.
- `f.size(): !i64`: current file size, cursor unchanged.
- `f.truncate(size: i64): !void`: shrink only, cursor at new EOF.
- `f.sync(): !void`: fsync/FlushFileBuffers on writable handles;
  no parent-directory sync or promise about dishonest storage hardware.
- `f.close(): !void`: idempotent; all aliases invalidated even on close
  failure. Other operations reject closed handles; writes/truncate/sync
  reject read-only handles.

Explicitly handle/propagate close errors; a cleanup helper can be used
with `defer`. No automatic close on GC, no locking, no concurrent cursor
operations. Use trusted paths. Directory creation is lexically normalized and is not a symlink-safe containment primitive. `read_all` uses the same sharing policy as
File, including on Windows. `io.file_handle_reader(f)` and `io.file_handle_writer(f)`
borrow a File, unlike the older path-based adapters.

## `std/strings` and `std/time`

`strings.compare(a, b)` returns -1, 0 or 1 by unsigned UTF-8 byte order.
`lower_ascii` and `upper_ascii` change ASCII letters only and preserve other
bytes. No locale, Unicode normalization or case folding.
`contains(text, sub)`, `starts_with(text, prefix)`, `ends_with(text, suffix)` and
`find(text, sub): option[i64]` use byte offsets; an empty needle matches at zero.
`trim(text)` removes ASCII space, tab, CR and LF. `split(text, sep)` preserves empty fields,
uses non-overlapping left-to-right matches, and splits into individual bytes for an empty separator.
These are ordinary package functions, not builtin methods of `str`.
`join(parts: view[str], sep: str)` preserves empty elements. `replace_all(text, old, new)` replaces non-overlapping matches; an empty old matches every byte boundary, including the start and end. `repeat(text, count)` requires a nonnegative count and rejects overflowing output lengths.

`time.now_ms()` returns UTC Unix wall-clock milliseconds. `parse_rfc3339(text)`
requires an explicit Z/z or numeric offset and returns UTC milliseconds;
fractions beyond three digits are truncated. `format_rfc3339(ms)` emits
`YYYY-MM-DDTHH:MM:SS.mmmZ`. Gregorian years 0001..9999 only, no leap seconds,
named time zones, DST, or locale-dependent formats. `-00:00` is interpreted as
zero offset for instant conversion; no original offset metadata is retained.

`time.monotonic_ns(): !i64` reads a nondecreasing native monotonic clock
(Linux CLOCK_MONOTONIC, Windows QPC). The origin is unspecified; compare
differences only, not Unix timestamps. Units are nanoseconds, not a guarantee
of resolution. Suspend behavior is platform-dependent. Integer conversion
rejects malformed or unrepresentable values; QPC frequencies above i64 max
divided by three are unsupported. Existing time.Error variants are retained,
with new variants for clock conversion errors.

## `std/random`

`new(seed: i64)` creates a stateful Park-Miller generator. The state is
`seed % 2147483646` adjusted to a nonnegative remainder, with zero mapped
to one. `next_i64()` returns 1..2147483646; `intn(n)` returns [0,n) using
rejection sampling, with 1 <= n <= 2147483646; `float64()` returns [0,1)
with about 31 bits of source state, not a full 53-bit random mantissa.
Aliased generators share state; separate constructors are independent.
Treat the state field as internal; no concurrent mutation guarantee.
For reproducible tests and modest simulations only, never security; use
`std/crypto/rand` for unpredictable bytes.

## `std/process`: execution, capture and child lifetime

`import "std/process"` provides synchronous `run(executable, args): !i64` and nonblocking `spawn(executable, args)`,
`Child.try_wait(): !option[i64]`, `Child.kill()` and `Child.close()`.
For bounded synchronous stdout capture, use `process.capture(executable, args, max_bytes, timeout_ms): !process.Captured`. All three operations accept an explicit executable path and arguments excluding argv[0]. Capture returns stdout bytes and exit status; stdin and stderr are inherited. Windows uses ordinary CRT quoting; Linux uses an argv array. Both limits must be positive. See the package README for errors and raw escape hatches.
A child must be reaped before it can be closed. This is a minimal pollable
process handle, **not** asynchronous stdout capture, a job scheduler, or a
process-tree manager. Windows and QEMU Linux native tests are available;
see [`process/README.md`](process/README.md).

## `std/net`: synchronous IPv4 TCP and name resolution

`import "std/net"` provides `listen`, `connect`, `TcpListener.accept`, and
`TcpStream.read` / `write_some` / `write_all` / `close` on Windows and Linux.
TCP remains blocking and numeric IPv4. `resolve_ipv4(name): !list[str]`
provides separate explicit name resolution (Windows system resolver, Linux
hosts + bounded UDP DNS). No TLS, public UDP, IPv6, async I/O or automatic
socket ownership management.
See [`net/README.md`](net/README.md) for precise byte-stream and error semantics.

## M9.1.1: platform-specific test files

Both `foo_windows_test.dp` and `foo_test_windows.dp` (and their Linux
counterparts) are test-only files. `dopant check` and `dopant test` on a root directory
select only the files for the chosen `--target`. `dopant build` excludes ALL
`*_test.dp`, `*_test_windows.dp`, and `*_test_linux.dp` files. Platform
selection is checked before parsing, so an invalid or unsupported test for
the other platform cannot break cross-compilation.

Prefer `foo_windows_test.dp` / `foo_linux_test.dp` for new files, so test
files consistently end in `_test.dp`. The alternative suffix order is
accepted for compatibility, not encouraged as a style.

## `std/os`: portable CLI primitives

`os` is a deliberately small wrapper over the existing native escape hatches.
It is available on Windows PE32+ and static Linux ELF64. New native helpers
are linked only if called, preserving the frozen Stage 1 and compiler fixed point.

| API | Result | Notes |
| --- | --- | --- |
| `platform()` | `str` | `windows` or `linux` |
| `args()` / `pid()` | `list[str]` / `i64` | `args()` returns a fresh mutable list snapshot; no language-level `argv` global |
| `getenv(name)` | `option[str]` | Returns some("") if OS exposes an empty value |
| `cwd()` | `!str` | Current working directory |
| `chdir(path)` | `!void` | Changes current process working directory |
| `mkdir(path)` | `!void` | One directory; parents must exist |
| `sleep_ms(ms)` | `!void` | Negative milliseconds are an error |
| `read_stdin_into(buf)` | `!i64` | Reads at most `buf.len`; zero means EOF |
| `read_stdin_all()` | `!list[u8]` | Unbounded whole input; avoid for large streams |
| `run_unchecked(path)` | `i64` | Legacy single-path execution; no argv or capture |
| `capture_argv(executable, arguments, max_bytes, timeout_ms)` | `!Captured` | **Linux only**: explicit complete `execve` argv (includes argv[0]); no shell or PATH lookup |
| `capture_command_line(executable, command_line, max_bytes, timeout_ms)` | `!Captured` | **Windows only**: raw CreateProcess command line; target-specific parsing, no synthesized argv |
| `Captured { stdout, exit_code }` | `list[u8]`, `i64` | stdout bytes and child exit status; failure returns `Error` |

**One preferred API per operation:** use `os.args()` for startup arguments,
`os.platform()` and `os.pid()` for process information, and `std/fs` for
filesystem work. `os.args()` returns a separately allocated list; changing its
contents does not alter later calls or the runtime's saved process arguments.
`argv` is now an ordinary identifier (no implicit global); users may name
local variables or function parameters `argv` without special behavior.
Wall-clock timestamps live in `std/time.now_ms()`.
The underlying `__os_*` and `__fs_*` compiler intrinsics are internal to the
compiler bootstrap and `std/` wrappers; user code uses `std/os` and `std/fs`.

`os.Error` preserves negative OS codes as `Error.Os(code)`. The implementation
uses Linux syscalls and Windows Kernel32 APIs. The new Windows capture API
uses UTF-8 to UTF-16 conversion and CreateProcessW, while some older Windows
helpers still use ANSI APIs.
The Windows stdin reader maps broken pipe to EOF. `getenv` handles a missing
name separately from an existing empty value, but has no environment mutation
API. The package does **not** normalize Linux/Windows error-code values.

**Native subprocess capture:** prefer `process.capture` for ordinary argument lists. The raw platform APIs remain distinct for applications needing custom argv[0] or Windows command-line parsing. Both are synchronous and
capture stdout only; stderr/stdin are inherited. The result is
`Captured { stdout: list[u8], exit_code: i64 }`; a nonzero exit code is a
normal result, while launch failure, timeout and excessive output are errors.
`max_bytes` and `timeout_ms` must be positive. No shell, PATH search,
environment overrides, working-directory overrides, or process-tree cleanup.
On Windows the UTF-8 command line is converted to UTF-16 and passed directly
to CreateProcessW (without re-quoting or normalizing), and the target program
chooses how to parse it; Qi executables follow CRT-style quoting, but other
Windows programs may differ. On Linux the caller supplies every argv entry,
including argv[0]; elements are passed directly to execve. Windows Unicode
executable paths and command-line characters are supported by this new API.

Linux example (Linux-only source):
```dopant
let result = os.capture_argv("/usr/bin/node", ["/usr/bin/node", "cli.js", "json"], 65536, 5000)?
```

Windows example (Windows-only source):
```dopant
let result = os.capture_command_line("C:\\Program Files\\nodejs\\node.exe", "\"node.exe\" \"cli.js\" json", 65536, 5000)?
```

Test with `python tests/stdlib/os_run.py` and
`python tests/os_capture/run.py` (add `--linux-vm` for QEMU execution),
plus `python tests/extern_dedup/run.py`.

## M9.4: `std/flag`

`flag` is a small command-line parser built entirely from ordinary Qi: one
`FlagSet` value, three registration methods (`bool`, `i64`, `string`), one
`parse` call, and typed getters. It has no global state, no reflection and no
external dependency, and every parse failure is a nominal `flag.Error` returned
through the open `!T` model.

```dopant
import "std/flag"
import "std/os"

fun main(): void {
    let cli_args = os.args()
    let flags = flag.new_set()
    flags.bool("verbose", false, "verbose output")
    flags.i64("port", 8080, "listening port")
    flags.str("output", "out.txt", "output file")
    flags.parse_or_exit("app", cli_args[1..])
    println(str(flags.get_i64("port")))
    println(str(flags.args().len))
}
```

Rules worth remembering:

- `-name=value`, `-name value`, `--name=value`, `--name value` are equivalent.
- A bool flag never consumes the next word: `--verbose build.log` leaves
  `build.log` positional. Use `--verbose=false` to turn it off explicitly.
- `--` ends option parsing; `-` alone and `""` are positional.
- Repeated input keeps the last value; a duplicated registration fails `parse`
  with `Error.DuplicateFlag`; every `parse` call restarts from the defaults.
- Getter misuse (unknown name or wrong type) is a programming error and panics
  with the flag name and both types, instead of returning an option.
- `str(e)` on the open error lazily returns the readable error text; use
  `e.as(flag.Error)` when the concrete payload is needed.

Not supported on purpose: subcommands, environment variables, config files,
`-abc` grouping, `-n5` gluing, repeated-flag lists and a built-in `-h`.

Tests: `python tests/stdlib/flag_run.py` (unit blocks, PE/ELF builds, real CLI
and usage errors).

## M9.5: `std/encoding/csv`

`csv` reads and writes RFC 4180-style text with two functions: `parse(text)`
returns `!list[list[str]]`, `stringify(rows)` returns `str`. Nothing is
streamed, no file is opened and no field is converted; `fs` remains the way to
get text in and out of a program.

```dopant
import "std/encoding/csv"

fun main(): void {
    let rows = csv.parse("name,note\nada,\"likes, commas\"\n") ?? panic("bad csv")
    print(csv.stringify(rows))
}
```

Rules worth remembering:

- `,` separates fields, `"` quotes them and `""` is one literal quote. LF and
  CRLF both end a record; a bare CR is data.
- Empty text is zero records. A blank line is skipped (as in Go), so a trailing
  newline never turns into an empty record. `""` is how you spell a record with
  one empty field, and `stringify` writes it that way so round trips stay exact.
  A trailing delimiter does add an empty field.
- Field bytes are preserved: no trimming, no newline rewriting, no Unicode
  normalization. A CRLF inside a quoted field survives the round trip.
- `csv.Error` is a struct with `kind: ErrorKind` (`BareQuote`, `ExtraneousQuote`,
  `UnterminatedQuote`) and 1-based `line` / `column` fields, where the column
  counts UTF-8 characters. The open error retains the struct via
  `e.as(csv.Error)`, and `str(e)` formats it lazily via the struct's `str()` method.
  To recover a particular kind, inspect `kind` after extracting the struct.
- A record with zero fields has no CSV spelling, so `stringify` panics with the
  row index instead of emitting something ambiguous.

Not supported on purpose: custom delimiters, lazy quotes, comment lines,
equal-width checks, streaming, CRLF output and BOM handling.

Tests: `python tests/stdlib/csv_run.py` (25 in-process tests, PE/ELF builds, a
native CLI over 30 parse cases and 7 error positions, 25 samples diffed against
Python's `csv` module, 7 pinned divergences, 120 randomised round trips).

## `std/encoding/hex`

`encode(data: view[u8]): str` emits lowercase hex, two digits per byte.
`decode(text: str): !list[u8]` accepts both cases, rejects odd lengths and non-hex
bytes (including spaces, separators and prefixes); odd length is checked first.
`decode_text(text: str): !str` preserves raw bytes without UTF-8 validation.
`Error.offset()` is the zero-based offending byte offset, or -1 for odd length.

## M9.6: `std/encoding/base64`

`base64` is RFC 4648 standard Base64 in plain Qi: `encode(view[u8])` returns
padded text, `decode(str)` returns `!list[u8]`, and `decode_text` returns str without UTF-8 validation. Use `encode(view(s))` for strings. Bytes are the real
interface, so any value from `fs.read_all` round-trips, including NUL and bytes that
are not valid UTF-8.

```dopant
import "std/encoding/base64"

fun main(): void {
    let coded = base64.encode(view("hello, 世界"))
    assert(coded == "aGVsbG8sIOS4lueVjA==")
    let raw = base64.decode(coded) ?? panic("bad base64")
    println(str(view(raw)))
}
```

Four explicit modes share one codec:

| Mode | Encode | Decode |
| --- | --- | --- |
| Standard padded | `encode` | `decode` |
| URL-safe padded | `encode_url` | `decode_url` |
| Standard raw | `encode_raw` | `decode_raw` |
| URL-safe raw | `encode_raw_url` | `decode_raw_url` |

All encoders accept `view[u8]`; decoders return `!list[u8]`.
`decode_text` remains the standard padded convenience wrapper.

- Standard alphabet uses + and /; URL-safe uses - and _. Neither guesses
  the alphabet or accepts mixed spellings.
- Padded input length must be a multiple of four, with at most two trailing
  equals signs. Raw input cannot have length 1 modulo 4 and rejects padding.
- All modes reject whitespace and nonzero unused trailing bits. Empty input
  is valid. Decoding preserves raw bytes without UTF-8 validation.
- `base64.Error` retains four variants (`InvalidCharacter`, `InvalidLength`,
  `InvalidPadding`, `NonZeroTrailingBits`). `offset()` returns a zero-based
  byte offset or -1 for length errors. The length error message is mode-neutral.

Not supported: streaming, files, and automatic whitespace skipping.

Tests: `python tests/stdlib/base64_run.py` (16 in-process tests, PE/ELF builds,
18 fixed vectors, 16 error positions, 300 random payloads diffed against
Python's `base64` module in both directions, 5 pinned divergences).

## M9.7: `std/encoding/json`

`json` is RFC 8259 parsing and printing in plain Qi: `parse(text)` returns
`!Value`, `stringify(value)` returns `!str`, and a `Value` is one of `Null`,
`Bool`, `Number`, `String`, `Array` or `Object`. Nothing is streamed, nothing is
bound to a schema, and no file is opened.

```dopant
import "std/encoding/json"

fun main(): void {
    let doc = json.parse("{\"a\":[1,2.50e3],\"b\":true}") ?? panic("bad json")
    println(json.stringify(doc) ?? panic("bad value"))   # {"a":[1,2.50e3],"b":true}
    match doc.get("a") {
        some(items) => println(items.kind())              # array
        none => println("no member a")
    }
}
```

Rules worth remembering:

- Numbers are stored as their original text in `Number(str)`. Nothing goes
  through `f64`, so `0.1`, `1e400` (Python turns it into `inf`) and
  `9007199254740993` print exactly as they arrived. Both `parse` and
  `stringify` validate the text against the RFC 8259 number grammar, so
  `Number("01")` cannot be parsed *or* printed.
- `Object` is `map[str, Value]`: member order is not preserved and a duplicate
  name keeps the last value, as in Go and Python. `stringify` writes names
  sorted by UTF-8 bytes, so output is canonical.
- Strings must be valid UTF-8. Raw bytes below 0x20 need escaping, and a
  `\uD800`-`\uDFFF` escape is only accepted as a complete pair. An unpaired
  surrogate is an error (Python keeps it, Go turns it into U+FFFD).
- Any JSON value may be the document root, including a bare number
  (RFC 8259 section 2). Only space, TAB, LF and CR are whitespace. A leading BOM
  is rejected rather than skipped.
- Nesting stops at 512 levels, checked before recursing, so a hostile document
  cannot exhaust the native stack.
- `json.Error` has twelve parse variants with 0-based `offset()`, 1-based
  `line()` and `column()` (counted in code points), plus three printing
  variants (`InvalidNumberText`, `InvalidStringText`) whose position methods
  return `-1` / `0`. `str(e)` on the open error lazily returns the readable sentence;
  use `e.as(json.Error)` to access its position.
- `stringify_indented(value, 2)` is the same printer with one name per line;
  `indent` outside 0-8 is a programming error and panics.

Not supported on purpose: streaming, comments, `NaN`/`Infinity`, relaxed
trailing commas, schema binding, and object member order preservation.

Tests: `python tests/stdlib/json_run.py` (27 in-process tests, PE/ELF builds,
43 fixed cases, 62 pinned error positions, 29 exact number spellings, 120 random
documents parsed by Qi and Python in both directions, 149 byte-level fuzz cases,
5 pinned divergences, 512-deep and 2000-wide round trips).

## `std/sort`: in-place heapsort

Use `sort.by[T](xs, less)` with explicit type arguments and a `fun(T, T): bool`
comparator (`less(a, b)` returns `true` iff `a` strictly precedes `b`, and must
define a strict weak order). Convenience helpers `sort.i64s(xs)` and
`sort.strs(xs)` cover ascending `i64` and bytewise `str` lists. The sort
mutates the list, is unstable, takes O(n log n) worst case time and O(1)
auxiliary space, and allocates no scratch list.

Caller-defined structs and structs imported from a third package can be
sorted with `sort.by[Record](rows, record_less)`: type arguments
resolve in the caller's scope even when the library defines a same-named type.
See `tests/generics/cross_scope` for cross-package examples.

## `std/bytes`: binary accumulation

`bytes.new_buffer(): bytes.Buffer` provides a small, pure Qi growable byte
buffer, with `append_byte`, `append(view[u8])`, `ends_with`,
`to_text`, `snapshot`, `clear`, and `len`. `Buffer.data` is a mutable list;
copying `Buffer` does **not** transfer ownership. `snapshot()` creates an
independent byte list. `to_text()` does not validate UTF-8 and is intended
only where byte content is already known to be textual.

Run `python tests/bytes/run.py` and inspect `docs/stdlib.html#bytes`.


## `std/encoding/binary`

Explicit little-endian (`_le`) and big-endian (`_be`) operations for
`u16`, `u32` and `i64` (suffixes describe the serialized width and signedness,
not additional language types). For each combination:

- `read_*(data: view[u8], offset: i64): !i64` reads an integer.
- `put_*(data: list[u8], offset: i64, value: i64): !void` overwrites existing bytes.
- `append_*(data: list[u8], value: i64)` appends bytes; u16/u32 return
  `!void`, i64 returns `void`.

Unsigned widths reject negative and oversized values. i64 preserves all 64
bits, including negative values (two's complement). Bounds are checked before
any byte access and invalid put/append operations do not mutate the buffer.
No implicit byte order, stream I/O, varints or native dependencies.

## `std/compress/flate`

Raw RFC 1951 DEFLATE (no zlib/gzip headers or preset dictionary).

- `compress(data: view[u8]): list[u8]`: fixed Huffman and a greedy,
  one-candidate LZ77 search with a 32 KiB window; falls back to stored blocks
  when smaller. No dynamic Huffman encoder, compression-level option or
  streaming API.
- `decompress(data: view[u8], max_output: i64): !list[u8]`: accepts stored,
  fixed and dynamic blocks; uses up to 9-bit Huffman prefix tables with a
  canonical fallback for longer codes. Long LZ77 matches use bulk extension
  of existing history and double the available periodic prefix as needed.
  Checks trees, back-references, truncation,
  and output limit. Rejects trailing bytes; ignores padding bits in the last
  byte. Empty uncompressed data is valid; empty encoded input is not.
- `decompress_prefix(data, max_output): !Decoded`: returns bytes and
  `consumed` (whole compressed bytes, including the final padded byte), so
  wrappers can locate their checksum/trailer. It does not authenticate data.

Both directions are in-memory and pure Qi. Always choose a realistic output
limit for untrusted compressed data; no wall-clock limit is implied.

## `std/compress/gzip`

- `compress(data: view[u8]): list[u8]`: deterministic single gzip member
  (MTIME=0, OS=255, no optional metadata), using `std/compress/flate`.
- `decompress(data: view[u8], max_output: i64): !list[u8]`: decode one or
  more concatenated RFC 1952 members, checking the header, optional fields
  (FEXTRA/FNAME/FCOMMENT/FHCRC), CRC32 and ISIZE modulo 2^32 for each member.
  FTEXT, MTIME, XFL and OS are accepted but not returned. The output limit
  is cumulative. Empty encoded input and trailing bytes, including zero
  padding, are rejected. Raw DEFLATE errors propagate unchanged.

In-memory only, no streaming API or metadata encoding. CRC32 detects
accidental corruption, not malicious modification. CRC32 exposes
`update(crc, data: view[u8])` and `checksum(data: view[u8])`.
CRC32 uses a 256-entry lookup table (pure Qi, no CPU features required).
Read-only binary inputs use views; use `view(list)`, `view(str)` or a subrange.


## `std/archive/zip`

Classic single-disk ZIP, in memory. Two operations, no filesystem side effects:

```dopant
import "std/archive/zip"

fun main(): void {
    let entries = [
        zip.Entry { name: "hello.txt", data: bytes("hello") },
        zip.Entry { name: "docs/", data: [] },
        zip.Entry { name: "docs/readme.txt", data: bytes("Qi") }
    ]
    let archive = zip.pack(view(entries)) ?? panic("pack")
    let decoded = zip.unpack(view(archive), 1024, 3) ?? panic("unpack")
    assert(decoded[0].name == "hello.txt")
}
```

- `pack(entries: view[Entry]): !list[u8]` emits deterministic UTF-8 names,
  stored or DEFLATE per entry (whichever is smaller), DOS date 1980-01-01,
  no extra fields/comments, local headers followed by the central directory.
- `unpack(data: view[u8], max_output: i64, max_entries: i64): !list[Entry]`
  returns entries in central-directory order with independent byte lists.
  Checks cumulative declared output and entry limits before inflation, exact
  local/central metadata consistency, nonoverlapping contiguous local regions,
  compressed stream consumption, uncompressed size, and IEEE CRC32.
  Supports stored/DEFLATE, classic data descriptors with or without signature,
  well-formed extra fields and entry/archive comments.
- Names must be valid UTF-8 (or ASCII if UTF-8 flag is absent), relative,
  slash-separated, without empty interior segments, dot/dot-dot segments,
  backslashes, colon, NUL or ASCII controls. Duplicate names are rejected.
  A trailing slash marks an empty directory. Unix special files are rejected.
- Deliberately unsupported: ZIP64, split/multi-disk archives, encryption,
  other compression methods, CP437/legacy non-ASCII names, self-extracting
  prefixes, gaps between local records, central-directory signatures,
  streaming and metadata preservation. Limits count decoded bytes/entries,
  not all intermediate memory allocations.
- No extract-to-disk API: callers must separately handle filesystem-specific
  path rules, case/normalization collisions, reserved names, symlinks and
  directory containment. Valid ZIP names are not safe filesystem capabilities.


## `std/archive/tar`

In-memory POSIX ustar; ordinary GNU headers are also accepted on read.
The same two operations and Entry shape as ZIP, with a separate entry type.

```dopant
import "std/archive/tar"
import "std/compress/gzip"

fun main(): void {
    let entries = [tar.Entry { name: "hello.txt", data: bytes("hello") }]
    let raw = tar.pack(view(entries)) ?? panic("pack")
    let tgz = gzip.compress(view(raw))
    let decoded = gzip.decompress(view(tgz), 4096) ?? panic("gunzip")
    let files = tar.unpack(view(decoded), 1024, 1) ?? panic("unpack")
    assert(files[0].name == "hello.txt")
}
```

- `pack(entries: view[Entry]): !list[u8]` writes deterministic ustar:
  input order, uid/gid/mtime zero, regular file mode 0644, directory mode
  0755, 512-byte alignment and two final zero blocks.
- `unpack(data: view[u8], max_output: i64, max_entries: i64): !list[Entry]`
  returns independent byte lists in archive order. Checks unsigned header
  checksum, octal size, bounds, zero padding, end marker and cumulative
  payload/entry limits. Extra trailing zero blocks are accepted.
- Names use the same UTF-8, relative path and duplicate-name policy as ZIP;
  directory entries are empty and normalized to a trailing slash. Ustar name
  fields support up to 100 bytes directly, or a 155-byte prefix and a
  100-byte final name separated by a slash (256 bytes when splittable).
- Deliberately unsupported: PAX, GNU long names, base-256 numbers, old
  non-ustar formats, sparse files, links, device files, metadata preservation,
  streaming and filesystem extraction. Root-relative names such as
  "./file" are rejected under the strict shared name policy.
- TAR checks header integrity, not payload integrity; compose with
  `std/compress/gzip` for a .tar.gz with a CRC32 over the uncompressed
  archive. Gzip output limit must include TAR headers and padding, and TAR
  output limit counts only payloads. Neither is a complete heap limit.
  Neither archive package guarantees names are safe to extract to disk.


## `std/path`

Lexical path operations for the executable's target OS; no filesystem access,
working-directory lookup, or symlink resolution. All functions reject embedded
NUL and return typed errors for malformed Windows roots or unsupported device
and extended-length namespaces.

```dopant
import "std/path"

fun main(): void {
    let p = path.join("data/cache", "../index.db") ?? panic("path")
    assert(p == "data/index.db")
    assert((path.dir(p) ?? panic("dir")) == "data")
    assert((path.base(p) ?? panic("base")) == "index.db")
    assert((path.ext(p) ?? panic("ext")) == ".db")
    assert(!(path.is_absolute(p) ?? panic("absolute")))
}
```

- `clean` removes redundant separators and dot segments. A relative path
  preserves unresolved parent segments; a rooted path cannot ascend above its
  root. Empty relative paths become "."; Windows bare drives remain "C:".
- `join` cleans the combined path. An absolute child replaces its parent;
  a Windows root-relative child inherits the parent's drive or UNC share,
  and a different explicit drive replaces the parent. Same-drive relative
  children append to the parent, comparing drive letters case-insensitively.
- `dir`, `base`, and `ext` operate on the cleaned path. Roots are their own
  parents and basenames. Extensions include the final dot; leading dots
  alone are not extensions.
- `is_absolute` means fully qualified: on Windows neither "C:foo" nor
  "/foo" is absolute; "C:/foo" and "//server/share/foo" are absolute.
- Windows accepts both slash forms, recognizes drive and UNC roots, and
  emits forward slashes. POSIX treats backslash and colon as literal bytes,
  collapses repeated leading slashes to one, and emits forward slashes.
- This is not a filesystem filename validator or a containment/security
  check. It does not handle reserved names, filesystem normalization,
  case collisions, trailing Windows dots/spaces, or actual symlink targets.
  Archive paths have separate strict validation in std/archive/names.


## `std/gc`

Explicit control and counter snapshots for Qi's conservative non-moving
mark-and-sweep collector.

```dopant
import "std/gc"

fun run_batch(): void {
    let prev = gc.set_auto(false)
    defer { gc.set_auto(prev) }
    # ... allocation-heavy work ...
    gc.collect()
}
```

- `collect(): void` runs a full stop-the-world conservative mark-and-sweep cycle
  immediately, even while automatic triggering is disabled.
- `set_auto(enabled: bool): bool` toggles automatic threshold-triggered
  collection during allocation and returns the previous state (single boolean
  flag, no hidden counter; save and restore `prev` around scoped suppression).
- `stats(): Stats` snapshots `live_bytes`, `threshold`, `collections`, and
  `auto_enabled` before allocating the returned record.
- `set_auto(false)` does not exempt programs from OS OOM or the 1 GiB small-slab
  arena cap, and is not a substitute for FFI pointer lifetime discipline.

## `std/encoding/utf8`

`valid(text)` checks strict UTF-8; `decode(text, offset)` returns
`!Rune` containing a Unicode scalar value and width in bytes (1..4).
`encode(value)` returns a one-scalar string, `append(out, value)`
appends directly to an existing byte list, and `count(text)` counts
scalars. `sequence_width(text, offset)` returns zero for malformed input
or an invalid offset. Errors report byte offsets; invalid scalar values
are rejected before modifying the output list. No replacement, normalization,
grapheme segmentation, or change to the language's byte-oriented str.
JSON and UTF-16 share this codec, preserving their own error contracts.

## std/encoding/utf16 and std/ffi

UTF-16 has explicit byte-order APIs: encode_le/be(str): !list[u8] and
decode_le/be(view[u8]): !str. Strict Unicode scalar validation rejects
malformed UTF-8, odd UTF-16 length and unpaired surrogates, with byte offsets.
BOM is an ordinary U+FEFF character; embedded NUL is preserved. No implicit
terminator, byte-order detection or replacement characters.
ffi.wstr adds exactly one UTF-16LE zero unit and rejects embedded NUL.
Raw ffi.load_* / store_* are unsafe x86-64 scalar memory operations; see
docs/UNSAFE_FFI.md for the lifetime and bounds contract.

## `std/math`

Binary64 `pi` and `e`, `abs`, `min`, `max`, `trunc`, `floor`, `ceil`,
`is_nan`, `is_inf`, and `sqrt`. Min/max ignore a single NaN; min selects
negative zero and max selects positive zero when the zero signs differ.
Abs clears the sign bit. Rounding helpers handle extreme finite values
without converting to i64. Sqrt uses baseline SSE2 on both x86-64 targets,
with the default IEEE round-to-nearest-even mode, including subnormals and
signed zeros; negative nonzero arguments return NaN.

## `std/net/url`

`parse(raw): !URL` splits raw URL components without decoding or resolving
them. `authority` preserves the full authority, `userinfo` excludes the at-sign separator, `host` is the hostname (without IPv6 brackets), `port` is
decimal text (possibly empty). `scheme`, `path`, `query`, `fragment` preserve
the spelling, including percent escapes. Bracketed IPv6 addresses support
compression and embedded IPv4. IPvFuture and zone IDs are not supported.
Malformed escapes, ASCII controls/spaces, invalid scheme prefixes and
malformed authorities are rejected. Raw non-ASCII host bytes are preserved;
no IDNA processing or origin validation is performed.

`path_escape` escapes one path segment (including slash), `path_escape_full`
preserves slash, semicolon and comma separators; `query_escape` escapes one
form-style query component (space becomes +). The segment and query escaping
sets match Go's PathEscape and QueryEscape. `path_unescape` keeps literal
plus, while `query_unescape` treats it as space. Both return arbitrary raw
bytes and reject malformed percent escapes. This is not a URL fetcher,
reference resolver or security policy; validate destinations independently.

## `std/crypto/hmac`

`digest(key: view[u8], message: view[u8]): list[u8]` returns the 32-byte
HMAC-SHA256 authentication code; `hex_digest` returns lowercase hexadecimal.
Keys longer than 64 bytes are hashed first. Empty keys and messages are valid.
This is a one-shot API using the existing SHA-256 and hex implementations,
not a streaming interface. No constant-time verification or secure key
erasure is promised.

## `std/crypto/rand`

`fill(buffer: list[u8]): !void` overwrites existing bytes without resizing.
`random_bytes(count: i64): !list[u8]` allocates and fills exactly count bytes.
Negative counts fail; zero succeeds without calling the OS. On Windows a
count above ULONG_MAX is rejected before allocation. Linux uses getrandom
and retries EINTR and short reads; Windows uses the system-preferred
BCryptGenRandom. No predictable fallback. A failed fill may have overwritten
a prefix; discard it on failure. Allocation failures retain the normal
Qi runtime allocation behavior. Tests cannot establish unpredictability.
