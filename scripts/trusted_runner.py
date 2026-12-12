#!/usr/bin/env python3
"""Trusted test runner.

Runs the candidate's tests with *this* runner, so branch code cannot replace the
verdict, and emits a machine-readable result: per-test PASS/FAIL plus load errors.

Supported styles:
  * unittest TestCase classes (preferred; exact discovery)
  * pytest-style module functions ``def test_*(tmp_path=None)``

Usage:  python3 trusted_runner.py <file-or-dir> [...]
        python3 trusted_runner.py --list <file-or-dir> [...]   # names only
Exit 0 only when at least one test ran and none failed.
"""
from __future__ import annotations

import importlib.util
import inspect
import json
import os
import pathlib
import sys
import tempfile
import unittest


def _load_module(path: str):
    spec = importlib.util.spec_from_file_location(f"awkw_{pathlib.Path(path).stem}", path)
    if spec is None or spec.loader is None:
        raise ImportError(f"cannot load module from {path}")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def run_file(path: str) -> dict:
    out = {"file": path, "tests": {}, "errors": []}
    try:
        mod = _load_module(path)
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"{type(exc).__name__}: {exc}")
        return out

    cases = [obj for _n, obj in vars(mod).items()
             if inspect.isclass(obj) and issubclass(obj, unittest.TestCase) and obj is not unittest.TestCase]
    for cls in cases:
        for name in unittest.TestLoader().getTestCaseNames(cls):
            test = cls(name)
            label = f"{cls.__name__}.{name}"
            try:
                test.setUp()
                getattr(test, name)()
            except Exception as exc:  # noqa: BLE001
                out["tests"][label] = f"FAIL {type(exc).__name__}: {str(exc)[:120]}"
            else:
                out["tests"][label] = "PASS"
            finally:
                try:
                    test.tearDown()
                except Exception:  # noqa: BLE001
                    pass

    for name in sorted(n for n in vars(mod) if n.startswith("test_") and callable(getattr(mod, n))):
        fn = getattr(mod, name)
        kwargs = {}
        if "tmp_path" in inspect.signature(fn).parameters:
            kwargs["tmp_path"] = pathlib.Path(tempfile.mkdtemp())
        try:
            fn(**kwargs)
            out["tests"][name] = "PASS"
        except Exception as exc:  # noqa: BLE001
            out["tests"][name] = f"FAIL {type(exc).__name__}: {str(exc)[:120]}"
    return out


def collect(targets):
    files = []
    for target in targets:
        if os.path.isdir(target):
            for root, _dirs, names in os.walk(target):
                files.extend(os.path.join(root, n) for n in sorted(names) if n.startswith("test_") and n.endswith(".py"))
        elif target.endswith(".py"):
            files.append(target)
    return sorted(set(files))


def test_names_in_file(path: str) -> list:
    names = []
    try:
        mod = _load_module(path)
    except Exception:  # noqa: BLE001
        return names
    for name, obj in vars(mod).items():
        if inspect.isclass(obj) and issubclass(obj, unittest.TestCase) and obj is not unittest.TestCase:
            names.extend(f"{obj.__name__}.{n}" for n in unittest.TestLoader().getTestCaseNames(obj))
        elif name.startswith("test_") and callable(obj):
            names.append(name)
    return names


def main() -> int:
    targets = sys.argv[1:] or ["tests"]
    if targets and targets[0] == "--list":
        names = []
        for f in collect(targets[1:] or ["tests"]):
            names.extend(test_names_in_file(f))
        print(json.dumps({"tests": sorted(set(names))}, ensure_ascii=False))
        return 0

    result = {"files": [], "passed": [], "failed": [], "errors": []}
    for f in collect(targets):
        r = run_file(f)
        result["files"].append(r)
        result["errors"].extend(r["errors"])
        for name, state in r["tests"].items():
            (result["passed"] if state == "PASS" else result["failed"]).append({"test": name, "state": state})
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["passed"] and not result["failed"] and not result["errors"] else 1


if __name__ == "__main__":
    sys.exit(main())
