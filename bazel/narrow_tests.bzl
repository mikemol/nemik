"""The files of src/nemik that each narrow test's target is given (nemik:W2208).

A test's import closure, read from the source. tools/narrow_tests.py --write regenerates this,
and tests/test_narrow_tests.py fails when it is stale.
"""

NARROW_TESTS = {
    "tests/test_clock.py": [
        "src/nemik/__init__.py",
        "src/nemik/clock.py",
    ],
    "tests/test_cones.py": [
        "src/nemik/__init__.py",
        "src/nemik/_typing.py",
        "src/nemik/cones.py",
    ],
}
