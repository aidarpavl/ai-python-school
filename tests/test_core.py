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


def test_lessons_github(tmp_path, monkeypatch):
    from core import lessons
    repo = {}  # подставной GitHub: path -> text
    monkeypatch.setattr(lessons, "github_save_file",
                        lambda cfg, path, text, msg: repo.__setitem__(path, text) or f"https://github.com/x/{path}")
    monkeypatch.setattr(lessons, "github_list_dir", lambda cfg, folder: [
        {"name": p.split("/")[-1], "path": p, "html_url": "u"} for p in repo if p.startswith(folder + "/")])
    monkeypatch.setattr(lessons, "github_read_file", lambda cfg, path: repo[path])
    cfg = {"token": "t", "repo": "x/y"}
    store = SQLiteStore(str(tmp_path / "l.db"))
    t, _ = auth.register(store, "teach", "secret1", "Учитель Асель", "teacher")
    assert lessons.slug("8 «А» класс, Словари") == "8-a-klass-slovari"
    text, src = lessons.compose(AIClient(), "5. Списки и словари", "8 класс", "Русский")
    assert src == "template" and "Частота слов" in text
    doc = lessons.save(store, cfg, t, "5. Списки и словари", "8 класс", "Русский", text, src)
    assert doc["github_url"] and doc["github_path"].startswith("lessons/") and doc["github_path"].endswith(".md")
    assert "Учитель Асель" in repo[doc["github_path"]]
    # файл, который есть только в GitHub (база стёрлась после перезапуска)
    repo["lessons/2026-11-30_0900_7-klass_tsikly.md"] = "# План урока: Циклы\n\nтекст"
    items, err = lessons.list_all(store, cfg, t)
    assert err is None and len(items) == 2 and items[0]["id"] == doc["id"]  # новейший первым
    gh_item = items[1]
    assert gh_item["origin"] == "github" and gh_item["created_local"] == "2026-11-30 09:00:00"
    assert lessons.read(cfg, gh_item).startswith("# План урока: Циклы")
    # без GitHub — только база
    doc2 = lessons.save(store, None, t, "Тема", "9 класс", "English", "plan", "ai")
    assert doc2["github_url"] is None and len(lessons.list_all(store, None, t)[0]) == 2


def test_lessons_same_minute(tmp_path):
    from core import lessons
    store = SQLiteStore(str(tmp_path / "m.db"))
    t, _ = auth.register(store, "teach", "secret1", "T", "teacher")
    a = lessons.save(store, None, t, "Циклы", "8", "Русский", "1", "ai")
    b = lessons.save(store, None, t, "Циклы", "8", "Русский", "2", "ai")
    assert a["github_path"] != b["github_path"] or a["sort_key"] != b["sort_key"]
    assert lessons.list_all(store, None, t)[0][0]["id"] == b["id"]


def test_trainers_find(tmp_path):
    from core import trainers
    (tmp_path / "trainers").mkdir()
    (tmp_path / "sistemy_schisleniya.html").write_text("<h1>Санау</h1>", encoding="utf-8")
    (tmp_path / "trainers" / "pygame_PRACTIKUM.html").write_text("<p>pg</p>", encoding="utf-8")
    (tmp_path / ".git").mkdir()
    (tmp_path / ".git" / "eki_olshem_massiv_practikum.html").write_text("x")
    assert trainers.load("sistemy_schisleniya.html", tmp_path) == ("<h1>Санау</h1>", "sistemy_schisleniya.html")
    assert trainers.load("PyGame_practikum.html", tmp_path)[1] == "trainers/pygame_PRACTIKUM.html"
    assert trainers.load("eki_olshem_massiv_practikum.html", tmp_path) == (None, None)
    assert len(trainers.TRAINERS) == 5


def test_trainer_results(tmp_path):
    from core import trainers
    store = SQLiteStore(str(tmp_path / "tr.db"))
    t, _ = auth.register(store, "teach", "secret1", "T", "teacher")
    cls = store.insert("classes", {"name": "8А", "teacher_id": t["id"], "join_code": "TRN111"})
    st, _ = auth.register(store, "aruzhan", "secret1", "Аружан", "student", class_code="TRN111")
    other, _ = auth.register(store, "nurlan", "secret1", "Нұрлан", "student", class_code="TRN111")
    tr = trainers.TRAINERS[0]
    # одна попытка: промежуточный и финальный результат -> одна запись
    tutor.save_trainer_result(store, st, tr, {"attempt": "a1", "correct": 3, "total": 10, "seconds": 30})
    tutor.save_trainer_result(store, st, tr, {"attempt": "a1", "correct": 8, "total": 10, "seconds": 120})
    tutor.save_trainer_result(store, st, tr, {"attempt": "a2", "correct": 10, "total": 10})
    tutor.save_trainer_result(store, other, trainers.TRAINERS[1], {"attempt": "b1", "correct": 1, "total": 4}, source="manual")
    mine = tutor.trainer_results_df(store, student_id=st["id"])
    assert len(mine) == 2 and set(mine["student_id"]) == {st["id"]}
    summ = tutor.trainer_summary(mine)
    assert summ.iloc[0]["Попыток"] == 2 and summ.iloc[0]["Лучший, %"] == 100
    assert len(tutor.trainer_results_df(store, class_id=cls["id"])) == 3
    assert tutor.student_stats(store, st)["trainers"]["Санау жүйесі"]["best"] == 100
    import pytest
    with pytest.raises(ValueError):
        tutor.save_trainer_result(store, st, tr, {"attempt": "x", "correct": 5, "total": 3})


def test_bridge_inject():
    import importlib.util, sys, types
    if importlib.util.find_spec("streamlit") is None:  # без установленного streamlit — заглушка
        v1 = types.SimpleNamespace(declare_component=lambda *a, **k: None)
        sys.modules.setdefault("streamlit", types.ModuleType("streamlit"))
        sys.modules.setdefault("streamlit.components", types.SimpleNamespace(v1=v1))
        sys.modules.setdefault("streamlit.components.v1", v1)
    from core.trainer_component import inject, BRIDGE
    out = inject("<html><head><title>x</title><script>var a=1</script></head><body>b</body></html>")
    assert out.index("PyMentor") < out.index("var a=1")
    assert inject("<p>plain</p>").startswith(BRIDGE)
    assert "<head>" in inject("<html><body>z</body></html>")


def test_journal(tmp_path):
    from datetime import date
    from core import journal, trainers
    store = SQLiteStore(str(tmp_path / "j.db"))
    t, _ = auth.register(store, "teach", "secret1", "Мұғалім", "teacher")
    cls = store.insert("classes", {"name": "8А", "teacher_id": t["id"], "join_code": "JRN111"})
    st, _ = auth.register(store, "aliya", "secret1", "Әлия", "student", class_code="JRN111")
    st2, _ = auth.register(store, "timur", "secret1", "Тимур", "student", class_code="JRN111")
    ai = AIClient()
    # ученик решает задачу -> автооценка 5 + события «задача», «достижение»
    task = tutor.generate_task(store, ai, st)
    sol = next(b["solution"] for b in OFFLINE_BANK[1] if b["title"] == task["title"])
    tutor.submit(store, ai, st, task, sol)
    day = journal.today()
    cell = store.get("journal", f"j_{st['id']}_{day}")
    assert cell["grade"] == "5" and cell["source"] == "auto" and cell["class_id"] == cls["id"]
    kinds = {e["kind"] for e in store.find("journal_events", student_id=st["id"])}
    assert {"task", "achievement"} <= kinds
    # слабый тренажёр в тот же день -> средний балл падает: (100 + 40) / 2 = 70 -> 4
    tutor.save_trainer_result(store, st, trainers.TRAINERS[0], {"attempt": "z", "correct": 4, "total": 10})
    assert store.get("journal", f"j_{st['id']}_{day}")["grade"] == "4"
    # учитель исправляет -> приоритет учителя, автоматика не перезаписывает
    journal.set_cell(store, cls["id"], st, day, "5", "Мұғалім")
    tutor.save_trainer_result(store, st, trainers.TRAINERS[0], {"attempt": "z2", "correct": 0, "total": 10})
    assert store.get("journal", f"j_{st['id']}_{day}")["grade"] == "5"
    journal.set_cell(store, cls["id"], st2, day, "н", "Мұғалім")
    df, dates, topics, students, cells = journal.grid(store, cls["id"], date.fromisoformat(day), date.fromisoformat(day))
    assert dates == [day] and df.at[st["id"], day] == "5" and df.at[st2["id"], day] == "н"
    assert df.at[st2["id"], "Н"] == 1 and df.at[st["id"], "🏆"] >= 1
    # вернуть автооценку: (100 + 40 + 0) / 3 = 47 -> 2
    assert journal.reset_cell_to_auto(store, st, day)["grade"] == "2"
    # дни уроков и повторный пересчёт без дублей событий
    journal.add_lesson_day(store, cls["id"], "2026-12-01", "Санау жүйесі")
    n_events = len(store.all("journal_events"))
    journal.rebuild(store, cls["id"])
    assert len(store.all("journal_events")) == n_events  # живые события и пересчёт используют одни id
    journal.rebuild(store, cls["id"])
    assert len(store.all("journal_events")) == n_events
    g, ev = journal.student_journal(store, st["id"])
    assert g and ev


def test_firestore_store_full_flow():
    """Весь сценарий портала на Firestore (имитация): совместимость и экономия чтений."""
    from core import journal, trainers
    from core.storage import FirestoreStore, firebase_config
    from tests.fake_firestore import FakeDB
    db = FakeDB()
    store = FirestoreStore({"project_id": "demo"}, client=db)
    auth.ensure_admin(store)
    t, _ = auth.register(store, "teach", "secret1", "T", "teacher")
    cls = store.insert("classes", {"name": "8А", "teacher_id": t["id"], "join_code": "FBS111"})
    st, _ = auth.register(store, "dias", "secret1", "Диас", "student", class_code="FBS111")
    ai = AIClient()
    for _ in range(3):
        st = store.get("users", st["id"])
        task = tutor.generate_task(store, ai, st)
        sol = next(b["solution"] for b in OFFLINE_BANK[task["stage"]] if b["title"] == task["title"])
        *_, st = tutor.submit(store, ai, st, task, sol)
    tutor.save_trainer_result(store, st, trainers.TRAINERS[0], {"attempt": "q", "correct": 9, "total": 10})
    assert store.get("users", st["id"])["current_stage"] == 2
    assert store.get("journal", f"j_{st['id']}_{journal.today()}")["grade"] == "5"
    reads_before = db.reads
    for _ in range(20):  # 20 открытий тяжёлых страниц аналитики
        tutor.class_matrix(store, cls["id"]); tutor.stage_progress_df(store, cls["id"])
        tutor.student_stats(store, st); journal.grid(store, cls["id"], __import__("datetime").date(2026, 1, 1),
                                                     __import__("datetime").date(2030, 1, 1))
    assert db.reads == reads_before, "аналитика не должна читать Firestore повторно"
    # данные действительно лежат в Firestore: новый процесс читает их заново
    store2 = FirestoreStore({"project_id": "demo"}, client=db)
    assert auth.login(store2, "dias", "secret1")["current_stage"] == 2
    assert len(store2.find("journal_events", student_id=st["id"])) >= 3
    # перенос SQLite -> Firestore
    import tempfile, os
    sq = SQLiteStore(os.path.join(tempfile.mkdtemp(), "m.db"))
    sq.load(store2.dump())
    db2 = FakeDB(); fs = FirestoreStore({}, client=db2)
    assert fs.load(sq.dump()) == sum(len(v) for v in sq.dump().values())
    assert auth.login(fs, "dias", "secret1") and auth.login(fs, "admin", auth.DEFAULT_ADMIN_PASSWORD)
    # ключ: целый JSON и раздел [firebase] с \\n в виде текста
    cfg = firebase_config(lambda k, d=None: {"FIREBASE_JSON": '{"project_id": "p", "private_key": "A\\\\nB"}'}.get(k, d))
    assert cfg["project_id"] == "p" and cfg["private_key"] == "A\nB"
    cfg = firebase_config(lambda k, d=None: {"firebase": {"project_id": "p2", "private_key": "X\\nY"}}.get(k, d))
    assert cfg["private_key"] == "X\nY"
    assert firebase_config(lambda k, d=None: d) is None


def test_admin_create_class_and_move(tmp_path):
    from datetime import date
    from core import journal, trainers
    store = SQLiteStore(str(tmp_path / "c.db"))
    admin = auth.ensure_admin(store)
    t, _ = auth.register(store, "teach", "secret1", "T", "teacher")
    old, _ = auth.create_class(store, "8А", t["id"])
    new, err = auth.create_class(store, "9Б 2026-2027", admin["id"], "Қазақша", "9 класс")
    assert err is None and new["join_code"] != old["join_code"] and len(new["join_code"]) == 6
    assert auth.create_class(store, "  ", t["id"])[1]
    # новый ученик регистрируется прямо в новый класс
    s_new, err = auth.register(store, "bota", "secret1", "Бота", "student", class_code=new["join_code"].lower())
    assert s_new["class_id"] == new["id"]
    # старый ученик с историей переводится
    st, _ = auth.register(store, "arman", "secret1", "Арман", "student", class_code=old["join_code"])
    ai = AIClient()
    task = tutor.generate_task(store, ai, st)
    sol = next(b["solution"] for b in OFFLINE_BANK[1] if b["title"] == task["title"])
    tutor.submit(store, ai, st, task, sol)
    tutor.save_trainer_result(store, st, trainers.TRAINERS[0], {"attempt": "m", "correct": 5, "total": 5})
    st, moved = tutor.move_student(store, store.get("users", st["id"]), new["id"])
    assert st["class_id"] == new["id"] and moved >= 4
    for coll in ("tasks", "submissions", "trainer_results", "journal_events"):
        assert all(d["class_id"] == new["id"] for d in store.find(coll, student_id=st["id"])), coll
    d = date.fromisoformat(journal.today())
    df, *_ = journal.grid(store, new["id"], d, d)
    assert set(df["Оқушы / Ученик"]) == {"Бота", "Арман"} and df.at[st["id"], journal.today()] == "5"
    assert len(tutor.class_matrix(store, new["id"])) == 2 and tutor.class_matrix(store, old["id"]).empty
    assert tutor.move_student(store, st, new["id"])[1] == 0  # повторный перевод — ничего не делает


def test_skip_task(tmp_path):
    store = SQLiteStore(str(tmp_path / "s.db"))
    t, _ = auth.register(store, "teach", "secret1", "T", "teacher")
    cls, _ = auth.create_class(store, "7А", t["id"])
    st, _ = auth.register(store, "zhan", "secret1", "Жан", "student", class_code=cls["join_code"])
    ai = AIClient()
    task = tutor.generate_task(store, ai, st)
    tutor.submit(store, ai, st, task, task["starter_code"])        # неудачная попытка
    subs_before = len(store.find("submissions", student_id=st["id"]))
    task = store.get("tasks", task["id"])
    new_task, st = tutor.skip_task(store, ai, st, task)
    assert store.get("tasks", task["id"])["status"] == "skipped"
    assert new_task["status"] == "assigned" and new_task["id"] != task["id"] and new_task["title"] != task["title"]
    assert len(store.find("submissions", student_id=st["id"])) == subs_before   # баллы не снимаются
    ev = store.get("journal_events", f"evk_{task['id']}")
    assert ev["kind"] == "skip" and task["title"] in ev["text"]
    assert st["review_queue"][0]["skill"] == task["skill"]
    assert tutor.student_stats(store, st)["skipped_tasks"]
    # навык пропущенного задания возвращается на повторение через задание
    nxt = tutor.generate_task(store, ai, store.get("users", st["id"]))
    assert nxt["skill"] == task["skill"] and nxt["is_review"] and nxt["stage"] == task["stage"]
    assert store.get("users", st["id"])["review_queue"] == []


def test_pygame_lab():
    import pathlib
    from core import pygame_lab as P
    base = pathlib.Path(__file__).resolve().parent.parent / "pygame_games"
    for g in P.GAMES:                                   # 4 сурет: бейімдеу + барлық талап
        src = (base / g["file"]).read_text(encoding="utf-8")
        t = P.transform(src)
        assert t["error"] is None and t["has_tick"] and len(t["code"].split("\n")) == len(src.split("\n"))
        assert all(v for k, v in P.static_check(src).items() if k != "error"), g["file"]
    s = P.static_check(P.TEMPLATE)                      # үлгі: update бос -> қозғалыс жоқ
    assert not s["update"] and not s["motion"] and s["sprite_class"] and s["loop"]
    good = P.TEMPLATE.replace("        pass\n\n\nball", "        self.rect.x += self.speed\n        if self.rect.left > W:\n            self.rect.right = 0\n\n\nball")
    sg = P.static_check(good)
    assert all(v for k, v in sg.items() if k != "error")
    r = P.score(sg, {"error": None, "distinct": 12, "sprites": 1, "updates": 140})
    assert r["passed"] == r["total"] == 13 and r["percent"] == 100
    r = P.score(sg, {"load_error": "offline"})          # браузер тексермесе — тек статика
    assert r["total"] == 10 and not r["browser_checked"]
    r = P.score(s, {"error": "5-жолда қате: NameError", "distinct": 1, "sprites": 1, "updates": 0})
    assert r["passed"] == 8 and r["total"] == 13
    bad = P.static_check("def f(:\n")
    assert bad["error"] and P.transform("def f(:\n")["error"]
    # ойын циклі функция ішінде + кириллица
    t = P.transform("import pygame\nc = pygame.time.Clock()\ndef main():\n    s = 'Ойын'; c.tick(30)\nmain()\n")
    assert t["error"] is None and "async def main" in t["code"] and "(await main())" in t["code"]
    # ойын циклі update() ішінде — түсінікті қате
    t = P.transform("import pygame\nclass A(pygame.sprite.Sprite):\n    def update(self):\n        pygame.display.flip()\n")
    assert t["error"]
