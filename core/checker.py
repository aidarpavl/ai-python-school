"""Автопроверка кода ученика: запуск тестов в отдельном процессе с ограничениями."""
import ast
import json
import os
import subprocess
import sys
import tempfile

FORBIDDEN_MODULES = {"os", "sys", "subprocess", "shutil", "socket", "requests", "urllib",
                     "http", "ctypes", "multiprocessing", "threading", "importlib", "pathlib",
                     "builtins", "signal", "pickle", "marshal"}
FORBIDDEN_CALLS = {"eval", "exec", "compile", "open", "__import__", "globals", "locals",
                   "getattr", "setattr", "delattr", "vars", "breakpoint", "input"}

HARNESS = r'''
import json, sys
try:
    import resource
    resource.setrlimit(resource.RLIMIT_AS, (512 * 1024 * 1024, 512 * 1024 * 1024))
    resource.setrlimit(resource.RLIMIT_CPU, (4, 4))
except Exception:
    pass
spec = json.loads(sys.stdin.read())
out = {"passed": 0, "total": len(spec["tests"]), "failures": [], "error": None}
ns = {"__name__": "student"}
try:
    exec(compile(spec["code"], "solution.py", "exec"), ns)
    fn = ns.get(spec["func_name"])
    if not callable(fn):
        raise NameError("Функция '%s' не найдена" % spec["func_name"])
    for i, t in enumerate(spec["tests"]):
        try:
            got = fn(*t["args"])
            if isinstance(got, tuple):
                got = list(got)
            exp = t["expected"]
            ok = got == exp or (isinstance(got, float) and isinstance(exp, (int, float))
                                and abs(got - exp) < 1e-6)
            if ok:
                out["passed"] += 1
            else:
                out["failures"].append({"test": i + 1, "args": t["args"], "expected": exp,
                                        "got": repr(got)[:200]})
        except Exception as e:
            out["failures"].append({"test": i + 1, "args": t["args"], "expected": t["expected"],
                                    "got": "%s: %s" % (type(e).__name__, str(e)[:150])})
except Exception as e:
    out["error"] = "%s: %s" % (type(e).__name__, str(e)[:300])
sys.stdout.write("@@RESULT@@" + json.dumps(out, ensure_ascii=False, default=repr))
'''


def static_check(code: str):
    """Возвращает текст ошибки или None. Блокирует опасные импорты и вызовы."""
    try:
        tree = ast.parse(code)
    except SyntaxError as e:
        return f"SyntaxError: строка {e.lineno}: {e.msg}"
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)):
            names = [a.name for a in node.names] if isinstance(node, ast.Import) else [node.module or ""]
            for n in names:
                if n.split(".")[0] in FORBIDDEN_MODULES:
                    return f"Запрещённый импорт: {n}"
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id in FORBIDDEN_CALLS:
            return f"Запрещённый вызов: {node.func.id}()"
        if isinstance(node, ast.Attribute) and node.attr.startswith("__") and node.attr not in ("__init__", "__name__", "__str__", "__repr__"):
            return f"Запрещённый атрибут: {node.attr}"
    return None


def run_tests(code: str, func_name: str, tests: list, timeout: int = 6) -> dict:
    """Результат: passed, total, failures, error, score (0..1), error_type."""
    total = len(tests)
    err = static_check(code)
    if err:
        return {"passed": 0, "total": total, "failures": [], "error": err, "score": 0.0,
                "error_type": err.split(":")[0]}
    payload = json.dumps({"code": code, "func_name": func_name, "tests": tests}, ensure_ascii=False)
    with tempfile.TemporaryDirectory() as tmp:
        try:
            proc = subprocess.run([sys.executable, "-I", "-c", HARNESS], input=payload,
                                  capture_output=True, text=True, timeout=timeout, cwd=tmp,
                                  env={"PYTHONIOENCODING": "utf-8", "PATH": os.environ.get("PATH", "")})
        except subprocess.TimeoutExpired:
            return {"passed": 0, "total": total, "failures": [], "score": 0.0,
                    "error": "Превышено время выполнения (бесконечный цикл?)", "error_type": "Timeout"}
    raw = proc.stdout
    if "@@RESULT@@" not in raw:
        msg = (proc.stderr or "Программа завершилась аварийно").strip().splitlines()[-1:]
        return {"passed": 0, "total": total, "failures": [], "score": 0.0,
                "error": " ".join(msg)[:300], "error_type": "Crash"}
    res = json.loads(raw.split("@@RESULT@@", 1)[1])
    res["score"] = res["passed"] / total if total else 0.0
    if res.get("error"):
        res["error_type"] = res["error"].split(":")[0]
    elif res["failures"]:
        kinds = {f["got"].split(":")[0] for f in res["failures"] if ":" in str(f["got"]) and "Error" in str(f["got"])}
        res["error_type"] = ", ".join(sorted(kinds)) if kinds else "WrongAnswer"
    else:
        res["error_type"] = None
    return res


def validate_task(task: dict) -> dict:
    """Оставляет только тесты, которые проходит эталонное решение ИИ."""
    sol, fn, tests = task.get("solution", ""), task.get("func_name", ""), task.get("tests", [])
    if not sol or not tests:
        task["tests"] = []
        return task
    r = run_tests(sol, fn, tests)
    if r.get("error"):
        task["tests"] = []
        return task
    bad = {f["test"] for f in r.get("failures", [])}
    task["tests"] = [t for i, t in enumerate(tests, 1) if i not in bad]
    return task
