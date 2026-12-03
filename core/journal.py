"""Электронный журнал: оценки по дням, посещаемость, темы уроков и лента событий (достижения и др.).

Коллекции:
  journal         — ячейки журнала (type="grade": ученик × дата) и дни уроков (type="day": класс × дата, тема)
  journal_events  — лента событий ученика: достижения, задачи, этапы, диагностика, тренажёры

Автосохранение: после каждого решения, тренажёра или диагностики оценка за день пересчитывается
и записывается в базу сама. Ручная правка учителя (source="teacher") имеет приоритет и не перезаписывается.
"""
from datetime import date, datetime, timedelta, timezone

import pandas as pd

from .storage import new_id, now_iso

LOCAL_TZ = timezone(timedelta(hours=5))  # Казахстан, UTC+5
GRADE_OPTIONS = ["", "5", "4", "3", "2", "н"]
EVENT_KINDS = {"achievement": "🏆 Достижение", "task": "✅ Задача", "stage": "🚀 Этап",
               "diagnostic": "🩺 Диагностика", "trainer": "🧪 Тренажёр", "grade": "📝 Оценка учителя", "skip": "⏭️ Пропуск"}


def today() -> str:
    return datetime.now(LOCAL_TZ).date().isoformat()


def local_date(iso_ts) -> str:
    ts = pd.to_datetime(iso_ts, utc=True, errors="coerce")
    return "" if pd.isna(ts) else ts.tz_convert(LOCAL_TZ).date().isoformat()


def grade_from_percent(p: float) -> str:
    return "5" if p >= 85 else "4" if p >= 70 else "3" if p >= 50 else "2"


def _cell_id(student_id, day):
    return f"j_{student_id}_{day}"


# ---------------- автозаполнение ----------------

def day_percents(store, student_id, day) -> list:
    """Результаты ученика за день: лучший балл по каждой задаче + каждая попытка тренажёра."""
    best = {}
    for s in store.find("submissions", student_id=student_id):
        if local_date(s.get("created_at")) == day:
            best[s["task_id"]] = max(best.get(s["task_id"], 0), s.get("score") or 0)
    vals = list(best.values())
    vals += [r.get("percent") or 0 for r in store.find("trainer_results", student_id=student_id)
             if local_date(r.get("created_at")) == day]
    return vals


def auto_update(store, student, day=None):
    """Пересчитывает и сохраняет автооценку ученика за день (если учитель не поставил свою)."""
    day = day or today()
    doc_id = _cell_id(student["id"], day)
    prev = store.get("journal", doc_id)
    if prev and prev.get("source") == "teacher":
        return prev
    vals = day_percents(store, student["id"], day)
    if not vals:
        return prev
    avg = round(sum(vals) / len(vals))
    return store.insert("journal", {
        "id": doc_id, "type": "grade", "class_id": student.get("class_id"), "student_id": student["id"],
        "student_name": student["full_name"], "date": day, "grade": grade_from_percent(avg), "percent": avg,
        "items": len(vals), "attendance": "+", "source": "auto",
        "created_at": (prev or {}).get("created_at") or now_iso(), "updated_at": now_iso()})


def log_event(store, student, kind, text, value=None, event_id=None, day=None):
    """Запись в ленту событий ученика. event_id делает запись идемпотентной (без дублей)."""
    eid = event_id or f"ev_{new_id()}"
    prev = store.get("journal_events", eid)
    return store.insert("journal_events", {
        "id": eid, "student_id": student["id"], "class_id": student.get("class_id"),
        "student_name": student["full_name"], "date": day or today(), "kind": kind, "text": text,
        "value": value, "created_at": (prev or {}).get("created_at") or now_iso()})


# ---------------- ручные правки учителя ----------------

def set_cell(store, class_id, student, day, value, teacher_name):
    """Учитель ставит/меняет/стирает отметку. Сохраняется сразу (автосохранение)."""
    value = (value or "").strip()
    doc_id = _cell_id(student["id"], day)
    prev = store.get("journal", doc_id) or {}
    doc = {"id": doc_id, "type": "grade", "class_id": class_id, "student_id": student["id"],
           "student_name": student["full_name"], "date": day,
           "grade": value if value in ("5", "4", "3", "2") else None,
           "attendance": "н" if value == "н" else ("+" if value else None),
           "percent": prev.get("percent"), "items": prev.get("items"), "source": "teacher",
           "teacher": teacher_name, "created_at": prev.get("created_at") or now_iso(), "updated_at": now_iso()}
    store.insert("journal", doc)
    if value:
        log_event(store, student, "grade", f"Учитель поставил «{value}» за {day}", value,
                  event_id=f"evg_{student['id']}_{day}", day=day)
    return doc


def reset_cell_to_auto(store, student, day):
    store.delete("journal", _cell_id(student["id"], day))
    return auto_update(store, student, day)


def add_lesson_day(store, class_id, day, topic=""):
    return store.insert("journal", {"id": f"d_{class_id}_{day}", "type": "day", "class_id": class_id,
                                    "date": day, "topic": topic, "updated_at": now_iso()})


# ---------------- таблица журнала ----------------

def grid(store, class_id, start: date, end: date):
    """Возвращает (df, dates, topics): строки — ученики (index = student_id), столбцы — даты."""
    students = sorted(store.find("users", class_id=class_id, role="student"), key=lambda s: s["full_name"])
    rows = store.find("journal", class_id=class_id)
    s_iso, e_iso = start.isoformat(), end.isoformat()
    rows = [r for r in rows if s_iso <= r.get("date", "") <= e_iso]
    topics = {r["date"]: r.get("topic", "") for r in rows if r.get("type") == "day"}
    cells = {(r["student_id"], r["date"]): r for r in rows if r.get("type") == "grade"}
    dates = sorted(set(topics) | {d for _, d in cells})
    ach = {}
    for e in store.find("journal_events", class_id=class_id, kind="achievement"):
        ach[e["student_id"]] = ach.get(e["student_id"], 0) + 1
    data = []
    for st in students:
        row = {"Оқушы / Ученик": st["full_name"]}
        marks = []
        for d in dates:
            c = cells.get((st["id"], d))
            v = (c.get("grade") or c.get("attendance") or "") if c else ""
            v = "" if v == "+" else v
            row[d] = v
            if v in ("5", "4", "3", "2"):
                marks.append(int(v))
        row["Орташа"] = round(sum(marks) / len(marks), 2) if marks else None
        row["Н"] = sum(1 for d in dates if row[d] == "н")
        row["🏆"] = ach.get(st["id"], 0)
        data.append(row)
    df = pd.DataFrame(data, index=[s["id"] for s in students])
    return df, dates, topics, {s["id"]: s for s in students}, cells


def student_journal(store, student_id):
    rows = [r for r in store.find("journal", student_id=student_id) if r.get("type") == "grade"]
    events = store.find("journal_events", student_id=student_id)
    return (sorted(rows, key=lambda r: r["date"], reverse=True),
            sorted(events, key=lambda e: e["created_at"], reverse=True))


def rebuild(store, class_id=None):
    """Пересчитать журнал по всем уже накопленным данным (для данных, появившихся до журнала)."""
    students = store.find("users", class_id=class_id, role="student") if class_id else store.find("users", role="student")
    n = 0
    for st in students:
        days = {local_date(s.get("created_at")) for s in store.find("submissions", student_id=st["id"])}
        days |= {local_date(r.get("created_at")) for r in store.find("trainer_results", student_id=st["id"])}
        for d in sorted(x for x in days if x):
            if auto_update(store, st, d):
                n += 1
        for a in store.find("achievements", student_id=st["id"]):
            log_event(store, st, "achievement", a["title"], event_id=f"eva_{a['id']}", day=local_date(a["created_at"]))
        for r in store.find("trainer_results", student_id=st["id"]):
            log_event(store, st, "trainer", f"{r['title']}: {r['correct']}/{r['total']}", r["percent"],
                      event_id=f"evt_{r['id']}", day=local_date(r["created_at"]))
    return n
