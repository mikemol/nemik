# Narrow tests: a target that takes the modules its test imports (nemik:W2208)

A test's target takes `//:.venv`, which holds all of `src/nemik`, so a change of any module runs
every test again. A NARROW target takes the files that its test's imports reach, and
`//:.venv_deps`, the same dependencies without nemik. A change elsewhere leaves it cached.

## Which tests, and what each is given

`tools/narrow_tests.py` reads both from the source. A test may be narrow when its imports are all it
takes. The tool's `reasons` says what speaks against it: a clause of its own in `BUILD.bazel`, a
helper of `tests/` or `tools/`, `__file__`, `sys.executable`, `subprocess`, `importlib`, an import by
a computed name, a module named in a string that it does not import, or a name by which the targets'
env gives a program. The same is asked of each module that its imports reach.

`bazel/narrow_tests.bzl` is written from that, and `tests/test_narrow_tests.py` fails when it is
stale. nemik is not in `//:.venv_deps`: a module left out of a list cannot be imported, so a list
that is too short fails the test and never reads another copy.

## What is tested is what is installed (nemik:W103)

W103 has every test run on the installed package, so that the form that ships is the form that is
tested. A narrow test imports nemik from the source files. That is a test of the installed form
because the two are the same bytes: nemik is plain python, and nothing changes it on the way into
the venv. This is held by `tests/test_installed_is_source.py`, in the full venv: the same files, none
more, and each equal byte for byte. The tests that are not narrow still run on the installed copy.

## The count

`wide-tests.json` lists the tests that may be narrow and are not yet. It is a ratchet, born at 157 on
2026-12-31: the tool found 159, and the first two, `test_clock` and `test_cones`, are narrow. To
narrow more, take lines out of it and run `tools/narrow_tests.py --write`. A new test that may be
narrow is narrow from the start.

A listed test that is changed so that the rules refuse it stays listed, and counts: `--write` puts
the rule beside its name, and the file's sha256 at that time. It is as wide as before, so its leaving
would be a fall that nothing earned. The gate compares the list with the one before the change
(`--since`) and refuses one that lost a test which is there and not narrow. A renamed test is the same
test, by git's own rename detection, and keeps its line under the new name (`--write --since SHA`
moves it). Only a deleted one leaves without being narrowed. A test rewritten by more than half as it
is renamed is a new one to git, and that is not caught.

An earlier count of 506, by imports alone, was too high: most of the others reach a module that reads
a file of the package or starts a program. 64 more have no other reason against them than a
module that uses `__file__`.
