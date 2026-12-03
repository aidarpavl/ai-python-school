"""Регистрация и вход: пароли хранятся как PBKDF2-SHA256 с солью."""
import hashlib
import hmac
import os
import random
import string


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, 200_000)
    return salt.hex() + "$" + dk.hex()


def verify_password(password: str, stored: str) -> bool:
    try:
        salt_hex, dk_hex = stored.split("$")
    except ValueError:
        return False
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt_hex), 200_000)
    return hmac.compare_digest(dk.hex(), dk_hex)


def join_code() -> str:
    return "".join(random.choices(string.ascii_uppercase + string.digits, k=6))


def unique_join_code(store) -> str:
    while True:
        code = join_code()
        if not store.find("classes", join_code=code):
            return code


def create_class(store, name, teacher_id, language="Русский", age=""):
    name = (name or "").strip()
    if not name:
        return None, "Укажите название класса."
    return store.insert("classes", {"name": name, "teacher_id": teacher_id, "join_code": unique_join_code(store),
                                    "language": language, "age": age or "школьники 12-17 лет"}), None


def register(store, username, password, full_name, role, class_code=None, teacher_code=None,
             required_teacher_code=None):
    username = username.strip().lower()
    if len(username) < 3 or len(password) < 6:
        return None, "Логин — минимум 3 символа, пароль — минимум 6."
    if store.find("users", username=username):
        return None, "Такой логин уже занят."
    class_id = None
    if role == "teacher":
        if required_teacher_code and teacher_code != required_teacher_code:
            return None, "Неверный код учителя (выдаёт администратор школы)."
    else:
        cls = store.find("classes", join_code=(class_code or "").strip().upper())
        if not cls:
            return None, "Класс с таким кодом не найден. Спросите код у учителя."
        class_id = cls[0]["id"]
    user = store.insert("users", {
        "username": username, "password_hash": hash_password(password),
        "full_name": full_name.strip() or username, "role": role, "class_id": class_id,
        "current_stage": 1, "difficulty": 1, "xp": 0,
        "diagnosed": role != "student",
    })
    return user, None


DEFAULT_ADMIN_LOGIN = "admin"
DEFAULT_ADMIN_PASSWORD = "PyMentor-Admin-2026"


def ensure_admin(store, username=None, password=None):
    """Создаёт администратора при первом запуске.
    Если пароль задан в secrets (ADMIN_PASSWORD) — он главный и синхронизируется при каждом старте.
    Если не задан — используется пароль по умолчанию, который администратор меняет в портале."""
    from_secrets = bool(password)
    username = (username or DEFAULT_ADMIN_LOGIN).strip().lower()
    password = password or DEFAULT_ADMIN_PASSWORD
    found = store.find("users", username=username)
    if not found:
        return store.insert("users", {
            "username": username, "password_hash": hash_password(password),
            "full_name": "Администратор", "role": "admin", "class_id": None,
        })
    admin = found[0]
    fields = {}
    if admin.get("role") != "admin":
        fields["role"] = "admin"
    if from_secrets and not verify_password(password, admin["password_hash"]):
        fields["password_hash"] = hash_password(password)
    return store.update("users", admin["id"], fields) if fields else admin


def change_password(store, user_id, new_password):
    if len(new_password) < 6:
        return "Пароль — минимум 6 символов."
    store.update("users", user_id, {"password_hash": hash_password(new_password)})
    return None


def login(store, username, password):
    found = store.find("users", username=username.strip().lower())
    if found and verify_password(password, found[0]["password_hash"]):
        return found[0]
    return None
