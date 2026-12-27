"""Measure executed line numbers of runtime modules with CPython 3.12 monitoring.

Run this file from the app root to assess that root's tests against that root's
backend, including when the script itself lives outside the baseline directory.
"""
import dis
import json
from pathlib import Path
import sys
from types import CodeType
import unittest


def lines(code):
    numbers = {n for _, n in dis.findlinestarts(code) if n and n > 0}
    for member in code.co_consts:
        if isinstance(member, CodeType):
            numbers.update(lines(member))
    return numbers


def measure():
    root = Path.cwd()
    sys.path.insert(0, str(root))
    files = sorted((root / 'backend').glob('*.py'))
    expected = {str(p): lines(compile(p.read_text(), str(p), 'exec')) for p in files}
    counts = {path: set() for path in expected}

    def mark(code, line):
        path = code.co_filename
        if path in counts:
            counts[path].add(line)
        return sys.monitoring.DISABLE

    tool = sys.monitoring.COVERAGE_ID
    sys.monitoring.use_tool_id(tool, "ParkIO line checks")
    sys.monitoring.register_callback(tool, sys.monitoring.events.LINE, mark)
    sys.monitoring.set_events(tool, sys.monitoring.events.LINE)
    try:
        tests = unittest.defaultTestLoader.discover("backend/tests")
        result = unittest.TextTestRunner().run(tests)
    finally:
        sys.monitoring.set_events(tool, 0)
        sys.monitoring.free_tool_id(tool)
    if not result.wasSuccessful():
        sys.exit(1)
    totals = {Path(k).name: dict(observed=len(counts[k] & v), line_starts=len(v))
              for k, v in expected.items()}
    print(json.dumps(dict(python=sys.version.split()[0], tests=result.testsRun,
                          observed=sum(m['observed'] for m in totals.values()),
                          line_starts=sum(m['line_starts'] for m in totals.values()),
                          modules=totals), indent=2))


if __name__ == '__main__':
    measure()
