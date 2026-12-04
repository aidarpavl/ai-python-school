# Рисунок 4: Красная машина едет по дороге
# Спрайты: машина едет и подпрыгивает, колёса крутятся,
# разметка дороги и холмы двигаются (холмы медленнее - эффект глубины).
import math
import pygame

pygame.init()
W, H = 900, 450
screen = pygame.display.set_mode((W, H))
pygame.display.set_caption("Машина")
clock = pygame.time.Clock()

SKY = (205, 225, 235)
ROAD = (120, 125, 135)
RED = (200, 40, 40)
DARK_RED = (140, 25, 25)
GLASS = (215, 215, 225)
TIRE = (45, 45, 50)


class Car(pygame.sprite.Sprite):
    WHEELS = ((80, 130), (265, 130))

    def __init__(self):
        super().__init__()
        self.image = pygame.Surface((345, 175), pygame.SRCALPHA)
        self.rect = self.image.get_rect()
        self.x = 100.0
        self.speed = 3.0
        self.angle = 0.0
        self.t = 0.0

    def wheel(self, cx, cy):
        pygame.draw.circle(self.image, TIRE, (cx, cy), 36)
        pygame.draw.circle(self.image, (225, 225, 225), (cx, cy), 24)
        for k in range(8):                                  # спицы диска крутятся
            a = self.angle + k * math.pi / 4
            pygame.draw.line(self.image, (160, 160, 165), (cx, cy),
                             (cx + 22 * math.cos(a), cy + 22 * math.sin(a)), 4)
        pygame.draw.circle(self.image, (140, 140, 145), (cx, cy), 6)

    def redraw(self):
        im = self.image
        im.fill((0, 0, 0, 0))
        pygame.draw.ellipse(im, (90, 90, 100), (20, 150, 310, 22))           # тень
        body = [(8, 62), (25, 10), (225, 10), (262, 58), (325, 70), (338, 85),
                (338, 128), (8, 128)]
        pygame.draw.polygon(im, RED, body)
        pygame.draw.polygon(im, DARK_RED, body, 3)
        # окна
        pygame.draw.rect(im, GLASS, (30, 18, 70, 42), border_radius=4)
        pygame.draw.rect(im, GLASS, (108, 18, 70, 42), border_radius=4)
        pygame.draw.polygon(im, GLASS, [(186, 18), (220, 18), (252, 58), (186, 58)])
        # двери, ручка, фонари
        pygame.draw.line(im, DARK_RED, (104, 15), (104, 125), 2)
        pygame.draw.line(im, DARK_RED, (182, 15), (182, 125), 2)
        pygame.draw.rect(im, (240, 200, 40), (195, 70, 16, 5))
        pygame.draw.rect(im, (240, 240, 240), (8, 70, 8, 22))
        pygame.draw.rect(im, (250, 230, 150), (330, 78, 8, 12))
        # чёрные арки и бампер
        for cx, cy in self.WHEELS:
            pygame.draw.circle(im, (50, 45, 45), (cx, cy - 4), 44)
        pygame.draw.rect(im, (50, 45, 45), (8, 118, 330, 14))
        for cx, cy in self.WHEELS:
            self.wheel(cx, cy)

    def update(self):
        self.t += 0.2
        self.x += self.speed
        if self.x > W:
            self.x = -self.rect.width
        self.angle += self.speed / 36                       # угол = путь / радиус
        self.rect.topleft = (int(self.x), 225 + int(1.5 * math.sin(self.t * 2)))
        self.redraw()


class Hills(pygame.sprite.Sprite):
    """Полоса холмов шириной в 2 экрана - прокручивается по кругу."""
    def __init__(self, color, base, amp, speed, seed):
        super().__init__()
        self.image = pygame.Surface((W * 2, 200), pygame.SRCALPHA)
        pts = [(0, 200)]
        for x in range(0, W + 1, 10):
            y = base - amp * (math.sin(x / 140 + seed) * 0.6 + math.sin(x / 57 + seed * 2) * 0.4)
            pts.append((x, y))
        pts.append((W, 200))
        for shift in (0, W):                                # две одинаковые копии подряд
            pygame.draw.polygon(self.image, color, [(x + shift, y) for x, y in pts])
        self.rect = self.image.get_rect(topleft=(0, 60))
        self.x, self.speed = 0.0, speed

    def update(self):
        self.x -= self.speed
        if self.x <= -W:
            self.x += W
        self.rect.x = int(self.x)


class Dash(pygame.sprite.Sprite):
    def __init__(self, x, y):
        super().__init__()
        self.image = pygame.Surface((50, 7))
        self.image.fill((240, 240, 240))
        self.rect = self.image.get_rect(topleft=(x, y))
        self.x = float(x)

    def update(self):
        self.x -= car.speed * 0.6
        if self.x < -50:
            self.x += W + 100
        self.rect.x = int(self.x)


car = Car()
hills = pygame.sprite.Group(Hills((150, 185, 70), 110, 45, 0.3, 0.0),
                            Hills((120, 170, 50), 150, 30, 0.7, 2.0))
road = pygame.sprite.Group([Dash(x, 395) for x in range(0, W + 100, 100)] +
                           [Dash(x, 268) for x in range(50, W + 100, 100)])
cars = pygame.sprite.Group(car)

running = True
while running:
    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            running = False
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_RIGHT:
                car.speed = min(car.speed + 1, 12)
            elif event.key == pygame.K_LEFT:
                car.speed = max(car.speed - 1, 0)

    hills.update()
    road.update()
    cars.update()

    screen.fill(SKY)
    hills.draw(screen)
    pygame.draw.rect(screen, ROAD, (0, 255, W, H - 255))
    pygame.draw.rect(screen, (240, 240, 240), (0, 255, W, 5))
    road.draw(screen)
    cars.draw(screen)
    pygame.display.flip()
    clock.tick(60)

pygame.quit()
