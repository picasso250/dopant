#!/usr/bin/env python3
"""Native dopant doc regression: real parsed pub API, cross-target, multi-file and no edits."""
from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
QI = ROOT / 'build' / ('dopant.exe' if sys.platform.startswith('win') else 'dopant')


def cmd(*args: str, cwd: Path = ROOT) -> subprocess.CompletedProcess[str]:
    return subprocess.run([str(QI), *args], cwd=cwd, text=True, encoding="utf8",
                          capture_output=True, timeout=30)


def must_ok(*args: str, cwd: Path = ROOT) -> str:
    p = cmd(*args, cwd=cwd)
    assert p.returncode == 0, (args, p.stdout, p.stderr)
    assert not p.stderr, (args, p.stderr)
    return p.stdout


def main() -> None:
    assert QI.is_file(), QI
    with tempfile.TemporaryDirectory(prefix='qi-doc-cli-') as tmp:
        other = Path(tmp)
        builtin = must_ok('doc', 'builtin', cwd=other)
        assert 'push(xs: list[T], value: T): void' in builtin
        assert 'pop(xs: list[T]): option[T]' in builtin
        assert 'm.del(key: K): bool' in builtin
        assert 'e.as(Type): option[Type]' in builtin
        assert 'string algorithms: dopant doc std/strings' in builtin
        assert '__fs_' not in builtin and '__os_' not in builtin
        for section in ('# Output and control', '# Conversion and numeric text', '# Bytes, lists and views', '# list[T]', '# view[T]', '# Unsafe representation access'):
            assert section in builtin, section
        assert 'xs.cap: i64' in builtin
        assert 'pop removes the last element, or returns none' in builtin
        assert 'self-extension is valid' in builtin
        assert 's.data: read-only raw pointer to u8' in builtin

        assert builtin == must_ok('doc', 'builtin', '--target', 'linux', cwd=other)
        assert builtin == must_ok('doc', 'builtin', '--std-root', str(other / 'missing'), cwd=other)
        for name, expression in [('push', 'push(xs)'), ('extend', 'extend(xs, 1)'), ('parse_i64', 'parse_i64(1)'), ('panic', 'panic()')]:
            probe = other / 'builtin_probe.dp'
            probe.write_text('fun main() {\n    let xs: list[i64] = list[i64]{}\n    ' + expression + '\n}\n', encoding='utf8')
            bad = cmd('check', '--error-format=json', str(probe), cwd=other)
            assert bad.returncode != 0
            signatures = [line for line in builtin.splitlines() if line.startswith(name + '(')]
            assert any(d.get('def') == ' | '.join(signatures) for d in json.loads(bad.stdout)), bad.stdout
        probe.write_text('import "builtin"\nfun main() {}\n', encoding='utf8')
        assert cmd('check', str(probe), cwd=other).returncode != 0
        print('PASS dopant doc builtin: public predeclared signatures, shared diagnostics, no import or std dependency')
        repeat_doc = must_ok('doc', 'std/strings', cwd=other)
        assert 'pub fun repeat(text: str, count: i64): str\n    pre count >= 0' in repeat_doc
        for expr, needle in [('strings.repeat("x", -1)', 'CONTRACT VIOLATION (pre)'), ('strings.repeat("xy", 9223372036854775807)', 'output length overflow')]:
            probe.write_text('import "std/strings"\nfun main() { println(' + expr + ') }\n', encoding='utf8')
            bad = cmd('run', str(probe), cwd=other)
            assert bad.returncode == 1 and needle in bad.stdout + bad.stderr, bad

        for target in ('linux', 'windows'):
            net = must_ok('doc', 'std/net', '--target', target, cwd=other)
            assert 'pub fun connect(ip: str, port: i64): !TcpStream' in net
            assert 'pub fun (s: TcpStream) read(buf: list[u8]): !i64' in net
            assert 'pub fun (s: TcpStream) write_all(buf: view[u8]): !void' in net
            assert 'pub enum Error {\n' in net and 'Os(i64)' in net
            assert 'from_os_error' not in net and 'fun main' not in net
            assert net == must_ok('doc', 'std/net', '--target', target, cwd=other)
        print('PASS dopant doc std/net: self-contained root lookup, API-only, both targets, deterministic')

        # Catalog is derived from installed source, not the documentation site.
        index = must_ok('doc', 'std', cwd=other)
        rows = index.splitlines()
        assert rows == sorted(rows) and len(rows) == len(set(rows))
        assert all(' # ' in row for row in rows), rows
        assert 'std/fs # Checked filesystem operations and explicit-lifetime file handles.' in rows
        assert any(row.startswith('std/crypto/sha256 # ') for row in rows)
        assert not any(row.startswith(('std/encoding ', 'std/encoding/json/json', 'std/hash/sha256')) for row in rows)
        assert index == must_ok('doc', 'std', '--target', 'linux', cwd=other)
        assert index == must_ok('doc', 'std', '--target', 'windows', cwd=other)

        custom_std = other / 'custom_std'
        custom_std.mkdir()
        def source(rel, content):
            f = custom_std / rel
            f.parent.mkdir(parents=True, exist_ok=True)
            f.write_text(content, encoding='utf8', newline='\n')
        source('alpha/alpha.dp', '# Primary summary.\n# Never include this.\npub fun f(): void {}\n')
        source('alpha/a.dp', '# Wrong primary.\n')
        source('beta.dp', '# Standalone module.\n')
        source('category/beta.dp', '# One file module.\n')
        source('category/gamma/gamma.dp', '#!/bin/qi # script\n# Never include this either.\n')
        source('category/blank/blank.dp', '\n# Not a header.\n')
        source('category/plain/plain.dp', 'pub fun f(): void {}\n')
        source('fallback/z.dp', '# Last file.\n')
        source('fallback/a.dp', '# First selected file.\n')
        source('only_windows/platform_windows.dp', '# Windows only.\n')
        source('only_linux/platform_linux.dp', '# Linux only.\n')
        source('tests_only/hidden_test.dp', '# Test only.\n')
        source('ignored-name/ignored.dp', '# Invalid import name.\n')
        common = ['std/alpha # Primary summary.', 'std/beta # Standalone module.', 'std/category # One file module.',
                  'std/category/blank', 'std/category/gamma #!/bin/qi # script', 'std/category/plain',
                  'std/fallback # First selected file.']
        for target in ('windows', 'linux'):
            txt = must_ok('doc', 'std', '--std-root', str(custom_std), '--target', target, cwd=other)
            assert txt.splitlines() == sorted(common + [f'std/only_{target} # {target.capitalize()} only.']), txt
        source('alpha.dp', '# Conflicting file module.\n')
        ambiguous = cmd('doc', 'std', '--std-root', str(custom_std), cwd=other)
        assert ambiguous.returncode != 0 and 'ambiguous module' in ambiguous.stdout
        assert cmd('doc', 'std', '--std-root', str(other / 'absent'), cwd=other).returncode != 0
        print('PASS dopant doc std: source catalog, first-line summaries, target filtering, namespace/file modules and conflicts')

        sort = must_ok('doc', 'std/sort', cwd=other)
        assert 'pub fun by[T](xs: list[T], less: fun(T, T): bool): void' in sort, sort
        assert 'pub fun i64s(xs: list[i64]): void' in sort and 'pub fun strs(xs: list[str]): void' in sort
        json_doc = must_ok('doc', 'std/encoding/json', cwd=other)
        assert '    Array(list[Value])' in json_doc and '    Object(map[str, Value])' in json_doc
        assert 'pub fun parse(text: str): !Value' in json_doc
        assert 'pub fun (v: Value) as_array(): option[list[Value]]' in json_doc
        assert 'fun at(' not in json_doc and 'fun parse_value(' not in json_doc
        print('PASS dopant doc: generic declarations, canonical !T/list/function types, enum payloads')

        win = must_ok('doc', 'std/os', '--target', 'windows', cwd=other)
        linux = must_ok('doc', 'std/os', '--target', 'linux', cwd=other)
        assert 'capture_command_line(' in win and 'capture_argv(' not in win
        assert 'capture_argv(' in linux and 'capture_command_line(' not in linux
        assert 'pub type Captured {' in win and 'pub type Captured {' in linux
        print('PASS dopant doc: platform-specific OS public API separation')

        # Each input is resolved in its own package context. Both os and
        # process export Error/Captured, which cannot be merged into one root.
        for target in ('windows', 'linux'):
            inputs = ['builtin', 'std/os', 'std/process', 'std/encoding/json', 'std']
            expected = ''.join('# ' + name + '\n' + must_ok('doc', name, '--target', target, cwd=other) + '\n'
                               for name in inputs)
            batch = must_ok('doc', *inputs, '--target', target, cwd=other)
            assert batch == expected, batch
            assert batch == must_ok('doc', *inputs, '--target', target, cwd=other)
        bad_batch = cmd('doc', 'std/os', 'std/does_not_exist', '--error-format=json', cwd=other)
        assert bad_batch.returncode != 0
        assert json.loads(bad_batch.stdout)[0]['code'] == 'E0502', bad_batch.stdout
        print('PASS batch dopant doc: exact single-module APIs, independent contexts, input order, atomic JSON errors')


        pkg = other / 'demo'
        pkg.mkdir()
        (pkg / 'a.dp').write_text('pub type Box[T] {\n value: T\n}\npub type Widget {\n n: i64\n}\nfun hidden(): void {}\npub fun hello(x: i64): i64 { ret x }\n', encoding='utf8', newline='\n')
        (pkg / 'b.dp').write_text('pub enum State {\n Open\n Failed { code: i64, msg: str }\n}\npub fun (w: Widget) describe(): str { ret "ok" }\n', encoding='utf8', newline='\n')
        (pkg / 'platform_windows.dp').write_text('pub fun win_only(): void {}\n', encoding='utf8', newline='\n')
        (pkg / 'platform_linux.dp').write_text('pub fun linux_only(): void {}\n', encoding='utf8', newline='\n')
        (pkg / 'bad_test.dp').write_text('this is not valid Qi\n', encoding='utf8', newline='\n')
        doc_win = must_ok('doc', str(pkg), '--target', 'windows')
        doc_linux = must_ok('doc', str(pkg), '--target', 'linux')
        for txt in (doc_win, doc_linux):
            assert 'pub type Box[T] {' in txt and 'value: T' in txt
            assert 'pub enum State {' in txt and 'Failed { code: i64, msg: str }' in txt
            assert 'pub fun hello(x: i64): i64' in txt
            assert 'pub fun (w: Widget) describe(): str' in txt
            assert 'hidden(' not in txt
            assert 'this is not valid' not in txt
        assert 'win_only' in doc_win and 'linux_only' not in doc_win
        assert 'linux_only' in doc_linux and 'win_only' not in doc_linux
        assert cmd('doc', str(pkg / 'bad_test.dp')).returncode != 0
        print('PASS dopant doc: multi-file directory merge, target filtering, excludes tests and private declarations')

        # User-visible type spelling, independent of the compiler's internal representation.
        mismatch = other / "type_mismatch.dp"
        for typ in ("list[i64]", "list[u8]", "list[str]", "i64", "u16", "u32"):
            mismatch.write_text(f"fun main(): void {{ let x: {typ} = true }}\n", encoding="utf8")
            result = cmd("check", "--error-format=json", str(mismatch))
            assert result.returncode != 0, result
            errors = json.loads(result.stdout)
            assert any(d["code"] == "E0304" and d.get("expected") == typ for d in errors), errors
        print("PASS canonical type names in structured diagnostics")

        contracts = other / 'contracts.dp'
        contracts.write_text("""pub fun bounded(n: i64): i64
    pre n >= 0
    pre n < 100
    post result == n + 1
{
    ret n + 1
}
pub fun inline(n: i64): i64 pre n >= 0
    post result >= n { ret n }
pub fun identity[T](x: T): T
    post true
{
    ret x
}
pub fun quoted(s: str): bool
    pre s != "a#b"
    post result == (s == "你好")
{
    ret s == "你好"
}
pub fun multiline(n: i64): i64
    pre match true {
        true => n >= 0
        false => false
    }
    post result == n
{
    ret n
}
fun private(n: i64): i64
    pre n == 666
{ ret n }
""", encoding='utf8', newline='\r\n')
        for target in ('windows', 'linux'):
            txt = must_ok('doc', str(contracts), '--target', target)
            assert 'pub fun bounded(n: i64): i64\n    pre n >= 0\n    pre n < 100\n    post result == n + 1\n' in txt, txt
            assert 'pub fun inline(n: i64): i64\n    pre n >= 0\n    post result >= n\n' in txt, txt
            assert 'pub fun identity[T](x: T): T\n    post true\n' in txt, txt
            assert '    pre s != "a#b"\n    post result == (s == "你好")\n' in txt, txt
            assert '    pre match true {\n        true => n >= 0\n        false => false\n    }\n    post result == n\n' in txt, txt
            assert '666' not in txt and 'private(' not in txt and '{ ret n }' not in txt, txt
            assert txt == must_ok('doc', str(contracts), '--target', target)
        print('PASS dopant doc: source-exact pre/post, inline and multiline clauses, CRLF, generic templates, private exclusion')

        bad = other / 'invalid.dp'
        bad.write_text('pub fun broken(: void {}\n', encoding='utf8', newline='\n')
        invalid = cmd('doc', str(bad))
        assert invalid.returncode != 0 and 'error[' in invalid.stdout, invalid
        assert cmd('doc').returncode != 0
        assert cmd('doc', 'std/../net').returncode != 0
        print('PASS dopant doc: parse diagnostics, explicit input, invalid std path rejection')
    print('PASS dopant doc CLI regression')


if __name__ == '__main__':
    main()
