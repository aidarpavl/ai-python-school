"""Pygame ойын: 4 анимацияланған сурет + оқушының өз коды (браузерде Pyodide арқылы іске қосылады).

transform()     — кодты браузерге бейімдейді (жол нөмірлері сақталады): ойын циклі await арқылы кадр сайын
                  браузерге басқаруды қайтарады, әйтпесе бет қатып қалады.
static_check()  — оқушы кодын серверде талдау (AST): Sprite класы, update(), қозғалыс, Group, ойын циклі…
score()         — статикалық + браузердегі (динамикалық) тексеру нәтижесі.
"""
import ast

GAMES = [
    {"file": "1_poezd.py", "icon": "🚂", "title": "Паровоз", "desc": "Паровоз жүреді, дөңгелектер айналады, мұржадан түтін шығады."},
    {"file": "2_naezdnik.py", "icon": "🏇", "title": "Шабандоз", "desc": "Бала атпен шабады: аяқтар қозғалады, дене тербеледі."},
    {"file": "3_kon_na_lugu.py", "icon": "🐴", "title": "Шалғындағы ат", "desc": "Ат жүреді, бұлттар қалқиды, күн айналады, бала қол бұлғайды."},
    {"file": "4_mashina.py", "icon": "🚗", "title": "Машина", "desc": "Машина жолмен жүреді, дөңгелектер айналады, төбелер қозғалады."},
]

TRAINER = {"file": "pygame_own_code", "title": "Pygame ойын: өз кодым"}

TEMPLATE = '''# Өз Pygame ойыныңды жаз: кемінде бір спрайт қозғалуы керек!
import pygame

pygame.init()
W, H = 800, 400
screen = pygame.display.set_mode((W, H))
clock = pygame.time.Clock()


class Ball(pygame.sprite.Sprite):
    def __init__(self):
        super().__init__()
        self.image = pygame.Surface((60, 60), pygame.SRCALPHA)
        pygame.draw.circle(self.image, (230, 80, 60), (30, 30), 30)
        self.rect = self.image.get_rect(center=(100, H // 2))
        self.speed = 4

    def update(self):
        # ТАПСЫРМА: допты оңға жылжыт (self.rect.x өзгерт),
        # экран шетінен шыққанда сол жақтан қайта шығар.
        pass


ball = Ball()
sprites = pygame.sprite.Group(ball)

running = True
while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
    sprites.update()
    screen.fill((200, 230, 255))
    sprites.draw(screen)
    pygame.display.flip()
    clock.tick(60)

pygame.quit()
'''

TICK_NAMES = ("tick", "tick_busy_loop")
PROTECTED = {"update", "draw", "__init__", "kill", "add", "remove"}  # pygame өзі шақыратын әдістер


# ---------------- көмекшілер ----------------

def _src(node) -> str:
    try:
        return ast.unparse(node)
    except Exception:  # noqa: BLE001
        return ""


def _is_tick(call):
    return isinstance(call.func, ast.Attribute) and call.func.attr in TICK_NAMES


def _is_flip(call):
    f = call.func
    return (isinstance(f, ast.Attribute) and f.attr in ("flip", "update")
            and _src(f.value) in ("pygame.display", "display"))


def _call_name(call):
    f = call.func
    if isinstance(f, ast.Name):
        return f.id
    if isinstance(f, ast.Attribute):
        return f.attr
    return None


def _char_col(line: str, byte_col: int) -> int:
    """AST береді UTF-8 байт ығысуы; кириллица болғанда символ ығысуына айналдырамыз."""
    return len(line.encode("utf-8")[:byte_col].decode("utf-8", errors="ignore"))


# ---------------- браузерге бейімдеу ----------------

def transform(src: str) -> dict:
    """Кодты Pyodide-та жүретіндей етеді, жол нөмірлерін өзгертпей.
    clock.tick(60)          -> (await _pmrt.tick_on(clock.tick(60)))
    pygame.display.flip()   -> (await _pmrt.flip(pygame.display.flip()))
    ойын циклі бар функция  -> async def, оны шақыру -> (await f())
    Қайтарады: {"code", "has_tick", "error"}."""
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        return {"code": "", "has_tick": False, "error": f"Синтаксис қатесі: {e.lineno}-жол: {e.msg}"}
    funcs = [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)]
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    has_tick = any(_is_tick(c) for c in calls)

    converted, changed = set(), True
    while changed:
        changed = False
        for fn in funcs:
            if fn.name in converted or fn.name in PROTECTED:
                continue
            inner = [c for c in ast.walk(fn) if isinstance(c, ast.Call)]
            if any(_is_tick(c) or _is_flip(c) or _call_name(c) in converted for c in inner):
                converted.add(fn.name)
                changed = True

    lines = src.split("\n")
    inserts = {}  # (line, char_col) -> list of (order, text)

    def add(lineno, byte_col, order, text):
        line = lines[lineno - 1]
        inserts.setdefault((lineno, _char_col(line, byte_col)), []).append((order, text))

    for fn in funcs:
        if fn.name in converted:
            add(fn.lineno, fn.col_offset, 0, "async ")
    for c in calls:
        if c.end_lineno is None:
            continue
        span = (c.end_lineno - c.lineno) * 10_000 + (c.end_col_offset - c.col_offset)
        if _is_tick(c):
            pre = "(await _pmrt.tick_on("
            post = "))"
        elif _is_flip(c):
            pre, post = "(await _pmrt.flip(", "))"
        elif _call_name(c) in converted:
            pre, post = "(await ", ")"
        else:
            continue
        add(c.lineno, c.col_offset, -span, pre)          # сыртқысы бірінші
        add(c.end_lineno, c.end_col_offset, span, post)  # іштегісі бірінші жабылады

    for (lineno, col) in sorted(inserts, reverse=True):
        parts = [t for _, t in sorted(inserts[(lineno, col)], key=lambda x: x[0])]
        line = lines[lineno - 1]
        lines[lineno - 1] = line[:col] + "".join(parts) + line[col:]
    code = "\n".join(lines)
    try:
        compile(code, "<exec>", "exec", flags=ast.PyCF_ALLOW_TOP_LEVEL_AWAIT)
    except SyntaxError as e:
        return {"code": "", "has_tick": has_tick,
                "error": f"Кодты браузерде іске қосу мүмкін емес ({e.lineno}-жол): ойын циклін "
                         "update()/draw() ішіне немесе lambda ішіне жазба."}
    return {"code": code, "has_tick": has_tick, "error": None}


# ---------------- статикалық тексеру ----------------

def _sprite_classes(tree):
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.ClassDef) and any(_src(b) in ("pygame.sprite.Sprite", "sprite.Sprite", "Sprite")
                                               for b in n.bases):
            out.append(n)
    return out


def _method(cls, name):
    return next((m for m in cls.body if isinstance(m, ast.FunctionDef) and m.name == name), None)


def _assigns_self_attr(node, attrs):
    for n in ast.walk(node):
        targets = n.targets if isinstance(n, ast.Assign) else [n.target] if isinstance(n, (ast.AnnAssign, ast.AugAssign)) else []
        for t in targets:
            if isinstance(t, ast.Attribute) and _src(t.value) == "self" and t.attr in attrs:
                return True
    return False


def _has_motion(fn):
    """update() ішінде орын өзгереді ме: self.rect.x += …, self.x -= …, self.rect.move_ip(…) т.с.с."""
    for n in ast.walk(fn):
        if isinstance(n, (ast.AugAssign, ast.Assign)):
            targets = [n.target] if isinstance(n, ast.AugAssign) else n.targets
            for t in targets:
                s = _src(t)
                if s.startswith("self.") and s not in ("self.image",):
                    return True
        if isinstance(n, ast.Call) and _src(n.func).startswith("self.rect.move"):
            return True
    return False


CHECKS = [
    ("import", "pygame импортталған"),
    ("sprite_class", "pygame.sprite.Sprite-тен мұраланған класс бар"),
    ("super_init", "__init__ ішінде super().__init__() шақырылған"),
    ("image_rect", "self.image және self.rect анықталған"),
    ("update", "Спрайтта update() әдісі бар (бос емес)"),
    ("motion", "update() ішінде спрайт орнын өзгертеді (қозғалыс)"),
    ("group", "pygame.sprite.Group қолданылған"),
    ("loop", "Ойын циклі: while + pygame.event.get() + QUIT"),
    ("draw", "Спрайттар салынады: group.draw(screen) және display.flip()/update()"),
    ("tick", "Кадр жиілігі: clock.tick(...)"),
]
DYN_CHECKS = [
    ("runs", "Код браузерде қатесіз іске қосылды"),
    ("animated", "Экранда анимация бар (кадрлар өзгереді)"),
    ("sprites_live", "Спрайттар жасалды және update() кадр сайын шақырылды"),
]
HINTS = {
    "import": "Бірінші жолға import pygame жаз.",
    "sprite_class": "class Menin(pygame.sprite.Sprite): деп класс жаса.",
    "super_init": "__init__ ішінде бірінші болып super().__init__() шақыр.",
    "image_rect": "__init__ ішінде self.image = pygame.Surface(...) және self.rect = self.image.get_rect() жаз.",
    "update": "Класқа def update(self): әдісін қос, ішіне pass емес, нақты код жаз.",
    "motion": "update() ішінде мысалы self.rect.x += self.speed жаз.",
    "group": "sprites = pygame.sprite.Group(menin_sprite) жаса.",
    "loop": "while running: ішінде for event in pygame.event.get(): және pygame.QUIT тексер.",
    "draw": "Циклде sprites.draw(screen) және pygame.display.flip() шақыр.",
    "tick": "Цикл соңында clock.tick(60) жаз.",
    "runs": "Қате мәтінін оқы: қай жолда екенін тап және түзет.",
    "animated": "Спрайт орны әр кадрда өзгеретінін тексер (update + sprites.update()).",
    "sprites_live": "Циклде sprites.update() шақырылып тұрғанын тексер.",
}


def static_check(src: str) -> dict:
    """{key: bool} + 'error' (синтаксис қатесі болса)."""
    res = {k: False for k, _ in CHECKS}
    try:
        tree = ast.parse(src)
    except SyntaxError as e:
        res["error"] = f"Синтаксис қатесі: {e.lineno}-жол: {e.msg}"
        return res
    res["error"] = None
    res["import"] = any(
        (isinstance(n, ast.Import) and any(a.name == "pygame" for a in n.names))
        or (isinstance(n, ast.ImportFrom) and (n.module or "").startswith("pygame"))
        for n in ast.walk(tree))
    classes = _sprite_classes(tree)
    res["sprite_class"] = bool(classes)
    for cls in classes:
        init, upd = _method(cls, "__init__"), _method(cls, "update")
        if init and any(isinstance(c, ast.Call) and _src(c.func) in ("super().__init__", "pygame.sprite.Sprite.__init__",
                                                                       "Sprite.__init__")
                        for c in ast.walk(init)):
            res["super_init"] = True
        if _assigns_self_attr(cls, {"image"}) and _assigns_self_attr(cls, {"rect"}):
            res["image_rect"] = True
        if upd and not all(isinstance(s, (ast.Pass, ast.Expr)) and (isinstance(s, ast.Pass) or isinstance(getattr(s, "value", None), ast.Constant))
                           for s in upd.body):
            res["update"] = True
            if _has_motion(upd):
                res["motion"] = True
    calls = [n for n in ast.walk(tree) if isinstance(n, ast.Call)]
    res["group"] = any(_src(c.func) in ("pygame.sprite.Group", "sprite.Group", "Group",
                                        "pygame.sprite.RenderUpdates", "pygame.sprite.LayeredUpdates")
                       for c in calls)
    for w in (n for n in ast.walk(tree) if isinstance(n, ast.While)):
        inner = list(ast.walk(w))
        if (any(isinstance(c, ast.Call) and _src(c.func) in ("pygame.event.get", "event.get") for c in inner)
                and any(isinstance(a, ast.Attribute) and a.attr == "QUIT" for a in inner)):
            res["loop"] = True
    res["draw"] = (any(isinstance(c.func, ast.Attribute) and c.func.attr == "draw" and _src(c.func.value) != "pygame"
                       and not _src(c.func.value).startswith("pygame.draw") for c in calls)
                   and any(_is_flip(c) for c in calls))
    res["tick"] = any(_is_tick(c) for c in calls)
    return res


def dynamic_result(dyn: dict) -> dict:
    """Браузерден келген есепті тексеру пункттеріне айналдыру."""
    if not dyn or dyn.get("load_error"):
        return {}
    return {
        "runs": not dyn.get("error"),
        "animated": (dyn.get("distinct") or 0) >= 3,
        "sprites_live": (dyn.get("sprites") or 0) >= 1 and (dyn.get("updates") or 0) >= 10,
    }


def score(static: dict, dyn: dict) -> dict:
    items = [(k, label, bool(static.get(k))) for k, label in CHECKS]
    d = dynamic_result(dyn)
    for k, label in DYN_CHECKS:
        items.append((k, label, d.get(k) if d else None))  # None = тексерілмеді
    checked = [ok for _, _, ok in items if ok is not None]
    passed = sum(1 for ok in checked if ok)
    return {"items": items, "passed": passed, "total": len(checked),
            "percent": round(100 * passed / len(checked)) if checked else 0,
            "browser_checked": bool(d)}
