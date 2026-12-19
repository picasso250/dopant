#!/usr/bin/env python3
"""Self-test for the judge using known-correct fixtures, NOT live AI agents."""
from pathlib import Path
import tempfile
from bench import ROOT, HERE, prepare, grade, get_tasks


def main() -> None:
    with tempfile.TemporaryDirectory(dir=ROOT / 'build', prefix='qi-agent-bench-',
                                     ignore_cleanup_errors=True) as td:
        for task in get_tasks():
            folder = Path(td) / task
            prepare(task, folder)
            assert 'vectors' not in (folder / 'TASK.md').read_text('utf8')
            assert not (folder / 'main.dp').exists()
            (folder / 'main.dp').write_bytes((HERE / 'references' / (task + '.dp')).read_bytes())
            result = grade(folder, execute=True, persist=False)
            assert result['correct'] and result['passed'] == result['total_vectors'] >= 3, (task, result)
            print(f'PASS cold-agent judge: reference {task}, {result["passed"]} input/output vectors')
        folder = Path(td) / 'rle_ascii'
        (folder / 'main.dp').write_text('fun main(): void { println("always wrong") }\n', 'utf8')
        bad = grade(folder, execute=True, persist=False)
        assert bad['compile_ok'] and not bad['correct'] and bad['passed'] == 0
        print('PASS cold-agent judge: deliberately wrong program rejected')


if __name__ == '__main__':
    main()
