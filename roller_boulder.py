#!/usr/bin/env python3
"""
ROLLER-BOULDER
==============
Controlas una roca que rueda cuesta abajo por una pendiente infinita.
Esquiva obstáculos, recoge power-ups y consigue la mayor puntuación posible.

Requisitos:  pip install pygame
Ejecutar:    python roller_boulder.py

Controles
  <- / ->  o  A / D : mover la bola
  P / ESC           : pausa
  ENTER / ESPACIO   : empezar / reiniciar
"""
import json
import math
import os
import random
import sys
from array import array

# ---------------------------------------------------------------- configuración
SELFTEST = "--selftest" in sys.argv
if SELFTEST:
    os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ["SDL_AUDIODRIVER"] = "dummy"

import pygame  # noqa: E402

W, H = 900, 700
FPS = 60
LANE_L, LANE_R = 150, 750  # límites de la pendiente jugable
BALL_Y = 200  # posición vertical fija de la bola en pantalla
BALL_R = 20
MAX_HITS = 3  # impactos para perder
SHIELD_CHARGES = 2  # impactos extra que resiste el escudo
GHOST_TIME = 5.0  # segundos de la pócima
DOUBLE_TIME = 10.0  # segundos del duplicador de puntos
BASE_SPEED = 280.0
MAX_SPEED = 620.0
JUMP_TIME = 0.9
JUMP_HEIGHT = 70
INVULN_TIME = 1.0

def _data_dir():
    """Carpeta de datos del usuario, fuera de la vista del jugador.
    Windows: %APPDATA%\\RollerBoulder   Linux/macOS: ~/.roller_boulder"""
    base = os.environ.get("APPDATA")
    path = os.path.join(base, "RollerBoulder") if base else os.path.join(
        os.path.expanduser("~"), ".roller_boulder")
    try:
        os.makedirs(path, exist_ok=True)
    except Exception:
        pass
    return path


SAVE_FILE = os.path.join(_data_dir(), "highscores.json")

# Si existe un archivo de puntajes antiguo junto al .exe / .py, se traslada
# una sola vez a la nueva ubicación para no perder los récords.
_OLD_DIR = (os.path.dirname(sys.executable) if getattr(sys, "frozen", False)
            else os.path.dirname(os.path.abspath(__file__)))
_OLD_FILE = os.path.join(_OLD_DIR, "roller_boulder_highscore.json")
try:
    if os.path.exists(_OLD_FILE) and not os.path.exists(SAVE_FILE):
        os.replace(_OLD_FILE, SAVE_FILE)
except Exception:
    pass

# Paleta
GRASS_DARK = (38, 94, 52)
GRASS_MID = (52, 120, 66)
LANE_A = (176, 146, 98)
LANE_B = (168, 138, 91)
WALL = (92, 64, 40)
WHITE = (245, 245, 245)
GOLD = (255, 205, 60)
BLUE = (80, 170, 255)
PURPLE = (190, 110, 255)
RED = (230, 60, 60)


# ---------------------------------------------------------------- utilidades
def load_highscores():
    """Carga los mejores 5 puntajes del archivo JSON."""
    try:
        if os.path.exists(SAVE_FILE):
            with open(SAVE_FILE, "r", encoding="utf-8") as f:
                data = json.load(f)
                scores = data.get("highscores", [])
                if isinstance(scores, list):
                    return sorted(scores, key=lambda x: x.get("score", 0), reverse=True)[:5]
    except Exception:
        pass
    return []


def save_highscores(scores):
    """Guarda la lista de los mejores 5 puntajes."""
    try:
        scores = sorted(scores, key=lambda x: x.get("score", 0), reverse=True)[:5]
        with open(SAVE_FILE, "w", encoding="utf-8") as f:
            json.dump({"highscores": scores}, f, indent=4)
    except Exception:
        pass


def make_tone(freq, ms, vol=0.25, slide=0.0):
    """Genera un pitido simple sin necesidad de archivos ni numpy."""
    try:
        rate = 22050
        n = int(rate * ms / 1000)
        buf = array("h")
        for i in range(n):
            f = freq + slide * (i / n)
            env = 1.0 - i / n
            buf.append(int(32767 * vol * env * math.sin(2 * math.pi * f * i / rate)))
        return pygame.mixer.Sound(buffer=buf.tobytes())
    except Exception:
        return None


def draw_text(surf, font, text, pos, color=WHITE, center=False, shadow=True):
    img = font.render(text, True, color)
    r = img.get_rect()
    if center:
        r.center = pos
    else:
        r.topleft = pos
    if shadow:
        sh = font.render(text, True, (0, 0, 0))
        surf.blit(sh, r.move(2, 2))
    surf.blit(img, r)
    return r


def draw_heart(surf, x, y, s, color):
    pygame.draw.circle(surf, color, (x - s // 2, y), s // 2 + 1)
    pygame.draw.circle(surf, color, (x + s // 2, y), s // 2 + 1)
    pygame.draw.polygon(surf, color, [(x - s - 1, y + 2), (x + s + 1, y + 2), (x, y + int(s * 1.6))])


def draw_tree(surf, sx, sy, scale=1.0):
    """Árbol visto desde arriba/inclinado: sombra, tronco y copa en capas."""
    pygame.draw.ellipse(surf, (30, 70, 40), (sx - 26 * scale, sy - 6 * scale, 52 * scale, 18 * scale))
    pygame.draw.rect(surf, (101, 67, 33), (sx - 5 * scale, sy - 12 * scale, 10 * scale, 24 * scale))
    for i, col in enumerate(((20, 100, 45), (30, 128, 58), (46, 158, 74))):
        base = sy - (8 + i * 26) * scale
        half = (34 - i * 6) * scale
        pygame.draw.polygon(surf, col, [(sx - half, base), (sx + half, base),
                                        (sx, base - 38 * scale)])


# ---------------------------------------------------------------- entidades
class Obstacle:
    def __init__(self, kind, x, y, rng):
        self.kind = kind
        self.x = x
        self.y = y
        self.used = False
        if kind == "tree":
            self.r = 22
        elif kind == "rock":
            self.r = rng.randint(20, 32)
            n = 9
            self.pts = [(math.cos(2 * math.pi * i / n) * self.r * rng.uniform(0.8, 1.1),
                         math.sin(2 * math.pi * i / n) * self.r * rng.uniform(0.7, 1.0))
                        for i in range(n)]
        elif kind == "spikes":
            self.w, self.h = 84, 26
        elif kind == "ramp":
            self.w, self.h = 84, 56

    def hits(self, bx, by, br):
        if self.kind in ("tree", "rock"):
            return (self.x - bx) ** 2 + (self.y - by) ** 2 < (self.r + br) ** 2
        rx = max(self.x - self.w / 2, min(bx, self.x + self.w / 2))
        ry = max(self.y - self.h / 2, min(by, self.y + self.h / 2))
        return (rx - bx) ** 2 + (ry - by) ** 2 < br * br

    def draw(self, surf, sx, sy):
        if self.kind == "tree":
            draw_tree(surf, sx, sy)
        elif self.kind == "rock":
            pygame.draw.ellipse(surf, (60, 55, 45), (sx - self.r, sy - self.r * 0.2, self.r * 2, self.r * 0.9))
            pts = [(sx + px, sy + py) for px, py in self.pts]
            pygame.draw.polygon(surf, (120, 120, 128), pts)
            pygame.draw.polygon(surf, (82, 82, 90), pts, 3)
            pygame.draw.polygon(surf, (160, 160, 168),
                                [(sx + px * 0.5 - 4, sy + py * 0.5 - 4) for px, py in self.pts[:5]])
        elif self.kind == "spikes":
            rect = pygame.Rect(sx - self.w / 2, sy - 4, self.w, 12)
            pygame.draw.rect(surf, (60, 60, 66), rect, border_radius=3)
            n = 4
            step = self.w / n
            for i in range(n):
                x0 = sx - self.w / 2 + i * step
                pygame.draw.polygon(surf, (205, 210, 220), [(x0 + 2, sy + 2), (x0 + step - 2, sy + 2),
                                                            (x0 + step / 2, sy - self.h)])
                pygame.draw.polygon(surf, (110, 115, 125), [(x0 + step / 2, sy - self.h),
                                                            (x0 + step - 2, sy + 2), (x0 + step / 2, sy + 2)])
                pygame.draw.circle(surf, RED, (int(x0 + step / 2), int(sy - self.h + 3)), 2)
        elif self.kind == "ramp":
            top = sy - self.h / 2
            bot = sy + self.h / 2
            pts = [(sx - self.w / 2, bot), (sx + self.w / 2, bot),
                   (sx + self.w / 2 - 14, top), (sx - self.w / 2 + 14, top)]
            pygame.draw.polygon(surf, (140, 92, 46), pts)
            pygame.draw.polygon(surf, (80, 50, 24), pts, 3)
            for k in range(3):
                yy = bot - 10 - k * 14
                pygame.draw.lines(surf, GOLD, False, [(sx - 14, yy + 6), (sx, yy - 4), (sx + 14, yy + 6)], 4)


POWERUPS = {
    "shield": (BLUE, "Escudo"),
    "ghost": (PURPLE, "Pócima"),
    "double": (GOLD, "x2"),
}


class Item:
    def __init__(self, kind, x, y):
        self.kind = kind
        self.x = x
        self.y = y
        self.phase = random.random() * 6.28

    def draw(self, surf, sx, sy, t, font):
        color, _ = POWERUPS[self.kind]
        bob = math.sin(t * 4 + self.phase) * 4
        cx, cy = int(sx), int(sy + bob)
        glow = pygame.Surface((80, 80), pygame.SRCALPHA)
        pygame.draw.circle(glow, (*color, 70), (40, 40), 30 + int(3 * math.sin(t * 5)))
        surf.blit(glow, (cx - 40, cy - 40))
        pygame.draw.circle(surf, (25, 25, 35), (cx, cy), 20)
        pygame.draw.circle(surf, color, (cx, cy), 20, 3)
        if self.kind == "shield":
            pygame.draw.polygon(surf, color, [(cx - 10, cy - 9), (cx + 10, cy - 9), (cx + 9, cy + 3),
                                              (cx, cy + 12), (cx - 9, cy + 3)])
        elif self.kind == "ghost":
            pygame.draw.rect(surf, color, (cx - 4, cy - 12, 8, 6))
            pygame.draw.polygon(surf, color, [(cx - 5, cy - 7), (cx + 5, cy - 7), (cx + 11, cy + 9), (cx - 11, cy + 9)])
            pygame.draw.circle(surf, (255, 255, 255), (cx - 3, cy + 3), 2)
        else:
            img = font.render("x2", True, color)
            surf.blit(img, img.get_rect(center=(cx, cy)))


# ---------------------------------------------------------------- juego
class Game:
    def __init__(self, screen):
        self.screen = screen
        self.canvas = pygame.Surface((W, H))
        self.clock = pygame.time.Clock()
        self.f_big = pygame.font.Font(None, 96)
        self.f_mid = pygame.font.Font(None, 44)
        self.f_small = pygame.font.Font(None, 28)
        self.f_tiny = pygame.font.Font(None, 22)

        self.highscores = load_highscores()
        self.best = self.highscores[0]["score"] if self.highscores else 0
        self.player_name = ""
        self.score_saved = False

        self.snd = {}
        try:
            pygame.mixer.init()
            self.snd = {
                "hit": make_tone(140, 220, 0.4, -60),
                "pick": make_tone(660, 160, 0.25, 500),
                "jump": make_tone(300, 220, 0.2, 400),
                "shield": make_tone(420, 140, 0.3, -120),
                "over": make_tone(300, 700, 0.35, -250),
            }
        except Exception:
            pass
        self.state = "menu"
        self.menu_cam = 0.0
        self.t = 0.0
        self.reset()

    def play(self, name):
        s = self.snd.get(name)
        if s:
            s.play()

    def reset(self):
        self.cam_y = 0.0
        self.speed = BASE_SPEED
        self.ball_x = (LANE_L + LANE_R) / 2
        self.vx = 0.0
        self.rot = 0.0
        self.hits = 0
        self.shield = 0
        self.ghost = 0.0
        self.double = 0.0
        self.invuln = 0.0
        self.jump_t = None
        self.z = 0.0
        self.score = 0.0
        self.obstacles = []
        self.items = []
        self.particles = []
        self.floaters = []
        self.next_row = 520.0
        self.shake = 0.0
        self.new_best = False
        self.player_name = ""
        self.score_saved = False

    def spawn_row(self, y):
        diff = self.cam_y
        spacing = max(230.0, 460.0 - diff / 60.0)
        slots = 6
        sw = (LANE_R - LANE_L) / slots
        maxk = min(3, 2 + int(diff // 10000))
        k = random.randint(1, maxk)
        chosen = random.sample(range(slots), k)
        kinds = random.choices(["tree", "rock", "ramp", "spikes"], weights=[30, 30, 15, 25], k=k)
        rng = random
        for s, kind in zip(chosen, kinds):
            x = LANE_L + sw * (s + 0.5) + random.uniform(-12, 12)
            self.obstacles.append(Obstacle(kind, x, y + random.uniform(-20, 20), rng))
        free = [s for s in range(slots) if s not in chosen]
        if random.random() < 0.2 and free:
            s = random.choice(free)
            kind = random.choices(list(POWERUPS), weights=[35, 30, 35])[0]
            self.items.append(Item(kind, LANE_L + sw * (s + 0.5), y + spacing * 0.5))
        self.next_row = y + spacing * random.uniform(0.9, 1.15)

    def burst(self, x, wy, color, n=14, spd=200):
        for _ in range(n):
            a = random.uniform(0, 6.28)
            v = random.uniform(40, spd)
            self.particles.append([x, wy, math.cos(a) * v, math.sin(a) * v,
                                   random.uniform(0.3, 0.8), color])

    def float_text(self, text, color):
        self.floaters.append([text, self.ball_x, self.cam_y - 30, 1.1, color])

    def take_hit(self, obstacle):
        if self.invuln > 0 or self.ghost > 0:
            return
        self.invuln = INVULN_TIME
        self.speed = max(BASE_SPEED * 0.8, self.speed * 0.65)
        if self.shield > 0:
            self.shield -= 1
            self.play("shield")
            self.burst(self.ball_x, self.cam_y, BLUE)
            self.float_text("¡Escudo! (%d)" % self.shield, BLUE)
            self.shake = 0.15
        else:
            self.hits += 1
            self.play("hit")
            self.burst(self.ball_x, self.cam_y, (200, 90, 60), 24, 280)
            self.float_text("¡Impacto!", RED)
            self.shake = 0.35
            if self.hits >= MAX_HITS:
                self.game_over()

    def game_over(self):
        self.state = "over"
        self.play("over")
        self.shake = 0.0
        final_score = int(self.score)
        if not self.highscores or len(self.highscores) < 5 or final_score > self.highscores[-1]["score"]:
            self.new_best = True

    def commit_score(self):
        """Guarda la puntuación en la lista Top 5."""
        if self.score_saved:
            return
        name = self.player_name.strip() if self.player_name.strip() else "Jugador"
        self.highscores.append({"name": name, "score": int(self.score)})
        self.highscores = sorted(self.highscores, key=lambda x: x["score"], reverse=True)[:5]
        save_highscores(self.highscores)
        self.best = self.highscores[0]["score"] if self.highscores else 0
        self.score_saved = True

    def update(self, dt, left, right):
        self.t += dt
        if self.state == "menu":
            self.menu_cam += 160 * dt
            return
        if self.state != "play":
            return

        target = min(MAX_SPEED, BASE_SPEED + self.cam_y * 0.012)
        self.speed = min(target, self.speed + 140 * dt)

        direction = (1 if right else 0) - (1 if left else 0)
        self.vx += direction * 2300 * dt
        self.vx *= 1 - min(1.0, (1.4 if direction else 5.0) * dt)
        self.vx = max(-470, min(470, self.vx))
        self.ball_x += self.vx * dt
        lo, hi = LANE_L + BALL_R, LANE_R - BALL_R
        if self.ball_x < lo:
            self.ball_x, self.vx = lo, abs(self.vx) * 0.3
        elif self.ball_x > hi:
            self.ball_x, self.vx = hi, -abs(self.vx) * 0.3

        self.cam_y += self.speed * dt
        self.rot += self.speed * dt / BALL_R
        mult = 2 if self.double > 0 else 1
        self.score += self.speed * dt * 0.1 * mult

        if self.jump_t is not None:
            self.jump_t += dt
            if self.jump_t >= JUMP_TIME:
                self.jump_t, self.z = None, 0.0
            else:
                self.z = math.sin(math.pi * self.jump_t / JUMP_TIME) * JUMP_HEIGHT

        self.invuln = max(0.0, self.invuln - dt)
        self.ghost = max(0.0, self.ghost - dt)
        self.double = max(0.0, self.double - dt)
        self.shake = max(0.0, self.shake - dt)

        while self.next_row < self.cam_y + H + 250:
            self.spawn_row(self.next_row)
        self.obstacles = [o for o in self.obstacles if o.y > self.cam_y - 250]
        self.items = [i for i in self.items if i.y > self.cam_y - 250]

        br = BALL_R * 0.85
        for o in self.obstacles:
            if abs(o.y - self.cam_y) > 90:
                continue
            if not o.hits(self.ball_x, self.cam_y, br):
                continue
            if o.kind == "ramp":
                if self.jump_t is None and not o.used:
                    o.used = True
                    self.jump_t = 0.0
                    self.score += 25 * mult
                    self.float_text("+%d ¡Salto!" % (25 * mult), GOLD)
                    self.play("jump")
                continue
            if o.kind == "tree" and self.z < JUMP_HEIGHT + 5:
                self.take_hit(o)
            elif o.kind in ("rock", "spikes") and self.z < 18:
                self.take_hit(o)
            if self.state != "play":
                return

        for it in self.items[:]:
            if (it.x - self.ball_x) ** 2 + (it.y - self.cam_y) ** 2 < (BALL_R + 22) ** 2:
                self.items.remove(it)
                self.play("pick")
                color, name = POWERUPS[it.kind]
                self.burst(it.x, it.y, color, 18)
                self.score += 50 * mult
                if it.kind == "shield":
                    self.shield = SHIELD_CHARGES
                    self.float_text("¡Escudo x%d!" % SHIELD_CHARGES, color)
                elif it.kind == "ghost":
                    self.ghost = GHOST_TIME
                    self.float_text("¡Fantasma 5s!", color)
                else:
                    self.double = DOUBLE_TIME
                    self.float_text("¡Puntos x2!", color)

        for p in self.particles:
            p[0] += p[2] * dt
            p[1] += p[3] * dt
            p[4] -= dt
        self.particles = [p for p in self.particles if p[4] > 0]
        for f in self.floaters:
            f[2] -= 40 * dt
            f[3] -= dt
        self.floaters = [f for f in self.floaters if f[3] > 0]

    def sy(self, wy, cam):
        return wy - cam + BALL_Y

    def draw_world_bg(self, s, cam):
        s.fill(GRASS_DARK)
        pygame.draw.rect(s, WALL, (LANE_L - 12, 0, 12, H))
        pygame.draw.rect(s, WALL, (LANE_R, 0, 12, H))
        band = 100
        b0 = int((cam - BALL_Y) // band) - 1
        b1 = int((cam - BALL_Y + H) // band) + 2
        for b in range(b0, b1):
            y = b * band - cam + BALL_Y
            col = LANE_A if b % 2 == 0 else LANE_B
            pygame.draw.rect(s, col, (LANE_L, y, LANE_R - LANE_L, band))
            rng = random.Random(b * 7919 + 13)
            for _ in range(3):
                px = rng.randint(LANE_L + 10, LANE_R - 10)
                py = y + rng.randint(0, band)
                pygame.draw.ellipse(s, (140, 115, 78), (px, py, rng.randint(5, 10), rng.randint(3, 6)))
            if rng.random() < 0.7:
                draw_tree(s, rng.randint(25, LANE_L - 40), y + rng.randint(0, band), rng.uniform(0.6, 0.9))
            if rng.random() < 0.7:
                draw_tree(s, rng.randint(LANE_R + 40, W - 25), y + rng.randint(0, band), rng.uniform(0.6, 0.9))
            if rng.random() < 0.5:
                bx = rng.choice([rng.randint(10, LANE_L - 20), rng.randint(LANE_R + 20, W - 10)])
                pygame.draw.circle(s, GRASS_MID, (bx, int(y + rng.randint(0, band))), rng.randint(6, 12))

    def draw_ball(self, s):
        sx, sy = int(self.ball_x), BALL_Y
        z = self.z
        sw = max(14, int(BALL_R * 2.1 * (1 - z / 170)))
        pygame.draw.ellipse(s, (70, 55, 36), (sx - sw // 2, sy + BALL_R - 8 + int(z * 0.1), sw, 12))
        size = BALL_R * 2 + 6
        tmp = pygame.Surface((size, size), pygame.SRCALPHA)
        c = size // 2
        pygame.draw.circle(tmp, (92, 80, 70), (c, c), BALL_R)
        pygame.draw.circle(tmp, (146, 132, 118), (c, c), BALL_R - 3)
        for i in range(4):
            a = self.rot + i * 1.57 + 0.4
            ex = c + math.cos(a) * (BALL_R - 4)
            ey = c + math.sin(a) * (BALL_R - 4)
            mx = c + math.cos(a + 0.35) * (BALL_R * 0.5)
            my = c + math.sin(a + 0.35) * (BALL_R * 0.5)
            pygame.draw.lines(tmp, (70, 60, 52), False, [(c, c), (mx, my), (ex, ey)], 2)
        pygame.draw.circle(tmp, (190, 178, 165), (c - 6, c - 7), 4)
        pygame.draw.circle(tmp, (60, 52, 46), (c, c), BALL_R, 2)
        alpha = 255
        if self.ghost > 0:
            alpha = 110 if self.ghost > 1 or int(self.t * 10) % 2 else 200
        elif self.invuln > 0 and int(self.t * 14) % 2:
            alpha = 120
        tmp.set_alpha(alpha)
        scale = 1 + z / 140
        ns = int(size * scale)
        if ns != size:
            tmp = pygame.transform.smoothscale(tmp, (ns, ns))
        s.blit(tmp, tmp.get_rect(center=(sx, sy - int(z))))
        cy = sy - int(z)
        if self.ghost > 0:
            aura = pygame.Surface((90, 90), pygame.SRCALPHA)
            pygame.draw.circle(aura, (*PURPLE, 70), (45, 45), 32 + int(3 * math.sin(self.t * 8)))
            pygame.draw.circle(aura, (*PURPLE, 160), (45, 45), 32, 2)
            s.blit(aura, (sx - 45, cy - 45))
        if self.shield > 0:
            aura = pygame.Surface((90, 90), pygame.SRCALPHA)
            pygame.draw.circle(aura, (*BLUE, 60), (45, 45), 33)
            pygame.draw.circle(aura, (*BLUE, 230), (45, 45), 33, 3 if self.shield == 2 else 1)
            s.blit(aura, (sx - 45, cy - 45))

    def draw_hud(self, s):
        draw_text(s, self.f_mid, "PUNTOS %06d" % int(self.score), (16, 12))
        draw_text(s, self.f_tiny, "MEJOR %06d" % max(self.best, int(self.score)), (18, 46), (210, 210, 210))
        draw_text(s, self.f_tiny, "VEL %d" % int(self.speed / 4), (18, 66), (210, 210, 210))
        for i in range(MAX_HITS):
            col = RED if i < MAX_HITS - self.hits else (70, 40, 40)
            draw_heart(s, W - 40 - i * 46, 28, 12, col)
        y = 70
        if self.shield > 0:
            pygame.draw.circle(s, BLUE, (W - 160, y + 8), 9, 3)
            draw_text(s, self.f_small, "Escudo: %d" % self.shield, (W - 142, y), BLUE)
            y += 30
        if self.ghost > 0:
            self.draw_bar(s, y, "Pócima", self.ghost / GHOST_TIME, PURPLE, "%.1fs" % self.ghost)
            y += 34
        if self.double > 0:
            self.draw_bar(s, y, "Puntos x2", self.double / DOUBLE_TIME, GOLD, "%.1fs" % self.double)

    def draw_bar(self, s, y, label, frac, color, txt):
        draw_text(s, self.f_tiny, "%s %s" % (label, txt), (W - 170, y), color)
        pygame.draw.rect(s, (30, 30, 30), (W - 170, y + 18, 150, 8), border_radius=4)
        pygame.draw.rect(s, color, (W - 170, y + 18, int(150 * frac), 8), border_radius=4)

    def draw_scene(self, s, cam, with_ball):
        self.draw_world_bg(s, cam)
        drawables = [(o.y, o) for o in self.obstacles] + [(i.y, i) for i in self.items]
        drawables.sort(key=lambda d: d[0])
        for wy, d in drawables:
            sy = self.sy(wy, cam)
            if -130 < sy < H + 130:
                if isinstance(d, Item):
                    d.draw(s, d.x, sy, self.t, self.f_small)
                else:
                    d.draw(s, d.x, sy)
        for p in self.particles:
            pygame.draw.circle(s, p[5], (int(p[0]), int(self.sy(p[1], cam))), max(1, int(p[4] * 6)))
        if with_ball:
            self.draw_ball(s)
        for f in self.floaters:
            draw_text(s, self.f_small, f[0], (f[1], self.sy(f[2], cam)), f[4], center=True)

    def draw(self):
        s = self.canvas
        if self.state == "menu":
            self.draw_scene(s, self.menu_cam, False)
            ov = pygame.Surface((W, H), pygame.SRCALPHA)
            ov.fill((0, 0, 0, 150))
            s.blit(ov, (0, 0))
            draw_text(s, self.f_big, "ROLLER-BOULDER", (W // 2, 80), GOLD, center=True)
            draw_text(s, self.f_small, "Rueda sin parar cuesta abajo. ¡Aguanta 3 impactos!", (W // 2, 140), WHITE,
                      center=True)

            lines = [
                ("Flechas / A D", "mover la bola", WHITE),
                ("Árboles", "no se pueden saltar", (90, 200, 110)),
                ("Rocas y pinchos", "salta sobre ellos con una rampa", (200, 200, 210)),
                ("Rampa", "te lanza por el aire (+25 puntos)", GOLD),
                ("Escudo", "resiste %d impactos extra" % SHIELD_CHARGES, BLUE),
                ("Pócima", "atraviesas todo durante %d s" % GHOST_TIME, PURPLE),
                ("x2", "puntos dobles durante %d s" % DOUBLE_TIME, GOLD),
            ]
            y = 185
            for a, b, col in lines:
                draw_text(s, self.f_small, a, (W // 2 - 200, y), col)
                draw_text(s, self.f_small, "- " + b, (W // 2 - 50, y), (225, 225, 225))
                y += 28

            # Tabla de los 5 mejores puntajes
            hs_box = pygame.Rect(W // 2 - 220, 395, 440, 190)
            pygame.draw.rect(s, (20, 20, 30, 200), hs_box, border_radius=8)
            pygame.draw.rect(s, GOLD, hs_box, width=2, border_radius=8)
            draw_text(s, self.f_small, "MEJORES 5 PUNTAJES", (W // 2, 410), GOLD, center=True)

            hy = 440
            if not self.highscores:
                draw_text(s, self.f_tiny, "No hay puntajes registrados", (W // 2, hy + 20), WHITE, center=True)
            else:
                for idx, hs in enumerate(self.highscores[:5]):
                    txt_rank = "%d. %-12s" % (idx + 1, hs["name"][:12])
                    txt_score = "%06d" % hs["score"]
                    draw_text(s, self.f_tiny, txt_rank, (W // 2 - 180, hy), WHITE)
                    draw_text(s, self.f_tiny, txt_score, (W // 2 + 100, hy), GOLD)
                    hy += 26

            if int(self.t * 2) % 2 == 0:
                draw_text(s, self.f_mid, "Pulsa ENTER para jugar", (W // 2, 620), WHITE, center=True)

        else:
            self.draw_scene(s, self.cam_y, True)
            self.draw_hud(s)
            if self.state == "pause":
                ov = pygame.Surface((W, H), pygame.SRCALPHA)
                ov.fill((0, 0, 0, 140))
                s.blit(ov, (0, 0))
                draw_text(s, self.f_big, "PAUSA", (W // 2, H // 2 - 20), WHITE, center=True)
                draw_text(s, self.f_small, "P o ESC para continuar", (W // 2, H // 2 + 40), WHITE, center=True)
            elif self.state == "over":
                ov = pygame.Surface((W, H), pygame.SRCALPHA)
                ov.fill((60, 0, 0, 170))
                s.blit(ov, (0, 0))
                draw_text(s, self.f_big, "¡TE HAN APLASTADO!", (W // 2, 160), RED, center=True)
                draw_text(s, self.f_mid, "Puntuación: %d" % int(self.score), (W // 2, 240), WHITE, center=True)

                # Formulario para ingresar nombre del jugador
                draw_text(s, self.f_small, "Escribe tu nombre:", (W // 2, 310), WHITE, center=True)
                input_box = pygame.Rect(W // 2 - 150, 340, 300, 45)
                pygame.draw.rect(s, (30, 30, 40), input_box, border_radius=6)
                pygame.draw.rect(s, GOLD if self.new_best else WHITE, input_box, width=2, border_radius=6)

                cursor = "_" if int(self.t * 3) % 2 == 0 else ""
                draw_text(s, self.f_mid, self.player_name + cursor, (W // 2, 362), GOLD, center=True)

                if self.new_best:
                    draw_text(s, self.f_small, "¡NUEVA ALTA PUNTUACIÓN!", (W // 2, 405), GOLD, center=True)

                draw_text(s, self.f_small, "Pulsa ENTER para guardar", (W // 2, 470), WHITE, center=True)
                draw_text(s, self.f_tiny, "ESC para ir al menú", (W // 2, 510), (200, 200, 200), center=True)

        off = (0, 0)
        if self.shake > 0 and self.state == "play":
            m = int(self.shake * 22)
            off = (random.randint(-m, m), random.randint(-m, m))

        self.screen.fill((0, 0, 0))

        # Escalado adaptativo para soporte de ventana maximizada sin deformación
        sw, sh = self.screen.get_size()
        scale = min(sw / W, sh / H)
        nw, nh = int(W * scale), int(H * scale)
        scaled_canvas = pygame.transform.smoothscale(s, (nw, nh))
        ox, oy = (sw - nw) // 2 + off[0], (sh - nh) // 2 + off[1]
        self.screen.blit(scaled_canvas, (ox, oy))
        pygame.display.flip()

    def handle_key(self, key, unicode_char=""):
        if self.state == "menu":
            if key in (pygame.K_RETURN, pygame.K_SPACE, pygame.K_KP_ENTER):
                self.reset()
                self.state = "play"
            elif key == pygame.K_ESCAPE:
                return False
        elif self.state == "play":
            if key in (pygame.K_p, pygame.K_ESCAPE):
                self.state = "pause"
        elif self.state == "pause":
            if key in (pygame.K_p, pygame.K_ESCAPE, pygame.K_RETURN):
                self.state = "play"
        elif self.state == "over":
            if key == pygame.K_BACKSPACE:
                self.player_name = self.player_name[:-1]
            elif key in (pygame.K_RETURN, pygame.K_KP_ENTER):
                self.commit_score()
                self.shake = 0.0
                self.state = "menu"
            elif key == pygame.K_ESCAPE:
                self.commit_score()
                self.shake = 0.0
                self.state = "menu"
            elif len(self.player_name) < 10 and unicode_char.isprintable() and unicode_char not in ("\r", "\n", "\t"):
                self.player_name += unicode_char
        return True

    def run(self):
        running = True
        while running:
            dt = min(self.clock.tick(FPS) / 1000.0, 1 / 30)
            for e in pygame.event.get():
                if e.type == pygame.QUIT:
                    running = False
                elif e.type == pygame.KEYDOWN:
                    if self.handle_key(e.key, e.unicode) is False:
                        running = False
            k = pygame.key.get_pressed()
            left = k[pygame.K_LEFT] or k[pygame.K_a]
            right = k[pygame.K_RIGHT] or k[pygame.K_d]
            self.update(dt, left, right)
            self.draw()
        pygame.quit()


# ---------------------------------------------------------------- autotest
def bot_input(g):
    danger = [o for o in g.obstacles if o.kind != "ramp" and 0 < o.y - g.cam_y < 260
              and abs(o.x - g.ball_x) < 60]
    if danger:
        o = min(danger, key=lambda d: d.y)
        return (o.x > g.ball_x, o.x <= g.ball_x)
    cx = (LANE_L + LANE_R) / 2
    if abs(g.ball_x - cx) > 80:
        return (g.ball_x > cx, g.ball_x < cx)
    return (False, False)


def selftest():
    pygame.init()
    screen = pygame.display.set_mode((W, H), pygame.RESIZABLE)
    g = Game(screen)
    g.draw()
    pygame.image.save(g.screen, "shot_menu.png")
    g.reset()
    g.state = "play"
    random.seed(7)
    dt = 1 / 60
    for frame in range(3600 * 2):
        l, r = bot_input(g)
        g.update(dt, l, r)
        if frame == 400:
            g.shield, g.ghost, g.double = 2, 4.0, 8.0
        if frame == 420:
            g.draw()
            pygame.image.save(g.screen, "shot_play.png")
        if g.state == "over":
            print("Game over en frame", frame)
            break
    g.draw()
    pygame.image.save(g.screen, "shot_end.png")
    print("OK  puntos=%d  distancia=%d px  impactos=%d  estado=%s"
          % (g.score, g.cam_y, g.hits, g.state))
    g.reset()
    g.state = "play"
    g.shield = 2
    kinds = []
    for i in range(5):
        g.invuln = 0
        g.take_hit(None)
        kinds.append((g.shield, g.hits, g.state))
    print("secuencia impactos (escudo, impactos, estado):", kinds)
    pygame.quit()


if __name__ == "__main__":
    if SELFTEST:
        selftest()
    else:
        pygame.init()
        pygame.display.set_caption("Roller-Boulder")
        Game(pygame.display.set_mode((W, H), pygame.RESIZABLE)).run()