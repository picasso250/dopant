#!/usr/bin/env python3
"""A verifier that never rejects bad output is not a verifier."""
from __future__ import annotations
import copy
import json
from pathlib import Path
from measure import MANIFEST, ValidationError, validate


def main() -> None:
    altered = copy.deepcopy(json.loads(MANIFEST.read_text('utf8')))
    altered['cases'][0]['vectors'][0]['stdout'] = '999999\n'
    try:
        validate(altered, ('dopant',), None)
    except ValidationError as e:
        assert 'incorrect behavior' in str(e), str(e)
        print('PASS verifier self-test: deliberate wrong oracle was rejected')
    else:
        raise AssertionError('verifier falsely accepted a deliberately wrong stdout oracle')


if __name__ == '__main__':
    main()
