"""Двусторонний компонент Streamlit для HTML-тренажёра: тренажёр → результат → база ученика."""
import hashlib
import pathlib
import re
import tempfile

import streamlit.components.v1 as components

BRIDGE = (pathlib.Path(__file__).parent / "trainer_bridge.js").read_text(encoding="utf-8")
_CACHE = {}


def inject(html: str) -> str:
    """Вставляет мост в начало <head> (до скриптов тренажёра), чтобы PyMentor.saveResult был доступен."""
    m = re.search(r"<head[^>]*>", html, flags=re.I)
    if m:
        return html[:m.end()] + BRIDGE + html[m.end():]
    m = re.search(r"<html[^>]*>", html, flags=re.I)
    if m:
        return html[:m.end()] + "<head>" + BRIDGE + "</head>" + html[m.end():]
    return BRIDGE + html


def get(file_name: str, html: str):
    digest = hashlib.md5((html + BRIDGE).encode("utf-8")).hexdigest()[:10]
    stem = re.sub(r"[^a-zA-Z0-9_]", "_", file_name.rsplit(".", 1)[0]).lower()
    name = f"pm_trainer_{stem}_{digest}"
    if name not in _CACHE:
        folder = pathlib.Path(tempfile.gettempdir()) / "pymentor_trainers" / name
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "index.html").write_text(inject(html), encoding="utf-8")
        _CACHE[name] = components.declare_component(name, path=str(folder))
    return _CACHE[name]
