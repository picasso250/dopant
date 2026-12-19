#!/usr/bin/env python3
"""Verify docs/stdlib.html matches live `dopant doc` output and showcase/AI_SPEC stay valid."""
from __future__ import annotations

from html.parser import HTMLParser
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
PAGE = ROOT / 'docs/stdlib.html'
COMPILER = ROOT / 'build' / ('dopant.exe' if sys.platform.startswith('win') else 'dopant')
sys.path.insert(0, str(ROOT / 'docs'))
import gen_stdlib  # noqa: E402


class Document(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.ids: set[str] = set()
        self.duplicate_ids: set[str] = set()
        self.fragment_targets: list[str] = []

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = dict(attrs)
        if a.get('id'):
            if a['id'] in self.ids:
                self.duplicate_ids.add(a['id'])
            self.ids.add(a['id'])
        if tag == 'a' and (a.get('href') or '').startswith('#'):
            self.fragment_targets.append(a['href'][1:])


def main() -> None:
    source = PAGE.read_text(encoding='utf8')
    expected = gen_stdlib.build_html()
    assert source == expected, 'docs/stdlib.html is out of sync; run `python docs/gen_stdlib.py`'
    assert '<script src=' not in source and '<link rel="stylesheet"' not in source
    assert '<meta name="viewport"' in source and '<html lang="zh-CN">' in source
    doc = Document()
    doc.feed(source)
    assert not doc.duplicate_ids, doc.duplicate_ids
    assert set(doc.fragment_targets).issubset(doc.ids), set(doc.fragment_targets) - doc.ids
    expected_pkgs = [gen_stdlib.slug(pkg) for _, items in gen_stdlib.GROUPS for pkg, *_ in items]
    for package in expected_pkgs:
        assert package in doc.ids, package
    print(f'PASS docs stdlib.html: offline, zero-drift from dopant doc, {len(expected_pkgs)} packages, valid anchors')
    # Verify the showcase's companion example programs still check, format, and run.
    demo = ROOT / 'examples/showcase_open_error.dp'
    for target in ('windows', 'linux'):
        check = subprocess.run([str(COMPILER), 'check', '--target', target, str(demo)],
                               cwd=ROOT, capture_output=True, text=True, timeout=25)
        assert check.returncode == 0 and check.stdout.strip() == 'OK', (target, check.stdout, check.stderr)
    native = subprocess.run([str(COMPILER), 'test', str(demo)], cwd=ROOT,
                            capture_output=True, text=True, timeout=25)
    assert native.returncode == 0 and '1 passed, 0 failed' in native.stdout, (native.stdout, native.stderr)
    print('PASS showcase !T + ? example: Windows/Linux typecheck + native error-propagation test')

    import_demo = ROOT / 'examples/showcase_tail_import.dp'
    fmt = subprocess.run([str(COMPILER), 'fmt', '--stdout', str(import_demo)],
                         cwd=ROOT, capture_output=True, text=True, timeout=25)
    assert fmt.returncode == 0 and fmt.stdout.startswith('import "std/bytes"\n\n'), (fmt.stdout, fmt.stderr)
    with tempfile.TemporaryDirectory(dir=ROOT, prefix='qi-docs-import-',
                                     ignore_cleanup_errors=True) as folder_name:
        folder = Path(folder_name)
        formatted = folder / 'formatted.dp'
        formatted.write_text(fmt.stdout, encoding='utf8', newline='\n')
        fixed = subprocess.run([str(COMPILER), 'fmt', '--check', str(formatted)],
                               cwd=ROOT, capture_output=True, text=True, timeout=25)
        assert fixed.returncode == 0, (fixed.stdout, fixed.stderr)
        for target in ('windows', 'linux'):
            for file in (import_demo, formatted):
                check = subprocess.run([str(COMPILER), 'check', '--target', target, str(file)],
                                       cwd=ROOT, capture_output=True, text=True, timeout=25)
                assert check.returncode == 0 and check.stdout.strip() == 'OK', (target, file, check.stdout, check.stderr)
        suffix = '.exe' if sys.platform.startswith('win') else ''
        observed = []
        for label, file in (('before', import_demo), ('after', formatted)):
            output = folder / (label + suffix)
            built = subprocess.run([str(COMPILER), 'build', '-o', str(output), str(file)],
                                   cwd=ROOT, capture_output=True, text=True, timeout=25)
            assert built.returncode == 0 and output.exists(), (label, built.stdout, built.stderr)
            run = subprocess.run([str(output)], cwd=ROOT, capture_output=True, text=True, timeout=10)
            assert run.returncode == 0, (label, run.stdout, run.stderr)
            observed.append(run.stdout)
        assert observed == ['Hello, Dopant!\n', 'Hello, Dopant!\n'], observed
    print('PASS showcase append-only import: idempotent fmt, both targets, identical native output')
    # The compact guide gives semantic rules and discovery paths, not duplicate API tables.
    ai_spec = (ROOT / 'docs/AI_SPEC.md').read_text(encoding='utf8')
    assert 'Use your best guess.' in ai_spec
    assert 'os.args()[1..]' in ai_spec and 'there is no global '+chr(96)+'argv'+chr(96) in ai_spec
    for topic in ('dopant doc builtin', 'dopant doc std', 'dopant doc std/<pkg>', 'dopant <command> --help'):
        assert topic in ai_spec, topic
    def live_doc(topic, target):
        return subprocess.check_output([str(COMPILER), 'doc', topic, '--target', target],
                                       cwd=ROOT, encoding='utf8')
    for target, capture in (('linux', 'capture_argv'), ('windows', 'capture_command_line')):
        os_doc = live_doc('std/os', target)
        assert 'pub fun args(): list[str]' in os_doc
        assert 'pub type Captured {' in os_doc and 'stdout: list[u8]' in os_doc and 'exit_code: i64' in os_doc
        assert 'pub fun ' + capture + '(' in os_doc
        process_doc = live_doc('std/process', target)
        assert 'pub fun capture(executable: str, args: list[str], max_bytes: i64, timeout_ms: i64): !Captured' in process_doc
    print('PASS AI_SPEC: discovery paths and live process APIs on both targets')
    print('PASS Qi standard library HTML documentation')


if __name__ == '__main__':
    main()
