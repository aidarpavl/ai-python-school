# Рисунок 2: Мальчик скачет на коне
# Конь с наездником - спрайт: скачет вправо, ноги двигаются, тело покачивается.
import math
import pygame

pygame.init()
W, H = 900, 600
screen = pygame.display.set_mode((W, H))
pygame.display.set_caption("Наездник")
clock = pygame.time.Clock()

GREEN = (130, 200, 60)
HORSE = (105, 55, 40)
HORSE_DARK = (70, 35, 25)
SADDLE = (70, 40, 30)
BLANKET = (110, 120, 60)
SHIRT = (230, 120, 60)
PANTS = (130, 110, 190)
SKIN = (245, 200, 165)
CAP = (110, 120, 70)


def leg(surf, hip, a1, a2, color, length=48, width=10):
    """Нога из двух частей. a1, a2 - углы (0 = вниз, + = вперёд)."""
    knee = (hip[0] + length * math.sin(a1), hip[1] + length * math.cos(a1))
    hoof = (knee[0] + length * math.sin(a1 + a2), knee[1] + length * math.cos(a1 + a2))
    pygame.draw.line(surf, color, hip, knee, width)
    pygame.draw.line(surf, color, knee, hoof, width - 2)
    pygame.draw.circle(surf, color, (int(knee[0]), int(knee[1])), width // 2)
    pygame.draw.circle(surf, (40, 25, 20), (int(hoof[0]), int(hoof[1])), width // 2 + 1)


def legs(surf, phase, ox, oy, color, far):
    # far=True - дальние ноги (темнее), со сдвигом фазы
    s = 0.6 if far else 0.0
    f = phase + s
    leg(surf, (ox + 190, oy + 110), 0.55 * math.sin(f), -0.9 * (0.5 + 0.5 * math.sin(f + 1.6)), color)
    b = phase + math.pi + s
    leg(surf, (ox + 70, oy + 105), 0.55 * math.sin(b), 0.8 * (0.5 + 0.5 * math.sin(b - 1.6)), color)


def draw_horse(surf, phase, ox, oy):
    legs(surf, phase, ox, oy, HORSE_DARK, True)
    # хвост
    sway = 8 * math.sin(phase * 2)
    pygame.draw.polygon(surf, HORSE_DARK, [(ox + 50, oy + 70), (ox + 5, oy + 85 + sway),
                                           (ox - 25, oy + 100 + sway), (ox + 10, oy + 105 + sway),
                                           (ox + 55, oy + 95)])
    # туловище
    pygame.draw.ellipse(surf, HORSE, (ox + 40, oy + 55, 180, 75))
    # шея и голова
    pygame.draw.polygon(surf, HORSE, [(ox + 175, oy + 70), (ox + 215, oy + 5), (ox + 240, oy + 10),
                                      (ox + 225, oy + 95)])
    pygame.draw.polygon(surf, HORSE, [(ox + 212, oy + 8), (ox + 240, oy - 5), (ox + 285, oy + 30),
                                      (ox + 278, oy + 45), (ox + 230, oy + 40)])
    pygame.draw.polygon(surf, HORSE, [(ox + 228, oy + 0), (ox + 232, oy - 20), (ox + 242, oy - 2)])  # ухо
    pygame.draw.circle(surf, (20, 10, 10), (ox + 245, oy + 12), 4)                               # глаз
    for i in range(6):                                                                       # грива
        pygame.draw.line(surf, HORSE_DARK, (ox + 215 - i * 7, oy + 8 + i * 11),
                         (ox + 200 - i * 7, oy + 2 + i * 11), 5)
    pygame.draw.line(surf, (30, 20, 20), (ox + 270, oy + 35), (ox + 180, oy + 60), 2)          # повод
    # попона и седло
    pygame.draw.rect(surf, BLANKET, (ox + 100, oy + 55, 70, 50), border_radius=6)
    pygame.draw.rect(surf, (190, 150, 60), (ox + 100, oy + 55, 70, 50), 3, border_radius=6)
    pygame.draw.ellipse(surf, SADDLE, (ox + 105, oy + 45, 65, 22))
    legs(surf, phase, ox, oy, HORSE, False)


def draw_rider(surf, phase, ox, oy):
    lean = 3 * math.sin(phase * 2)
    # нога
    pygame.draw.line(surf, PANTS, (ox + 130, oy + 45), (ox + 155, oy + 85), 16)
    pygame.draw.line(surf, PANTS, (ox + 155, oy + 85), (ox + 145, oy + 110), 14)
    pygame.draw.ellipse(surf, (60, 45, 40), (ox + 135, oy + 105, 25, 12))
    # туловище (наклонено вперёд)
    pygame.draw.polygon(surf, SHIRT, [(ox + 115, oy + 45), (ox + 150, oy + 50),
                                      (ox + 170 + lean, oy - 10), (ox + 135 + lean, oy - 25)])
    # руки к поводьям
    pygame.draw.line(surf, SHIRT, (ox + 160 + lean, oy - 15), (ox + 185, oy + 15), 12)
    pygame.draw.line(surf, SKIN, (ox + 185, oy + 15), (ox + 205, oy + 25), 9)
    # голова и кепка
    hx, hy = ox + 165 + lean, oy - 45
    pygame.draw.circle(surf, SKIN, (int(hx), hy), 20)
    pygame.draw.ellipse(surf, CAP, (hx - 22, hy - 28, 44, 24))
    pygame.draw.circle(surf, (20, 10, 10), (int(hx + 9), hy - 2), 3)


class Rider(pygame.sprite.Sprite):
    def __init__(self):
        super().__init__()
        self.image = pygame.Surface((340, 320), pygame.SRCALPHA)
        self.rect = self.image.get_rect()
        self.x = -340.0
        self.base_y = 230
        self.speed = 4.0
        self.phase = 0.0

    def update(self):
        self.phase += 0.25 * self.speed / 4
        self.x += self.speed
        if self.x > W:
            self.x = -self.rect.width
        bob = 6 * math.sin(self.phase * 2)           # покачивание при галопе
        self.rect.topleft = (int(self.x), int(self.base_y + bob))
        self.image.fill((0, 0, 0, 0))
        draw_horse(self.image, self.phase, 30, 100)
        draw_rider(self.image, self.phase, 30, 100)


class Grass(pygame.sprite.Sprite):
    """Пучки травы бегут назад - кажется, что конь мчится быстрее."""
    def __init__(self, x, y):
        super().__init__()
        self.image = pygame.Surface((20, 14), pygame.SRCALPHA)
        for dx in (3, 10, 17):
            pygame.draw.line(self.image, (90, 160, 40), (dx, 14), (dx - 3, 0), 3)
        self.rect = self.image.get_rect(topleft=(x, y))

    def update(self):
        self.rect.x -= 2
        if self.rect.right < 0:
            self.rect.left = W


rider = Rider()
grass = pygame.sprite.Group(Grass(x, y) for x, y in
                            [(i * 97 % W, 470 + (i * 37) % 110) for i in range(25)])
riders = pygame.sprite.Group(rider)

running = True
while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_RIGHT:
                rider.speed = min(rider.speed + 1, 10)
            elif event.key == pygame.K_LEFT:
                rider.speed = max(rider.speed - 1, 1)

    grass.update()
    riders.update()
    screen.fill(GREEN)
    grass.draw(screen)
    riders.draw(screen)
    pygame.display.flip()
    clock.tick(60)

pygame.quit()
