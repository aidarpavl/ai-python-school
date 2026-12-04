# Рисунок 1: Паровозик на координатной сетке
# Паровоз - спрайт, едет вправо, колёса крутятся, из трубы идёт дым.
import math
import random
import pygame

pygame.init()
S = 7                                  # 1 клетка (1 единица) = 7 пикселей
W, H = 130 * S, 80 * S
screen = pygame.display.set_mode((W, H))
pygame.display.set_caption("Паровоз")
clock = pygame.time.Clock()

ORANGE = (232, 192, 130)
BROWN = (160, 80, 50)
GLASS = (180, 225, 230)
WAGON = (170, 200, 228)
WHEEL = (120, 110, 180)
BLACK = (40, 40, 40)
SMOKE = (175, 220, 225)


def world(x, y):
    """Координаты сетки -> пиксели экрана (ось Y вверх)."""
    return int((x + 5) * S), int(H - (y + 5) * S)


def draw_grid():
    screen.fill((245, 245, 240))
    font = pygame.font.SysFont("arial", 14)
    for x in range(0, 121, 5):
        c = (200, 200, 200) if x % 10 else (160, 160, 160)
        pygame.draw.line(screen, c, world(x, 0), world(x, 72))
        if x % 10 == 0:
            screen.blit(font.render(str(x), True, BLACK), (world(x, 0)[0] - 8, world(x, 0)[1] + 5))
    for y in range(0, 73, 5):
        c = (200, 200, 200) if y % 10 else (160, 160, 160)
        pygame.draw.line(screen, c, world(0, y), world(120, y))
        if y % 10 == 0 and y > 0:
            screen.blit(font.render(str(y), True, BLACK), (5, world(0, y)[1] - 8))


class Train(pygame.sprite.Sprite):
    # Спрайт занимает область сетки x: 20..116, y: 10..51
    X0, Y_TOP = 20, 51

    def __init__(self):
        super().__init__()
        self.image = pygame.Surface((96 * S, 41 * S), pygame.SRCALPHA)
        self.rect = self.image.get_rect()
        self.rect.bottomleft = world(20, 10)
        self.x = float(self.rect.x)
        self.speed = 2.0
        self.angle = 0.0

    def p(self, x, y):
        return int((x - self.X0) * S), int((self.Y_TOP - y) * S)

    def box(self, x1, y1, x2, y2, color):
        a, b = self.p(x1, y2), self.p(x2, y1)
        r = pygame.Rect(a, (b[0] - a[0], b[1] - a[1]))
        pygame.draw.rect(self.image, color, r)
        pygame.draw.rect(self.image, BLACK, r, 3)

    def wheel(self, cx, cy):
        c = self.p(cx, cy)
        r = int(3.5 * S)
        pygame.draw.circle(self.image, WHEEL, c, r)
        pygame.draw.circle(self.image, BLACK, c, r, 3)
        for k in range(3):                       # спицы крутятся
            a = self.angle + k * math.pi / 3
            dx, dy = math.cos(a) * (r - 3), math.sin(a) * (r - 3)
            pygame.draw.line(self.image, BLACK, (c[0] - dx, c[1] - dy), (c[0] + dx, c[1] + dy), 2)

    def redraw(self):
        self.image.fill((0, 0, 0, 0))
        self.box(26, 35, 31, 50, BROWN)          # труба
        self.box(20, 20, 45, 35, ORANGE)         # корпус
        self.box(45, 20, 65, 50, ORANGE)         # кабина
        self.box(50, 35, 60, 45, GLASS)          # окно
        pygame.draw.line(self.image, BLACK, self.p(65, 25), self.p(70, 25), 4)  # сцепка
        self.box(70, 20, 115, 44, WAGON)         # вагон
        for x in (30, 55, 75, 85, 100, 110):
            self.wheel(x, 15)

    def chimney_top(self):
        return self.rect.x + (28.5 - self.X0) * S, self.rect.y + (self.Y_TOP - 50) * S

    def update(self):
        self.x += self.speed
        if self.x > W:                           # уехал за край - появляется слева
            self.x = -self.rect.width
        self.rect.x = int(self.x)
        self.angle += self.speed / (3.5 * S)     # колёса крутятся в такт движению
        self.redraw()


class Smoke(pygame.sprite.Sprite):
    def __init__(self, pos):
        super().__init__()
        self.x, self.y = pos
        self.r = 1.5 * S
        self.life = 255
        self.image = pygame.Surface((1, 1))
        self.rect = self.image.get_rect()

    def update(self):
        self.y -= 1.2
        self.x += random.uniform(-0.3, 1.0)
        self.r += 0.25
        self.life -= 2.5
        if self.life <= 0:
            self.kill()
            return
        size = int(self.r * 2) + 4
        self.image = pygame.Surface((size, size), pygame.SRCALPHA)
        pygame.draw.circle(self.image, (*SMOKE, int(self.life)), (size // 2, size // 2), int(self.r))
        pygame.draw.circle(self.image, (60, 60, 60, int(self.life)), (size // 2, size // 2), int(self.r), 2)
        self.rect = self.image.get_rect(center=(int(self.x), int(self.y)))


train = Train()
all_sprites = pygame.sprite.Group(train)
smoke = pygame.sprite.Group()
timer = 0

running = True
while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_RIGHT:
                train.speed = min(train.speed + 0.5, 8)
            elif event.key == pygame.K_LEFT:
                train.speed = max(train.speed - 0.5, 0)

    timer += 1
    if timer % 18 == 0 and train.speed > 0:
        smoke.add(Smoke(train.chimney_top()))

    all_sprites.update()
    smoke.update()

    draw_grid()
    all_sprites.draw(screen)
    smoke.draw(screen)
    pygame.display.flip()
    clock.tick(60)

pygame.quit()
