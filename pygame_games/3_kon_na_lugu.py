# Рисунок 3: Конь на лугу, мальчик, дерево, солнце, забор
# Спрайты: конь ходит туда-обратно, облака плывут, солнце вращается, мальчик машет рукой.
import math
import pygame

pygame.init()
W, H = 900, 600
screen = pygame.display.set_mode((W, H))
pygame.display.set_caption("Конь на лугу")
clock = pygame.time.Clock()

SKY = (200, 225, 240)
GRASS = (80, 160, 60)
HORSE = (130, 55, 35)
HORSE_DARK = (85, 35, 25)
WHITE = (240, 235, 220)
WOOD = (220, 140, 90)


def leg(surf, hip, a1, a2, color, length=50, width=12):
    knee = (hip[0] + length * math.sin(a1), hip[1] + length * math.cos(a1))
    hoof = (knee[0] + length * math.sin(a1 + a2), knee[1] + length * math.cos(a1 + a2))
    pygame.draw.line(surf, color, hip, knee, width)
    pygame.draw.line(surf, color, knee, hoof, width - 3)
    pygame.draw.circle(surf, color, (int(knee[0]), int(knee[1])), width // 2)
    # белые "носочки" и копыто
    sock = (knee[0] + 0.7 * (hoof[0] - knee[0]), knee[1] + 0.7 * (hoof[1] - knee[1]))
    pygame.draw.line(surf, WHITE, sock, hoof, width - 2)
    pygame.draw.circle(surf, (120, 60, 50), (int(hoof[0]), int(hoof[1]) + 3), width // 2)


def legs(surf, phase, ox, oy, color, far):
    s = math.pi if far else 0.0          # шаг: дальние ноги в противофазе
    f = phase + s
    leg(surf, (ox + 185, oy + 105), 0.35 * math.sin(f), -0.7 * max(0, math.sin(f + 1.2)), color)
    b = phase + math.pi / 2 + s
    leg(surf, (ox + 70, oy + 100), 0.3 * math.sin(b), 0.6 * max(0, math.sin(b - 1.2)), color)


def draw_horse(surf, phase, ox, oy):
    legs(surf, phase, ox, oy, HORSE_DARK, True)
    sway = 6 * math.sin(phase)
    pygame.draw.polygon(surf, (40, 30, 30), [(ox + 45, oy + 60), (ox + 20 + sway, oy + 110),
                                             (ox + 15 + sway, oy + 180), (ox + 35 + sway, oy + 120),
                                             (ox + 55, oy + 80)])                    # хвост
    pygame.draw.ellipse(surf, HORSE, (ox + 35, oy + 50, 185, 80))                     # туловище
    pygame.draw.polygon(surf, HORSE, [(ox + 170, oy + 65), (ox + 220, oy - 30), (ox + 245, oy - 25),
                                      (ox + 230, oy + 90)])                           # шея
    pygame.draw.polygon(surf, HORSE, [(ox + 218, oy - 28), (ox + 245, oy - 40), (ox + 270, oy + 15),
                                      (ox + 258, oy + 25), (ox + 232, oy + 5)])        # голова
    pygame.draw.polygon(surf, HORSE, [(ox + 233, oy - 35), (ox + 240, oy - 55), (ox + 247, oy - 38)])
    pygame.draw.circle(surf, (20, 10, 10), (ox + 248, oy - 18), 4)
    for i in range(7):                                                                # грива
        pygame.draw.line(surf, (40, 30, 30), (ox + 222 - i * 7, oy - 30 + i * 13),
                         (ox + 212 - i * 7, oy - 32 + i * 13), 6)
    pygame.draw.ellipse(surf, (165, 85, 60), (ox + 120, oy + 60, 60, 30))              # блик
    legs(surf, phase, ox, oy, HORSE, False)


class Horse(pygame.sprite.Sprite):
    def __init__(self):
        super().__init__()
        self.canvas = pygame.Surface((300, 290), pygame.SRCALPHA)
        self.image = self.canvas
        self.rect = self.image.get_rect()
        self.x = 150.0
        self.speed = 1.5
        self.dir = 1                      # 1 - вправо, -1 - влево
        self.phase = 0.0

    def update(self):
        self.x += self.speed * self.dir
        if self.x > 420 or self.x < 60:   # дошёл до края - разворачивается
            self.dir *= -1
        self.phase += 0.08
        self.canvas.fill((0, 0, 0, 0))
        draw_horse(self.canvas, self.phase, 10, 70)
        self.image = self.canvas if self.dir == 1 else pygame.transform.flip(self.canvas, True, False)
        self.rect.topleft = (int(self.x), 230 + int(2 * math.sin(self.phase * 2)))


class Boy(pygame.sprite.Sprite):
    def __init__(self, x, y):
        super().__init__()
        self.image = pygame.Surface((80, 200), pygame.SRCALPHA)
        self.rect = self.image.get_rect(midbottom=(x, y))
        self.t = 0

    def update(self):
        self.t += 0.1
        im = self.image
        im.fill((0, 0, 0, 0))
        pygame.draw.rect(im, (120, 70, 40), (27, 170, 12, 28))                # сапоги
        pygame.draw.rect(im, (120, 70, 40), (42, 170, 12, 28))
        pygame.draw.rect(im, (200, 160, 110), (27, 110, 27, 62))               # брюки
        pygame.draw.rect(im, (240, 240, 245), (25, 55, 31, 58))                # рубашка
        pygame.draw.rect(im, (90, 100, 150), (25, 55, 10, 58))                 # жилет
        pygame.draw.rect(im, (90, 100, 150), (46, 55, 10, 58))
        pygame.draw.line(im, (240, 240, 245), (27, 62), (14, 95), 9)           # левая рука на поясе
        pygame.draw.line(im, (240, 240, 245), (14, 95), (28, 108), 8)
        a = -1.9 + 0.5 * math.sin(self.t * 3)                                  # правая рука машет
        ex, ey = 54 + 22 * math.cos(a + 0.6), 62 + 22 * math.sin(a + 0.6)
        hx, hy = ex + 20 * math.cos(a), ey + 20 * math.sin(a)
        pygame.draw.line(im, (240, 240, 245), (54, 62), (ex, ey), 8)
        pygame.draw.line(im, (245, 200, 165), (ex, ey), (hx, hy), 7)
        pygame.draw.circle(im, (245, 200, 165), (40, 40), 16)                  # голова
        pygame.draw.rect(im, (60, 80, 140), (24, 18, 32, 12), border_radius=4) # фуражка
        pygame.draw.rect(im, (40, 50, 90), (34, 28, 26, 5))
        pygame.draw.circle(im, (220, 50, 50), (44, 18), 4)
        pygame.draw.circle(im, (20, 20, 20), (46, 42), 2)


class Cloud(pygame.sprite.Sprite):
    def __init__(self, x, y, speed):
        super().__init__()
        self.image = pygame.Surface((180, 80), pygame.SRCALPHA)
        for cx, cy, r in [(40, 50, 28), (80, 35, 35), (125, 48, 30), (90, 58, 26)]:
            pygame.draw.circle(self.image, (255, 255, 255), (cx, cy), r)
        self.rect = self.image.get_rect(topleft=(x, y))
        self.x, self.speed = float(x), speed

    def update(self):
        self.x += self.speed
        if self.x > W:
            self.x = -180
        self.rect.x = int(self.x)


class Sun(pygame.sprite.Sprite):
    def __init__(self, x, y):
        super().__init__()
        self.image = pygame.Surface((160, 160), pygame.SRCALPHA)
        self.rect = self.image.get_rect(center=(x, y))
        self.angle = 0.0

    def update(self):
        self.angle += 0.02
        self.image.fill((0, 0, 0, 0))
        c = 80
        for i in range(16):                               # лучи вращаются
            a = self.angle + i * math.pi / 8
            r2 = 72 if i % 2 else 60
            pts = [(c + 40 * math.cos(a - 0.15), c + 40 * math.sin(a - 0.15)),
                   (c + r2 * math.cos(a), c + r2 * math.sin(a)),
                   (c + 40 * math.cos(a + 0.15), c + 40 * math.sin(a + 0.15))]
            pygame.draw.polygon(self.image, (250, 200, 40), pts)
        pygame.draw.circle(self.image, (250, 225, 60), (c, c), 42)


def draw_land():
    pygame.draw.rect(screen, GRASS, (0, 280, W, H - 280))
    for x in range(0, W, 12):                             # травинки на горизонте
        pygame.draw.line(screen, (60, 140, 50), (x, 285), (x + 4, 268), 3)
    # дерево
    pygame.draw.polygon(screen, (190, 90, 70), [(105, 340), (125, 220), (150, 220), (170, 340)])
    for cx, cy, r in [(90, 160, 55), (140, 120, 60), (195, 165, 55), (140, 195, 55), (100, 200, 40)]:
        pygame.draw.circle(screen, (60, 120, 40), (cx, cy), r + 3)
    for cx, cy, r in [(90, 160, 55), (140, 120, 60), (195, 165, 55), (140, 195, 55), (100, 200, 40)]:
        pygame.draw.circle(screen, (130, 200, 80), (cx, cy), r)
    # забор
    for x in range(640, 900, 40):
        pygame.draw.polygon(screen, WOOD, [(x, 380), (x, 230), (x + 14, 210), (x + 28, 230), (x + 28, 380)])
        pygame.draw.polygon(screen, (150, 90, 60), [(x, 380), (x, 230), (x + 14, 210), (x + 28, 230), (x + 28, 380)], 2)
    for y in (260, 330):
        pygame.draw.rect(screen, WOOD, (630, y, 270, 16))
        pygame.draw.rect(screen, (150, 90, 60), (630, y, 270, 16), 2)


sky = pygame.sprite.Group(Sun(560, 110), Cloud(100, 20, 0.4), Cloud(500, 60, 0.25))
horse = Horse()
boy = Boy(800, 560)
ground = pygame.sprite.Group(horse, boy)

running = True
while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False

    sky.update()
    ground.update()
    screen.fill(SKY)
    sky.draw(screen)          # солнце и облака - позади дерева
    draw_land()
    ground.draw(screen)
    pygame.display.flip()
    clock.tick(60)

pygame.quit()
