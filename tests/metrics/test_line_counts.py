"""Guard the meaning of 'lines of code' across commits."""
from stage2 import classify, count_lines, count_tree


class CharacterTokenizer:
    def encode(self, data: str) -> str:
        return data


def main() -> None:
    assert classify('stage0/qi.py') == 'stage0_python'
    assert classify('src/dopant.dp') == 'stage2_qi'
    assert classify('src/qi.qi') == 'stage2_qi'
    assert classify('stage1/runtime/gc.asm') == 'frozen_stage1'
    assert classify('tests/metrics/example.py') is None
    assert count_lines('fun main(): void {\n    # comment\n    ret\n\n}\n', 'src/dopant.dp') == {
        'physical': 5, 'nonblank': 4, 'code': 3, 'comment': 1, 'blank': 1}
    assert count_lines('; comment\nmov rax, 1\n', 'runtime/start.asm')['code'] == 1
    assert count_lines('# AI Spec\nbody\n', 'docs/AI_SPEC.md')['code'] == 2
    sample = {
        'src/qi.qi': b'fun x(): void {\n    ret\n}\n',
        'docs/AI_SPEC.md': b'# Spec\n',
        'stage0/qi.py': b'# Python\nprint(1)\n',
    }
    measured = count_tree(sample, CharacterTokenizer())
    assert measured['lines']['stage2_qi']['code'] == 3
    assert measured['lines']['stage0_python']['code'] == 1
    assert measured['lines']['ai_spec']['physical'] == 1
    assert measured['tokens']['stage2_qi'] == len(sample['src/qi.qi'])
    print('PASS line counts: code/comment/blank, compiler stages, Git-compatible source accounting')


if __name__ == '__main__':
    main()
