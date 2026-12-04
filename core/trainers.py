"""Digital Auditor — интерактивные HTML-тренажёры из репозитория."""
import pathlib

TRAINERS = [
    {"icon": "🔢", "title": "Санау жүйесі", "subtitle": "Системы счисления", "file": "sistemy_schisleniya.html"},
    {"icon": "🔄", "title": "Бір өлшемді жиым элементін ауыстыру", "subtitle": "Замена элементов одномерного массива",
     "file": "bir_olshem_elem_auystyru.html"},
    {"icon": "📊", "title": "Бір өлшемді массив практикум", "subtitle": "Практикум: одномерный массив",
     "file": "bir_olshem_massiv_practikum.html"},
    {"icon": "🧮", "title": "Екі өлшемді массив практикум", "subtitle": "Практикум: двумерный массив",
     "file": "eki_olshem_massiv_practikum.html"},
    {"icon": "🎮", "title": "PyGame практикум", "subtitle": "Практикум по PyGame", "file": "PyGame_practikum.html"},
]

SKIP_DIRS = {".git", "__pycache__", ".venv", "venv", "node_modules", ".streamlit"}


def find_file(name: str, base: pathlib.Path):
    """Ищет файл в папке приложения и во всех подпапках (без учёта регистра)."""
    direct = base / name
    if direct.is_file():
        return direct
    target = name.lower()
    suffix = pathlib.Path(name).suffix.lower() or ".html"
    for p in base.rglob("*" + suffix):
        if p.name.lower() == target and not (set(p.relative_to(base).parts[:-1]) & SKIP_DIRS):
            return p
    return None


def load(name: str, base: pathlib.Path):
    p = find_file(name, base)
    if p is None:
        return None, None
    return p.read_text(encoding="utf-8", errors="replace"), p.relative_to(base).as_posix()
