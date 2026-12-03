"""Логика ИИ-наставника: адаптивные задания, проверка, достижения, аналитика и отчёты."""
import random
from collections import Counter, defaultdict

import pandas as pd

from . import journal, prompts
from .checker import run_tests, validate_task
from .curriculum import MIN_SOLVED, OFFLINE_BANK, PASS_MASTERY, STAGES, starter_for

ACHIEVEMENTS = {
    "first_solve": ("🎉", "Первое решение"),
    "first_try": ("🎯", "С первой попытки"),
    "solved_5": ("⭐", "5 решённых задач"),
    "solved_20": ("🌟", "20 решённых задач"),
    "solved_50": ("🏆", "50 решённых задач"),
    "hard_task": ("💪", "Решил задачу сложности 5"),
    "xp_500": ("💎", "500 XP"),
    **{f"stage_{i}": ("🏅", f"Этап {i} пройден: {s['title']}") for i, s in STAGES.items()},
}


# ---------------- статистика ----------------

def submissions_df(store, student_id=None, class_id=None) -> pd.DataFrame:
    if student_id:
        subs = store.find("submissions", student_id=student_id)
    elif class_id:
        subs = store.find("submissions", class_id=class_id)
    else:
        subs = store.all("submissions")
    cols = ["id", "task_id", "student_id", "class_id", "stage", "skill", "difficulty", "title",
            "score", "test_score", "quality_score", "error_type", "mistakes", "created_at"]
    df = pd.DataFrame(subs, columns=cols) if subs else pd.DataFrame(columns=cols)
    if not df.empty:
        df["created_at"] = pd.to_datetime(df["created_at"], utc=True, errors="coerce")
        df = df.sort_values("created_at")
    return df


def best_per_task(df: pd.DataFrame) -> pd.DataFrame:
    if df.empty:
        return df
    return (df.sort_values("score").groupby(["student_id", "task_id"], as_index=False).last())


def stage_mastery(df: pd.DataFrame) -> dict:
    """{stage: {'mastery': %, 'solved': n, 'attempts': n}} для одного ученика."""
    res = {s: {"mastery": 0, "solved": 0, "attempts": 0} for s in STAGES}
    if df.empty:
        return res
    best = best_per_task(df)
    for s in STAGES:
        b = best[best["stage"] == s]
        if len(b):
            res[s]["mastery"] = int(round(b["score"].mean()))
            res[s]["solved"] = int((b["test_score"] >= 1).sum())
            res[s]["attempts"] = int((df["stage"] == s).sum())
    return res


def skill_mastery(df: pd.DataFrame) -> dict:
    if df.empty:
        return {}
    best = best_per_task(df)
    return {f"{int(r.stage)}:{r.skill}": int(round(r.score))
            for r in best.groupby(["stage", "skill"], as_index=False)["score"].mean().itertuples()}


def student_stats(store, student) -> dict:
    df = submissions_df(store, student_id=student["id"])
    sm = stage_mastery(df)
    skills = skill_mastery(df)
    errors = Counter()
    mistakes = []
    if not df.empty:
        errors = Counter(e for e in df["error_type"].dropna() if e)
        for m in df["mistakes"].dropna().tail(10):
            mistakes.extend(m if isinstance(m, list) else [])
    return {
        "current_stage": student.get("current_stage", 1),
        "difficulty": student.get("difficulty", 1),
        "xp": student.get("xp", 0),
        "attempts": int(len(df)),
        "solved": int((best_per_task(df)["test_score"] >= 1).sum()) if not df.empty else 0,
        "avg_score": int(round(df["score"].mean())) if not df.empty else 0,
        "stages": {STAGES[s]["title"]: v for s, v in sm.items() if v["attempts"]},
        "weak_skills": sorted([k for k, v in skills.items() if v < 60], key=lambda k: skills[k])[:5],
        "strong_skills": [k for k, v in skills.items() if v >= 85][:5],
        "error_types": dict(errors.most_common(5)),
        "recent_mistakes": mistakes[-8:],
        "last_scores": [int(x) for x in df["score"].tail(10)] if not df.empty else [],
        "skipped_tasks": [f"{t['title']} ({t.get('skill')})" for t in store.find("tasks", student_id=student["id"])
                          if t.get("status") == "skipped"][-10:],
        "trainers": {r["Тренажёр"]: {"best": int(r["Лучший, %"]), "attempts": int(r["Попыток"])}
                     for _, r in trainer_summary(trainer_results_df(store, student_id=student["id"])).iterrows()},
    }


def class_matrix(store, class_id) -> pd.DataFrame:
    students = store.find("users", class_id=class_id, role="student")
    df = submissions_df(store, class_id=class_id)
    rows = []
    for st in students:
        sm = stage_mastery(df[df["student_id"] == st["id"]] if not df.empty else df)
        row = {"Ученик": st["full_name"], "Этап": st.get("current_stage", 1), "XP": st.get("xp", 0)}
        row.update({f"Э{s}": sm[s]["mastery"] if sm[s]["attempts"] else None for s in STAGES})
        rows.append(row)
    return pd.DataFrame(rows)


def stage_stats(store, class_id, stage) -> dict:
    df = submissions_df(store, class_id=class_id)
    students = {u["id"]: u["full_name"] for u in store.find("users", class_id=class_id, role="student")}
    if not df.empty:
        df = df[df["stage"] == stage]
    if df.empty:
        return {"stage": stage, "students": {}, "avg": 0, "errors": {}, "skills": {}}
    best = best_per_task(df)
    per_student = {}
    for sid, g in best.groupby("student_id"):
        per_student[students.get(sid, sid)] = {"mastery": int(round(g["score"].mean())),
                                               "solved": int((g["test_score"] >= 1).sum())}
    mistakes = Counter()
    for m in df["mistakes"].dropna():
        for x in (m if isinstance(m, list) else []):
            mistakes[x.split(":")[0].strip()] += 1
    return {
        "stage": stage,
        "avg": int(round(best["score"].mean())),
        "students": per_student,
        "ready": [n for n, v in per_student.items() if v["mastery"] >= PASS_MASTERY and v["solved"] >= MIN_SOLVED],
        "need_help": [n for n, v in per_student.items() if v["mastery"] < 50],
        "errors": dict(Counter(e for e in df["error_type"].dropna() if e).most_common(6)),
        "mistakes": dict(mistakes.most_common(6)),
        "skills": {r.skill: int(round(r.score)) for r in best.groupby("skill", as_index=False)["score"].mean().itertuples()},
    }


# ---------------- контекст {ЯЗЫК} / {ВОЗРАСТ} ----------------

LANGUAGES = ["Русский", "Қазақша", "English"]


def context_line(store, class_id=None) -> str:
    cls = store.get("classes", class_id) if class_id else None
    lang = (cls or {}).get("language", "Русский")
    age = (cls or {}).get("age", "школьники 12-17 лет")
    return f"КОНТЕКСТ: язык ответа — {lang}; возраст/класс учеников — {age}.\n\n"


# ---------------- входная диагностика ----------------

def diagnostic_tasks():
    """По одной лёгкой задаче на этапы 1-5."""
    return [dict(OFFLINE_BANK[s][0], stage=s) for s in range(1, 6)]


def run_diagnostic(store, ai, student, codes: dict) -> dict:
    """codes: {stage: код}. Определяет стартовый этап, сохраняет попытки как решения."""
    results, start = [], None
    for t in diagnostic_tasks():
        code = codes.get(t["stage"], "") or ""
        check = run_tests(code, t["func_name"], t["tests"]) if code.strip() else \
            {"passed": 0, "total": len(t["tests"]), "score": 0.0, "error": "нет ответа", "error_type": "NoAnswer", "failures": []}
        results.append({"stage": t["stage"], "skill": t["skill"], "title": t["title"],
                        "passed": check["passed"], "total": check["total"], "error": check.get("error")})
        if check["score"] < 1 and start is None:
            start = t["stage"]
        if code.strip():
            store.insert("submissions", {
                "task_id": f"diag_{student['id']}_{t['stage']}", "student_id": student["id"],
                "class_id": student.get("class_id"), "stage": t["stage"], "skill": t["skill"],
                "difficulty": 1, "title": "Диагностика: " + t["title"], "code": code,
                "passed": check["passed"], "total": check["total"], "test_score": check["score"],
                "quality_score": None, "score": round(100 * check["score"]),
                "error_type": check.get("error_type"), "error": check.get("error"),
                "failures": check.get("failures", [])[:3], "mistakes": [], "attempt": 1, "diagnostic": True})
    start = start or 6
    weak = [r["skill"] for r in results if r["passed"] < r["total"]]
    result = {"start_stage": start, "weak_skills": weak,
              "comment": f"Входной тест: решено {sum(r['passed'] == r['total'] for r in results)} из 5. "
                         f"Начинаем с этапа {start}: {STAGES[start]['title']}."}
    if ai.enabled:
        try:
            r = ai.chat_json(context_line(store, student.get("class_id")) + prompts.diagnostic_prompt(results), 800)
            if int(r.get("start_stage", 0)) in STAGES:
                result.update(r)
                result["start_stage"] = int(r["start_stage"])
        except Exception:  # noqa: BLE001
            pass
    result["results"] = results
    store.update("users", student["id"], {"current_stage": result["start_stage"], "difficulty": 1,
                                           "diagnosed": True, "diagnostic": result})
    try:
        journal.log_event(store, student, "diagnostic",
                          f"Диагностика: стартовый этап {result['start_stage']}", result["start_stage"])
        journal.auto_update(store, student)
    except Exception:  # noqa: BLE001
        pass
    return result


# ---------------- генерация задания ----------------

def adapt_difficulty(student, df) -> int:
    d = student.get("difficulty", 1)
    if len(df) >= 3:
        avg = df["score"].tail(3).mean()
        if avg >= 85:
            d += 1
        elif avg < 50:
            d -= 1
    return max(1, min(5, d))


def pick_target(student, df):
    """70% — текущий этап (самый слабый навык), 30% — повтор слабого навыка прошлых этапов.
    Если средний балл последних 3 попыток < 50% — обязательный повтор самого слабого навыка."""
    stage = student.get("current_stage", 1)
    skills = skill_mastery(df)
    if len(df) >= 3 and df["score"].tail(3).mean() < 50:
        weak_all = sorted(((v, k) for k, v in skills.items() if v < 60 and int(k.split(":")[0]) <= stage))
        if weak_all:
            k = weak_all[0][1]
            return int(k.split(":")[0]), k.split(":", 1)[1], True
    weak_past = [(int(k.split(":")[0]), k.split(":", 1)[1]) for k, v in skills.items()
                 if v < 60 and int(k.split(":")[0]) < stage]
    if weak_past and random.random() < 0.3:
        return random.choice(weak_past) + (True,)
    cur = {s: skills.get(f"{stage}:{s}", -1) for s in STAGES[stage]["skills"]}
    skill = min(cur, key=lambda s: (cur[s], random.random()))
    return stage, skill, False


def generate_task(store, ai, student, teacher_note: str = ""):
    df = submissions_df(store, student_id=student["id"])
    difficulty = adapt_difficulty(student, df)
    # очередь повторения пропущенных навыков: навык вернётся через 2 задания
    student = store.get("users", student["id"]) or student
    queue = [dict(q, wait=q.get("wait", 0) - 1) for q in student.get("review_queue", [])]
    due = next((q for q in queue if q["wait"] <= 0), None)
    if due:
        queue.remove(due)
        stage, skill, is_review = int(due["stage"]), due["skill"], True
    else:
        stage, skill, is_review = pick_target(student, df)
    if student.get("review_queue") or queue:
        store.update("users", student["id"], {"review_queue": queue})
    solved_titles = [t["title"] for t in store.find("tasks", student_id=student["id"])][-30:]
    task, source = None, "offline"
    if ai.enabled:
        profile = {
            "name": student["full_name"], "stage": stage, "stage_title": STAGES[stage]["title"],
            "target_skill": skill, "difficulty": difficulty, "is_review": is_review,
            "mastery_by_stage": {STAGES[s]["title"]: v["mastery"] for s, v in stage_mastery(df).items() if v["attempts"]},
            "weak_skills": student_stats(store, student)["weak_skills"],
            "recent_errors": list(df["error_type"].dropna().tail(5)) if not df.empty else [],
            "solved_titles": solved_titles, "teacher_note": teacher_note,
            "diagnostic": (student.get("diagnostic") or {}).get("comment", ""),
        }
        for _ in range(2):
            try:
                t = ai.chat_json(context_line(store, student.get("class_id")) + prompts.task_prompt(profile))
                t = validate_task(t)
                if len(t["tests"]) >= 3:
                    task, source = t, "ai"
                    break
            except Exception as e:  # noqa: BLE001
                task_error = str(e)
    if task is None:
        bank = OFFLINE_BANK[stage]
        mine = store.find("tasks", student_id=student["id"])
        solved = {t["title"] for t in mine if t.get("status") == "solved"}
        active = {t["title"] for t in mine if t.get("status") == "assigned"}
        fresh = [t for t in bank if t["title"] not in solved_titles] or bank
        # повтор навыка: можно снова дать нерешённое (в т.ч. пропущенное) задание на этот навык
        retry = [t for t in bank if t["skill"] == skill and t["title"] not in solved and t["title"] not in active]
        pool = [t for t in fresh if t["skill"] == skill] or (retry if is_review else []) or fresh
        task = dict(min(pool, key=lambda t: (t["skill"] != skill, t["title"] in solved_titles,
                                             abs(t["difficulty"] - difficulty))))
    doc = {
        "student_id": student["id"], "class_id": student.get("class_id"), "stage": stage,
        "skill": task.get("skill", skill), "difficulty": int(task.get("difficulty", difficulty)),
        "title": task["title"], "description": task["description"], "func_name": task["func_name"],
        "starter_code": task.get("starter_code") or starter_for(task["func_name"], task.get("solution", "")),
        "tests": task["tests"], "hints": task.get("hints", []), "solution": task.get("solution", ""),
        "source": source, "status": "assigned", "is_review": is_review, "attempts": 0,
    }
    store.update("users", student["id"], {"difficulty": difficulty})
    return store.insert("tasks", doc)


# ---------------- проверка решения ----------------

def submit(store, ai, student, task, code):
    check = run_tests(code, task["func_name"], task["tests"])
    review = {}
    if ai.enabled:
        try:
            review = ai.chat_json(context_line(store, student.get("class_id")) + prompts.review_prompt(task, code, check), max_tokens=1200)
        except Exception:  # noqa: BLE001
            review = {}
    test_score = check["score"]
    quality = review.get("quality_score")
    if isinstance(quality, (int, float)):
        score = round(100 * (0.8 * test_score + 0.2 * quality / 100))
    else:
        score = round(100 * test_score)
    if not review:
        review = offline_feedback(check)
    attempts = task.get("attempts", 0) + 1
    sub = store.insert("submissions", {
        "task_id": task["id"], "student_id": student["id"], "class_id": student.get("class_id"),
        "stage": task["stage"], "skill": task["skill"], "difficulty": task["difficulty"],
        "title": task["title"], "code": code, "passed": check["passed"], "total": check["total"],
        "test_score": test_score, "quality_score": quality, "score": score,
        "error_type": check.get("error_type"), "error": check.get("error"),
        "failures": check.get("failures", [])[:5], "feedback": review.get("feedback", ""),
        "mistakes": review.get("mistakes", []), "strengths": review.get("strengths", []),
        "next_focus": review.get("next_focus", ""), "attempt": attempts,
    })
    task_update = {"attempts": attempts}
    new_badges, gained_xp, stage_up = [], 0, False
    if test_score >= 1 and task.get("status") != "solved":
        task_update["status"] = "solved"
        gained_xp = 10 * task["difficulty"] + (5 if attempts == 1 else 0)
    store.update("tasks", task["id"], task_update)
    if gained_xp:
        student = store.update("users", student["id"], {"xp": student.get("xp", 0) + gained_xp})
    student, stage_up = maybe_advance(store, student)
    new_badges = award_achievements(store, student, task, attempts, test_score)
    # --- журнал: автосохранение ---
    try:
        journal.auto_update(store, student)
        if gained_xp:
            journal.log_event(store, student, "task", f"Решена задача «{task['title']}» (этап {task['stage']})",
                              score, event_id=f"evs_{task['id']}")
        if stage_up:
            new_stage = student.get("current_stage", 1)
            journal.log_event(store, student, "stage", f"Переход на этап {new_stage}: {STAGES[new_stage]['title']}",
                              new_stage, event_id=f"evst_{student['id']}_{new_stage}")
    except Exception:  # noqa: BLE001  журнал не должен ломать проверку решения
        pass
    return sub, check, new_badges, gained_xp, stage_up, student


def offline_feedback(check):
    if check.get("error"):
        fb = f"Код не запустился: {check['error']}. Проверь синтаксис и имя функции."
    elif check["passed"] == check["total"]:
        fb = "Отлично! Все тесты пройдены. Попробуй сделать решение ещё короче и понятнее."
    else:
        f = check["failures"][0]
        fb = (f"Пройдено {check['passed']} из {check['total']} тестов. Например, для аргументов "
              f"{f['args']} ожидалось {f['expected']!r}, а получено {f['got']}. Подумай о граничных случаях.")
    return {"feedback": fb, "mistakes": [f"{check.get('error_type')}: см. проваленные тесты"] if check.get("error_type") else []}


def maybe_advance(store, student):
    stage = student.get("current_stage", 1)
    df = submissions_df(store, student_id=student["id"])
    sm = stage_mastery(df)[stage]
    if stage < max(STAGES) and sm["mastery"] >= PASS_MASTERY and sm["solved"] >= MIN_SOLVED:
        student = store.update("users", student["id"], {"current_stage": stage + 1,
                                                        "difficulty": max(1, student.get("difficulty", 1) - 1)})
        return student, True
    return student, False


def award_achievements(store, student, task, attempts, test_score):
    have = {a["code"] for a in store.find("achievements", student_id=student["id"])}
    solved = len([t for t in store.find("tasks", student_id=student["id"]) if t.get("status") == "solved"])
    earned = []
    checks = {
        "first_solve": solved >= 1, "solved_5": solved >= 5, "solved_20": solved >= 20,
        "solved_50": solved >= 50, "xp_500": student.get("xp", 0) >= 500,
        "first_try": test_score >= 1 and attempts == 1,
        "hard_task": test_score >= 1 and task["difficulty"] >= 5,
    }
    for s in range(1, student.get("current_stage", 1)):
        checks[f"stage_{s}"] = True
    for code, ok in checks.items():
        if ok and code not in have:
            icon, title = ACHIEVEMENTS[code]
            a = store.insert("achievements", {"student_id": student["id"], "code": code,
                                              "title": f"{icon} {title}"})
            journal.log_event(store, student, "achievement", a["title"], event_id=f"eva_{a['id']}")
            earned.append(f"{icon} {title}")
    return earned


# ---------------- подсказки и отчёты ----------------

def get_hint(ai, task, code, level, ctx=""):
    if ai.enabled:
        try:
            return ai.chat(ctx + prompts.hint_prompt(task, code, level), max_tokens=500)
        except Exception:  # noqa: BLE001
            pass
    hints = task.get("hints") or ["Перечитай условие и разбери пример вручную."]
    return hints[min(level, len(hints)) - 1]


def student_report(store, ai, student):
    stats = student_stats(store, student)
    if ai.enabled:
        try:
            text = ai.chat(context_line(store, student.get("class_id")) + prompts.student_report_prompt(student["full_name"], stats), max_tokens=2000)
            return _save_report(store, "student", student["id"], text)
        except Exception:  # noqa: BLE001
            pass
    lines = [f"### Отчёт: {student['full_name']}",
             f"**Итог:** этап {stats['current_stage']}, решено {stats['solved']} задач, средний балл {stats['avg_score']}%."]
    if stats["strong_skills"]:
        lines.append("**Сильные стороны:** " + ", ".join(stats["strong_skills"]))
    if stats["weak_skills"]:
        lines.append("**Пробелы:** " + ", ".join(stats["weak_skills"]))
    if stats["error_types"]:
        lines.append("**Частые ошибки:** " + ", ".join(f"{k} ({v})" for k, v in stats["error_types"].items()))
    sc = stats["last_scores"]
    if len(sc) >= 4:
        trend = sum(sc[-3:]) / 3 - sum(sc[:3]) / 3
        lines.append(f"**Динамика:** {'рост' if trend > 5 else 'спад' if trend < -5 else 'стабильно'} ({trend:+.0f} п.)")
    lines.append("**Рекомендации:** повторить слабые навыки, решать задачи без подсказок, проверять граничные случаи.")
    return _save_report(store, "student", student["id"], "\n\n".join(lines))


def stage_report(store, ai, cls, stage):
    stats = stage_stats(store, cls["id"], stage)
    title = f"Этап {stage}: {STAGES[stage]['title']}"
    if ai.enabled and stats["students"]:
        try:
            text = ai.chat(context_line(store, cls["id"]) + prompts.stage_report_prompt(title, stats), max_tokens=2000)
            return _save_report(store, f"stage_{stage}", cls["id"], text)
        except Exception:  # noqa: BLE001
            pass
    text = (f"### {title}\n\nСредний уровень освоения: **{stats['avg']}%**\n\n"
            f"Готовы идти дальше: {', '.join(stats.get('ready', [])) or '—'}\n\n"
            f"Нужна помощь: {', '.join(stats.get('need_help', [])) or '—'}\n\n"
            f"Типичные ошибки: {stats['errors'] or '—'}")
    return _save_report(store, f"stage_{stage}", cls["id"], text)


def class_report(store, ai, cls):
    m = class_matrix(store, cls["id"])
    stats = {"matrix": m.fillna(-1).to_dict(orient="records"),
             "stages": {STAGES[s]["title"]: stage_stats(store, cls["id"], s)["avg"] for s in STAGES}}
    if ai.enabled and not m.empty:
        try:
            text = ai.chat(context_line(store, cls["id"]) + prompts.class_report_prompt(cls["name"], stats), max_tokens=2500)
            return _save_report(store, "class", cls["id"], text)
        except Exception:  # noqa: BLE001
            pass
    if m.empty:
        return _save_report(store, "class", cls["id"], "В классе пока нет учеников.")
    avg_stage = m["Этап"].mean()
    ahead = m[m["Этап"] > avg_stage + 0.5]["Ученик"].tolist()
    behind = m[m["Этап"] < avg_stage - 0.5]["Ученик"].tolist()
    weak = sorted([(v, k) for k, v in stats["stages"].items() if v > 0])[:3]
    text = (f"### Класс {cls['name']}\n\nСредний этап: **{avg_stage:.1f}**, учеников: {len(m)}\n\n"
            f"**Опережают:** {', '.join(ahead) or '—'}\n\n**Отстают:** {', '.join(behind) or '—'}\n\n"
            f"**Проблемные темы:** {', '.join(f'{k} ({v}%)' for v, k in weak) or '—'}\n\n"
            "**Рекомендация:** объединить в пары опережающих и отстающих, мини-урок по самой слабой теме.")
    return _save_report(store, "class", cls["id"], text)


def _save_report(store, scope, target_id, text):
    store.insert("reports", {"scope": scope, "target_id": target_id, "text": text})
    return text


def stage_progress_df(store, class_id):
    """Сводка по этапам для класса: средний % освоения и число учеников на этапе."""
    students = store.find("users", class_id=class_id, role="student")
    on_stage = Counter(s.get("current_stage", 1) for s in students)
    rows = []
    for s in STAGES:
        st = stage_stats(store, class_id, s)
        rows.append({"Этап": f"{s}. {STAGES[s]['title']}", "Освоение, %": st["avg"],
                     "Учеников сейчас на этапе": on_stage.get(s, 0),
                     "Работали": len(st["students"])})
    return pd.DataFrame(rows)


def history_df(store, student_id):
    df = submissions_df(store, student_id=student_id)
    if df.empty:
        return df
    return df[["created_at", "title", "stage", "skill", "difficulty", "score"]].rename(columns={
        "created_at": "Дата", "title": "Задание", "stage": "Этап", "skill": "Навык",
        "difficulty": "Сложность", "score": "Балл"})


def skill_table(store, student_id):
    df = submissions_df(store, student_id=student_id)
    sk = skill_mastery(df)
    rows = defaultdict(dict)
    for k, v in sk.items():
        s, name = k.split(":", 1)
        rows[k] = {"Этап": int(s), "Навык": name, "Освоение, %": v}
    return pd.DataFrame(list(rows.values())).sort_values(["Этап", "Освоение, %"]) if rows else pd.DataFrame()


# ---------------- Digital Auditor: результаты тренажёров ----------------

def save_trainer_result(store, student, trainer: dict, value: dict, source=None):
    """Одна запись на одну попытку (открытие тренажёра): при новых данных запись обновляется."""
    from .storage import now_iso
    attempt = str(value.get("attempt") or now_iso())
    correct, total = int(value["correct"]), int(value["total"])
    if total <= 0 or not 0 <= correct <= total:
        raise ValueError("Неверный результат")
    doc_id = f"tr_{student['id']}_{attempt}"
    prev = store.get("trainer_results", doc_id)
    doc = {"id": doc_id, "student_id": student["id"], "class_id": student.get("class_id"),
           "student_name": student["full_name"], "trainer": trainer["file"], "title": trainer["title"],
           "correct": correct, "total": total, "percent": round(100 * correct / total),
           "details": str(value.get("details", ""))[:500], "source": source or value.get("source", "auto"),
           "seconds": int(value.get("seconds") or 0), "attempt": attempt,
           "created_at": (prev or {}).get("created_at") or now_iso(), "updated_at": now_iso()}
    doc = store.insert("trainer_results", doc)
    try:
        journal.auto_update(store, student)
        journal.log_event(store, student, "trainer", f"{trainer['title']}: {correct}/{total}", doc["percent"],
                          event_id=f"evt_{doc_id}")
    except Exception:  # noqa: BLE001
        pass
    return doc


def trainer_results_df(store, student_id=None, class_id=None) -> pd.DataFrame:
    rows = (store.find("trainer_results", student_id=student_id) if student_id
            else store.find("trainer_results", class_id=class_id) if class_id else store.all("trainer_results"))
    cols = ["student_id", "student_name", "trainer", "title", "correct", "total", "percent", "source",
            "seconds", "details", "created_at", "updated_at"]
    df = pd.DataFrame(rows, columns=cols) if rows else pd.DataFrame(columns=cols)
    if not df.empty:
        df["created_at"] = pd.to_datetime(df["created_at"], utc=True, errors="coerce")
        df = df.sort_values("created_at", ascending=False)
    return df


def trainer_summary(df: pd.DataFrame) -> pd.DataFrame:
    """По каждому тренажёру: попытки, лучший и последний результат."""
    if df.empty:
        return pd.DataFrame()
    g = df.groupby("title")
    return pd.DataFrame({"Попыток": g.size(), "Лучший, %": g["percent"].max(),
                         "Последний, %": df.sort_values("created_at").groupby("title")["percent"].last(),
                         "Всего минут": (g["seconds"].sum() / 60).round(1)}).reset_index().rename(columns={"title": "Тренажёр"})


# ---------------- перевод ученика в другой класс ----------------

def move_student(store, student, new_class_id):
    """Переводит ученика вместе со всей историей: задания, решения, тренажёры, журнал, события."""
    if student.get("class_id") == new_class_id:
        return student, 0
    moved = 0
    for coll in ("tasks", "submissions", "trainer_results", "journal_events"):
        for d in store.find(coll, student_id=student["id"]):
            store.update(coll, d["id"], {"class_id": new_class_id})
            moved += 1
    for d in store.find("journal", student_id=student["id"]):
        if d.get("type") == "grade":
            store.update("journal", d["id"], {"class_id": new_class_id})
            moved += 1
    student = store.update("users", student["id"], {"class_id": new_class_id})
    cls = store.get("classes", new_class_id)
    journal.log_event(store, student, "stage", f"Переведён в класс «{cls['name'] if cls else new_class_id}»")
    return student, moved


# ---------------- пропуск задания ----------------

def skip_task(store, ai, student, task):
    """Ученик не справился и пропускает задание: оно помечается «пропущено» (баллы не снимаются),
    навык ставится в очередь повторения, событие пишется в журнал, сразу выдаётся следующее задание."""
    from .storage import now_iso
    store.update("tasks", task["id"], {"status": "skipped", "skipped_at": now_iso()})
    queue = [q for q in (store.get("users", student["id"]) or student).get("review_queue", [])
             if not (q["stage"] == task["stage"] and q["skill"] == task["skill"])]
    queue.append({"stage": task["stage"], "skill": task["skill"], "wait": 2, "title": task["title"]})
    student = store.update("users", student["id"], {"review_queue": queue[-5:]})
    journal.log_event(store, student, "skip",
                      f"Пропущено задание «{task['title']}» (навык: {task['skill']}, попыток: {task.get('attempts', 0)})",
                      task.get("attempts", 0), event_id=f"evk_{task['id']}")
    new_task = generate_task(store, ai, student)
    return new_task, store.get("users", student["id"])
