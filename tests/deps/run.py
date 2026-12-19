#!/usr/bin/env python3
"""Offline dopant.json dependency namespace contract and transitive scope tests."""
from __future__ import annotations

import json
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[2]
QI = ROOT/'build'/('dopant.exe' if sys.platform == 'win32' else 'dopant')
SHA_A = '1'*40
SHA_B = '2'*40
SHA_C = '3'*40


def put(path: Path, data: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(data, encoding='utf8', newline='\n')
    return path


def manifest(root: Path, **deps: tuple[str, str]) -> None:
    put(root/'dopant.json', json.dumps({'deps': {k: {'repo': r, 'rev': h} for k, (r,h) in deps.items()}}))


def run(*args: str | Path, ok: bool = True, message: str = '') -> str:
    p = subprocess.run([str(QI), *map(str, args)], cwd=ROOT, capture_output=True, text=True, timeout=50)
    assert (p.returncode == 0) == ok, (args, p.returncode, p.stdout, p.stderr)
    if message:
        assert message in p.stdout, (args, p.stdout)
    return p.stdout


def main() -> None:
    with tempfile.TemporaryDirectory(prefix='qi-deps-') as td:
        tmp = Path(td)
        app = tmp/'project'
        app.mkdir()
        main_qi = put(app/'main.dp', 'import "local"\nfun main(): void { println(str(local.number())) }\n')
        put(app/'local'/'local.dp', 'pub fun number(): i64 { ret 42 }\n')
        run('check', main_qi)
        print('PASS legacy bare local import without dopant.json')

        manifest(app, local=('github.com/example/local',SHA_A))
        run('check', main_qi, ok=False, message='E0505')
        run('doc', app/'local')
        put(main_qi, 'import "./local"\nfun main(): void { println(str(local.number())) }\n')
        run('check', main_qi)
        print('PASS local vs manifest ambiguity; explicit ./local works')

        manifest(app, remote=('github.com/example/remote', SHA_A))
        put(main_qi, 'import "remote"\nfun main(): void { println(str(remote.number())) }\n')
        run('check', main_qi, ok=False, message='missing cached dependency')
        # Only Qi source in a prepopulated local cache; no network or git invoked.
        cache = app/'.dopant'/'pkg'
        remote = cache/'github.com'/'example'/('remote@'+SHA_A)
        put(remote/'base.dp', 'pub fun number(): i64 { ret 88 }\n')
        run('check', main_qi)
        for target in ('windows','linux'):
            binary = tmp/('native-'+target+('.exe' if target=='windows' else ''))
            run('build','--target',target,'-o',binary,main_qi)
            assert binary.read_bytes().startswith(b'MZ' if target=='windows' else b'\x7fELF')
            if sys.platform.startswith('win') and target=='windows' or sys.platform.startswith('linux') and target=='linux':
                p=subprocess.run([str(binary)],capture_output=True,text=True,timeout=5)
                assert p.returncode == 0 and p.stdout.strip() == '88',p
        print('PASS external alias from offline cache, Windows PE/Linux ELF and native execution')

        # External repo's own manifest is authoritative in its source scope,
        # and its local imports resolve within that repository, not the root app.
        manifest(app, alpha=('github.com/example/alpha',SHA_A))
        alpha = cache/'github.com'/'example'/('alpha@'+SHA_A)
        manifest(alpha, child=('github.com/other/child',SHA_B))
        put(alpha/'main.dp','import "child"\npub fun answer(): i64 { ret child.number() }\n')
        child=cache/'github.com'/'other'/('child@'+SHA_B)
        put(child/'child.dp','pub fun number(): i64 { ret 71 }\n')
        put(main_qi,'import "alpha"\nfun main(): void { println(str(alpha.answer())) }\n')
        run('check',main_qi)
        print('PASS transitive scoped dopant.json dependency; caller aliases are not inherited')

        # Transitive bare local must never accidentally resolve from caller.
        (alpha/'dopant.json').unlink()
        put(alpha/'main.dp','import "helper"\npub fun answer(): i64 { ret helper.number() }\n')
        put(app/'helper'/'helper.dp','pub fun number(): i64 { ret 999 }\n')
        run('check',main_qi,ok=False,message='imported module not found')
        put(alpha/'helper'/'helper.dp','pub fun number(): i64 { ret 69 }\n')
        run('check',main_qi)
        print('PASS local package import inside dependency confined to its own repo')

        # Root lists a pinned version, transitive package demands another commit.
        manifest(app, alpha=('github.com/example/alpha',SHA_A),child=('github.com/other/child',SHA_C))
        manifest(alpha, child=('github.com/other/child',SHA_B))
        put(alpha/'main.dp','import "child"\npub fun answer(): i64 { ret child.number() }\n')
        run('check',main_qi,ok=False,message='conflicting dependency revisions')
        print('PASS conflicting transitive revisions rejected rather than silently overridden')
        manifest(app, first=('github.com/one/repo', SHA_A), second=('github.com/one/repo', SHA_B))
        run('check', main_qi, ok=False, message='conflicting dependency revisions')
        print('PASS same root manifest cannot pin conflicting versions of the same repository')

        # No hidden path traversal, no floating branch versions, no custom JSON syntax.
        for value in (
            {'repo':'../escape','rev':SHA_A},
            {'repo':'github.com/example/repo','rev':'main'},
            {'repo':'github.com/example/repo','rev':SHA_A,'scripts':['oops']},
        ):
            put(app/'dopant.json', json.dumps({'deps': {'alpha': value}}))
            run('check',main_qi,ok=False,message='invalid ')
        put(app/'dopant.json','{ "deps": {}, }')
        run('check',main_qi,ok=False,message='invalid ')
        print('PASS strict JSON and unsafe repo/rev declarations rejected')

        # --pkg-cache allows a shared cache outside the project without modifying its manifest.
        manifest(app,remote=('github.com/example/remote',SHA_A))
        put(main_qi,'import "remote"\nfun main(): void { println(str(remote.number())) }\n')
        alternate=tmp/'shared-cache'
        put(alternate/'github.com'/'example'/('remote@'+SHA_A)/'source.dp',
            'pub fun number(): i64 { ret 19 }\n')
        run('check','--pkg-cache',alternate,main_qi)
        print('PASS --pkg-cache alternate root; source and manifest unchanged')
        # Standard layout: dopant.json lives at project root, entrypoint in src/.
        project=tmp/'nested-root'
        manifest(project, remote=('github.com/example/remote',SHA_A))
        entry=put(project/'src'/'main.dp', 'import "remote"\nfun main(): void { println(str(remote.number())) }\n')
        run('check','--pkg-cache',alternate,entry)
        print('PASS nearest enclosing dopant.json found for src/main.dp')

    print('PASS dopant.json offline namespace integration')


if __name__ == '__main__':
    main()
