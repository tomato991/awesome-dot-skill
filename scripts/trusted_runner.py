#!/usr/bin/env python3
"""验证器自有测试 runner（代理分支改不到）。支持 pytest 风格 test_ 函数与 tmp_path。"""
import importlib.util
import inspect
import json
import pathlib
import sys
import tempfile
import traceback


def run_file(path: str) -> dict:
    out = {"file": path, "tests": {}, "errors": []}
    spec = importlib.util.spec_from_file_location("tmod", path)
    mod = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(mod)
    except Exception as exc:  # noqa: BLE001
        out["errors"].append(f"{type(exc).__name__}: {exc}")
        return out
    names = sorted(n for n in dir(mod) if n.startswith("test_") and callable(getattr(mod, n)))
    for name in names:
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


def main() -> int:
    paths = sys.argv[1:]
    result = {"files": [], "passed": [], "failed": [], "errors": []}
    for p in paths:
        r = run_file(p)
        result["files"].append(r)
        result["errors"].extend(r["errors"])
        for name, state in r["tests"].items():
            (result["passed"] if state == "PASS" else result["failed"]).append({"test": name, "state": state})
    print(json.dumps(result, ensure_ascii=False))
    return 0 if not result["failed"] and not result["errors"] and result["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
