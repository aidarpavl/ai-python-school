"""PyMentor — учебный портал: преподавание Python с помощью ИИ.
Запуск: streamlit run app.py"""
import json

import pandas as pd
import plotly.express as px
import streamlit as st

import pathlib


from core import auth, journal, lessons, pygame_lab, trainer_component, trainers, tutor
from core.ai import AIClient
from core.curriculum import STAGES, PASS_MASTERY, MIN_SOLVED, starter_for
from core.storage import COLLECTIONS, FirestoreStore, SQLiteStore, firebase_config, github_backup, github_restore

st.set_page_config(page_title="PyMentor — Python с ИИ", page_icon="🐍", layout="wide")
st.markdown("""<style>
textarea {font-family: 'JetBrains Mono', Consolas, monospace !important; font-size: 14px !important;}
div[data-testid="stMetricValue"] {font-size: 1.6rem;}
</style>""", unsafe_allow_html=True)


# ---------------- настройки ----------------

def secret(key, default=None):
    try:
        return st.secrets.get(key, default)
    except Exception:  # noqa: BLE001  (нет secrets.toml)
        return default


def code_version() -> str:
    """Хэш файлов проекта: при любом обновлении кода кэш объектов сбрасывается автоматически."""
    import hashlib
    import pathlib
    h = hashlib.md5()
    base = pathlib.Path(globals().get("__file__", "app.py")).resolve().parent
    for f in sorted(base.glob("core/*.py")):
        h.update(f.read_bytes())
    return h.hexdigest()


CODE_VERSION = code_version()

_CORE_ORDER = ["core.curriculum", "core.prompts", "core.storage", "core.checker", "core.ai", "core.auth",
               "core.journal", "core.tutor", "core.trainers", "core.trainer_component", "core.lessons",
               "core.pygame_lab"]


@st.cache_resource
def reload_core(version: str):
    """После обновления файлов в GitHub Streamlit может держать в памяти старые модули core/*.
    При каждой новой версии кода перезагружаем их (зависимости — первыми)."""
    import importlib
    import sys
    for name in _CORE_ORDER:
        if name in sys.modules:
            importlib.reload(sys.modules[name])
    return version


reload_core(CODE_VERSION)
from core import auth, journal, lessons, pygame_lab, trainer_component, trainers, tutor  # noqa: E402,F811
from core.ai import AIClient  # noqa: E402,F811
from core.curriculum import STAGES, PASS_MASTERY, MIN_SOLVED, starter_for  # noqa: E402,F811
from core.storage import (COLLECTIONS, FirestoreStore, SQLiteStore, firebase_config,  # noqa: E402,F811
                          github_backup, github_restore)


@st.cache_resource
def get_store(version: str):
    fb = firebase_config(secret)
    if fb:
        store_ = FirestoreStore(fb, database_id=secret("FIRESTORE_DATABASE", ""))
        store_.get("users", "_ping_")  # первое чтение: проверяем ключ и доступ сразу
        return store_
    return SQLiteStore(secret("DB_PATH", "school.db"))


def get_ai():
    # без кэша: объект лёгкий, а изменения ключа в secrets применяются сразу
    return AIClient(secret("AI_PROVIDER", ""), secret("AI_API_KEY", ""), secret("AI_MODEL", ""))


try:
    store = get_store(CODE_VERSION)
except Exception as _e:  # noqa: BLE001
    st.error("❌ Не удалось подключиться к Firebase. Проверьте ключ в Secrets "
             "(FIREBASE_JSON или раздел [firebase]) и что база Firestore создана в консоли Firebase "
             "(Databases & Storage → Firestore). Если ID базы не «(default)», укажите его в Secrets: "
             "FIRESTORE_DATABASE = \"имя-базы\".\n\n"
             f"Подробности: {type(_e).__name__}: {str(_e)[:400]}")
    st.stop()
ai = get_ai()
GITHUB_CFG = secret("github")
ADMIN_FROM_SECRETS = bool(secret("ADMIN_PASSWORD"))


@st.cache_resource
def init_admin(version: str):
    return auth.ensure_admin(store, secret("ADMIN_USERNAME"), secret("ADMIN_PASSWORD"))


init_admin(CODE_VERSION)


def refresh_user():
    st.session_state.user = store.get("users", st.session_state.user["id"])
    return st.session_state.user


def stage_name(s):
    return f"{s}. {STAGES[s]['title']}"


# ---------------- вход и регистрация ----------------

AUTHOR = "Шайхимов Айдар Абылаевич"


def author_note():
    st.markdown(f"<div style='margin-top:1.2rem;font-size:.85rem;opacity:.75'>Автор: {AUTHOR}</div>",
                unsafe_allow_html=True)


def auth_page():
    with st.sidebar:
        st.markdown("## 🐍 PyMentor")
        author_note()
    st.title("🐍 PyMentor")
    st.caption("Учебный портал: Python с персональным ИИ-наставником")
    c1, c2, c3 = st.columns(3)
    c1.info("🧩 **ИИ составляет задания** под уровень каждого ученика")
    c2.info("✅ **Автопроверка кода** тестами и отзыв ИИ за секунды")
    c3.info("📊 **Аналитика** по ученику, этапу и всему классу")

    t_login, t_student, t_teacher = st.tabs(["Вход", "Регистрация ученика", "Регистрация учителя"])
    with t_login:
        with st.form("login"):
            u = st.text_input("Логин")
            p = st.text_input("Пароль", type="password")
            if st.form_submit_button("Войти", type="primary"):
                user = auth.login(store, u, p)
                if user:
                    st.session_state.user = user
                    st.rerun()
                st.error("Неверный логин или пароль")
    with t_student:
        with st.form("reg_student"):
            name = st.text_input("Имя и фамилия")
            u = st.text_input("Придумайте логин")
            p = st.text_input("Пароль (от 6 символов)", type="password")
            code = st.text_input("Код класса (выдаёт учитель)")
            if st.form_submit_button("Зарегистрироваться", type="primary"):
                user, err = auth.register(store, u, p, name, "student", class_code=code)
                if err:
                    st.error(err)
                else:
                    st.session_state.user = user
                    st.rerun()
    with t_teacher:
        with st.form("reg_teacher"):
            name = st.text_input("ФИО учителя")
            u = st.text_input("Логин")
            p = st.text_input("Пароль (от 6 символов)", type="password")
            tcode = st.text_input("Код учителя", type="password",
                                  help="Задаётся администратором в secrets (TEACHER_CODE)")
            if st.form_submit_button("Зарегистрироваться как учитель", type="primary"):
                user, err = auth.register(store, u, p, name, "teacher", teacher_code=tcode,
                                          required_teacher_code=secret("TEACHER_CODE", "TEACHER-2026"))
                if err:
                    st.error(err)
                else:
                    st.session_state.user = user
                    st.rerun()


# ---------------- общие виджеты ----------------

def mastery_chart(stats_df, title="Освоение по этапам"):
    fig = px.bar(stats_df, x="Этап", y="Освоение, %", range_y=[0, 100], title=title,
                 color="Освоение, %", color_continuous_scale="RdYlGn", range_color=[0, 100])
    fig.add_hline(y=PASS_MASTERY, line_dash="dot", annotation_text="порог перехода")
    fig.update_layout(height=360, coloraxis_showscale=False)
    st.plotly_chart(fig, width="stretch")


def student_dashboard(student, for_teacher=False):
    stats = tutor.student_stats(store, student)
    c = st.columns(5)
    c[0].metric("Этап", stats["current_stage"])
    c[1].metric("Решено задач", stats["solved"])
    c[2].metric("Попыток", stats["attempts"])
    c[3].metric("Средний балл", f"{stats['avg_score']}%")
    c[4].metric("XP", stats["xp"])

    df = tutor.submissions_df(store, student_id=student["id"])
    sm = tutor.stage_mastery(df)
    mdf = pd.DataFrame([{"Этап": stage_name(s), "Освоение, %": v["mastery"], "Решено": v["solved"]}
                        for s, v in sm.items()])
    col1, col2 = st.columns(2)
    with col1:
        mastery_chart(mdf)
    with col2:
        hist = tutor.history_df(store, student["id"])
        if hist.empty:
            st.info("Пока нет решений.")
        else:
            fig = px.line(hist, x="Дата", y="Балл", markers=True, hover_data=["Задание", "Навык"],
                          title="Динамика баллов", range_y=[0, 105])
            fig.update_layout(height=360)
            st.plotly_chart(fig, width="stretch")

    sk = tutor.skill_table(store, student["id"])
    if not sk.empty:
        with st.expander("🧠 Освоение навыков", expanded=for_teacher):
            st.dataframe(sk, width="stretch", hide_index=True,
                         column_config={"Освоение, %": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d%%")})
    if stats["weak_skills"]:
        st.warning("Слабые навыки: " + ", ".join(stats["weak_skills"]))
    return stats


# ---------------- ученик ----------------

def student_task_page(student):
    if not student.get("class_id"):
        st.warning("Вы не состоите в классе.")
        return
    if student.get("diagnosed", True) is False:
        diagnostic_page(student)
        return
    tasks = [t for t in store.find("tasks", student_id=student["id"]) if t.get("status") == "assigned"]
    tasks.sort(key=lambda t: t["created_at"])
    if st.session_state.get("diag_done"):
        d = st.session_state.pop("diag_done")
        st.success(f"🩺 Диагностика завершена. {d.get('comment', '')}")
        if d.get("weak_skills"):
            st.info("Навыки, которые подтянем: " + ", ".join(d["weak_skills"]))
    sk = st.session_state.get("skipped_info")
    if sk:
        st.info(f"⏭️ Задание «{sk['title']}» пропущено. Ниже — следующее задание.")
        if sk.get("solution"):
            with st.expander(f"📖 Разбор пропущенного задания «{sk['title']}»"):
                st.markdown(sk["description"])
                st.markdown("**Один из правильных вариантов решения:**")
                st.code(sk["solution"], language="python")
                st.caption(f"Разбери решение построчно. Навык «{sk['skill']}» ещё встретится в следующих заданиях.")
        if st.button("Понятно, скрыть", key="hide_skip"):
            st.session_state.pop("skipped_info", None)
            st.rerun()
    st.subheader(f"🧩 Задание · этап {stage_name(student.get('current_stage', 1))}")
    if not tasks:
        st.write("Активных заданий нет. ИИ составит новое задание по твоим результатам.")
        if st.button("✨ Получить новое задание", type="primary"):
            with st.spinner("ИИ-наставник составляет задание…"):
                tutor.generate_task(store, ai, student)
            st.rerun()
        return
    if len(tasks) > 1:
        labels = {f"{t['title']} (этап {t['stage']})": t for t in tasks}
        task = labels[st.selectbox("Активные задания", list(labels))]
    else:
        task = tasks[0]

    badge = "🤖 ИИ" if task["source"] == "ai" else ("👩‍🏫 учитель" if task["source"] == "teacher" else "📚 банк")
    st.markdown(f"### {task['title']}")
    st.caption(f"Навык: **{task['skill']}** · сложность {'⭐' * task['difficulty']} · {badge}"
               + (" · 🔁 повторение" if task.get("is_review") else ""))
    st.markdown(task["description"])
    with st.expander("Примеры тестов"):
        for t in task["tests"][:2]:
            st.code(f"{task['func_name']}({', '.join(map(repr, t['args']))})  →  {t['expected']!r}", language="python")

    key = f"code_{task['id']}"
    if key not in st.session_state:
        st.session_state[key] = task["starter_code"]
    code = st.text_area("Твой код", height=300, key=key)
    c1, c2, c3 = st.columns([1, 1, 2])
    hint_key = f"hint_{task['id']}"
    level = st.session_state.get(hint_key, 0)
    if c1.button("✅ Проверить", type="primary"):
        with st.spinner("Запускаю тесты и анализирую код…"):
            sub, check, badges, xp, stage_up, student = tutor.submit(store, ai, student, task, code)
        st.session_state.user = student
        st.session_state.last_result = {"task_id": task["id"], "sub": sub, "check": check,
                                        "badges": badges, "xp": xp, "stage_up": stage_up}
        st.rerun()
    if c2.button(f"💡 Подсказка ({level}/4)", disabled=level >= 4):
        st.session_state[hint_key] = level + 1
        with st.spinner("Наставник думает…"):
            st.session_state[f"hinttext_{task['id']}"] = tutor.get_hint(ai, task, code, level + 1,
                                                                            tutor.context_line(store, student.get("class_id")))
        st.rerun()
    if st.session_state.get(f"hinttext_{task['id']}"):
        st.info(f"💡 Подсказка уровня {level}: " + st.session_state[f"hinttext_{task['id']}"])

    res = st.session_state.get("last_result")
    if res and res["task_id"] == task["id"]:
        show_result(res)

    # кнопка «Пропустить» — после хотя бы одной неудачной попытки
    if task.get("attempts", 0) >= 1 and task.get("status") == "assigned":
        st.divider()
        k1, k2 = st.columns([1.3, 3])
        k2.caption("Не получается? Можно пропустить задание и перейти к следующему. Баллы не снимаются, "
                   "а эту тему наставник даст повторить чуть позже. Учитель увидит пропуск.")
        if k1.button("⏭️ Пропустить задание", key=f"skip_{task['id']}"):
            with st.spinner("Пропускаю и составляю следующее задание…"):
                new_task, st.session_state.user = tutor.skip_task(store, ai, student, task)
            st.session_state.skipped_info = {"title": task["title"], "skill": task["skill"],
                                             "description": task["description"], "solution": task.get("solution", "")}
            st.session_state.pop("last_result", None)
            st.rerun()


def diagnostic_page(student):
    st.subheader("🩺 Входная диагностика")
    st.write("Реши 5 коротких задач — от простых к сложным. Так ИИ-наставник поймёт, с какого этапа тебе начать. "
             "Если задача пока непонятна — оставь её пустой, это нормально.")
    codes = {}
    for t in tutor.diagnostic_tasks():
        with st.container(border=True):
            st.markdown(f"**Этап {t['stage']}. {t['title']}**")
            st.markdown(t["description"])
            key = f"diag_{student['id']}_{t['stage']}"
            if key not in st.session_state:
                st.session_state[key] = t.get("starter_code") or starter_for(t["func_name"], t["solution"])
            codes[t["stage"]] = st.text_area("Код", height=140, key=key)
    c1, c2 = st.columns([1, 3])
    if c1.button("✅ Завершить диагностику", type="primary"):
        starters = {t["stage"]: starter_for(t["func_name"], t["solution"])
                    for t in tutor.diagnostic_tasks()}
        clean = {k: ("" if v.strip() == starters[k].strip() else v) for k, v in codes.items()}
        with st.spinner("Проверяю и анализирую…"):
            res = tutor.run_diagnostic(store, ai, student, clean)
        st.session_state.user = store.get("users", student["id"])
        st.session_state.diag_done = res
        st.rerun()
    if c2.button("Пропустить и начать с этапа 1"):
        store.update("users", student["id"], {"diagnosed": True, "current_stage": 1,
                                               "diagnostic": {"start_stage": 1, "comment": "Диагностика пропущена."}})
        st.rerun()


def show_result(res):
    sub, check = res["sub"], res["check"]
    if check["passed"] == check["total"]:
        st.success(f"🎉 Все тесты пройдены! Балл: **{sub['score']}** · +{res['xp']} XP")
        st.balloons()
    else:
        st.error(f"Пройдено тестов: {check['passed']} из {check['total']} · балл {sub['score']}")
    if check.get("error"):
        st.code(check["error"])
    for f in check.get("failures", [])[:3]:
        st.write(f"❌ Тест {f['test']}: аргументы `{f['args']}` → ожидалось `{f['expected']!r}`, получено `{f['got']}`")
    if sub.get("feedback"):
        st.markdown(f"**🤖 Наставник:** {sub['feedback']}")
    if sub.get("strengths"):
        st.markdown("**Сильные стороны:** " + "; ".join(sub["strengths"]))
    if sub.get("mistakes"):
        st.markdown("**Над чем поработать:** " + "; ".join(sub["mistakes"]))
    for b in res["badges"]:
        st.toast(f"Новое достижение: {b}")
    if res["stage_up"]:
        st.success("🚀 Этап пройден! Ты переходишь на следующий этап.")


def student_achievements(student):
    st.subheader("🏆 Достижения")
    have = {a["code"]: a for a in store.find("achievements", student_id=student["id"])}
    cols = st.columns(4)
    for i, (code, (icon, title)) in enumerate(tutor.ACHIEVEMENTS.items()):
        with cols[i % 4]:
            if code in have:
                st.success(f"{icon} **{title}**\n\n{have[code]['created_at'][:10]}")
            else:
                st.markdown(f"<div style='opacity:.35;border:1px dashed #999;border-radius:8px;padding:12px'>"
                            f"🔒 {title}</div>", unsafe_allow_html=True)
    st.subheader("📜 История решений")
    hist = tutor.history_df(store, student["id"])
    st.dataframe(hist.sort_values("Дата", ascending=False) if not hist.empty else hist,
                 width="stretch", hide_index=True)


def mentor_chat(student):
    st.subheader("💬 Спроси наставника")
    st.caption("Наставник объясняет темы и помогает разобраться, но не решает задания за тебя.")
    if not ai.enabled:
        st.info("ИИ не подключён. Попросите учителя добавить ключ ИИ в настройки портала.")
        return
    hist = st.session_state.setdefault("chat", [])
    for m in hist:
        st.chat_message(m["role"]).markdown(m["content"])
    q = st.chat_input("Например: чем список отличается от кортежа?")
    if q:
        hist.append({"role": "user", "content": q})
        st.chat_message("user").markdown(q)
        context = "\n".join(f"{m['role']}: {m['content']}" for m in hist[-6:])
        prompt = tutor.context_line(store, student.get("class_id")) + (f"Ученик на этапе {student.get('current_stage', 1)}. Диалог:\n{context}\n\n"
                  "Ответь ученику коротко и понятно, с маленьким примером. Не решай за него текущие задания.")
        with st.spinner("…"):
            try:
                ans = ai.chat(prompt, max_tokens=900)
            except Exception as e:  # noqa: BLE001
                ans = f"Ошибка ИИ: {e}"
        hist.append({"role": "assistant", "content": ans})
        st.chat_message("assistant").markdown(ans)


def student_app(page):
    student = refresh_user()
    if page == "🏠 Мой прогресс":
        st.title(f"Привет, {student['full_name']}! 👋")
        cls = store.get("classes", student["class_id"]) if student.get("class_id") else None
        st.caption(f"Класс: {cls['name'] if cls else '—'} · Чтобы пройти этап: освоение ≥ {PASS_MASTERY}% и {MIN_SOLVED}+ решённых задач")
        if student.get("diagnosed", True) is False:
            st.info("👉 Начни с входной диагностики в разделе «🧩 Задания».")
        student_dashboard(student)
        st.subheader("🧾 Анализ от ИИ-наставника")
        if st.button("Сформировать мой анализ"):
            with st.spinner("Анализирую твои результаты…"):
                st.markdown(tutor.student_report(store, ai, student))
    elif page == "🧩 Задания":
        student_task_page(student)
    elif page == "🏆 Достижения":
        student_achievements(student)
    elif page == "💬 Наставник":
        mentor_chat(student)


# ---------------- учитель ----------------

def teacher_classes(teacher):
    classes = store.find("classes", teacher_id=teacher["id"])
    st.subheader("🏫 Мои классы")
    with st.form("new_class", clear_on_submit=True):
        c1, c2, c3, c4 = st.columns([3, 2, 2, 1.4])
        name = c1.text_input("Название класса", placeholder="8 «А», группа Python-1")
        lang = c2.selectbox("Язык ИИ-наставника", tutor.LANGUAGES)
        age = c3.text_input("Возраст / класс", placeholder="8 класс, 14 лет")
        if c4.form_submit_button("Создать класс", type="primary") and name:
            auth.create_class(store, name, teacher["id"], lang, age)
            st.rerun()
    for cls in classes:
        students = store.find("users", class_id=cls["id"], role="student")
        with st.expander(f"**{cls['name']}** · учеников: {len(students)} · код для входа: `{cls['join_code']}`"):
            st.write("Ученики регистрируются на портале и вводят этот код класса.")
            e1, e2, e3 = st.columns([2, 2, 1])
            langs = tutor.LANGUAGES
            lang = e1.selectbox("Язык ИИ", langs, index=langs.index(cls.get("language", "Русский")) if cls.get("language", "Русский") in langs else 0, key=f"lang_{cls['id']}")
            age = e2.text_input("Возраст / класс", cls.get("age", ""), key=f"age_{cls['id']}")
            if e3.button("Сохранить", key=f"save_{cls['id']}"):
                store.update("classes", cls["id"], {"language": lang, "age": age})
                st.success("Сохранено")
            if students:
                st.dataframe(pd.DataFrame([{"Ученик": s["full_name"], "Логин": s["username"],
                                            "Этап": s.get("current_stage", 1), "XP": s.get("xp", 0),
                                            "Сложность": s.get("difficulty", 1)} for s in students]),
                             hide_index=True, width="stretch")
    return classes


def pick_class(teacher):
    if teacher["role"] == "admin":
        classes = store.all("classes")
    else:
        classes = store.find("classes", teacher_id=teacher["id"])
    if not classes:
        st.info("Сначала создайте класс в разделе «🏫 Классы»" +
                (" или «🏫 Все классы»." if teacher["role"] == "admin" else "."))
        return None
    classes = sorted(classes, key=lambda c: c["name"])
    teachers = {u["id"]: u["full_name"] for u in store.all("users") if u["role"] in ("teacher", "admin")}
    counts = {}
    for u in store.find("users", role="student"):
        counts[u.get("class_id")] = counts.get(u.get("class_id"), 0) + 1
    labels, by_label = [], {}
    for c in classes:
        lab = f"{c['name']} · учеников: {counts.get(c['id'], 0)} · код {c['join_code']}"
        if teacher["role"] == "admin":
            lab += f" · {teachers.get(c['teacher_id'], '—')}"
        labels.append(lab)
        by_label[lab] = c
    # выбор запоминается между страницами (Ученики, Журнал, Класс, Этапы)
    saved = st.session_state.get("chosen_class_id")
    idx = next((i for i, c in enumerate(classes) if c["id"] == saved), 0)
    lab = st.selectbox("🏫 Выберите класс", labels, index=idx, key=f"class_pick_{st.session_state.get('menu', '')}")
    cls = by_label[lab]
    st.session_state.chosen_class_id = cls["id"]
    st.divider()
    return cls


def teacher_class_analytics(cls):
    st.subheader(f"📊 Аналитика класса {cls['name']}")
    m = tutor.class_matrix(store, cls["id"])
    if m.empty:
        st.info(f"В классе нет учеников. Код для регистрации: `{cls['join_code']}`")
        return
    df = tutor.submissions_df(store, class_id=cls["id"])
    c = st.columns(4)
    c[0].metric("Учеников", len(m))
    c[1].metric("Средний этап", f"{m['Этап'].mean():.1f}")
    c[2].metric("Решений отправлено", len(df))
    c[3].metric("Средний балл", f"{df['score'].mean():.0f}%" if not df.empty else "—")

    stage_cols = [f"Э{s}" for s in STAGES]
    heat = m.set_index("Ученик")[stage_cols].astype(float)
    fig = px.imshow(heat, text_auto=".0f", color_continuous_scale="RdYlGn", zmin=0, zmax=100,
                    aspect="auto", title="Тепловая карта: освоение этапов (%)")
    fig.update_layout(height=120 + 35 * len(m))
    st.plotly_chart(fig, width="stretch")

    col1, col2 = st.columns(2)
    with col1:
        sp = tutor.stage_progress_df(store, cls["id"])
        mastery_chart(sp, "Среднее освоение этапов классом")
    with col2:
        fig = px.bar(sp, x="Этап", y="Учеников сейчас на этапе", title="Распределение учеников по этапам")
        fig.update_layout(height=360)
        st.plotly_chart(fig, width="stretch")

    st.markdown("**🏆 Рейтинг класса**")
    st.dataframe(m.sort_values(["Этап", "XP"], ascending=False), hide_index=True, width="stretch")
    st.download_button("⬇️ Скачать таблицу (CSV)", m.to_csv(index=False).encode("utf-8-sig"),
                       f"class_{cls['name']}.csv", "text/csv")
    class_trainer_section(cls)
    st.subheader("🤖 ИИ-анализ класса")
    if st.button("Сформировать анализ класса", type="primary"):
        with st.spinner("ИИ анализирует весь класс…"):
            st.markdown(tutor.class_report(store, ai, cls))
    show_last_report("class", cls["id"])


def teacher_stage_analytics(cls):
    st.subheader("🎯 Анализ по этапам")
    stage = st.selectbox("Этап", list(STAGES), format_func=stage_name)
    s = tutor.stage_stats(store, cls["id"], stage)
    if not s["students"]:
        st.info("На этом этапе ещё никто не решал задания.")
        return
    c = st.columns(3)
    c[0].metric("Среднее освоение", f"{s['avg']}%")
    c[1].metric("Готовы идти дальше", len(s["ready"]))
    c[2].metric("Нужна помощь", len(s["need_help"]))
    col1, col2 = st.columns(2)
    with col1:
        sd = pd.DataFrame([{"Ученик": k, "Освоение, %": v["mastery"], "Решено": v["solved"]} for k, v in s["students"].items()])
        fig = px.bar(sd.sort_values("Освоение, %"), x="Освоение, %", y="Ученик", orientation="h",
                     color="Освоение, %", color_continuous_scale="RdYlGn", range_color=[0, 100], title="Ученики на этапе")
        fig.update_layout(coloraxis_showscale=False, height=120 + 30 * len(sd))
        st.plotly_chart(fig, width="stretch")
    with col2:
        if s["skills"]:
            fig = px.bar(x=list(s["skills"]), y=list(s["skills"].values()), range_y=[0, 100],
                         labels={"x": "Навык", "y": "Освоение, %"}, title="Навыки этапа")
            st.plotly_chart(fig, width="stretch")
        if s["errors"]:
            st.markdown("**Типичные ошибки:** " + ", ".join(f"`{k}` × {v}" for k, v in s["errors"].items()))
    st.markdown(f"✅ Готовы: {', '.join(s['ready']) or '—'}  \n🆘 Нужна помощь: {', '.join(s['need_help']) or '—'}")
    if st.button("🤖 ИИ-анализ этапа и план мини-урока", type="primary"):
        with st.spinner("ИИ анализирует этап…"):
            st.markdown(tutor.stage_report(store, ai, cls, stage))


def teacher_student_view(cls):
    st.title(f"👤 Ученики класса {cls['name']}")
    students = sorted(store.find("users", class_id=cls["id"], role="student"), key=lambda s: s["full_name"])
    if not students:
        st.info(f"В классе «{cls['name']}» нет учеников. Код для регистрации: `{cls['join_code']}`")
        return
    rows = []
    for s_ in students:
        stats = tutor.student_stats(store, s_)
        rows.append({"Ученик": s_["full_name"], "Логин": s_["username"], "Этап": stats["current_stage"],
                     "Решено": stats["solved"], "Средний балл, %": stats["avg_score"], "XP": stats["xp"],
                     "Тренажёров": len(stats.get("trainers", {})),
                     "Диагностика": "✅" if s_.get("diagnosed", True) else "—"})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch",
                 column_config={"Средний балл, %": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d%%")})
    names = {f"{s['full_name']} ({s['username']})": s for s in students}
    student = names[st.selectbox("Ученик для подробного просмотра", list(names), key=f"stud_pick_{cls['id']}")]
    st.subheader(f"👤 {student['full_name']}")
    student_dashboard(student, for_teacher=True)

    t1, t2, t5, t3, t4 = st.tabs(["🤖 ИИ-анализ", "📝 Решения", "🧪 Тренажёры", "🎯 Выдать задание", "⚙️ Управление"])
    with t5:
        tdf = tutor.trainer_results_df(store, student_id=student["id"])
        if tdf.empty:
            st.info("Ученик ещё не проходил тренажёры Digital Auditor.")
        else:
            st.dataframe(tutor.trainer_summary(tdf), hide_index=True, width="stretch")
            st.dataframe(trainer_attempts_table(tdf), hide_index=True, width="stretch")
    with t1:
        if st.button("Сформировать анализ ученика", type="primary"):
            with st.spinner("ИИ анализирует ученика…"):
                st.markdown(tutor.student_report(store, ai, student))
        show_last_report("student", student["id"])
    with t2:
        skipped = sorted((t for t in store.find("tasks", student_id=student["id"]) if t.get("status") == "skipped"),
                         key=lambda t: t.get("skipped_at", ""), reverse=True)
        if skipped:
            st.warning(f"⏭️ Пропущено заданий: {len(skipped)}")
            st.dataframe(pd.DataFrame([{"Дата": (t.get("skipped_at") or "")[:16].replace("T", " "), "Задание": t["title"],
                                        "Этап": t["stage"], "Навык": t["skill"], "Попыток": t.get("attempts", 0)}
                                       for t in skipped]), hide_index=True, width="stretch")
        subs = sorted(store.find("submissions", student_id=student["id"]), key=lambda x: x["created_at"], reverse=True)
        for sub in subs[:30]:
            icon = "✅" if sub["test_score"] >= 1 else "❌"
            with st.expander(f"{icon} {sub['created_at'][:16].replace('T', ' ')} · {sub['title']} · балл {sub['score']} · попытка {sub.get('attempt', 1)}"):
                st.code(sub["code"], language="python")
                st.write(f"Тесты: {sub['passed']}/{sub['total']}. {sub.get('error') or ''}")
                if sub.get("feedback"):
                    st.markdown(f"**Отзыв ИИ:** {sub['feedback']}")
                if sub.get("mistakes"):
                    st.markdown("**Ошибки:** " + "; ".join(sub["mistakes"]))
        if not subs:
            st.info("Решений пока нет.")
    with t3:
        note = st.text_area("Пожелание для ИИ (необязательно)",
                            placeholder="Например: задача про футбол, повторить срезы строк")
        if st.button("✨ Сгенерировать индивидуальное задание"):
            with st.spinner("ИИ составляет задание…"):
                t = tutor.generate_task(store, ai, student, teacher_note=note)
                store.update("tasks", t["id"], {"source": "teacher" if t["source"] == "offline" else t["source"],
                                                "teacher_note": note})
            st.success(f"Задание «{t['title']}» выдано ученику.")
            with st.expander("Эталонное решение (видит только учитель)"):
                st.code(t.get("solution", ""), language="python")
        active = [t for t in store.find("tasks", student_id=student["id"]) if t.get("status") == "assigned"]
        if active:
            st.markdown("**Активные задания:** " + ", ".join(t["title"] for t in active))
    with t4:
        new_stage = st.selectbox("Изменить этап вручную", list(STAGES), index=student.get("current_stage", 1) - 1,
                                 format_func=stage_name)
        new_diff = st.slider("Сложность", 1, 5, student.get("difficulty", 1))
        if st.button("Сохранить"):
            store.update("users", student["id"], {"current_stage": new_stage, "difficulty": new_diff})
            st.success("Сохранено")
        st.divider()
        diag = student.get("diagnostic")
        if student.get("diagnosed", True) is False:
            st.info("🩺 Ученик ещё не прошёл входную диагностику.")
        elif diag:
            st.markdown(f"🩺 **Диагностика:** стартовый этап {diag.get('start_stage')}. {diag.get('comment', '')}")
            if diag.get("results"):
                st.dataframe(pd.DataFrame(diag["results"]), hide_index=True, width="stretch")
        if st.button("🔄 Назначить диагностику заново"):
            store.update("users", student["id"], {"diagnosed": False})
            st.success("При следующем входе в «Задания» ученик пройдёт диагностику.")


def show_last_report(scope, target_id):
    reps = sorted(store.find("reports", scope=scope, target_id=target_id), key=lambda r: r["created_at"])
    if reps:
        with st.expander(f"Последний сохранённый анализ ({reps[-1]['created_at'][:16].replace('T', ' ')})"):
            st.markdown(reps[-1]["text"])


def get_lessons(user, refresh=False):
    """Список планов храним в сессии: при новом входе он загружается заново (в т.ч. из GitHub)."""
    if refresh or "lessons_cache" not in st.session_state:
        st.session_state.lessons_cache = lessons.list_all(store, GITHUB_CFG, user)
    return st.session_state.lessons_cache


def open_lesson(item_id):
    st.session_state.lesson_open_id = item_id


def show_lesson(item):
    try:
        text = lessons.read(GITHUB_CFG, item)
    except Exception as e:  # noqa: BLE001
        st.error(f"Не удалось открыть файл из GitHub: {e}")
        return
    with st.container(border=True):
        c1, c2, c3 = st.columns([4, 1.3, 1.3])
        c1.markdown(f"#### 📖 {lessons.title_from_md(text, item.get('topic', 'План урока'))}")
        c1.caption(f"{item.get('created_local', '')} · {item.get('age') or ''} · {item.get('author', '')}")
        name = (item.get("github_path") or "plan.md").split("/")[-1]
        c2.download_button("⬇️ Скачать .md", text.encode("utf-8"), name, "text/markdown", key=f"dl_{item['id']}")
        if item.get("github_url"):
            c3.link_button("🐙 Открыть в GitHub", item["github_url"])
        st.markdown(text)


def teacher_lesson_plan(user):
    st.subheader("📝 Планы уроков")
    if not GITHUB_CFG:
        st.info("Планы сохраняются в базу портала. Чтобы каждый план сохранялся отдельным файлом в GitHub, "
                "добавьте раздел [github] в secrets (см. README).")
    items, gh_error = get_lessons(user)

    # --- составить новый план ---
    with st.expander("✨ Составить новый план урока", expanded=not items):
        topic = st.selectbox("Тема", [stage_name(s) for s in STAGES] + ["Своя тема"])
        if topic == "Своя тема":
            topic = st.text_input("Тема урока")
        c1, c2 = st.columns(2)
        age = c1.text_input("Возраст / класс", "8 класс, 14 лет")
        lang = c2.selectbox("Язык плана", tutor.LANGUAGES)
        if st.button("Составить и сохранить план", type="primary") and topic:
            with st.spinner("Составляю план урока…" if ai.enabled else "ИИ не подключён — составляю план по шаблону…"):
                try:
                    text, source = lessons.compose(ai, topic, age, lang)
                except Exception as e:  # noqa: BLE001
                    st.error(f"Ошибка ИИ: {e}")
                    return
                doc = lessons.save(store, GITHUB_CFG, user, topic, age, lang, text, source)
            if doc.get("github_url"):
                st.success(f"✅ План сохранён в GitHub: {doc['github_path']}")
            elif doc.get("github_error"):
                st.warning(f"План сохранён в портале, но не в GitHub: {doc['github_error']}")
            else:
                st.success("✅ План сохранён в портале.")
            open_lesson(doc["id"])
            items, gh_error = get_lessons(user, refresh=True)

    if gh_error:
        st.warning(f"Не удалось прочитать список из GitHub: {gh_error}")

    # --- открытый план: при новом входе автоматически открывается последний ---
    if items:
        if st.session_state.get("lesson_open_id") not in {i["id"] for i in items}:
            open_lesson(items[0]["id"])
        current = next(i for i in items if i["id"] == st.session_state.lesson_open_id)
        show_lesson(current)

    # --- список всех планов ---
    head, btn = st.columns([4, 1])
    head.markdown(f"### 📚 Составленные уроки ({len(items)})")
    if btn.button("🔄 Обновить список"):
        items, gh_error = get_lessons(user, refresh=True)
        st.rerun()
    if not items:
        st.write("Пока нет сохранённых планов.")
    query = st.text_input("Поиск по теме или классу", key="lesson_search") if len(items) > 5 else ""
    for it in items:
        label = f"{it.get('topic', '')} {it.get('age', '')}"
        if query and query.lower() not in label.lower():
            continue
        c1, c2, c3, c4 = st.columns([1.4, 3.5, 1.6, 1])
        c1.write(it.get("created_local", "")[:16])
        c2.write(("▶️ " if it["id"] == st.session_state.get("lesson_open_id") else "") + f"**{it.get('topic', '')}**")
        c3.write(it.get("age") or ("🐙 из GitHub" if it.get("origin") == "github" else ""))
        c4.button("Открыть", key=f"open_{it['id']}", on_click=open_lesson, args=(it["id"],))

    with st.expander("🧠 Супер-промт (для любого чат-бота)"):
        try:
            st.markdown(open("SUPER_PROMPT.md", encoding="utf-8").read())
        except OSError:
            st.write("Файл SUPER_PROMPT.md не найден.")


def latest_lesson_box(user):
    """На главной учителя: последний план урока открывается сразу после входа."""
    items, _ = get_lessons(user)
    if not items:
        return
    with st.expander(f"📝 Последний план урока: {items[0].get('topic', '')} ({items[0].get('created_local', '')[:10]})",
                     expanded=True):
        try:
            st.markdown(lessons.read(GITHUB_CFG, items[0]))
        except Exception as e:  # noqa: BLE001
            st.warning(f"Не удалось открыть: {e}")
        st.button("📚 Все планы уроков", on_click=lambda: st.session_state.update(menu="📝 План урока"))


def teacher_data(teacher):
    st.subheader("💾 Данные и резервные копии")
    st.write(f"Хранилище: **{store.name}** · ИИ: **{ai.provider + ' / ' + ai.model if ai.enabled else 'офлайн-режим'}**")
    data = store.dump()
    if teacher["role"] == "admin":
        st.markdown("#### 🔁 Перенос данных (например, из SQLite в Firebase)")
        st.caption("1) До переключения: скачайте полную копию. 2) Подключите Firebase в Secrets. "
                   "3) Войдите как администратор и загрузите файл сюда — ученики, оценки, журнал и пароли сохранятся.")
        st.download_button("⬇️ Полная копия для переноса (с паролями, хранить в тайне!)",
                           json.dumps(data, ensure_ascii=False).encode(), "pymentor_full_backup.json",
                           "application/json", type="primary")
        up = st.file_uploader("⬆️ Загрузить копию в текущее хранилище", type=["json"])
        if up is not None and st.button(f"Загрузить в {store.name}"):
            try:
                payload = json.loads(up.getvalue().decode("utf-8"))
                unknown = set(payload) - set(COLLECTIONS)
                with st.spinner("Переношу данные…"):
                    n = store.load(payload)
                st.success(f"✅ Перенесено записей: {n}" + (f" (пропущены разделы: {', '.join(unknown)})" if unknown else ""))
                st.session_state.clear()
                st.info("Войдите заново.")
            except Exception as e:  # noqa: BLE001
                st.error(f"Не удалось загрузить: {e}")
        st.divider()
    safe = {k: [dict(d) for d in v] for k, v in data.items()}
    for u in safe["users"]:
        u.pop("password_hash", None)
    st.download_button("⬇️ Экспорт всех данных (JSON, без паролей)", json.dumps(safe, ensure_ascii=False, indent=1).encode(),
                       "pymentor_backup.json", "application/json")
    if GITHUB_CFG:
        c1, c2 = st.columns(2)
        if c1.button("☁️ Сохранить копию в GitHub"):
            try:
                st.success(f"Сохранено: {github_backup(store, GITHUB_CFG)}")
            except Exception as e:  # noqa: BLE001
                st.error(f"Ошибка GitHub: {e}")
        if c2.button("♻️ Восстановить из GitHub"):
            try:
                st.success(f"Восстановлено записей: {github_restore(store, GITHUB_CFG)}")
            except Exception as e:  # noqa: BLE001
                st.error(f"Ошибка GitHub: {e}")
    else:
        st.info("Чтобы хранить копию данных в GitHub, добавьте раздел [github] в secrets (см. README).")


def teacher_app(page):
    teacher = refresh_user()
    if page == "🏫 Классы":
        st.title(f"Кабинет учителя · {teacher['full_name']}")
        latest_lesson_box(teacher)
        teacher_classes(teacher)
        return
    if page == "📝 План урока":
        teacher_lesson_plan(teacher)
        return
    if page == "💾 Данные":
        teacher_data(teacher)
        return
    cls = pick_class(teacher)
    if not cls:
        return
    if page == "📊 Класс":
        teacher_class_analytics(cls)
    elif page == "🎯 Этапы":
        teacher_stage_analytics(cls)
    elif page == "👤 Ученики":
        teacher_student_view(cls)


# ---------------- Журнал ----------------

def teacher_journal_page(user, cls):
    st.title(f"📒 Журнал · {cls['name']}")
    st.caption("Оценки ставятся **автоматически** по результатам заданий и тренажёров за день "
               "(≥85% → 5, ≥70% → 4, ≥50% → 3, иначе 2). Любую ячейку можно изменить — "
               "правка **сохраняется сразу**, без кнопки. «н» — отсутствовал. Ручная оценка учителя "
               "не перезаписывается автоматикой.")
    today = pd.Timestamp(journal.today()).date()
    c1, c2, c3 = st.columns([2, 2, 1.2])
    period = c1.date_input("Период", (today - pd.Timedelta(days=13), today), format="DD.MM.YYYY")
    start, end = (period if isinstance(period, (list, tuple)) and len(period) == 2 else (today, today))
    with c2.popover("➕ Добавить дату урока"):
        with st.form("add_day", clear_on_submit=True):
            d = st.date_input("Дата", today, format="DD.MM.YYYY")
            topic = st.text_input("Тема урока")
            if st.form_submit_button("Добавить", type="primary"):
                journal.add_lesson_day(store, cls["id"], d.isoformat(), topic)
                st.rerun()
    if c3.button("🔄 Пересчитать", help="Заполнить журнал по всем ранее накопленным результатам"):
        with st.spinner("Пересчитываю…"):
            n = journal.rebuild(store, cls["id"])
        st.toast(f"Обновлено ячеек: {n}")

    df, dates, topics, students, cells = journal.grid(store, cls["id"], start, end)
    if df.empty:
        st.info(f"В классе нет учеников. Код для регистрации: `{cls['join_code']}`")
        return
    if not dates:
        st.info("За выбранный период нет ни оценок, ни уроков. Добавьте дату урока или дождитесь, "
                "когда ученики решат задания — оценки появятся сами.")
    labels = {d: pd.Timestamp(d).strftime("%d.%m") for d in dates}
    if len(set(labels.values())) < len(labels):  # период длиннее года
        labels = {d: pd.Timestamp(d).strftime("%d.%m.%y") for d in dates}
    view = df.rename(columns=labels)
    col_cfg = {"Оқушы / Ученик": st.column_config.TextColumn(disabled=True, width="medium"),
               "Орташа": st.column_config.NumberColumn("Орташа", disabled=True, format="%.2f"),
               "Н": st.column_config.NumberColumn("Н", disabled=True, help="Пропуски"),
               "🏆": st.column_config.NumberColumn("🏆", disabled=True, help="Достижений")}
    for d, lab in labels.items():
        auto = sum(1 for (sid, dd), c in cells.items() if dd == d and c.get("source") == "auto")
        col_cfg[lab] = st.column_config.SelectboxColumn(
            lab, options=journal.GRADE_OPTIONS, width="small",
            help=(topics.get(d) or "Тема не указана") + (f" · автооценок: {auto}" if auto else ""))
    edited = st.data_editor(view, column_config=col_cfg, hide_index=True, width="stretch",
                            key=f"journal_{cls['id']}_{start}_{end}_{'-'.join(dates)}")

    # --- автосохранение изменённых ячеек ---
    saved = 0
    for d, lab in labels.items():
        for sid in df.index:
            old, new = cell_str(view.at[sid, lab]), cell_str(edited.at[sid, lab])
            if new != old:
                journal.set_cell(store, cls["id"], students[sid], d, new, user["full_name"])
                saved += 1
    if saved:
        st.toast(f"💾 Сохранено автоматически: {saved}")
        st.rerun()

    if topics:
        st.caption("Темы уроков: " + " · ".join(f"**{labels.get(d, d)}** {t}" for d, t in sorted(topics.items()) if t))
    st.download_button("⬇️ Скачать журнал (CSV)", view.to_csv(index=False).encode("utf-8-sig"),
                       f"journal_{cls['name']}_{start}_{end}.csv", "text/csv")

    with st.expander("↩️ Вернуть автооценку"):
        names = {s["full_name"]: s for s in students.values()}
        r1, r2, r3 = st.columns([2, 1.5, 1])
        who = r1.selectbox("Ученик", list(names), key="reset_who")
        when = r2.date_input("Дата", today, format="DD.MM.YYYY", key="reset_when")
        if r3.button("Вернуть"):
            journal.reset_cell_to_auto(store, names[who], when.isoformat())
            st.success("Ручная отметка удалена, оценка пересчитана автоматически.")

    st.subheader("📜 Лента событий класса")
    events = [e for e in store.find("journal_events", class_id=cls["id"])
              if start.isoformat() <= e.get("date", "") <= end.isoformat()]
    kinds = st.multiselect("Показать", list(journal.EVENT_KINDS), default=list(journal.EVENT_KINDS),
                           format_func=lambda k: journal.EVENT_KINDS[k])
    events = sorted((e for e in events if e["kind"] in kinds), key=lambda e: e["created_at"], reverse=True)
    if events:
        st.dataframe(events_table(events, with_student=True), hide_index=True, width="stretch")
    else:
        st.write("Событий за период нет.")


def cell_str(v) -> str:
    if v is None or (isinstance(v, float) and pd.isna(v)):
        return ""
    return str(v).strip()


def events_table(events, with_student=False):
    rows = []
    for e in events:
        row = {"Дата": pd.Timestamp(e["date"]).strftime("%d.%m.%Y"), "Тип": journal.EVENT_KINDS.get(e["kind"], e["kind"]),
               "Событие": e["text"]}
        if with_student:
            row = {"Дата": row["Дата"], "Ученик": e.get("student_name", ""), **{k: v for k, v in row.items() if k != "Дата"}}
        rows.append(row)
    return pd.DataFrame(rows)


def student_journal_page(student):
    st.title("📒 Менің журналым · Мой журнал")
    grades, events = journal.student_journal(store, student["id"])
    marks = [int(g["grade"]) for g in grades if g.get("grade")]
    c = st.columns(4)
    c[0].metric("Орташа баға · Средняя", f"{sum(marks) / len(marks):.2f}" if marks else "—")
    c[1].metric("Бағалар · Оценок", len(marks))
    c[2].metric("Жетістіктер · Достижений", sum(1 for e in events if e["kind"] == "achievement"))
    c[3].metric("Пропусков", sum(1 for g in grades if g.get("attendance") == "н"))
    st.subheader("📝 Бағалар · Оценки")
    if grades:
        st.dataframe(pd.DataFrame([{
            "Дата": pd.Timestamp(g["date"]).strftime("%d.%m.%Y"),
            "Баға": g.get("grade") or ("н" if g.get("attendance") == "н" else "—"),
            "Нәтиже, %": g.get("percent"), "Жұмыс саны": g.get("items"),
            "Кім қойды": "мұғалім" if g.get("source") == "teacher" else "авто"} for g in grades]),
            hide_index=True, width="stretch")
        if len(marks) >= 2:
            gdf = pd.DataFrame([{"Дата": g["date"], "Баға": int(g["grade"])} for g in reversed(grades) if g.get("grade")])
            fig = px.line(gdf, x="Дата", y="Баға", markers=True, range_y=[1.5, 5.5], title="Бағалар динамикасы")
            fig.update_layout(height=300)
            st.plotly_chart(fig, width="stretch")
    else:
        st.info("Бағалар әлі жоқ. Тапсырма немесе тренажер орында — баға автоматты түрде қойылады.")
    st.subheader("🏆 Жетістіктер мен оқиғалар · Достижения и события")
    if events:
        st.dataframe(events_table(events), hide_index=True, width="stretch")
    else:
        st.write("Әзірге оқиғалар жоқ.")


# ---------------- Digital Auditor ----------------

APP_DIR = pathlib.Path(globals().get("__file__", "app.py")).resolve().parent


def digital_auditor_page(user):
    st.title("🧪 Digital Auditor")
    tab = st.radio("Бөлім", ["🧪 Тренажерлар", "🎮 Pygame ойын"], horizontal=True, key="da_tab",
                   label_visibility="collapsed")
    if tab == "🎮 Pygame ойын":
        pygame_page(user)
        return
    st.caption("Интерактивті тренажерлар · Интерактивные тренажёры")
    is_student = user["role"] == "student"
    my = tutor.trainer_results_df(store, student_id=user["id"]) if is_student else pd.DataFrame()
    best = my.groupby("trainer")["percent"].max().to_dict() if not my.empty else {}
    cols = st.columns(len(trainers.TRAINERS))
    for col, t in zip(cols, trainers.TRAINERS):
        with col:
            with st.container(border=True):
                active = st.session_state.get("trainer_open") == t["file"]
                score = f"<br>🏅 Ең жақсы: <b>{best[t['file']]}%</b>" if t["file"] in best else ""
                st.markdown(f"<div style='font-size:2rem'>{t['icon']}</div><b>{t['title']}</b><br>"
                            f"<span style='opacity:.65;font-size:.85rem'>{t['subtitle']}</span>{score}",
                            unsafe_allow_html=True)
                st.button("▶️ Ашылған" if active else "Ашу / Открыть", key=f"tr_{t['file']}",
                          type="primary" if active else "secondary", width="stretch",
                          on_click=lambda f=t["file"]: st.session_state.update(trainer_open=f))
    current = st.session_state.get("trainer_open")
    if not current:
        st.info("👆 Тақырыпты таңдаңыз · Выберите тему тренажёра")
        trainer_history(my)
        return
    t = next(x for x in trainers.TRAINERS if x["file"] == current)
    html, rel = trainers.load(t["file"], APP_DIR)
    st.subheader(f"{t['icon']} {t['title']}")
    if html is None:
        st.error(f"Файл `{t['file']}` не найден в репозитории портала. Загрузите его в тот же репозиторий, "
                 "где лежит app.py (в корень или в любую папку, например `trainers/`), и перезапустите приложение.")
        return
    c1, c2 = st.columns([3, 1])
    min_h = c1.select_slider("Минимальная высота окна", [500, 650, 800, 1000, 1200], value=800, key="tr_height")
    c2.download_button("⬇️ Скачать / открыть отдельно", html.encode("utf-8"), t["file"], "text/html",
                       width="stretch")
    if is_student:
        st.caption("💾 Нәтижең автоматты түрде сенің профиліңе сақталады · Результат сохраняется в твой профиль автоматически")
    else:
        st.caption(f"Файл: `{rel}` · Результаты сохраняются только для учеников.")

    value = trainer_component.get(t["file"], html)(min_height=min_h, key=f"trainer_{t['file']}", default=None)

    if is_student and isinstance(value, dict) and value.get("total"):
        sig = f"{value.get('attempt')}|{value.get('ts')}"
        if st.session_state.get("trainer_saved_sig") != sig:
            try:
                tutor.save_trainer_result(store, user, t, value)
                st.session_state.trainer_saved_sig = sig
                st.toast(f"💾 Сақталды: {value['correct']}/{value['total']} ({value.get('percent')}%)")
            except Exception as e:  # noqa: BLE001
                st.error(f"Не удалось сохранить результат: {e}")
        st.success(f"💾 Соңғы сақталған нәтиже: **{value['correct']}/{value['total']}** ({value.get('percent')}%)")

    if is_student:
        with st.expander("✍️ Нәтижені қолмен енгізу · Ввести результат вручную"):
            st.caption("Если тренажёр не передал результат автоматически — введи то, что он показал.")
            with st.form(f"manual_{t['file']}", clear_on_submit=True):
                m1, m2 = st.columns(2)
                correct = m1.number_input("Дұрыс жауаптар · Правильных", min_value=0, step=1, value=0)
                total = m2.number_input("Барлығы · Всего", min_value=1, step=1, value=10)
                note = st.text_input("Түсініктеме · Комментарий")
                if st.form_submit_button("💾 Сақтау · Сохранить", type="primary"):
                    if correct > total:
                        st.error("Правильных не может быть больше, чем всего.")
                    else:
                        tutor.save_trainer_result(store, user, t, {"correct": correct, "total": total, "details": note,
                                                                   "attempt": f"manual_{pd.Timestamp.now().value}"},
                                                  source="manual")
                        st.success("Сақталды!")
        trainer_history(tutor.trainer_results_df(store, student_id=user["id"]))


def load_pygame_games(version: str):
    """Без кэша: файлы ищутся заново при каждом открытии (4 небольших файла — это быстро).
    Раньше кэш мог запомнить «файл не найден» и не видеть файлы, загруженные позже."""
    games = []
    for g in pygame_lab.GAMES:
        p = trainers.find_file(g["file"], APP_DIR)
        item = {k: g[k] for k in ("icon", "title", "desc", "file")}
        if p is None:
            item.update(code="", has_tick=False, error=f"{g['file']} файлы репозиторийде табылмады")
        else:
            t = pygame_lab.transform(p.read_text(encoding="utf-8", errors="replace"))
            item.update(code=t["code"], has_tick=t["has_tick"], error=t["error"])
        games.append(item)
    return games


@st.cache_resource
def _declare_pygame(path: str):
    import streamlit.components.v1 as components
    return components.declare_component("pm_pygame_runner", path=path)


def pygame_component():
    folder = APP_DIR / "core" / "pygame_runner"
    if not (folder / "index.html").is_file():
        return None
    return _declare_pygame(str(folder))


def pygame_page(user):
    st.subheader("🎮 Pygame ойын")
    st.caption("Төрт сурет — әрқайсысы спрайт. «▶ Қозғалту» батырмасын бас, ◀ / ▶ — жылдамдық. "
               "Төменде өз кодыңды жаз: бағдарлама оны тексеріп, нәтижені профиліңе сақтайды.")
    is_student = user["role"] == "student"
    me = store.get("users", user["id"]) or user
    if "pg_code" not in st.session_state:
        st.session_state.pg_code = me.get("pygame_code") or pygame_lab.TEMPLATE

    games = load_pygame_games(CODE_VERSION)
    code = st.session_state.pg_code
    tr = pygame_lab.transform(code)
    chk = st.session_state.get("pg_check")

    runner = pygame_component()
    if runner is None:
        st.error("Файл `core/pygame_runner/index.html` серверде табылмады. GitHub-қа архивтегі "
                 "`core/pygame_runner` папкасын толығымен жүктеңіз, сосын Manage app → Reboot app.")
        return
    value = runner(
        games=games, student_code=tr["code"], student_has_tick=tr["has_tick"], student_error=tr["error"],
        check={"nonce": chk["nonce"], "code": chk["code_t"], "has_tick": chk["has_tick"]} if chk and not chk.get("done") else None,
        key="pygame_runner", default=None)

    st.markdown("#### 🧑‍💻 Өз кодың")
    st.text_area("Python / Pygame коды", key="pg_code", height=420, label_visibility="collapsed")
    b1, b2, b3 = st.columns([1.2, 1.2, 3])
    if b1.button("✅ Тексеру", type="primary"):
        code = st.session_state.pg_code
        static = pygame_lab.static_check(code)
        t = pygame_lab.transform(code)
        nonce = f"{pd.Timestamp.now().value}"
        st.session_state.pg_check = {"nonce": nonce, "static": static, "code": code, "code_t": t["code"],
                                     "has_tick": t["has_tick"], "done": False}
        store.update("users", user["id"], {"pygame_code": code})
        if not t["code"]:      # синтаксис қатесі — браузерде іске қоспаймыз
            st.session_state.pg_check["dyn"] = {"error": t["error"], "distinct": 0}
            finish_pygame_check(user, is_student)
        st.rerun()
    b2.button("↺ Үлгі код", on_click=lambda: st.session_state.update(pg_code=pygame_lab.TEMPLATE))
    b3.caption("Кодты өзгерткен соң Ctrl+Enter бас (немесе ұяшықтан тыс жерді шерт), сосын жоғарыдағы "
               "«▶ Іске қосу» немесе «✅ Тексеру».")

    chk = st.session_state.get("pg_check")
    if chk and not chk.get("done"):
        if isinstance(value, dict) and value.get("nonce") == chk["nonce"]:
            chk["dyn"] = value
            finish_pygame_check(user, is_student)
        else:
            st.info("🔎 Код браузерде тексерілуде… (Pygame алғаш жүктелгенде ұзағырақ)")
    chk = st.session_state.get("pg_check")
    if chk and chk.get("done"):
        show_pygame_result(chk)

    if is_student:
        hist = tutor.trainer_results_df(store, student_id=user["id"])
        hist = hist[hist["trainer"] == pygame_lab.TRAINER["file"]] if not hist.empty else hist
        if not hist.empty:
            with st.expander(f"📈 Менің тексерулерім ({len(hist)})"):
                st.dataframe(trainer_attempts_table(hist), hide_index=True, width="stretch")


def finish_pygame_check(user, is_student):
    chk = st.session_state.pg_check
    res = pygame_lab.score(chk["static"], chk.get("dyn") or {})
    chk.update(result=res, done=True)
    if is_student and res["total"] and not chk["static"].get("error"):
        # күніне бір жазба: ең жақсы нәтиже сақталады, тексеру саны санайды
        attempt = f"pg_{journal.today()}"
        prev = store.get("trainer_results", f"tr_{user['id']}_{attempt}")
        checks = (prev or {}).get("checks", 0) + 1
        if prev is None or res["percent"] >= prev.get("percent", 0):
            failed = [label for _, label, ok in res["items"] if ok is False]
            doc = tutor.save_trainer_result(store, user, pygame_lab.TRAINER, {
                "attempt": attempt, "correct": res["passed"], "total": res["total"],
                "details": ("Орындалмады: " + "; ".join(failed)) if failed else "Барлық талап орындалды"})
            store.update("trainer_results", doc["id"], {"code": chk["code"][:20000], "checks": checks})
            chk["saved"] = True
        else:
            store.update("trainer_results", prev["id"], {"checks": checks})
            chk["saved_best"] = prev.get("percent")


def show_pygame_result(chk):
    res = chk["result"]
    pct = res["percent"]
    (st.success if pct >= 85 else st.warning if pct >= 50 else st.error)(
        f"Нәтиже: **{res['passed']}/{res['total']}** ({pct}%)" + (" · 💾 профиліңе сақталды" if chk.get("saved") else "")
        + (f" · бүгінгі ең жақсы нәтижең сақталған: {chk['saved_best']}%" if chk.get("saved_best") is not None else ""))
    if chk["static"].get("error"):
        st.caption("Синтаксис қатесі бар код бағаланбайды және сақталмайды — алдымен қатені түзет.")
    dyn = chk.get("dyn") or {}
    if dyn.get("load_error"):
        st.caption("⚠️ Браузерде Pygame жүктелмеді, сондықтан тек код құрылымы тексерілді: " + dyn["load_error"])
    elif dyn.get("error"):
        st.error(dyn["error"])
    rows = []
    for key, label, ok in res["items"]:
        rows.append({"": "✅" if ok else ("⏺" if ok is None else "❌"), "Талап": label,
                     "Кеңес": "" if ok or ok is None else pygame_lab.HINTS.get(key, "")})
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")


def trainer_history(df):
    if df.empty:
        return
    st.markdown("#### 📈 Менің нәтижелерім · Мои результаты")
    st.dataframe(tutor.trainer_summary(df), hide_index=True, width="stretch",
                 column_config={"Лучший, %": st.column_config.ProgressColumn(min_value=0, max_value=100, format="%d%%")})
    with st.expander("Все попытки"):
        st.dataframe(trainer_attempts_table(df), hide_index=True, width="stretch")


def trainer_attempts_table(df):
    src = {"auto": "авто", "api": "тренажёр", "manual": "вручную"}
    return pd.DataFrame({
        "Дата": df["created_at"].dt.tz_convert("Asia/Almaty").dt.strftime("%Y-%m-%d %H:%M"),
        "Ученик": df["student_name"], "Тренажёр": df["title"],
        "Результат": df["correct"].astype(str) + "/" + df["total"].astype(str),
        "%": df["percent"], "Минут": (df["seconds"] / 60).round(1),
        "Источник": df["source"].map(src).fillna(df["source"]), "Детали": df["details"]})


def class_trainer_section(cls):
    df = tutor.trainer_results_df(store, class_id=cls["id"])
    st.subheader("🧪 Digital Auditor: тренажёры класса")
    if df.empty:
        st.info("Ученики класса ещё не проходили тренажёры.")
        return
    pivot = df.pivot_table(index="student_name", columns="title", values="percent", aggfunc="max")
    fig = px.imshow(pivot, text_auto=".0f", color_continuous_scale="RdYlGn", zmin=0, zmax=100, aspect="auto",
                    title="Лучший результат ученика по каждому тренажёру (%)")
    fig.update_layout(height=140 + 35 * len(pivot))
    st.plotly_chart(fig, width="stretch")
    with st.expander("Все попытки класса"):
        table = trainer_attempts_table(df)
        st.dataframe(table, hide_index=True, width="stretch")
        st.download_button("⬇️ Скачать (CSV)", table.to_csv(index=False).encode("utf-8-sig"),
                           f"trainers_{cls['name']}.csv", "text/csv")


# ---------------- администратор ----------------

def admin_users():
    st.subheader("👥 Все пользователи")
    users = store.all("users")
    classes = {c["id"]: c for c in store.all("classes")}
    roles = {"admin": "Администратор", "teacher": "Учитель", "student": "Ученик"}
    role_filter = st.multiselect("Роль", list(roles.values()), default=list(roles.values()))
    rows = [{"ФИО": u["full_name"], "Логин": u["username"], "Роль": roles.get(u["role"], u["role"]),
             "Класс": classes.get(u.get("class_id"), {}).get("name", "—"),
             "Этап": u.get("current_stage", "—") if u["role"] == "student" else "—",
             "XP": u.get("xp", 0), "Создан": u["created_at"][:10]}
            for u in users if roles.get(u["role"]) in role_filter]
    st.dataframe(pd.DataFrame(rows), hide_index=True, width="stretch")
    c = st.columns(3)
    c[0].metric("Учителей", sum(u["role"] == "teacher" for u in users))
    c[1].metric("Учеников", sum(u["role"] == "student" for u in users))
    c[2].metric("Классов", len(classes))

    others = {f"{u['full_name']} ({u['username']}, {roles.get(u['role'])})": u for u in users if u["role"] != "admin"}
    if not others:
        return
    st.subheader("⚙️ Управление пользователем")
    user = others[st.selectbox("Пользователь", list(others))]
    t1, t2, t3 = st.tabs(["🔑 Сбросить пароль", "🔁 Роль и класс", "🗑️ Удалить"])
    with t1:
        new_pw = st.text_input("Новый пароль", type="password", key="adm_pw")
        if st.button("Сбросить пароль"):
            err = auth.change_password(store, user["id"], new_pw)
            st.error(err) if err else st.success(f"Пароль для «{user['username']}» изменён. Сообщите его пользователю.")
    with t2:
        new_role = st.selectbox("Роль", ["student", "teacher"], index=0 if user["role"] == "student" else 1,
                                format_func=lambda r: roles[r])
        cls_opts = {"—": None, **{f"{c['name']} · {c['join_code']}": cid for cid, c in classes.items()}}
        cur = next((k for k, v in cls_opts.items() if v == user.get("class_id")), "—")
        new_cls = st.selectbox("Класс ученика", list(cls_opts), index=list(cls_opts).index(cur))
        if st.button("Сохранить изменения"):
            store.update("users", user["id"], {"role": new_role})
            if new_role == "student" and cls_opts[new_cls]:
                tutor.move_student(store, store.get("users", user["id"]), cls_opts[new_cls])
            elif new_role != "student":
                store.update("users", user["id"], {"class_id": None})
            st.success("Сохранено")
    with t3:
        st.warning("Удаляется аккаунт и все его задания, решения и достижения.")
        if st.checkbox(f"Да, удалить «{user['username']}»") and st.button("Удалить навсегда", type="primary"):
            for coll in ("tasks", "submissions", "achievements"):
                for d in store.find(coll, student_id=user["id"]):
                    store.delete(coll, d["id"])
            store.delete("users", user["id"])
            st.success("Пользователь удалён")


def admin_classes():
    st.subheader("🏫 Все классы")
    teachers = {u["id"]: u for u in store.find("users", role="teacher")}
    admin = st.session_state.user

    with st.expander("➕ Создать класс", expanded=not store.all("classes")):
        with st.form("admin_new_class", clear_on_submit=True):
            c1, c2 = st.columns(2)
            name = c1.text_input("Название класса", placeholder="9 «Б», 2026–2027")
            t_opts = {f"{t['full_name']} ({t['username']})": tid for tid, t in teachers.items()}
            t_opts[f"Администратор — {admin['full_name']}"] = admin["id"]
            teacher_label = c2.selectbox("Учитель класса", list(t_opts))
            c3, c4 = st.columns(2)
            lang = c3.selectbox("Язык ИИ-наставника", tutor.LANGUAGES)
            age = c4.text_input("Возраст / класс", placeholder="9 класс, 15 лет")
            if st.form_submit_button("Создать класс", type="primary"):
                cls, err = auth.create_class(store, name, t_opts[teacher_label], lang, age)
                if err:
                    st.error(err)
                else:
                    st.session_state.new_class_code = (cls["name"], cls["join_code"])
                    st.rerun()
    if st.session_state.get("new_class_code"):
        n, code = st.session_state.new_class_code
        st.success(f"✅ Класс «{n}» создан. Код для регистрации учеников: **{code}**")
        st.markdown(f"<div style='font-size:2.2rem;font-weight:700;letter-spacing:.3rem'>{code}</div>",
                    unsafe_allow_html=True)
        st.caption("Новые ученики: «Регистрация ученика» → вводят этот код. Ученики с аккаунтом: "
                   "в меню слева «🏫 Вступить в класс по коду». Или переведите их ниже.")

    classes = store.all("classes")
    if not classes:
        st.info("Классов пока нет.")
        return
    rows = []
    for c in classes:
        df = tutor.submissions_df(store, class_id=c["id"])
        studs = store.find("users", class_id=c["id"], role="student")
        rows.append({"Класс": c["name"], "Код": c["join_code"],
                     "Учитель": teachers.get(c["teacher_id"], {}).get("full_name", "—"),
                     "Учеников": len(studs),
                     "Средний этап": round(sum(s.get("current_stage", 1) for s in studs) / len(studs), 1) if studs else 0,
                     "Решений": len(df), "Средний балл": round(df["score"].mean()) if not df.empty else 0})
    summary = pd.DataFrame(rows)
    st.dataframe(summary, hide_index=True, width="stretch")
    if summary["Учеников"].sum():
        fig = px.bar(summary, x="Класс", y="Средний балл", color="Средний этап", title="Сравнение классов",
                     range_y=[0, 100])
        st.plotly_chart(fig, width="stretch")
    st.download_button("⬇️ Скачать сводку (CSV)", summary.to_csv(index=False).encode("utf-8-sig"),
                       "school_summary.csv", "text/csv")
    st.subheader("👥 Перевести учеников в другой класс")
    st.caption("История ученика (задания, оценки, журнал, тренажёры, достижения) переносится вместе с ним.")
    cl_all = {f"{c['name']} · {c['join_code']}": c for c in classes}
    no_class = [u for u in store.find("users", role="student") if not u.get("class_id")
                or u["class_id"] not in {c["id"] for c in classes}]
    src_opts = list(cl_all) + (["— без класса —"] if no_class else [])
    m1, m2 = st.columns(2)
    src = m1.selectbox("Из класса", src_opts, key="mv_src")
    dst = m2.selectbox("В класс", list(cl_all), index=len(cl_all) - 1, key="mv_dst")
    pool = no_class if src == "— без класса —" else store.find("users", class_id=cl_all[src]["id"], role="student")
    who = {f"{u['full_name']} ({u['username']})": u for u in sorted(pool, key=lambda u: u["full_name"])}
    chosen = st.multiselect("Ученики", list(who), key="mv_who")
    if st.button("Перевести", type="primary", disabled=not chosen):
        if src != "— без класса —" and cl_all[src]["id"] == cl_all[dst]["id"]:
            st.warning("Выберите другой класс.")
        else:
            for k in chosen:
                tutor.move_student(store, who[k], cl_all[dst]["id"])
            st.success(f"✅ Переведено учеников: {len(chosen)} → «{cl_all[dst]['name']}»")

    if teachers:
        st.subheader("🔁 Передать класс другому учителю")
        cl = {f"{c['name']} · {c['join_code']}": c for c in classes}
        c_sel = cl[st.selectbox("Класс", list(cl))]
        t_opts = {f"{t['full_name']} ({t['username']})": tid for tid, t in teachers.items()}
        t_sel = st.selectbox("Новый учитель", list(t_opts))
        if st.button("Передать"):
            store.update("classes", c_sel["id"], {"teacher_id": t_opts[t_sel]})
            st.success("Класс передан")


def admin_settings(admin):
    st.subheader("🔑 Безопасность и настройки")
    st.write(f"Код для регистрации учителей: `{secret('TEACHER_CODE', 'TEACHER-2026')}`")
    st.write(f"ИИ: **{ai.provider + ' / ' + ai.model if ai.enabled else 'не подключён (офлайн-режим)'}** · "
             f"Хранилище: **{store.name}**")
    if st.button("🗄️ Проверить хранилище"):
        try:
            counts = {c: len(store.all(c)) for c in COLLECTIONS}
            st.success(f"✅ {store.name}" + (f" · проект `{store.project_id}`" if getattr(store, "project_id", "") else "")
                       + (f" · база `{store.database_id}`" if getattr(store, "database_id", "") else ""))
            st.dataframe(pd.DataFrame([{"Коллекция": k, "Записей": v} for k, v in counts.items()]),
                         hide_index=True)
            if isinstance(store, FirestoreStore):
                st.caption(f"Прочитано документов из Firestore с момента запуска сервера: {store.reads} "
                           "(бесплатно — 50 000 в день; данные кэшируются в памяти).")
            else:
                st.warning("Используется SQLite: на Streamlit Cloud файл базы стирается при перезапуске. "
                           "Подключите Firebase, чтобы журнал и результаты не пропадали.")
        except Exception as e:  # noqa: BLE001
            st.error(f"❌ Ошибка хранилища: {e}")
    if isinstance(store, FirestoreStore) and st.button("🔄 Перечитать данные из Firebase",
                                                      help="Нужно, только если данные меняли вручную в консоли Firebase"):
        store.refresh()
        st.success("Кэш сброшен — данные будут прочитаны заново.")
    if st.button("🔌 Проверить подключение ИИ"):
        with st.spinner("Отправляю тестовый запрос…"):
            if hasattr(ai, "test"):
                ok, msg = ai.test()
            else:
                ok, msg = False, "Файл core/ai.py устарел — загрузите в GitHub все файлы из нового архива."
        (st.success if ok else st.error)(msg)
    if ADMIN_FROM_SECRETS:
        st.info("Пароль администратора задан в secrets (ADMIN_PASSWORD) — меняйте его там.")
    else:
        if auth.verify_password(auth.DEFAULT_ADMIN_PASSWORD, admin["password_hash"]):
            st.error("Используется пароль по умолчанию — смените его прямо сейчас!")
        with st.form("admin_pw"):
            p1 = st.text_input("Новый пароль администратора", type="password")
            p2 = st.text_input("Повторите пароль", type="password")
            if st.form_submit_button("Сменить пароль", type="primary"):
                if p1 != p2:
                    st.error("Пароли не совпадают")
                else:
                    err = auth.change_password(store, admin["id"], p1)
                    st.error(err) if err else st.success("Пароль изменён")


def admin_app(page):
    admin = refresh_user()
    if page == "👥 Пользователи":
        st.title("Панель администратора")
        admin_users()
    elif page == "🏫 Все классы":
        admin_classes()
    elif page == "🔑 Настройки":
        admin_settings(admin)
    elif page == "💾 Данные":
        teacher_data(admin)
    elif page == "📝 План урока":
        teacher_lesson_plan(admin)
    else:
        cls = pick_class(admin)
        if not cls:
            return
        if page == "📊 Класс":
            teacher_class_analytics(cls)
        elif page == "🎯 Этапы":
            teacher_stage_analytics(cls)
        elif page == "👤 Ученики":
            teacher_student_view(cls)


# ---------------- main ----------------

def main():
    if "user" not in st.session_state:
        auth_page()
        return
    user = st.session_state.user
    with st.sidebar:
        role_label = {"admin": "🛡️ Администратор", "teacher": "👩‍🏫 Учитель"}.get(user["role"], "🎓 Ученик")
        st.markdown(f"## 🐍 PyMentor\n**{user['full_name']}**  \n{role_label}")
        if user["role"] == "admin":
            page = st.radio("Меню", ["👥 Пользователи", "🏫 Все классы", "📊 Класс", "🎯 Этапы", "👤 Ученики",
                                     "📒 Журнал", "📝 План урока", "🧪 Digital Auditor", "💾 Данные", "🔑 Настройки"], key="menu")
        elif user["role"] == "teacher":
            page = st.radio("Меню", ["🏫 Классы", "📒 Журнал", "📊 Класс", "🎯 Этапы", "👤 Ученики", "📝 План урока", "🧪 Digital Auditor",
                             "💾 Данные"],
                            key="menu")
        else:
            page = st.radio("Меню", ["🏠 Мой прогресс", "🧩 Задания", "🧪 Digital Auditor", "📒 Журнал", "🏆 Достижения", "💬 Наставник"],
                            key="menu")
        st.divider()
        st.caption(("🤖 ИИ: " + ai.provider) if ai.enabled else "📚 Офлайн-режим (без ключа ИИ)")
        st.caption(f"💾 {store.name}")
        if user["role"] == "student":
            with st.expander("🏫 Вступить в класс по коду", expanded=not user.get("class_id")):
                code = st.text_input("Код класса", key="join_code_input").strip().upper()
                if st.button("Вступить"):
                    found = store.find("classes", join_code=code)
                    if not found:
                        st.error("Класс с таким кодом не найден.")
                    elif found[0]["id"] == user.get("class_id"):
                        st.info("Вы уже в этом классе.")
                    else:
                        st.session_state.user, _ = tutor.move_student(store, user, found[0]["id"])
                        st.success(f"Вы в классе «{found[0]['name']}»")
                        st.rerun()
        if user["role"] != "admin":
            with st.expander("🔑 Сменить пароль"):
                np1 = st.text_input("Новый пароль", type="password", key="own_pw")
                if st.button("Сменить"):
                    err = auth.change_password(store, user["id"], np1)
                    st.error(err) if err else st.success("Пароль изменён")
        if st.button("Выйти"):
            st.session_state.clear()
            st.rerun()
        author_note()
    if page == "🧪 Digital Auditor":
        digital_auditor_page(user)
    elif page == "📒 Журнал":
        if user["role"] == "student":
            student_journal_page(user)
        else:
            cls = pick_class(user)
            if cls:
                teacher_journal_page(user, cls)
    elif user["role"] == "admin":
        admin_app(page)
    elif user["role"] == "teacher":
        teacher_app(page)
    else:
        student_app(page)


main()
