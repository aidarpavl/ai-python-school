import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from core.storage import SQLiteStore
from core.checker import run_tests, validate_task
from core.curriculum import OFFLINE_BANK
from core import auth, tutor
from core.ai import AIClient

def test_bank_solutions_pass():
    for stage, tasks in OFFLINE_BANK.items():
        for t in tasks:
            r = run_tests(t["solution"], t["func_name"], t["tests"])
            assert r["passed"] == r["total"], (stage, t["title"], r)

def test_checker_errors():
    assert run_tests("def f(:", "f", [{"args": [], "expected": 1}])["error_type"] == "SyntaxError"
    assert "Запрещённый" in run_tests("import os\ndef f(): return 1", "f", [{"args": [], "expected": 1}])["error"]
    assert run_tests("def f():\n    while True: pass", "f", [{"args": [], "expected": 1}])["error_type"] in ("Timeout", "Crash")
    r = run_tests("def f(x): return x+1", "f", [{"args": [1], "expected": 2}, {"args": [2], "expected": 5}])
    assert r["passed"] == 1 and r["error_type"] == "WrongAnswer"

def test_validate():
    t = validate_task({"solution": "def f(x): return x*2", "func_name": "f",
        "tests": [{"args": [2], "expected": 4}, {"args": [3], "expected": 7}]})
    assert len(t["tests"]) == 1

def test_flow(tmp_path):
    store = SQLiteStore(str(tmp_path / "t.db"))
    ai = AIClient()
    teacher, err = auth.register(store, "teacher1", "secret1", "Учитель", "teacher", teacher_code="X", required_teacher_code="X")
    assert teacher and not err
    cls = store.insert("classes", {"name": "8А", "teacher_id": teacher["id"], "join_code": "ABC123"})
    st, err = auth.register(store, "aigerim", "secret1", "Айгерим", "student", class_code="abc123")
    assert st and st["class_id"] == cls["id"], err
    assert auth.login(store, "AIGERIM", "secret1")
    assert not auth.login(store, "aigerim", "wrong")
    # решаем 3 задачи этапа 1 → переход на этап 2
    for i in range(3):
        st = store.get("users", st["id"])
        task = tutor.generate_task(store, ai, st)
        assert task["stage"] == 1
        sol = next(t["solution"] for t in OFFLINE_BANK[1] if t["title"] == task["title"])
        sub, check, badges, xp, up, st = tutor.submit(store, ai, st, task, sol)
        assert sub["score"] == 100
    assert st["current_stage"] == 2
    codes = {a["code"] for a in store.find("achievements", student_id=st["id"])}
    assert {"first_solve", "first_try", "stage_1"} <= codes
    # неверное решение
    task = tutor.generate_task(store, ai, st)
    sub, check, *_ = tutor.submit(store, ai, st, task, task["starter_code"])
    assert sub["score"] < 100 and sub["feedback"]
    # аналитика
    m = tutor.class_matrix(store, cls["id"])
    assert m.iloc[0]["Э1"] == 100
    assert tutor.stage_stats(store, cls["id"], 1)["ready"] == ["Айгерим"]
    assert "Айгерим" in tutor.student_report(store, ai, st)
    assert "8А" in tutor.class_report(store, ai, cls)
    assert tutor.stage_report(store, ai, cls, 1)
    assert not tutor.stage_progress_df(store, cls["id"]).empty
    assert not tutor.skill_table(store, st["id"]).empty
    assert tutor.get_hint(ai, task, "", 1)
    data = store.dump()
    s2 = SQLiteStore(str(tmp_path / "t2.db")); s2.load(data)
    assert len(s2.all("submissions")) == 4


class FakeAI:
    enabled = True
    def chat(self, prompt, max_tokens=0, json_mode=False):
        return "### Анализ\nВсё хорошо."
    def chat_json(self, prompt, max_tokens=0):
        if "[ДИАГНОСТИКА]" in prompt:
            return {"start_stage": 3, "weak_skills": ["while"], "comment": "Начнём с циклов"}
        if "[ЗАДАНИЕ]" in prompt:
            assert "язык ответа — Қазақша" in prompt
            return {"title": "Удвоение", "skill": "арифметика", "difficulty": 2,
                    "description": "Верни x*2", "func_name": "double",
                    "starter_code": "def double(x):\n    pass",
                    "tests": [{"args": [1], "expected": 2}, {"args": [5], "expected": 10},
                              {"args": [0], "expected": 0}, {"args": [3], "expected": 7}],
                    "hints": ["a", "b", "c"], "solution": "def double(x):\n    return x * 2"}
        return {"quality_score": 50, "feedback": "Хорошо", "mistakes": ["стиль: имена"],
                "strengths": ["верно"], "next_focus": "циклы"}


def test_ai_path(tmp_path):
    store = SQLiteStore(str(tmp_path / "a.db"))
    t, _ = auth.register(store, "teach", "secret1", "T", "teacher")
    store.insert("classes", {"name": "9Б", "teacher_id": t["id"], "join_code": "ZZZ999", "language": "Қазақша", "age": "9 класс"})
    st, _ = auth.register(store, "bek", "secret1", "Бек", "student", class_code="ZZZ999")
    task = tutor.generate_task(store, FakeAI(), st)
    assert task["source"] == "ai" and len(task["tests"]) == 3  # неверный тест отброшен
    sub, *_ = tutor.submit(store, FakeAI(), st, task, "def double(x):\n    return x + x")
    assert sub["score"] == 90 and sub["feedback"] == "Хорошо"
    assert "Анализ" in tutor.student_report(store, FakeAI(), st)


def test_admin(tmp_path):
    store = SQLiteStore(str(tmp_path / "adm.db"))
    a = auth.ensure_admin(store)
    assert a["role"] == "admin"
    assert auth.login(store, "admin", auth.DEFAULT_ADMIN_PASSWORD)
    auth.ensure_admin(store)  # повторный запуск не создаёт дубль
    assert len(store.find("users", role="admin")) == 1
    auth.ensure_admin(store, "admin", "FromSecrets123")  # пароль из secrets главный
    assert auth.login(store, "admin", "FromSecrets123")
    assert not auth.login(store, "admin", auth.DEFAULT_ADMIN_PASSWORD)
    assert auth.change_password(store, a["id"], "123") is not None


def test_diagnostic_and_review(tmp_path):
    store = SQLiteStore(str(tmp_path / "d.db"))
    t, _ = auth.register(store, "teach", "secret1", "T", "teacher")
    store.insert("classes", {"name": "7В", "teacher_id": t["id"], "join_code": "DDD111"})
    st, _ = auth.register(store, "dana", "secret1", "Дана", "student", class_code="DDD111")
    assert st["diagnosed"] is False
    sols = {d["stage"]: d["solution"] for d in tutor.diagnostic_tasks()}
    res = tutor.run_diagnostic(store, AIClient(), st, {1: sols[1], 2: sols[2], 3: "def sum_to(n):\n    return 0"})
    st = store.get("users", st["id"])
    assert res["start_stage"] == 3 and st["current_stage"] == 3 and st["diagnosed"]
    assert "for и range" in res["weak_skills"] or res["weak_skills"]
    # с ИИ стартовый этап берётся из ответа ИИ
    st2, _ = auth.register(store, "erlan", "secret1", "Ерлан", "student", class_code="DDD111")
    assert tutor.run_diagnostic(store, FakeAI(), st2, {})["start_stage"] == 3
    # 3 плохие попытки подряд -> обязательный повтор слабого навыка
    st = store.get("users", st["id"])
    for _ in range(3):
        task = tutor.generate_task(store, AIClient(), st)
        tutor.submit(store, AIClient(), st, task, task["starter_code"])
        st = store.get("users", st["id"])
    import pandas as pd
    df = tutor.submissions_df(store, student_id=st["id"])
    stage, skill, is_review = tutor.pick_target(st, df)
    assert is_review and stage <= st["current_stage"]
