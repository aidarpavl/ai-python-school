"""Планы уроков: составление (ИИ или шаблон), сохранение в GitHub отдельным .md-файлом и в базу."""
import re
from datetime import datetime, timedelta, timezone

from .curriculum import OFFLINE_BANK, STAGES
from .prompts import lesson_plan_prompt
from .storage import github_list_dir, github_read_file, github_save_file

TRANSLIT = dict(zip("абвгдеёжзийклмнопрстуфхцчшщъыьэюяәғқңөұүһі",
                    ["a", "b", "v", "g", "d", "e", "e", "zh", "z", "i", "y", "k", "l", "m", "n", "o", "p", "r",
                     "s", "t", "u", "f", "h", "ts", "ch", "sh", "sch", "", "y", "", "e", "yu", "ya",
                     "a", "g", "q", "n", "o", "u", "u", "h", "i"]))
LOCAL_TZ = timezone(timedelta(hours=5))  # Казахстан (UTC+5)


def slug(text: str, limit: int = 40) -> str:
    t = "".join(TRANSLIT.get(ch, ch) for ch in text.lower())
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return t[:limit].strip("-") or "urok"


def folder(cfg: dict) -> str:
    return (cfg or {}).get("lessons_path", "lessons").strip("/")


def template_plan(topic: str, age: str) -> str:
    """План без ИИ — по шаблону из учебной программы."""
    stage = next((s for s, v in STAGES.items() if v["title"] in topic or topic.startswith(f"{s}.")), None)
    skills = ", ".join(STAGES[stage]["skills"]) if stage else topic
    tasks = OFFLINE_BANK.get(stage, [])
    practice = "\n".join(f"   - «{t['title']}» (сложность {t['difficulty']}): {t['description'].splitlines()[0]}" for t in tasks) \
        or "   - 3 задачи по теме возрастающей сложности (выдаёт портал PyMentor)"
    return f"""## Цель урока
Ученики ({age}) понимают и применяют: {skills}.

## 1. Разминка — 5 мин
Устный вопрос по прошлой теме и мини-задача на чтение кода: «что выведет программа?».

## 2. Объяснение — 10 мин
Новая тема «{topic}»: определение, пример кода, разбор типичной ошибки. Ученики предсказывают результат до запуска.

## 3. Практика с ИИ-наставником — 15 мин
В портале PyMentor каждый получает индивидуальное задание. Подсказки — только по уровням, без готовых решений.
{practice}

## 4. Мини-проверка — 7 мин
2 коротких вопроса на понимание + 1 задача «найди ошибку в коде».

## 5. Рефлексия — 3 мин
«Что я понял сегодня?», «Где я застрял?», «Что спрошу у наставника?».

## Домашнее задание (3 уровня)
- **Базовый:** 1 задача из портала по теме.
- **Средний:** 2 задачи, одна — со сложностью выше текущей.
- **Продвинутый:** придумать свою задачу по теме с 3 тестами.

> Шаблонный план (ИИ не подключён). Подключите ИИ, чтобы план составлялся индивидуально под класс."""


def compose(ai, topic: str, age: str, lang: str) -> tuple:
    """Возвращает (текст, источник)."""
    if ai.enabled:
        text = ai.chat(f"КОНТЕКСТ: язык ответа — {lang}.\n\n" + lesson_plan_prompt(topic, age), max_tokens=3000)
        return text, "ai"
    return template_plan(topic, age), "template"


def to_markdown(topic, age, lang, author, text, created) -> str:
    return (f"# План урока: {topic}\n\n"
            f"- **Класс / возраст:** {age}\n- **Язык:** {lang}\n- **Учитель:** {author}\n"
            f"- **Создан:** {created}\n\n---\n\n{text.strip()}\n")


def save(store, gh_cfg, teacher, topic, age, lang, text, source):
    """Сохраняет план в базу и (если настроено) отдельным файлом в GitHub."""
    now = datetime.now(LOCAL_TZ)
    created = now.strftime("%Y-%m-%d %H:%M:%S")
    md = to_markdown(topic, age, lang, teacher["full_name"], text, created)
    path = f"{folder(gh_cfg)}/{now:%Y-%m-%d_%H%M%S}_{slug(age, 15)}_{slug(topic)}.md"
    doc = {"teacher_id": teacher["id"], "author": teacher["full_name"], "topic": topic, "age": age,
           "lang": lang, "text": md, "source": source, "github_path": path, "github_url": None,
           "github_error": None, "created_local": created, "sort_key": now.isoformat()}
    if gh_cfg:
        try:
            doc["github_url"] = github_save_file(gh_cfg, path, md, f"План урока: {topic} ({age})")
        except Exception as e:  # noqa: BLE001
            doc["github_error"] = str(e)[:300]
    return store.insert("lessons", doc)


def list_all(store, gh_cfg, teacher):
    """Список планов: база + файлы из GitHub, которых нет в базе (например, после перезапуска сервера).
    Администратор видит все планы, учитель — свои и файлы GitHub."""
    if teacher["role"] == "admin":
        items = store.all("lessons")
    else:
        items = store.find("lessons", teacher_id=teacher["id"])
    items = [dict(i, origin="db") for i in items]
    gh_error = None
    if gh_cfg:
        try:
            known = {i.get("github_path") for i in items}
            for f in github_list_dir(gh_cfg, folder(gh_cfg)):
                if f["name"].endswith(".md") and f["path"] not in known:
                    m = re.match(r"(\d{4}-\d{2}-\d{2})_(\d{2})(\d{2})(\d{2})?_", f["name"])
                    created = f"{m.group(1)} {m.group(2)}:{m.group(3)}:{m.group(4) or '00'}" if m else ""
                    items.append({"id": "gh:" + f["path"], "topic": f["name"][:-3], "age": "", "author": "GitHub",
                                  "github_path": f["path"], "github_url": f["html_url"], "text": None,
                                  "created_local": created, "sort_key": created, "origin": "github"})
        except Exception as e:  # noqa: BLE001
            gh_error = str(e)[:300]
    items.sort(key=lambda i: i.get("sort_key") or i.get("created_local") or i.get("created_at", ""), reverse=True)
    return items, gh_error


def read(gh_cfg, item) -> str:
    if item.get("text"):
        return item["text"]
    return github_read_file(gh_cfg, item["github_path"])


def title_from_md(text: str, fallback: str) -> str:
    first = text.strip().splitlines()[0] if text.strip() else ""
    return first.removeprefix("# План урока: ").removeprefix("# ").strip() or fallback
