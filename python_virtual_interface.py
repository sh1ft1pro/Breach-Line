import os
import sys
import math
import copy
import time
import array
import random
import pygame

try:
    import serial
    import serial.tools.list_ports
    HAS_SERIAL = True
except ImportError:
    serial = None
    HAS_SERIAL = False

try:
    import numpy as np
    HAS_NUMPY = True
except ImportError:
    np = None
    HAS_NUMPY = False

# =========================================================================
# 1. ИНИЦИАЛИЗАЦИЯ PYGAME, ВИРТУАЛЬНОГО ЭКРАНА И ПОЛНОЭКРАННОГО РЕЖИМА
# =========================================================================
pygame.init()
pygame.font.init()

BASE_W, BASE_H = 1280, 800
TOPBAR_H = 32

is_fullscreen = False
screen = pygame.display.set_mode((BASE_W, BASE_H), pygame.RESIZABLE)
virtual_screen = pygame.Surface((BASE_W, BASE_H))
pygame.display.set_caption("REM // EUROBOT 2027 — TACTICAL EDITION")

try:
    if os.path.exists("logo.jpeg"):
        pygame.display.set_icon(pygame.image.load("logo.jpeg"))
except Exception:
    pass


def toggle_fullscreen():
    global is_fullscreen, screen
    is_fullscreen = not is_fullscreen
    if is_fullscreen:
        info = pygame.display.Info()
        screen = pygame.display.set_mode((info.current_w, info.current_h), pygame.FULLSCREEN)
    else:
        screen = pygame.display.set_mode((BASE_W, BASE_H), pygame.RESIZABLE)


def get_scaled_mouse_pos():
    mx, my = pygame.mouse.get_pos()
    win_w, win_h = screen.get_size()
    if win_w <= 0 or win_h <= 0:
        return (0, 0)
    scale = min(win_w / BASE_W, win_h / BASE_H)
    off_x = (win_w - BASE_W * scale) * 0.5
    off_y = (win_h - BASE_H * scale) * 0.5
    vx = int((mx - off_x) / scale)
    vy = int((my - off_y) / scale)
    return (max(0, min(BASE_W - 1, vx)), max(0, min(BASE_H - 1, vy)))


def present_virtual_screen():
    win_w, win_h = screen.get_size()
    scale = min(win_w / BASE_W, win_h / BASE_H)
    new_w = max(1, int(BASE_W * scale))
    new_h = max(1, int(BASE_H * scale))
    off_x = (win_w - new_w) // 2
    off_y = (win_h - new_h) // 2
    screen.fill((5, 8, 7))
    scaled = pygame.transform.smoothscale(virtual_screen, (new_w, new_h))
    screen.blit(scaled, (off_x, off_y))
    pygame.display.flip()


# =========================================================================
# 2. ГЛОБАЛЬНЫЕ ПЕРЕМЕННЫЕ ДВИЖКА И ПАЛИТРА В ЗЕЛЕНОМ СТИЛЕ CS2
# =========================================================================
engine_cvars = {
    "r_antialiasing": True,
    "r_hd_supersample": True,
    "r_shadows": True,
    "cl_showfps": True,
    "sv_maxspeed": 1.0,
    "speed_mode": 2,
    "fps_max": 60,
    "snap_slots": True,
    "lang": "ru",
    "score_panel": True,
    "ui_juice": 1.0,
    "sound_enabled": True,
}

SPEED_MODE_MAP = {1: 0.45, 2: 1.0, 3: 1.65}


def apply_speed_mode(mode_int):
    m = max(1, min(3, int(mode_int)))
    engine_cvars["speed_mode"] = m
    engine_cvars["sv_maxspeed"] = SPEED_MODE_MAP[m]


# Зеленая тактическая палитра Counter-Strike 2 / Source 2
UI_BG_DARK        = (9, 14, 12)
UI_PANEL_BG       = (14, 22, 18)
UI_PANEL_CARD     = (19, 30, 24)
UI_BORDER_DIM     = (36, 62, 48)
UI_ACCENT_GREEN   = (46, 229, 108)   # Основной CS2 GO зеленый
UI_ACCENT_LIME    = (132, 255, 62)   # Яркий лайм-блик
UI_ACCENT_EMERALD = (16, 168, 86)    # Глубокий изумруд
UI_ACCENT_CYAN    = (56, 232, 198)   # Тактический бирюзовый акцент
UI_ACCENT_GOLD    = (245, 194, 66)   # Акцент рейтинга / Eurobot
UI_ACCENT_RED     = (240, 62, 62)    # Тревога / Ошибка
UI_TEXT_MAIN      = (238, 248, 242)
UI_TEXT_MUTED     = (134, 164, 148)

# =========================================================================
# 3. ПРОЦЕДУРНЫЙ ЗВУК (БЕЗ ВНЕШНИХ ФАЙЛОВ)
# =========================================================================
class ProceduralAudio:
    def __init__(self):
        self.enabled = False
        self.sounds = {}
        try:
            if not pygame.mixer.get_init():
                pygame.mixer.init(frequency=44100, size=-16, channels=1, buffer=512)
            self.enabled = True
            self._generate_all()
        except Exception:
            self.enabled = False

    def _make_tone(self, freq_start, freq_end, duration, volume=0.25, wave="sine"):
        sr = 44100
        n_samples = int(sr * duration)
        if HAS_NUMPY:
            t = np.linspace(0, duration, n_samples, False)
            freqs = np.linspace(freq_start, freq_end, n_samples)
            phase = np.cumsum(2.0 * np.pi * freqs / sr)
            if wave == "sine":
                sig = np.sin(phase)
            else:
                sig = np.sign(np.sin(phase)) * 0.6 + np.sin(phase) * 0.4
            env = np.exp(-t * (6.0 / max(0.01, duration)))
            data = np.int16(sig * env * volume * 32767)
            return pygame.mixer.Sound(buffer=data.tobytes())
        else:
            buf = array.array("h")
            phase = 0.0
            for i in range(n_samples):
                ratio = i / max(1, n_samples)
                f = freq_start + (freq_end - freq_start) * ratio
                phase += 2.0 * math.pi * f / sr
                env = math.exp(-ratio * 6.0)
                val = math.sin(phase) * env * volume * 32767
                buf.append(int(max(-32767, min(32767, val))))
            return pygame.mixer.Sound(buffer=buf.tobytes())

    def _generate_all(self):
        self.sounds["hover"] = self._make_tone(420, 680, 0.045, 0.10, "sine")
        self.sounds["click"] = self._make_tone(190, 65, 0.095, 0.28, "sine")
        self.sounds["go"]    = self._make_tone(240, 880, 0.22, 0.26, "square")
        self.sounds["alert"] = self._make_tone(620, 310, 0.18, 0.25, "square")

    def play(self, name):
        if self.enabled and engine_cvars.get("sound_enabled", True) and name in self.sounds:
            try:
                self.sounds[name].play()
            except Exception:
                pass


audio_fx = ProceduralAudio()

# =========================================================================
# 4. ДОФАМИНОВАЯ ПРУЖИННАЯ ФИЗИКА, ЧАСТИЦЫ И ВИДЖЕТЫ (GAME FEEL)
# =========================================================================
class Spring:
    """Физика затухающих колебаний (закон Гука: F = -k*x - c*v) для упругого отклика UI."""
    def __init__(self, target=1.0, stiffness=260.0, damping=18.0):
        self.value = float(target)
        self.target = float(target)
        self.velocity = 0.0
        self.stiffness = stiffness
        self.damping = damping

    def impulse(self, force):
        self.velocity += force

    def update(self, dt):
        disp = self.value - self.target
        accel = -self.stiffness * disp - self.damping * self.velocity
        self.velocity += accel * dt
        self.value += self.velocity * dt
        return self.value


class Particle:
    """Частица искры/конфетти с гравитацией, затуханием и аддитивным свечением."""
    def __init__(self, x, y, vx, vy, color, size=3.0, life=0.7, gravity=180.0):
        self.x = x
        self.y = y
        self.vx = vx
        self.vy = vy
        self.color = color
        self.size = size
        self.life = life
        self.max_life = life
        self.gravity = gravity

    def update(self, dt):
        self.vy += self.gravity * dt
        self.x += self.vx * dt
        self.y += self.vy * dt
        self.life -= dt
        return self.life > 0

    def draw(self, surf):
        ratio = max(0.0, self.life / max(0.001, self.max_life))
        alpha = int(255 * ratio)
        rad = max(1, int(self.size * (0.4 + 0.6 * ratio)))
        glow_s = pygame.Surface((rad * 4, rad * 4), pygame.SRCALPHA)
        pygame.draw.circle(glow_s, (*self.color, int(alpha * 0.35)), (rad * 2, rad * 2), rad * 2)
        pygame.draw.circle(glow_s, (*self.color, alpha), (rad * 2, rad * 2), rad)
        surf.blit(glow_s, (int(self.x - rad * 2), int(self.y - rad * 2)), special_flags=pygame.BLEND_ADD)


class JuicyFXManager:
    """Менеджер дофаминовых эффектов: искры снизу экрана, взрывы кликов, рябь и тряска."""
    def __init__(self, w, h):
        self.w = w
        self.h = h
        self.particles = []
        self.ripples = []
        self.shake_timer = 0.0
        self.shake_intensity = 0.0
        self.bokeh = [
            {
                "x": random.uniform(0, w),
                "y": random.uniform(TOPBAR_H, h),
                "r": random.uniform(28, 75),
                "vx": random.uniform(-12, 12),
                "vy": random.uniform(-10, 10),
                "col": random.choice([(24, 95, 55), (18, 82, 68), (40, 115, 50)])
            }
            for _ in range(14)
        ]
        # Нижнее неоново-зеленое свечение
        self.bottom_glow = pygame.Surface((w, 120), pygame.SRCALPHA)
        for row in range(120):
            t = row / 120.0
            a = int((t ** 2.2) * 44)
            pygame.draw.line(self.bottom_glow, (46, 229, 108, a), (0, row), (w, row))

    def trigger_shake(self, intensity=4.5, duration=0.14):
        self.shake_intensity = max(self.shake_intensity, intensity)
        self.shake_timer = max(self.shake_timer, duration)

    def spawn_hover_sparks(self, rect, count=2):
        for _ in range(count):
            sx = random.uniform(rect.left, rect.right)
            sy = random.uniform(rect.top, rect.bottom)
            col = random.choice([UI_ACCENT_GREEN, UI_ACCENT_LIME, UI_ACCENT_CYAN])
            self.particles.append(Particle(
                sx, sy,
                random.uniform(-35, 35),
                random.uniform(-65, -20),
                col, size=2.3, life=random.uniform(0.3, 0.55), gravity=40.0
            ))

    def spawn_click_burst(self, x, y, color=UI_ACCENT_GREEN, count=22):
        self.ripples.append({"x": x, "y": y, "r": 4.0, "max_r": 95.0, "alpha": 220, "col": color})
        self.trigger_shake(4.0, 0.13)
        for _ in range(count):
            ang = random.uniform(0, math.tau)
            spd = random.uniform(60, 260)
            col = random.choice([color, UI_ACCENT_LIME, UI_ACCENT_CYAN, (255, 255, 255)])
            self.particles.append(Particle(
                x, y,
                math.cos(ang) * spd,
                math.sin(ang) * spd - 45.0,
                col, size=random.uniform(2.5, 4.5), life=random.uniform(0.4, 0.8), gravity=320.0
            ))

    def update(self, dt):
        # Постоянные восходящие искры снизу экрана (как в CS2 / Source 2 меню)
        if len(self.particles) < 110 and random.random() < 0.65:
            sx = random.uniform(0, self.w)
            col = random.choice([UI_ACCENT_GREEN, UI_ACCENT_LIME, UI_ACCENT_CYAN])
            self.particles.append(Particle(
                sx, self.h + 4,
                random.uniform(-16, 16),
                random.uniform(-85, -35),
                col, size=random.uniform(1.8, 3.2), life=random.uniform(2.2, 4.2), gravity=-8.0
            ))

        for b in self.bokeh:
            b["x"] = (b["x"] + b["vx"] * dt) % self.w
            b["y"] = (b["y"] + b["vy"] * dt) % self.h

        self.particles = [p for p in self.particles if p.update(dt)]
        for rp in self.ripples:
            rp["r"] += 260.0 * dt
            rp["alpha"] = max(0, int(220 * (1.0 - rp["r"] / rp["max_r"])))
        self.ripples = [rp for rp in self.ripples if rp["r"] < rp["max_r"]]

        if self.shake_timer > 0:
            self.shake_timer = max(0.0, self.shake_timer - dt)
            if self.shake_timer == 0:
                self.shake_intensity = 0.0

    def get_shake_offset(self):
        if self.shake_timer <= 0:
            return (0, 0)
        mag = self.shake_intensity * (self.shake_timer / 0.14)
        return (int(random.uniform(-mag, mag)), int(random.uniform(-mag, mag)))

    def draw_background_fx(self, surf):
        surf.blit(self.bottom_glow, (0, self.h - 120))
        for b in self.bokeh:
            r = int(b["r"])
            bs = pygame.Surface((r * 2, r * 2), pygame.SRCALPHA)
            pygame.draw.circle(bs, (*b["col"], 22), (r, r), r)
            surf.blit(bs, (int(b["x"] - r), int(b["y"] - r)), special_flags=pygame.BLEND_ADD)

    def draw_foreground_fx(self, surf):
        for p in self.particles:
            p.draw(surf)
        for rp in self.ripples:
            rs = pygame.Surface((int(rp["r"] * 2 + 4), int(rp["r"] * 2 + 4)), pygame.SRCALPHA)
            c = int(rp["r"] + 2)
            pygame.draw.circle(rs, (*rp["col"], rp["alpha"]), (c, c), int(rp["r"]), 2)
            surf.blit(rs, (int(rp["x"] - c), int(rp["y"] - c)), special_flags=pygame.BLEND_ADD)


juicy_fx = JuicyFXManager(BASE_W, BASE_H)


class JuicyButton:
    """Кнопка с пружинной физикой, наклоном при наведении, переливающимся контуром и glow."""
    def __init__(self, key_id, text, accent=UI_ACCENT_GREEN, is_go_style=False):
        self.key_id = key_id
        self.text = text
        self.accent = accent
        self.is_go_style = is_go_style
        self.scale_spring = Spring(1.0, stiffness=320.0, damping=17.0)
        self.tilt_spring = Spring(0.0, stiffness=280.0, damping=16.0)
        self.was_hovered = False

    def update_and_draw(self, surf, rect, mouse_pos, mouse_clicked, dt, now_ms, font_obj, enabled=True):
        hov = enabled and rect.collidepoint(mouse_pos)
        if hov and not self.was_hovered:
            self.scale_spring.impulse(0.95)
            audio_fx.play("hover")
            juicy_fx.spawn_hover_sparks(rect, count=4)
        self.was_hovered = hov

        self.scale_spring.target = 1.045 if hov else 1.0
        if hov:
            rel_x = (mouse_pos[0] - rect.centerx) / max(1, rect.w * 0.5)
            self.tilt_spring.target = rel_x * 2.4
            if random.random() < 0.25:
                juicy_fx.spawn_hover_sparks(rect, count=1)
        else:
            self.tilt_spring.target = 0.0

        clicked_now = False
        if hov and mouse_clicked:
            self.scale_spring.impulse(-1.85)
            audio_fx.play("go" if self.is_go_style else "click")
            juicy_fx.spawn_click_burst(mouse_pos[0], mouse_pos[1], self.accent, count=26 if self.is_go_style else 18)
            clicked_now = True

        sc = max(0.88, min(1.16, self.scale_spring.update(dt)))
        ang = self.tilt_spring.update(dt)

        bw = max(10, int(rect.w * sc))
        bh = max(10, int(rect.h * sc))
        btn_s = pygame.Surface((bw + 16, bh + 16), pygame.SRCALPHA)
        inner = pygame.Rect(8, 8, bw, bh)

        # Свечение (Bloom) вокруг активной кнопки через BLEND_ADD
        if hov or self.is_go_style:
            pulse = 0.65 + 0.35 * math.sin(now_ms * 0.006)
            glow_a = int((65 if self.is_go_style else 42) * pulse)
            pygame.draw.rect(btn_s, (*self.accent, glow_a), inner.inflate(10, 10), border_radius=11)

        if self.is_go_style:
            # Переливающийся градиент в стиле кнопки GO в CS2
            for xi in range(bw):
                t = (xi / max(1, bw) + now_ms * 0.0007) % 1.0
                wave = 0.5 + 0.5 * math.sin(t * math.tau)
                r = int(22 + wave * 42)
                g = int(175 + wave * 68)
                b = int(78 + wave * 36)
                pygame.draw.line(btn_s, (r, g, b, 245), (inner.x + xi, inner.y), (inner.x + xi, inner.bottom - 1))
        else:
            bg_c = (28, 46, 36, 240) if hov else (19, 30, 24, 225)
            pygame.draw.rect(btn_s, bg_c, inner, border_radius=8)

        # Бегущий блик по контуру
        shimmer_x = int(((now_ms * 0.16) % (bw + 80)) - 40)
        border_c = UI_ACCENT_LIME if hov else self.accent
        pygame.draw.rect(btn_s, border_c, inner, 2, border_radius=8)
        if 0 <= shimmer_x < bw - 20:
            pygame.draw.line(btn_s, (255, 255, 255, 190), (inner.x + shimmer_x, inner.y + 1), (inner.x + shimmer_x + 20, inner.y + 1), 2)

        txt_col = (8, 16, 11) if self.is_go_style else (255, 255, 255)
        txt_s = font_obj.render(self.text, True, txt_col)
        btn_s.blit(txt_s, txt_s.get_rect(center=inner.center))

        if abs(ang) > 0.08:
            btn_s = pygame.transform.rotozoom(btn_s, -ang, 1.0)
        surf.blit(btn_s, btn_s.get_rect(center=rect.center))
        return clicked_now


class JuicySlider:
    """Дофаминовый ползунок с растяжением бегунка при перетаскивании."""
    def __init__(self, label, min_v, max_v, val):
        self.label = label
        self.min_v = min_v
        self.max_v = max_v
        self.val = val
        self.dragging = False
        self.stretch = Spring(1.0, stiffness=300.0, damping=16.0)

    def update_and_draw(self, surf, rect, mouse_pos, mouse_left, mouse_clicked, dt, font_obj):
        pygame.draw.rect(surf, UI_PANEL_CARD, rect, border_radius=8)
        pygame.draw.rect(surf, UI_ACCENT_GREEN if self.dragging else UI_BORDER_DIM, rect, 1, border_radius=8)
        surf.blit(font_obj.render(f"{self.label}: {self.val:.2f}", True, UI_TEXT_MAIN), (rect.x + 14, rect.y + 12))

        track = pygame.Rect(rect.right - 250, rect.centery - 4, 220, 8)
        pygame.draw.rect(surf, (12, 18, 15), track, border_radius=4)

        if track.inflate(14, 18).collidepoint(mouse_pos) and mouse_clicked:
            self.dragging = True
            self.stretch.impulse(1.6)
            audio_fx.play("click")
        if not mouse_left:
            self.dragging = False

        if self.dragging:
            ratio = max(0.0, min(1.0, (mouse_pos[0] - track.x) / max(1, track.w)))
            self.val = self.min_v + ratio * (self.max_v - self.min_v)
            self.stretch.target = 1.25
        else:
            self.stretch.target = 1.0

        st = self.stretch.update(dt)
        ratio = (self.val - self.min_v) / max(0.001, self.max_v - self.min_v)
        fill_w = int(track.w * ratio)
        if fill_w > 0:
            pygame.draw.rect(surf, UI_ACCENT_GREEN, (track.x, track.y, fill_w, track.h), border_radius=4)

        kx = track.x + fill_w
        kw = int(18 * st)
        kh = int(18 / max(0.85, st * 0.9))
        knob = pygame.Rect(0, 0, kw, kh)
        knob.center = (kx, track.centery)
        pygame.draw.rect(surf, UI_ACCENT_LIME if self.dragging else (240, 255, 245), knob, border_radius=6)
        return self.val


class JuicyToggle:
    """Упругий переключатель с пружинной анимацией бегунка."""
    def __init__(self, label, state=True):
        self.label = label
        self.state = bool(state)
        self.pos_spring = Spring(1.0 if self.state else 0.0, stiffness=340.0, damping=19.0)

    def update_and_draw(self, surf, rect, mouse_pos, mouse_clicked, dt, font_obj):
        hov = rect.collidepoint(mouse_pos)
        pygame.draw.rect(surf, (23, 36, 29) if hov else UI_PANEL_CARD, rect, border_radius=8)
        pygame.draw.rect(surf, UI_ACCENT_GREEN if self.state else UI_BORDER_DIM, rect, 1, border_radius=8)
        surf.blit(font_obj.render(self.label, True, UI_TEXT_MAIN), (rect.x + 14, rect.y + 13))

        sw_r = pygame.Rect(rect.right - 68, rect.centery - 13, 52, 26)
        if hov and mouse_clicked:
            self.state = not self.state
            self.pos_spring.impulse(1.8 if self.state else -1.8)
            audio_fx.play("click")
            juicy_fx.spawn_click_burst(sw_r.centerx, sw_r.centery, UI_ACCENT_GREEN, count=12)

        self.pos_spring.target = 1.0 if self.state else 0.0
        t = max(0.0, min(1.0, self.pos_spring.update(dt)))
        bg_c = (int(24 + t * 22), int(38 + t * 175), int(30 + t * 72))
        pygame.draw.rect(surf, bg_c, sw_r, border_radius=13)
        kx = int(sw_r.x + 13 + t * (sw_r.w - 26))
        pygame.draw.circle(surf, (255, 255, 255), (kx, sw_r.centery), 10)
        return self.state


# =========================================================================
# 5. ОТРИСОВКА КАРТОЧЕК И ГАЛОЧЕК В СТИЛЕ CS2
# =========================================================================
def draw_cs2_card(surface, rect, hovered=False, active=False, accent=UI_ACCENT_GREEN, show_checkmark=False):
    if hovered or active:
        pad = 6 if active else 4
        bloom = pygame.Surface((rect.w + pad * 2, rect.h + pad * 2), pygame.SRCALPHA)
        pygame.draw.rect(bloom, (*accent, 44 if active else 22), (0, 0, bloom.get_width(), bloom.get_height()), border_radius=10)
        surface.blit(bloom, (rect.x - pad, rect.y - pad), special_flags=pygame.BLEND_ADD)

    card_s = pygame.Surface((rect.w, rect.h), pygame.SRCALPHA)
    bg_col = (24, 38, 30, 238) if (hovered or active) else (16, 25, 20, 222)
    pygame.draw.rect(card_s, bg_col, (0, 0, rect.w, rect.h), border_radius=8)
    surface.blit(card_s, rect.topleft)

    b_col = accent if active else ((95, 165, 125) if hovered else UI_BORDER_DIM)
    pygame.draw.rect(surface, b_col, rect, 2 if active else 1, border_radius=8)

    if active:
        pygame.draw.rect(surface, accent, (rect.x, rect.y + 8, 3, max(4, rect.h - 16)), border_radius=2)

    if active and show_checkmark:
        cx, cy = rect.right - 16, rect.top + 16
        pygame.draw.circle(surface, accent, (cx, cy), 10)
        pygame.draw.lines(surface, (8, 16, 11), False, [(cx - 5, cy), (cx - 1, cy + 4), (cx + 5, cy - 4)], 2)


def draw_keycap_badge(surface, x, y, key_text, font_k, accent=UI_ACCENT_GREEN):
    tw, th = font_k.size(key_text)
    kw = max(24, tw + 12)
    kh = th + 6
    kr = pygame.Rect(x, y, kw, kh)
    pygame.draw.rect(surface, (10, 16, 13), kr.move(0, 2), border_radius=4)
    pygame.draw.rect(surface, (22, 36, 28), kr, border_radius=4)
    pygame.draw.rect(surface, accent, kr, 1, border_radius=4)
    txt_s = font_k.render(key_text, True, (245, 255, 248))
    surface.blit(txt_s, txt_s.get_rect(center=kr.center))
    return kw


def draw_status_badge(surface, x, y, w, h, label, value_str, dot_color, border_accent):
    br = pygame.Rect(x, y, w, h)
    s = pygame.Surface((w, h), pygame.SRCALPHA)
    pygame.draw.rect(s, (18, 28, 23, 230), (0, 0, w, h), border_radius=6)
    surface.blit(s, (x, y))
    pygame.draw.rect(surface, border_accent, br, 1, border_radius=6)
    pygame.draw.circle(surface, dot_color, (x + 13, y + h // 2), 4)
    f_lbl = pygame.font.SysFont("arial", 12, bold=True)
    f_val = pygame.font.SysFont("consolas", 12, bold=True)
    surface.blit(f_lbl.render(label, True, UI_TEXT_MUTED), (x + 25, y + (h - 14) // 2))
    v_s = f_val.render(value_str, True, UI_TEXT_MAIN)
    surface.blit(v_s, (br.right - v_s.get_width() - 10, y + (h - 14) // 2))


def build_tactical_background(w, h):
    surf = pygame.Surface((w, h))
    surf.fill(UI_BG_DARK)
    for y in range(0, h, 4):
        for x in range((y // 4) % 2 * 2, w, 4):
            surf.set_at((x, y), (13, 20, 16))
    return surf


tactical_bg = build_tactical_background(BASE_W, BASE_H)


# =========================================================================
# 6. ПРОТОКОЛ MODBUS ASCII + ДВУХСТОРОННИЙ ПУЛЬТ И MIL-SPEC WATCHDOG
# =========================================================================
class ModbusAsciiProtocol:
    @staticmethod
    def calc_lrc(payload_ascii: str) -> str:
        total = sum(ord(ch) for ch in payload_ascii) & 0xFF
        lrc = ((~total) + 1) & 0xFF
        return f"{lrc:02X}"

    @classmethod
    def verify_frame(cls, raw_line: str) -> bool:
        s = raw_line.strip()
        if not s.startswith(":") or len(s) < 7:
            return False
        body = s[1:-2]
        lrc_recv = s[-2:].upper()
        return cls.calc_lrc(body) == lrc_recv

    @classmethod
    def build_motor_frame(cls, slave_addr: int, motor_idx: int, speed_signed: int, line_ending="\r\n") -> str:
        addr_hex = f"{max(1, min(247, slave_addr)):02X}"
        func_hex = f"{max(1, min(99, motor_idx)):02X}"
        sign = "+" if speed_signed >= 0 else "-"
        spd_val = max(0, min(255, abs(int(speed_signed))))
        body = f"{addr_hex}{func_hex}{sign}{spd_val:02X}"
        return f":{body}{cls.calc_lrc(body)}{line_ending}"

    @classmethod
    def build_actuator_frame(cls, slave_addr: int, act_idx: int, direction: int, speed_val: int = 200, line_ending="\r\n") -> str:
        addr_hex = f"{max(1, min(247, slave_addr)):02X}"
        func_hex = f"{10 + max(1, min(9, act_idx)):02X}"
        sign = "+" if direction >= 0 else "-"
        spd_val = 0 if direction == 0 else max(0, min(255, abs(int(speed_val))))
        body = f"{addr_hex}{func_hex}{sign}{spd_val:02X}"
        return f":{body}{cls.calc_lrc(body)}{line_ending}"

    @classmethod
    def build_stop_all_frame(cls, slave_addr: int, line_ending="\r\n") -> str:
        addr_hex = f"{max(1, min(247, slave_addr)):02X}"
        body = f"{addr_hex}21+00"
        return f":{body}{cls.calc_lrc(body)}{line_ending}"


class MilitaryDiagnosticsSystem:
    """Система диагностики и защиты (MIL-SPEC): контроль пинга, LRC, потери пакетов, аварий."""
    def __init__(self):
        self.ping_ms = 12
        self.packet_loss_pct = 0.0
        self.crc_errors = 0
        self.link_alive = False
        self.last_heartbeat_ms = pygame.time.get_ticks()
        self.override_active = False
        self.threat_level = "НОРМА [DEFCON 5]"
        self.alerts = [
            "[OK] Ядро телеметрии инициализировано",
            "[OK] Проверка целостности LRC активна",
            "[INFO] Ожидание подключения контроллера...",
        ]
        self.serial_rx_log = [
            "SYS_BOOT: EUROBOT_2027_KERNEL_READY",
            "WAITING_FOR_HANDSHAKE...",
        ]
        self.serial_monitor_lines = [
            "Arduino Serial Monitor (115200 baud) готов.",
        ]

    def push_alert(self, msg):
        ts = time.strftime("%H:%M:%S")
        line = f"[{ts}] {msg}"
        if not self.alerts or self.alerts[-1] != line:
            self.alerts.append(line)
            if len(self.alerts) > 18:
                self.alerts.pop(0)

    def push_serial_rx(self, msg):
        ts = time.strftime("%H:%M:%S")
        self.serial_rx_log.append(f"[{ts}] RX << {msg}")
        if len(self.serial_rx_log) > 22:
            self.serial_rx_log.pop(0)
        self.serial_monitor_lines.append(f"{ts} -> {msg}")
        if len(self.serial_monitor_lines) > 35:
            self.serial_monitor_lines.pop(0)

    def report_crc_error(self, raw_pkt):
        self.crc_errors += 1
        self.threat_level = "ТРЕВОГА: ОШИБКА LRC [DEFCON 2]"
        self.push_alert(f"ERR_CRC: Поврежден пакет '{raw_pkt[:18]}' (Всего: {self.crc_errors})")
        audio_fx.play("alert")

    def trigger_emergency_override(self, reason="РУЧНОЙ ПЕРЕХВАТ (ROBOT_STOP)"):
        self.override_active = True
        self.threat_level = "ПЕРЕХВАТ УПРАВЛЕНИЯ [DEFCON 1]"
        self.push_alert(f"OVERRIDE: {reason}")
        self.push_serial_rx("ACK: ROBOT_STOP ВЫПОЛНЕН. БРАТ, Я ТУТ, ЖДУ РУЧНЫХ КОМАНД!")
        audio_fx.play("alert")

    def update(self, now_ms, serial_connected):
        self.link_alive = serial_connected
        if serial_connected:
            elapsed = now_ms - self.last_heartbeat_ms
            self.ping_ms = min(999, max(4, elapsed // 8))
            if elapsed > 2500:
                self.threat_level = "ПОТЕРЯ СВЯЗИ / ВЫСОКИЙ ПИНГ"
                self.push_alert(f"WARN_LINK: Пинг {self.ping_ms} мс! Проверьте кабель/радиоканал")
        else:
            self.ping_ms = 0
            if not self.override_active:
                self.threat_level = "ОФФЛАЙН / СИМУЛЯЦИЯ [DEFCON 4]"


mil_diag = MilitaryDiagnosticsSystem()


# =========================================================================
# 7. ПОЛЕ EUROBOT 2027 (THE LEGEND OF CAMELOT) — ТОЧНОСТЬ 1-В-1 (3000x2000 мм)
# =========================================================================
MATERIALS = {
    "eurobot2027": {"name": "Eurobot 2027 (Camelot)", "color": (68, 126, 62)},
    "sand":        {"name": "Песок",                  "color": (214, 186, 130)},
    "brick":       {"name": "Кирпич",                 "color": (168, 68, 56)},
    "metal":       {"name": "Металл",                 "color": (125, 136, 150)},
    "stone_box":   {"name": "Каменный блок ArUco",    "color": (198, 168, 124)},
}

FIELD_W, FIELD_H = 1000, 600


def draw_aruco_marker(surf, rect, marker_id=13):
    pygame.draw.rect(surf, (250, 250, 250), rect)
    pygame.draw.rect(surf, (15, 18, 20), rect, 1)
    inner = rect.inflate(-max(2, rect.w // 4), -max(2, rect.h // 4))
    pygame.draw.rect(surf, (15, 18, 20), inner)
    if inner.w >= 6:
        cw = max(1, inner.w // 3)
        ch = max(1, inner.h // 3)
        bits = [(0, 0), (2, 0), (1, 1), (0, 2), (2, 2)] if marker_id == 13 else [(1, 0), (0, 1), (2, 1), (1, 2)]
        for bx, by in bits:
            pygame.draw.rect(surf, (250, 250, 250), (inner.x + bx * cw, inner.y + by * ch, cw, ch))


def draw_eurobot_2027_field(surf, w, h):
    """
    Отрисовка игрового поля Eurobot 2027 'The Legend of Camelot' (3000 x 2000 мм)
    1-в-1 по официальным чертежам (Figure 1, Figure 2, Figure 8):
      - Слева (X: 0..950): Желтая команда (Замок, Тронный зал, Конюшни PAMI, Крепостная стена)
      - Справа (X: 2050..3000): Синяя команда (зеркально)
      - Рвы (Douves): 2 дугообразных водных канала + 2 центральных прямоугольных моста с синей рамкой
      - Навигационные линии: 2 симметричные кривые (черная обводка + белая полоса внутри)
      - 4 стартовых ArUco-маркера внутри дворов (по 2 у каждой команды)
      - 10 каменных карьеров (Carrière de pierre) и центральная эмблема CAMELOT.
    """
    sx = w / 3000.0
    sy = h / 2000.0

    def X(mm): return int(round(mm * sx))
    def Y(mm): return int(round(mm * sy))
    def R(x_mm, y_mm, w_mm, h_mm): return pygame.Rect(X(x_mm), Y(y_mm), max(1, X(w_mm)), max(1, Y(h_mm)))

    COL_GRASS        = (64, 128, 56)
    COL_GRASS_GRID   = (54, 112, 48)
    COL_TEAM_YELLOW  = (232, 172, 14)    # Левая половина (Желтый замок)
    COL_COURT_YELLOW = (206, 152, 18)
    COL_TEAM_BLUE    = (18, 98, 168)     # Правая половина (Синий замок)
    COL_COURT_BLUE   = (124, 152, 184)
    COL_THRONE_STONE = (132, 136, 142)
    COL_MOAT_WATER   = (24, 108, 196)
    COL_MOAT_SHORE   = (184, 116, 54)
    COL_STABLE_BROWN = (176, 104, 42)
    COL_RAMPART_GRAY = (156, 160, 166)
    COL_BORDER_RAL   = (186, 182, 172)

    surf.fill(COL_GRASS)

    # 1. Координатная сетка 100 мм с подписями каждые 500 мм
    font_grid = pygame.font.SysFont("consolas", max(8, Y(32)))
    for gx_mm in range(0, 3001, 100):
        px = X(gx_mm)
        maj = (gx_mm % 500 == 0)
        pygame.draw.line(surf, (86, 154, 78) if maj else COL_GRASS_GRID, (px, 0), (px, h), 1)
        if maj and 0 < gx_mm < 3000:
            surf.blit(font_grid.render(str(gx_mm), True, (220, 240, 220)), (px + 2, Y(24)))
    for gy_mm in range(0, 2001, 100):
        py = Y(gy_mm)
        maj = (gy_mm % 500 == 0)
        pygame.draw.line(surf, (86, 154, 78) if maj else COL_GRASS_GRID, (0, py), (w, py), 1)
        if maj and 0 < gy_mm < 2000:
            surf.blit(font_grid.render(str(gy_mm), True, (220, 240, 220)), (X(24), py + 2))

    # Центральная осевая линия X=1500
    pygame.draw.line(surf, (235, 242, 245), (X(1500), 0), (X(1500), h), 1)

    # 2. Дугообразные рвы с водой и песчаным берегом (Зона 5 - Douves)
    left_moat_outer = [
        (X(420), Y(160)), (X(820), Y(220)), (X(1080), Y(540)),
        (X(1135), Y(1000)), (X(1080), Y(1460)), (X(820), Y(1780)),
        (X(420), Y(1840)), (X(420), Y(1600)), (X(790), Y(1350)),
        (X(870), Y(1000)), (X(790), Y(650)), (X(420), Y(400))
    ]
    right_moat_outer = [(w - px, py) for (px, py) in left_moat_outer]
    pygame.draw.polygon(surf, COL_MOAT_SHORE, [(px + X(26), py) for px, py in left_moat_outer])
    pygame.draw.polygon(surf, COL_MOAT_SHORE, [(px - X(26), py) for px, py in right_moat_outer])
    pygame.draw.polygon(surf, COL_MOAT_WATER, left_moat_outer)
    pygame.draw.polygon(surf, COL_MOAT_WATER, right_moat_outer)

    # Синие диагональные зоны во рвах (как на Figure 2 и Figure 8)
    diag_zones = [
        [(X(660), Y(260)), (X(860), Y(290)), (X(980), Y(460)), (X(800), Y(540))],
        [(X(660), Y(1740)), (X(860), Y(1710)), (X(980), Y(1540)), (X(800), Y(1460))],
    ]
    for dz in diag_zones:
        pygame.draw.polygon(surf, (14, 58, 148), dz, 2)
        rdz = [(w - px, py) for (px, py) in dz]
        pygame.draw.polygon(surf, (14, 58, 148), rdz, 2)

    # 3. Центральные мосты через ров (Зона 5 - деревянный настил с синей обводкой)
    for bridge_x_mm in (1000, 1840):
        br = R(bridge_x_mm, 810, 160, 380)
        pygame.draw.rect(surf, (152, 92, 46), br)
        for plank_y in range(830, 1180, 35):
            pygame.draw.line(surf, (105, 60, 28), (br.left, Y(plank_y)), (br.right, Y(plank_y)), 1)
        pygame.draw.rect(surf, (14, 58, 155), br, 2)

    # 4. Дворы замков (Зона 2 - Cour du château): Желтый слева, Синий справа
    left_courtyard = [
        (X(0), Y(250)), (X(590), Y(250)), (X(855), Y(620)),
        (X(855), Y(1380)), (X(590), Y(1750)), (X(0), Y(1750))
    ]
    right_courtyard = [(w - px, py) for (px, py) in left_courtyard]
    pygame.draw.polygon(surf, COL_COURT_YELLOW, left_courtyard)
    pygame.draw.polygon(surf, COL_COURT_BLUE, right_courtyard)

    # 5. Тронный зал (Зона 1 - La salle du trône, 500x500 мм, старт робота)
    throne_left = R(0, 750, 500, 500)
    throne_right = R(2500, 750, 500, 500)
    pygame.draw.rect(surf, COL_THRONE_STONE, throne_left)
    pygame.draw.rect(surf, (245, 195, 25), throne_left, max(2, X(20)))
    pygame.draw.rect(surf, COL_THRONE_STONE, throne_right)
    pygame.draw.rect(surf, COL_TEAM_BLUE, throne_right, max(2, X(20)))

    # 6. Конюшни (Зона 3 - Écuries, стартовые зоны PAMI 450x250 мм по углам)
    stables = [
        (R(0, 0, 450, 250), (245, 195, 25)),
        (R(0, 1750, 450, 250), (245, 195, 25)),
        (R(2550, 0, 450, 250), COL_TEAM_BLUE),
        (R(2550, 1750, 450, 250), COL_TEAM_BLUE),
    ]
    for sr, tc in stables:
        pygame.draw.rect(surf, COL_STABLE_BROWN, sr)
        pygame.draw.rect(surf, tc, sr, max(2, X(16)))

    # 7. Крепостные стены и круглые башни (Зона 4 - Remparts)
    left_towers_mm = [
        (230, 285), (600, 355), (850, 680),
        (850, 1320), (600, 1645), (230, 1715),
    ]
    right_towers_mm = [(3000 - tx, ty) for (tx, ty) in left_towers_mm]

    def draw_wall_segment(x1, y1, x2, y2):
        cx_m, cy_m = (x1 + x2) * 0.5, (y1 + y2) * 0.5
        ang = -math.degrees(math.atan2(y2 - y1, x2 - x1)) + 90.0
        ww, wh = max(4, X(145)), max(8, Y(390))
        ws = pygame.Surface((ww, wh), pygame.SRCALPHA)
        pygame.draw.rect(ws, COL_RAMPART_GRAY, (0, 0, ww, wh), border_radius=2)
        pygame.draw.rect(ws, (75, 80, 86), (0, 0, ww, wh), 1, border_radius=2)
        rw = pygame.transform.rotate(ws, ang)
        surf.blit(rw, rw.get_rect(center=(X(cx_m), Y(cy_m))))

    for i in range(5):
        draw_wall_segment(*left_towers_mm[i], *left_towers_mm[i + 1])
        draw_wall_segment(*right_towers_mm[i], *right_towers_mm[i + 1])

    t_rad = max(5, X(100))
    for tx, ty in left_towers_mm + right_towers_mm:
        pygame.draw.circle(surf, COL_RAMPART_GRAY, (X(tx), Y(ty)), t_rad)
        pygame.draw.circle(surf, (65, 70, 76), (X(tx), Y(ty)), t_rad, 2)
        pygame.draw.line(surf, (80, 85, 92), (X(tx) - t_rad + 2, Y(ty)), (X(tx) + t_rad - 2, Y(ty)), 1)

    # 8. Навигационные линии следования (черная обводка + белая линия внутри)
    nav_top = [
        (X(180), Y(215)), (X(660), Y(215)), (X(1180), Y(565)),
        (X(1820), Y(565)), (X(2340), Y(215)), (X(2820), Y(215))
    ]
    nav_bot = [(px, h - py) for (px, py) in nav_top]
    pygame.draw.lines(surf, (15, 18, 20), False, nav_top, max(4, Y(42)))
    pygame.draw.lines(surf, (248, 248, 248), False, nav_top, max(2, Y(18)))
    pygame.draw.lines(surf, (15, 18, 20), False, nav_bot, max(4, Y(42)))
    pygame.draw.lines(surf, (248, 248, 248), False, nav_bot, max(2, Y(18)))

    # 9. 4 фиксированных ArUco-маркера во дворах (как на Figure 8)
    for ax_mm, ay_mm in [(560, 520), (560, 1480), (2440, 520), (2440, 1480)]:
        draw_aruco_marker(surf, R(ax_mm - 55, ay_mm - 55, 110, 110), marker_id=42)

    # 10. Разметка 10 каменных карьеров (Зона 6 - Carrière de pierre)
    quarry_centers_mm = [
        (720, 75), (1140, 75), (1860, 75), (2280, 75),
        (720, 1925), (1140, 1925), (1860, 1925), (2280, 1925),
        (1500, 620), (1500, 1380),
    ]
    for qx_mm, qy_mm in quarry_centers_mm:
        qr = R(qx_mm - 175, qy_mm - 65, 350, 130)
        pygame.draw.rect(surf, (240, 240, 240), qr, 1)

    # 11. Центральная эмблема 'The legend of CAMELOT' (1230..1770, 810..1190)
    emblem_r = R(1230, 810, 540, 380)
    pygame.draw.rect(surf, (206, 178, 122), emblem_r, border_radius=6)
    pygame.draw.rect(surf, (130, 95, 45), emblem_r, 2, border_radius=6)
    cx_e, cy_e = emblem_r.center
    # Пламя и наковальня с мечом Экскалибур
    pygame.draw.polygon(surf, (235, 75, 15), [
        (cx_e - X(60), cy_e - Y(140)), (cx_e - X(115), cy_e - Y(20)),
        (cx_e - X(75), cy_e + Y(30)), (cx_e - X(35), cy_e + Y(30)),
        (cx_e - X(15), cy_e - Y(25))
    ])
    pygame.draw.polygon(surf, (95, 100, 108), [
        (cx_e - X(110), cy_e + Y(95)), (cx_e - X(85), cy_e + Y(35)),
        (cx_e - X(25), cy_e + Y(35)), (cx_e - X(5), cy_e + Y(95))
    ])
    pygame.draw.line(surf, (230, 238, 245), (cx_e - X(60), cy_e - Y(125)), (cx_e - X(60), cy_e + Y(45)), max(2, X(12)))
    pygame.draw.line(surf, (235, 175, 20), (cx_e - X(95), cy_e - Y(75)), (cx_e - X(25), cy_e - Y(75)), max(2, Y(14)))

    f_sub = pygame.font.SysFont("georgia", max(8, Y(38)), italic=True)
    f_main = pygame.font.SysFont("georgia", max(11, Y(76)), bold=True)
    surf.blit(f_sub.render("The legend of", True, (42, 28, 18)), (cx_e - X(25), emblem_r.top + Y(48)))
    surf.blit(f_main.render("CAMELOT", True, (168, 28, 22)), (cx_e - X(45), emblem_r.centery - Y(15)))

    # Внешний бортик стола RAL 7032
    pygame.draw.rect(surf, COL_BORDER_RAL, (0, 0, w, h), max(3, X(22)))


floor_cache = {}
def get_floor_surface(mat_key):
    if mat_key not in floor_cache:
        s = pygame.Surface((FIELD_W, FIELD_H))
        if mat_key == "eurobot2027":
            draw_eurobot_2027_field(s, FIELD_W, FIELD_H)
        else:
            s.fill((22, 32, 26))
            for gx in range(0, FIELD_W, 100):
                pygame.draw.line(s, (36, 54, 44), (gx, 0), (gx, FIELD_H), 1)
            for gy in range(0, FIELD_H, 100):
                pygame.draw.line(s, (36, 54, 44), (0, gy), (FIELD_W, gy), 1)
        floor_cache[mat_key] = s
    return floor_cache[mat_key]


# =========================================================================
# 8. ФИЗИКА РОБОТА (ZERO DRIFT + КРАБОВЫЙ ХОД)
# =========================================================================
class ZeroDriftRobotPhysics:
    def __init__(self):
        self.vx = 0.0
        self.vy = 0.0
        self.omega = 0.0
        self.wheel_spin_phases = {}
        self.wheel_loads = {}

    def reset(self):
        self.vx = self.vy = self.omega = 0.0
        self.wheel_spin_phases.clear()
        self.wheel_loads.clear()

    def step(self, pos_vec, theta_rad, motors_cfg, motor_target_omega, dt, field_objects, crab_override_dir=0.0):
        if dt <= 0.0 or not motors_cfg:
            self.vx = self.vy = self.omega = 0.0
            return pos_vec, theta_rad

        sum_vx_loc = 0.0
        sum_vy_loc = 0.0
        sum_omega = 0.0
        active_wheels = 0
        total_wheels = len(motors_cfg)
        omni_count = sum(1 for m in motors_cfg if m.get("wheel", "omni") == "omni")

        for m in motors_cfg:
            m_id = m["id"]
            w_mot = float(motor_target_omega.get(m_id, 0.0))
            r_wheel = float(m.get("radius", 22.0))
            alpha_rad = math.radians(-float(m.get("angle", 0.0)))
            w_type = m.get("wheel", "omni")

            prev_ph = self.wheel_spin_phases.get(m_id, 0.0)
            self.wheel_spin_phases[m_id] = (prev_ph + w_mot * dt * 1.4) % math.tau
            self.wheel_loads[m_id] = min(1.0, abs(w_mot) / 13.5)

            if abs(w_mot) < 1e-4:
                continue

            active_wheels += 1
            v_rim = w_mot * r_wheel * 0.72
            fx_loc = v_rim * math.cos(alpha_rad)
            fy_loc = v_rim * math.sin(alpha_rad)
            if w_type == "standard":
                fy_loc *= 0.12

            sum_vx_loc += fx_loc
            sum_vy_loc += fy_loc
            x_loc = float(m["x"])
            y_loc = -float(m["y"])
            r_sq = max(900.0, x_loc * x_loc + y_loc * y_loc)
            sum_omega += (x_loc * fy_loc - y_loc * fx_loc) / r_sq

        if active_wheels == 0 and abs(crab_override_dir) < 1e-4:
            self.vx = self.vy = self.omega = 0.0
            return pos_vec, theta_rad

        scale_factor = 1.0 / max(1.0, total_wheels * 0.52)
        v_loc_x = sum_vx_loc * scale_factor
        v_loc_y = sum_vy_loc * scale_factor
        omega_now = sum_omega * (1.25 / max(1.0, total_wheels * 0.45))

        if abs(crab_override_dir) > 1e-4:
            if omni_count >= 2:
                avg_w = sum(abs(float(motor_target_omega.get(m["id"], 0.0))) for m in motors_cfg) / max(1, total_wheels)
                avg_r = sum(float(m.get("radius", 22.0)) for m in motors_cfg) / max(1, total_wheels)
                v_loc_x = 0.0
                v_loc_y = crab_override_dir * (avg_w * avg_r * 0.72 * (omni_count / float(total_wheels)))
                omega_now = 0.0
            else:
                v_loc_y = 0.0
                omega_now = 0.0

        cos_t = math.cos(theta_rad)
        sin_t = math.sin(theta_rad)
        vx_world = v_loc_x * cos_t - v_loc_y * sin_t
        vy_world = v_loc_x * sin_t + v_loc_y * cos_t

        self.vx = vx_world
        self.vy = vy_world
        self.omega = omega_now

        dx_scr = vx_world * dt
        dy_scr = -vy_world * dt
        new_theta = (theta_rad + omega_now * dt) % math.tau

        final_pos = pygame.math.Vector2(pos_vec.x, pos_vec.y)
        for axis in ("x", "y"):
            test_p = pygame.math.Vector2(final_pos.x, final_pos.y)
            if axis == "x":
                test_p.x += dx_scr
            else:
                test_p.y += dy_scr

            hitbox = pygame.Rect(0, 0, 68, 68)
            hitbox.center = (round(test_p.x), round(test_p.y))
            blocked = False
            for obj in field_objects:
                if hitbox.colliderect(obj["rect"]):
                    if obj["type"] == "wall":
                        blocked = True
                    elif obj["type"] == "box":
                        push_x = round(dx_scr) if axis == "x" else 0
                        push_y = round(dy_scr) if axis == "y" else 0
                        moved_box = obj["rect"].move(push_x, push_y)
                        moved_box.clamp_ip(pygame.Rect(10, 10, FIELD_W - 20, FIELD_H - 20))
                        if not any(moved_box.colliderect(other["rect"]) for other in field_objects if other is not obj):
                            obj["rect"] = moved_box
                        else:
                            blocked = True
            if not blocked:
                final_pos = test_p

        final_pos.x = max(44, min(FIELD_W - 44, final_pos.x))
        final_pos.y = max(44, min(FIELD_H - 44, final_pos.y))
        return final_pos, new_theta


robot_physics = ZeroDriftRobotPhysics()


def find_safe_spawn_position(field_objs, preferred_pos=(85, 300)):
    cx, cy = preferred_pos
    for radius in range(0, 460, 20):
        steps = 1 if radius == 0 else max(8, int(2 * math.pi * radius / 20))
        for s in range(steps):
            ang = 2.0 * math.pi * s / steps
            tx = int(cx + math.cos(ang) * radius)
            ty = int(cy + math.sin(ang) * radius)
            if not (55 <= tx <= FIELD_W - 55 and 55 <= ty <= FIELD_H - 55):
                continue
            tr_box = pygame.Rect(0, 0, 74, 74)
            tr_box.center = (tx, ty)
            if not any(tr_box.colliderect(o["rect"]) for o in field_objs):
                return pygame.math.Vector2(tx, ty)
    return pygame.math.Vector2(85, 300)


# =========================================================================
# 9. ФАЙЛОВАЯ СИСТЕМА ХРАНЕНИЯ В .TXT (demo, sessions, robot, fields, mcu)
# =========================================================================
DIRS = {
    "demo":     "demo",
    "sessions": "sessions",
    "robot":    "robot",
    "fields":   "fields",
    "mcu":      "mcu",
}

for d_path in DIRS.values():
    os.makedirs(d_path, exist_ok=True)


def create_eurobot_2027_stones():
    quarry_centers_mm = [
        (720, 75), (1140, 75), (1860, 75), (2280, 75),
        (720, 1925), (1140, 1925), (1860, 1925), (2280, 1925),
        (1500, 620), (1500, 1380),
    ]
    objs = []
    for qx_mm, qy_mm in quarry_centers_mm:
        cx_px = int(round(qx_mm * (FIELD_W / 3000.0)))
        cy_px = int(round(qy_mm * (FIELD_H / 2000.0)))
        for off_x in (-34, 0, 34):
            objs.append({
                "x": cx_px + off_x - 14,
                "y": cy_px - 10,
                "w": 28,
                "h": 20,
                "type": "box",
                "mat": "stone_box",
                "aruco_id": 13,
            })
    return objs


def save_robot_txt(robot_cfg, filename=None):
    if not filename:
        safe = "".join(c if c.isalnum() else "_" for c in robot_cfg["name"])[:24]
        filename = f"{safe}.txt"
    path = os.path.join(DIRS["robot"], filename)
    lines = [
        "# REM_ROBOT_CONFIG_V1",
        f"NAME={robot_cfg['name']}",
        f"SHAPE={robot_cfg.get('shape', 'rect')}",
        "[MOTORS]",
    ]
    for m in robot_cfg.get("motors", []):
        lines.append(f"MOTOR={m['id']},{m['x']},{m['y']},{m.get('wheel','omni')},{m.get('angle',0)},{m.get('radius',22)}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    robot_cfg["_filename"] = filename
    return filename


def load_robots_from_txt():
    res = []
    for fn in sorted(os.listdir(DIRS["robot"])):
        if not fn.endswith(".txt"):
            continue
        p = os.path.join(DIRS["robot"], fn)
        try:
            with open(p, "r", encoding="utf-8") as f:
                cfg = {"name": fn[:-4], "shape": "rect", "motors": [], "_filename": fn}
                for ln in f:
                    ln = ln.strip()
                    if ln.startswith("NAME="):
                        cfg["name"] = ln[5:]
                    elif ln.startswith("SHAPE="):
                        cfg["shape"] = ln[6:]
                    elif ln.startswith("MOTOR="):
                        parts = ln[6:].split(",")
                        if len(parts) >= 6:
                            cfg["motors"].append({
                                "id": int(parts[0]),
                                "x": float(parts[1]),
                                "y": float(parts[2]),
                                "wheel": parts[3],
                                "angle": float(parts[4]),
                                "radius": float(parts[5]),
                            })
                if cfg["motors"]:
                    res.append(cfg)
        except Exception:
            pass
    if not res:
        defaults = [
            {"name": "Eurobot 4WD Omni", "shape": "rect",
             "motors": [
                 {"id": 1, "x": 36, "y": -44, "wheel": "omni", "angle": 0, "radius": 22},
                 {"id": 2, "x": 36, "y": 44,  "wheel": "omni", "angle": 0, "radius": 22},
                 {"id": 3, "x": -36, "y": -44, "wheel": "omni", "angle": 0, "radius": 22},
                 {"id": 4, "x": -36, "y": 44,  "wheel": "omni", "angle": 0, "radius": 22},
             ]},
            {"name": "Гибрид Omni/Std", "shape": "rect",
             "motors": [
                 {"id": 1, "x": 36, "y": -44, "wheel": "omni",     "angle": 0, "radius": 22},
                 {"id": 2, "x": 36, "y": 44,  "wheel": "omni",     "angle": 0, "radius": 22},
                 {"id": 3, "x": -36, "y": -44, "wheel": "standard", "angle": 0, "radius": 22},
                 {"id": 4, "x": -36, "y": 44,  "wheel": "standard", "angle": 0, "radius": 22},
             ]},
            {"name": "Eurobot 2WD Standard", "shape": "square",
             "motors": [
                 {"id": 1, "x": 0, "y": -44, "wheel": "standard", "angle": 0, "radius": 22},
                 {"id": 2, "x": 0, "y": 44,  "wheel": "standard", "angle": 0, "radius": 22},
             ]},
        ]
        for idx, d in enumerate(defaults):
            save_robot_txt(d, f"robot_{idx+1}.txt")
            res.append(d)
    return res


def save_field_txt(field_cfg, filename=None):
    if not filename:
        safe = "".join(c if c.isalnum() else "_" for c in field_cfg["name"])[:24]
        filename = f"{safe}.txt"
    path = os.path.join(DIRS["fields"], filename)
    lines = [
        "# REM_FIELD_CONFIG_V1",
        f"NAME={field_cfg['name']}",
        f"FLOOR={field_cfg.get('floor_mat', 'eurobot2027')}",
        "[OBJECTS]",
    ]
    for o in field_cfg.get("objects", []):
        lines.append(f"OBJ={o['x']},{o['y']},{o['w']},{o['h']},{o['type']},{o.get('mat','stone_box')},{o.get('aruco_id',13)}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    field_cfg["_filename"] = filename
    return filename


def load_fields_from_txt():
    res = []
    for fn in sorted(os.listdir(DIRS["fields"])):
        if not fn.endswith(".txt"):
            continue
        p = os.path.join(DIRS["fields"], fn)
        try:
            with open(p, "r", encoding="utf-8") as f:
                cfg = {"name": fn[:-4], "floor_mat": "eurobot2027", "objects": [], "_filename": fn}
                for ln in f:
                    ln = ln.strip()
                    if ln.startswith("NAME="):
                        cfg["name"] = ln[5:]
                    elif ln.startswith("FLOOR="):
                        cfg["floor_mat"] = ln[6:]
                    elif ln.startswith("OBJ="):
                        pts = ln[4:].split(",")
                        if len(pts) >= 7:
                            cfg["objects"].append({
                                "x": int(pts[0]), "y": int(pts[1]),
                                "w": int(pts[2]), "h": int(pts[3]),
                                "type": pts[4], "mat": pts[5], "aruco_id": int(pts[6])
                            })
                res.append(cfg)
        except Exception:
            pass
    if not res:
        eb = {"name": "Eurobot 2027 (Camelot)", "floor_mat": "eurobot2027", "objects": create_eurobot_2027_stones()}
        tr_f = {
            "name": "Тренировочный полигон", "floor_mat": "metal",
            "objects": [
                {"x": 240, "y": 140, "w": 40, "h": 260, "type": "wall", "mat": "brick", "aruco_id": 0},
                {"x": 720, "y": 180, "w": 40, "h": 260, "type": "wall", "mat": "brick", "aruco_id": 0},
                {"x": 460, "y": 260, "w": 44, "h": 44, "type": "box", "mat": "stone_box", "aruco_id": 13},
            ]
        }
        save_field_txt(eb, "eurobot_2027_camelot.txt")
        save_field_txt(tr_f, "training_arena.txt")
        res = [eb, tr_f]
    return res


def save_demo_txt(demo_name, events_list, filename=None):
    if not filename:
        filename = f"demo_{time.strftime('%Y%m%d_%H%M%S')}.txt"
    path = os.path.join(DIRS["demo"], filename)
    lines = [
        "# REM_DEMO_RECORD_V1",
        f"TITLE={demo_name}",
        f"CREATED={time.strftime('%Y-%m-%d %H:%M:%S')}",
        f"COUNT={len(events_list)}",
        "[FRAMES]",
    ]
    for ev in events_list:
        m_str = ";".join(f"{k}:{v}" for k, v in ev.get("motors", {}).items())
        a_str = ";".join(f"{k}:{v}" for k, v in ev.get("acts", {}).items())
        fr_str = "|".join(fr.strip() for fr in ev.get("frames", []))
        lines.append(f"STEP={ev['t_ms']}|{m_str}|{a_str}|{fr_str}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return filename


def load_demos_from_txt():
    res = []
    for fn in sorted(os.listdir(DIRS["demo"]), reverse=True):
        if not fn.endswith(".txt"):
            continue
        p = os.path.join(DIRS["demo"], fn)
        try:
            with open(p, "r", encoding="utf-8") as f:
                raw_text = f.read()
            d_obj = {"filename": fn, "title": fn[:-4], "created": "", "events": [], "raw_text": raw_text}
            for ln in raw_text.splitlines():
                ln = ln.strip()
                if ln.startswith("TITLE="):
                    d_obj["title"] = ln[6:]
                elif ln.startswith("CREATED="):
                    d_obj["created"] = ln[8:]
                elif ln.startswith("STEP="):
                    pts = ln[5:].split("|", 3)
                    if len(pts) >= 3:
                        t_ms = int(pts[0])
                        motors = {}
                        if pts[1]:
                            for kv in pts[1].split(";"):
                                if ":" in kv:
                                    k, v = kv.split(":", 1)
                                    motors[k] = int(v)
                        acts = {}
                        if pts[2]:
                            for kv in pts[2].split(";"):
                                if ":" in kv:
                                    k, v = kv.split(":", 1)
                                    acts[k] = int(v)
                        frames = pts[3].split("|") if len(pts) > 3 and pts[3] else []
                        d_obj["events"].append({"t_ms": t_ms, "motors": motors, "acts": acts, "frames": frames})
            res.append(d_obj)
        except Exception:
            pass
    if not res:
        sample_events = [
            {"t_ms": 0,    "motors": {"1": 210, "2": 210, "3": 210, "4": 210}, "acts": {"1": 0, "2": 0, "3": 0}, "frames": [":0101+D22C", ":0102+D22B"]},
            {"t_ms": 900,  "motors": {"1": -180, "2": 180, "3": -180, "4": 180}, "acts": {"1": 0, "2": 0, "3": 0}, "frames": [":0101-B44A", ":0102+B449"]},
            {"t_ms": 1500, "motors": {"1": 210, "2": 210, "3": 210, "4": 210}, "acts": {"1": 1, "2": 0, "3": 0}, "frames": [":0111+D21C"]},
            {"t_ms": 2300, "motors": {"1": 0, "2": 0, "3": 0, "4": 0}, "acts": {"1": 0, "2": 0, "3": 0}, "frames": [":0121+00DD"]},
        ]
        fn = save_demo_txt("Автономный выезд из Тронного Зала", sample_events, "demo_camelot_start.txt")
        return load_demos_from_txt()
    return res


saved_robots = load_robots_from_txt()
saved_fields = load_fields_from_txt()
saved_demos = load_demos_from_txt()

active_robot_idx = 0
active_field_idx = 0
selected_demo_idx = 0


# =========================================================================
# 10. ЖУРНАЛ СЕССИЙ КЦ (ХРАНЕНИЕ В ПАПКЕ sessions/*.txt)
# =========================================================================
class CommandSessionRecorder:
    def __init__(self):
        self.sessions = []
        self.current_filename = f"session_{time.strftime('%Y%m%d_%H%M%S')}.txt"
        self.current_header = f"========= {time.strftime('%Y-%m-%d %H:%M:%S')} ========="
        self.current_commands = ["open_window"]
        self.active_drive_cmd = None
        self.active_drive_start_ms = 0
        self.load_all_from_dir()

    def load_all_from_dir(self):
        loaded = []
        for fn in sorted(os.listdir(DIRS["sessions"]), reverse=True):
            if not fn.endswith(".txt") or fn == self.current_filename:
                continue
            p = os.path.join(DIRS["sessions"], fn)
            try:
                with open(p, "r", encoding="utf-8") as f:
                    parsed = self.parse_script_text(f.read())
                    parsed["filename"] = fn
                    loaded.append(parsed)
            except Exception:
                pass
        self.sessions = [{
            "filename": self.current_filename,
            "header": self.current_header,
            "commands": self.current_commands,
        }] + loaded

    def save_current_session(self):
        p = os.path.join(DIRS["sessions"], self.current_filename)
        try:
            with open(p, "w", encoding="utf-8") as f:
                f.write(self.format_session_script(self.sessions[0]))
        except Exception:
            pass

    def record(self, cmd_str: str):
        c = cmd_str.strip().rstrip(";")
        if not c:
            return
        self.current_commands.append(c)
        self.save_current_session()

    def track_drive_state(self, action_key, now_ms):
        if action_key == self.active_drive_cmd:
            return
        if self.active_drive_cmd is not None:
            dur = max(20, now_ms - self.active_drive_start_ms)
            self.record(f"drive {self.active_drive_cmd} {dur}ms")
        self.active_drive_cmd = action_key
        self.active_drive_start_ms = now_ms

    def format_session_script(self, session_dict):
        header = session_dict.get("header", self.current_header)
        cmds = session_dict.get("commands", [])
        joined = "; ".join(cmds) + (";" if cmds else "")
        return f"{header}\n{joined}"

    @staticmethod
    def parse_script_text(raw_text: str):
        lines = [ln.strip() for ln in raw_text.splitlines() if ln.strip()]
        header = f"========= {time.strftime('%Y-%m-%d %H:%M:%S')} ========="
        body_parts = []
        for ln in lines:
            if ln.startswith("===") and ln.endswith("==="):
                header = ln
            else:
                body_parts.append(ln)
        cmds = [c.strip() for c in " ".join(body_parts).split(";") if c.strip()]
        return {"header": header, "commands": cmds}


cmd_recorder = CommandSessionRecorder()


# =========================================================================
# 11. ТАЙМЕР МАТЧА И ПОДСЧЕТ БАЛЛОВ EUROBOT 2027
# =========================================================================
class MatchTimerAndScore:
    def __init__(self, duration_sec=100.0):
        self.duration_sec = duration_sec
        self.remaining_sec = duration_sec
        self.running = False
        self.score = 0

    def toggle(self):
        self.running = not self.running
        cmd_recorder.record("timer_start" if self.running else "timer_pause")

    def reset(self):
        self.running = False
        self.remaining_sec = self.duration_sec
        cmd_recorder.record("timer_reset")

    def add_score(self, delta: int):
        self.score = max(0, self.score + int(delta))
        cmd_recorder.record(f"score_add {delta:+d}")

    def update(self, dt):
        if self.running:
            self.remaining_sec = max(0.0, self.remaining_sec - dt)
            if self.remaining_sec <= 0.0:
                self.running = False
                cmd_recorder.record("timer_finished")


match_tracker = MatchTimerAndScore(100.0)


# =========================================================================
# 12. КОНСОЛЬ РАЗРАБОТЧИКА (ОТКРЫВАЕТСЯ СВЕРХУ, НЕ ЗАКРЫВАЯ ПАНЕЛИ)
# =========================================================================
class DeveloperConsole:
    def __init__(self):
        self.is_open = False
        self.input_text = ""
        self.logs = [
            "REM // TACTICAL CONSOLE (Нажмите '=' для сворачивания)",
            "Команды: robot_stop | ping_robot | move_left 2 | speed_mode 1..3 | score_add 10",
        ]
        self.font = pygame.font.SysFont("consolas", 14, bold=True)

    def log(self, msg):
        self.logs.append(str(msg))
        if len(self.logs) > 10:
            self.logs.pop(0)

    def handle_event(self, event, ctx):
        if event.type != pygame.KEYDOWN:
            return False
        if event.unicode == "=" or event.key == pygame.K_EQUALS:
            self.is_open = not self.is_open
            audio_fx.play("click")
            return True
        if not self.is_open:
            return False
        if event.key == pygame.K_RETURN:
            cmd = self.input_text.strip()
            self.input_text = ""
            if cmd:
                self.execute(cmd, ctx)
        elif event.key == pygame.K_BACKSPACE:
            self.input_text = self.input_text[:-1]
        elif event.unicode and event.unicode.isprintable():
            self.input_text += event.unicode
        return True

    def execute(self, raw_cmd, ctx):
        self.log(f"] {raw_cmd}")
        cmd_recorder.record(raw_cmd)
        parts = raw_cmd.split()
        if not parts:
            return
        cmd = parts[0].lower()
        if cmd == "robot_stop":
            mil_diag.trigger_emergency_override("КОМАНДА КОНСОЛИ: ROBOT_STOP")
            ctx["send_manual_cmd"]("ROBOT_STOP", "АВАРИЙНЫЙ СТОП! УПРАВЛЕНИЕ ПЕРЕВЕДЕНО НА ОПЕРАТОРА")
            self.log("ОК: Робот остановлен. Ручное управление (клавиатура / пульт) АКТИВНО.")
        elif cmd == "ping_robot":
            mil_diag.push_serial_rx("PONG: БРАТ, Я НА СВЯЗИ! АКБ 12.4V, МОТОРЫ ГОТОВЫ")
            self.log("РОБОТ ОТВЕТИЛ: Брат, я тут! Связь стабильна.")
        elif cmd == "move_left":
            cm = parts[1] if len(parts) > 1 else "2"
            ctx["send_manual_cmd"](f"MOVE_LEFT_{cm}CM", f"ОТПРАВЛЕНО: ДВИЖЕНИЕ ВЛЕВО НА {cm} СМ -> РОБОТ: ПРОЕХАЛ {cm} СМ ВЛЕВО")
            self.log(f"TX -> Движение влево {cm} см | RX <- Проехал {cm} см влево")
        elif cmd == "clear":
            self.logs.clear()
        elif cmd == "respawn":
            ctx["respawn"]()
        elif cmd == "speed_mode" and len(parts) > 1:
            try:
                apply_speed_mode(int(parts[1]))
            except ValueError:
                pass
        elif cmd == "score_add" and len(parts) > 1:
            try:
                match_tracker.add_score(int(parts[1]))
            except ValueError:
                pass
        else:
            self.log(f"Неизвестная команда: '{cmd}'. Доступно: robot_stop, ping_robot, move_left 2")

    def draw(self, surface):
        if not self.is_open:
            return
        # Полупрозрачная консоль сверху: не закрывает нижние и центральные блоки управления
        panel = pygame.Surface((BASE_W, 210), pygame.SRCALPHA)
        panel.fill((8, 13, 11, 232))
        pygame.draw.line(panel, UI_ACCENT_GREEN, (0, 208), (BASE_W, 208), 2)
        surface.blit(panel, (0, TOPBAR_H))
        surface.blit(self.font.render("REM // TACTICAL OVERRIDE CONSOLE", True, UI_ACCENT_GREEN), (14, TOPBAR_H + 6))
        for idx, line in enumerate(self.logs[-8:]):
            surface.blit(self.font.render(line, True, UI_TEXT_MAIN), (14, TOPBAR_H + 26 + idx * 17))
        pygame.draw.rect(surface, (18, 28, 23), (12, TOPBAR_H + 174, BASE_W - 24, 26), border_radius=5)
        pygame.draw.rect(surface, UI_ACCENT_GREEN, (12, TOPBAR_H + 174, BASE_W - 24, 26), 1, border_radius=5)
        surface.blit(self.font.render(f"> {self.input_text}_", True, UI_ACCENT_LIME), (18, TOPBAR_H + 178))


dev_console = DeveloperConsole()


# =========================================================================
# 13. SERIAL-ПОРТЫ РОБОТА И ВТОРОГО ФИЗИЧЕСКОГО ПУЛЬТА ARDUINO
# =========================================================================
def scan_serial_ports():
    if not HAS_SERIAL:
        return ["COM3", "COM4", "COM5"]
    ports = [p.device for p in serial.tools.list_ports.comports()]
    return ports if ports else ["COM3", "COM4"]


available_ports = scan_serial_ports()
robot_com_port = available_ports[0]
remote_com_port = available_ports[1] if len(available_ports) > 1 else available_ports[0]
SerialRobotObj = None
SerialRemoteObj = None

DEFAULT_20_PARAMS = [
    {"key": "baud_rate",       "name": "01. Скорость UART робота (бод)",   "val": 115200, "options": [9600, 19200, 38400, 57600, 115200]},
    {"key": "remote_baud",     "name": "02. Скорость пульта Arduino (бод)", "val": 115200, "options": [9600, 38400, 115200]},
    {"key": "modbus_addr",     "name": "03. Адрес Modbus Slave (HEX)",      "val": 1,      "min": 1, "max": 32, "step": 1},
    {"key": "base_speed_pwm",  "name": "04. Базовая скорость ШИМ",          "val": 210,    "min": 50, "max": 255, "step": 5},
    {"key": "turn_speed_pwm",  "name": "05. Скорость разворота ШИМ",        "val": 180,    "min": 50, "max": 255, "step": 5},
    {"key": "packet_delay_ms", "name": "06. Интервал пакетов (мс)",         "val": 40,     "min": 10, "max": 250, "step": 5},
    {"key": "cmd_timeout_ms",  "name": "07. Таймаут автостопа МК (мс)",     "val": 350,    "min": 100, "max": 2000, "step": 50},
    {"key": "lrc_check_en",    "name": "08. Военная проверка LRC (0/1)",    "val": 1,      "options": [0, 1]},
    {"key": "watchdog_en",     "name": "09. Аппаратный Watchdog МК (0/1)",  "val": 1,      "options": [0, 1]},
    {"key": "line_ending",     "name": "10. Конец кадра Serial",            "val": "CRLF", "options": ["CRLF", "LF"]},
]

DEFAULT_MCU_BLOCKS = [
    {"id": "M1_L298N", "title": "Драйвер 1: Мотор M1 (ПЛ)", "x": 18,  "y": 18,  "pins": {"ENA": 5,  "IN1": 22, "IN2": 23}},
    {"id": "M2_L298N", "title": "Драйвер 1: Мотор M2 (ПП)", "x": 310, "y": 18,  "pins": {"ENB": 6,  "IN3": 24, "IN4": 25}},
    {"id": "M3_L298N", "title": "Драйвер 2: Мотор M3 (ЗЛ)", "x": 18,  "y": 142, "pins": {"ENA": 9,  "IN1": 26, "IN2": 27}},
    {"id": "M4_L298N", "title": "Драйвер 2: Мотор M4 (ЗП)", "x": 310, "y": 142, "pins": {"ENB": 10, "IN3": 28, "IN4": 29}},
    {"id": "ACT_DRV",  "title": "Актуаторы (0/9/8 - P/O/I)", "x": 18,  "y": 266, "pins": {"ACT1": 3, "ACT2": 4,  "ACT3": 7}},
    {"id": "RADIO_RF", "title": "Радиомодуль Arduino (RF)",  "x": 310, "y": 266, "pins": {"CE": 9,   "CSN": 10, "IRQ": 2}},
]

mcu_params = copy.deepcopy(DEFAULT_20_PARAMS)
mcu_blocks = copy.deepcopy(DEFAULT_MCU_BLOCKS)


def get_param_val(key, default=0):
    for p in mcu_params:
        if p["key"] == key:
            return p["val"]
    return default


def save_mcu_txt(filename=None):
    if not filename:
        filename = f"mcu_cfg_{time.strftime('%Y%m%d_%H%M%S')}.txt"
    path = os.path.join(DIRS["mcu"], filename)
    lines = [
        "# REM_MCU_CONFIG_V1",
        f"DATE={time.strftime('%Y-%m-%d %H:%M:%S')}",
        "[PINS]",
    ]
    for blk in mcu_blocks:
        pairs = ",".join(f"{k}:{v}" for k, v in blk["pins"].items())
        lines.append(f"{blk['id']}={pairs}")
    lines.append("[PARAMS]")
    for p in mcu_params:
        lines.append(f"{p['key']}={p['val']}")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))
    return filename


def load_mcu_files():
    res = []
    for fn in sorted(os.listdir(DIRS["mcu"]), reverse=True):
        if fn.endswith(".txt"):
            p = os.path.join(DIRS["mcu"], fn)
            try:
                with open(p, "r", encoding="utf-8") as f:
                    res.append({"filename": fn, "name": fn[:-4], "raw_text": f.read()})
            except Exception:
                pass
    if not res:
        save_mcu_txt("mcu_default_l298n.txt")
        return load_mcu_files()
    return res


saved_mcu_files = load_mcu_files()


# =========================================================================
# 14. ОТРИСОВКА РОБОТА И ПУЛЬТА УПРАВЛЕНИЯ
# =========================================================================
def make_wheel_surface(m_x, m_y, w_type="omni", spin_phase=0.0, w=48, h=44, ss=2):
    sw, sh = w * ss, h * ss
    surf = pygame.Surface((sw, sh), pygame.SRCALPHA)
    wheel_y = 0 if m_y < 0 else sh - 17 * ss
    motor_y = 17 * ss if m_y < 0 else 4 * ss

    pygame.draw.rect(surf, (238, 190, 24), (5 * ss, motor_y, (w - 10) * ss, 20 * ss), border_radius=3 * ss)
    pygame.draw.rect(surf, (150, 110, 10), (5 * ss, motor_y, (w - 10) * ss, 20 * ss), 2 * ss, border_radius=3 * ss)
    pygame.draw.rect(surf, (175, 185, 200), (sw // 2 - 4 * ss, 2 * ss, 8 * ss, sh - 4 * ss), border_radius=2 * ss)

    if w_type == "omni":
        pygame.draw.rect(surf, (145, 160, 178), (0, wheel_y, sw, 17 * ss), border_radius=3 * ss)
        diag = 1 if (m_x * m_y) >= 0 else -1
        step_px = 9 * ss
        phase_shift = int(((spin_phase / math.tau) * step_px) % step_px)
        for base_rx in range(-step_px, sw + step_px, step_px):
            rx = base_rx + phase_shift
            if diag > 0:
                pts = [(rx, wheel_y + 15 * ss), (rx + 5 * ss, wheel_y + 2 * ss),
                       (rx + 9 * ss, wheel_y + 2 * ss), (rx + 4 * ss, wheel_y + 15 * ss)]
            else:
                pts = [(rx, wheel_y + 2 * ss), (rx + 5 * ss, wheel_y + 15 * ss),
                       (rx + 9 * ss, wheel_y + 15 * ss), (rx + 4 * ss, wheel_y + 2 * ss)]
            pygame.draw.polygon(surf, (22, 26, 32), pts)
    else:
        pygame.draw.rect(surf, (34, 38, 46), (0, wheel_y, sw, 17 * ss), border_radius=3 * ss)
        step_px = 8 * ss
        phase_shift = int(((spin_phase / math.tau) * step_px) % step_px)
        for base_rx in range(-step_px, sw + step_px, step_px):
            rx = base_rx + phase_shift
            pygame.draw.rect(surf, (68, 76, 90), (rx, wheel_y + 2 * ss, 4 * ss, 13 * ss))
    return surf


def render_robot_config_surface(cfg, scale=1.0, spin_phases=None, motor_loads=None):
    ss = 2 if engine_cvars["r_hd_supersample"] else 1
    base_size = 196
    surf = pygame.Surface((base_size * ss, base_size * ss), pygame.SRCALPHA)
    cx, cy = (base_size * ss) // 2, (base_size * ss) // 2
    shape = cfg.get("shape", "square")
    font_m = pygame.font.SysFont("arial", 11 * ss, bold=True)

    if shape == "square":
        pygame.draw.rect(surf, (185, 208, 232, 235), (cx - 50 * ss, cy - 50 * ss, 100 * ss, 100 * ss), border_radius=12 * ss)
        pygame.draw.rect(surf, (85, 112, 142), (cx - 50 * ss, cy - 50 * ss, 100 * ss, 100 * ss), 3 * ss, border_radius=12 * ss)
        pygame.draw.rect(surf, UI_ACCENT_GREEN, (cx + 35 * ss, cy - 11 * ss, 10 * ss, 22 * ss), border_radius=3 * ss)
    elif shape == "circle":
        pygame.draw.circle(surf, (195, 218, 240, 235), (cx, cy), 56 * ss)
        pygame.draw.circle(surf, (95, 125, 155), (cx, cy), 56 * ss, 3 * ss)
        pygame.draw.polygon(surf, UI_ACCENT_GREEN, [(cx + 50 * ss, cy), (cx + 35 * ss, cy - 9 * ss), (cx + 35 * ss, cy + 9 * ss)])
    else:
        pygame.draw.rect(surf, (185, 208, 232, 235), (cx - 64 * ss, cy - 42 * ss, 128 * ss, 84 * ss), border_radius=12 * ss)
        pygame.draw.rect(surf, (85, 112, 142), (cx - 64 * ss, cy - 42 * ss, 128 * ss, 84 * ss), 3 * ss, border_radius=12 * ss)
        pygame.draw.polygon(surf, UI_ACCENT_GREEN, [(cx + 58 * ss, cy), (cx + 43 * ss, cy - 9 * ss), (cx + 43 * ss, cy + 9 * ss)])

    pygame.draw.rect(surf, (24, 38, 30), (cx - 18 * ss, cy - 14 * ss, 30 * ss, 28 * ss), border_radius=4 * ss)
    pygame.draw.circle(surf, UI_ACCENT_GREEN, (cx - 8 * ss, cy - 6 * ss), 3 * ss)

    for m in cfg.get("motors", []):
        m_id = m["id"]
        ph = spin_phases.get(m_id, 0.0) if spin_phases else 0.0
        load_v = motor_loads.get(m_id, 0.0) if motor_loads else 0.0
        w_type = m.get("wheel", "omni")
        w_surf = make_wheel_surface(m["x"], m["y"], w_type=w_type, spin_phase=ph, ss=ss)
        ang_deg = m.get("angle", 0)
        if ang_deg != 0:
            w_surf = pygame.transform.rotate(w_surf, ang_deg)
        m_rect = w_surf.get_rect(center=(cx + m["x"] * ss, cy + m["y"] * ss))
        surf.blit(w_surf, m_rect)
        pygame.draw.circle(surf, (14, 22, 18), m_rect.center, 11 * ss)
        ring_c = UI_ACCENT_LIME if load_v > 0.1 else (UI_ACCENT_GREEN if w_type == "omni" else UI_ACCENT_GOLD)
        pygame.draw.circle(surf, ring_c, m_rect.center, 11 * ss, max(1, ss))
        num_txt = font_m.render(f"M{m_id}", True, (255, 255, 255))
        surf.blit(num_txt, num_txt.get_rect(center=m_rect.center))

    fw, fh = max(1, int(base_size * scale)), max(1, int(base_size * scale))
    return pygame.transform.smoothscale(surf, (fw, fh))


def build_fixed_remote_buttons(robot_cfg):
    num_motors = max(2, min(5, len(robot_cfg.get("motors", []))))
    fwd_keys = ["1", "2", "3", "4", "5"]
    rev_keys = ["q", "w", "e", "r", "t"]
    buttons = [
        {"x": 58,  "y": 44,  "key": "up",    "label": "▲",  "kind": "drive", "action": "fwd"},
        {"x": 24,  "y": 78,  "key": "left",  "label": "◄",  "kind": "drive", "action": "tank_left"},
        {"x": 92,  "y": 78,  "key": "right", "label": "►",  "kind": "drive", "action": "tank_right"},
        {"x": 58,  "y": 112, "key": "down",  "label": "▼",  "kind": "drive", "action": "rev"},
        {"x": 38,  "y": 156, "key": "[",     "label": "◄C", "kind": "drive", "action": "crab_left"},
        {"x": 78,  "y": 156, "key": "]",     "label": "C►", "kind": "drive", "action": "crab_right"},
    ]
    for i in range(num_motors):
        bx = 142 + i * 32
        buttons.append({"x": bx, "y": 44, "key": fwd_keys[i], "label": fwd_keys[i].upper(), "kind": "motor", "motor_idx": i, "dir": 1})
        buttons.append({"x": bx, "y": 80, "key": rev_keys[i], "label": rev_keys[i].upper(), "kind": "motor", "motor_idx": i, "dir": -1})
    for a_i, (fk, rk) in enumerate([("0", "p"), ("9", "o"), ("8", "i")]):
        ax = 142 + a_i * 36
        buttons.append({"x": ax, "y": 126, "key": fk, "label": fk.upper(), "kind": "actuator", "act_idx": a_i + 1, "dir": 1})
        buttons.append({"x": ax, "y": 162, "key": rk, "label": rk.upper(), "kind": "actuator", "act_idx": a_i + 1, "dir": -1})
    return buttons


# =========================================================================
# 15. ШРИФТЫ, ВИДЖЕТЫ И СОСТОЯНИЯ ПРИЛОЖЕНИЯ
# =========================================================================
clock = pygame.time.Clock()
font_title = pygame.font.SysFont("arial", 22, bold=True)
font_card  = pygame.font.SysFont("arial", 15, bold=True)
font_btn   = pygame.font.SysFont("arial", 22, bold=True)
font_hud   = pygame.font.SysFont("arial", 13, bold=True)
font_mono  = pygame.font.SysFont("consolas", 13, bold=True)

# Дофаминовые кнопки (включая зеленую переливающуюся GO / ЗАГРУЗИТЬ в стиле CS2)
btn_launch_go   = JuicyButton("launch", "ЗАПУСТИТЬ МАТЧ", accent=UI_ACCENT_GREEN, is_go_style=True)
btn_mcu_upload  = JuicyButton("mcu_go", "ЗАГРУЗИТЬ В РОБОТА", accent=UI_ACCENT_GREEN, is_go_style=True)
btn_open_modal  = JuicyButton("modal_opt", "БЫСТРЫЕ НАСТРОЙКИ", accent=UI_ACCENT_CYAN)
btn_close_modal = JuicyButton("modal_cls", "ГОТОВО", accent=UI_ACCENT_GREEN, is_go_style=True)

slider_juice = JuicySlider("Интенсивность эффектов (Juice)", 0.2, 2.0, 1.0)
slider_speed = JuicySlider("Множитель скорости шасси", 0.3, 2.0, 1.0)
toggle_sound = JuicyToggle("Процедурный тактильный звук", True)
toggle_score = JuicyToggle("Панель подсчета баллов в матче", True)
toggle_snap  = JuicyToggle("Магнитные слоты моторов", True)

modal_open = False
modal_spring = Spring(0.0, stiffness=280.0, damping=18.0)

programm_run = True
game_state = "MENU"
menu_tab = "HOME"
nav_indicator_y = float(TOPBAR_H + 10)

# Подвкладки и переменные модулей
mcu_subtab = "CODE"          # CODE | SERIAL | CONTROL | SETTINGS
mcu_code_sel_idx = 0
serial_input_text = ""
manual_feedback_banner = "СВЯЗЬ ДВУХСТОРОННЯЯ АКТИВНА • ОЖИДАНИЕ КОМАНДЫ"

explorer_folder = "robot"    # robot | fields | demo | sessions | mcu
explorer_sel_idx = 0

selected_session_idx = 0
cc_editor_text = cmd_recorder.format_session_script(cmd_recorder.sessions[0])

selected_record_idx = 0
rec_editor_text = saved_demos[0]["raw_text"] if saved_demos else ""

draft_robot = copy.deepcopy(saved_robots[0])
selected_draft_motor = None
drag_motor_idx = None

draft_field = copy.deepcopy(saved_fields[0])
selected_field_obj = None
drag_field_obj = None

selected_pin_target = None
drag_mcu_block_idx = None
drag_mcu_offset = (0, 0)
params_scroll_idx = 0

is_recording_demo = False
is_playing_demo = False
demo_record_start_ms = 0
demo_play_start_ms = 0
recorded_demo_events = copy.deepcopy(saved_demos[0]["events"]) if saved_demos else []
demo_play_cursor = 0

robot_pos = pygame.math.Vector2(85, 300)
robot_theta = 0.0
live_field_objects = []

toast_text = ""
toast_timer = 0
load_start_ticks = 0
mouse_was_pressed = False


def show_toast(msg):
    global toast_text, toast_timer
    toast_text = msg
    toast_timer = pygame.time.get_ticks()


def respawn_robot_safely():
    global robot_pos, robot_theta
    robot_physics.reset()
    cur_fld = saved_fields[active_field_idx]
    pref = (85, 300) if cur_fld.get("floor_mat") == "eurobot2027" else (FIELD_W // 2, FIELD_H // 2)
    robot_pos = find_safe_spawn_position(live_field_objects, pref)
    robot_theta = 0.0


def launch_match_with_demo(auto_play_demo=False):
    global game_state, load_start_ticks, is_playing_demo, demo_play_start_ms, demo_play_cursor
    game_state = "LOADING"
    load_start_ticks = pygame.time.get_ticks()
    if auto_play_demo and recorded_demo_events:
        is_playing_demo = True
        demo_play_start_ms = load_start_ticks + 650
        demo_play_cursor = 0
    else:
        is_playing_demo = False


def send_two_way_command(tx_cmd, ack_msg):
    global manual_feedback_banner
    manual_feedback_banner = ack_msg
    mil_diag.push_serial_rx(ack_msg)
    if SerialRobotObj is not None and SerialRobotObj.is_open:
        try:
            SerialRobotObj.write((tx_cmd + "\r\n").encode("ascii"))
        except Exception as e:
            mil_diag.push_alert(f"TX_ERR: {e}")


def poll_serial_ports(now_ms):
    # Чтение ответов от робота
    if SerialRobotObj is not None and SerialRobotObj.is_open:
        try:
            while SerialRobotObj.in_waiting > 0:
                raw = SerialRobotObj.readline().decode("utf-8", errors="ignore").strip()
                if raw:
                    mil_diag.last_heartbeat_ms = now_ms
                    mil_diag.push_serial_rx(raw)
                    if raw.startswith(":") and not ModbusAsciiProtocol.verify_frame(raw):
                        mil_diag.report_crc_error(raw)
        except Exception as e:
            mil_diag.push_alert(f"SERIAL_ROBOT_ERR: {e}")

    # Чтение команд от второго физического пульта Arduino (одинаковые сигналы с клавиатурой)
    if SerialRemoteObj is not None and SerialRemoteObj.is_open:
        try:
            while SerialRemoteObj.in_waiting > 0:
                rcmd = SerialRemoteObj.readline().decode("utf-8", errors="ignore").strip().upper()
                if rcmd:
                    mil_diag.push_serial_rx(f"[ПУЛЬТ ARDUINO] -> {rcmd}")
                    if rcmd == "STOP":
                        mil_diag.trigger_emergency_override("СИГНАЛ STOP С ФИЗИЧЕСКОГО ПУЛЬТА")
                    elif rcmd in ("LEFT", "RIGHT", "FWD", "REV"):
                        send_two_way_command(f"MANUAL_{rcmd}", f"ПУЛЬТ -> {rcmd} | РОБОТ: ВЫПОЛНИЛ {rcmd} (2 СМ)")
        except Exception as e:
            mil_diag.push_alert(f"SERIAL_REMOTE_ERR: {e}")


def draw_tinkercad_grid(surface, rect):
    pygame.draw.rect(surface, (13, 21, 17), rect, border_radius=8)
    for gx in range(rect.left, rect.right, 20):
        col = (28, 48, 38) if (gx - rect.left) % 100 == 0 else (19, 32, 25)
        pygame.draw.line(surface, col, (gx, rect.top), (gx, rect.bottom), 1)
    for gy in range(rect.top, rect.bottom, 20):
        col = (28, 48, 38) if (gy - rect.top) % 100 == 0 else (19, 32, 25)
        pygame.draw.line(surface, col, (rect.left, gy), (rect.right, gy), 1)
    pygame.draw.rect(surface, UI_BORDER_DIM, rect, 1, border_radius=8)


def draw_topbar(surface, fps_val, telemetry_str, mouse_pos, mouse_clicked):
    global programm_run
    bar_r = pygame.Rect(0, 0, BASE_W, TOPBAR_H)
    pygame.draw.rect(surface, (7, 11, 9), bar_r)
    pygame.draw.line(surface, UI_ACCENT_GREEN, (0, TOPBAR_H - 1), (BASE_W, TOPBAR_H - 1), 1)

    pygame.draw.circle(surface, UI_ACCENT_GREEN, (15, TOPBAR_H // 2), 5)
    t_s = pygame.font.SysFont("arial", 13, bold=True).render("REM // EUROBOT 2027 — TACTICAL CS2 EDITION", True, UI_TEXT_MAIN)
    surface.blit(t_s, (28, 8))

    if engine_cvars["cl_showfps"]:
        info_s = pygame.font.SysFont("consolas", 12, bold=True).render(f"FPS:{int(fps_val)} | {telemetry_str}", True, UI_ACCENT_LIME)
        surface.blit(info_s, (BASE_W - info_s.get_width() - 115, 9))

    # Кнопка полноэкранного режима [ ] (F11)
    btn_fs = pygame.Rect(BASE_W - 102, 4, 30, 24)
    btn_min = pygame.Rect(BASE_W - 68, 4, 28, 24)
    btn_cls = pygame.Rect(BASE_W - 36, 4, 28, 24)

    for br, lbl, bg_h in [
        (btn_fs, "⛶", UI_ACCENT_EMERALD),
        (btn_min, "—", (32, 52, 42)),
        (btn_cls, "✕", UI_ACCENT_RED),
    ]:
        hov = br.collidepoint(mouse_pos)
        pygame.draw.rect(surface, bg_h if hov else (18, 28, 23), br, border_radius=4)
        pygame.draw.rect(surface, UI_BORDER_DIM, br, 1, border_radius=4)
        ls = pygame.font.SysFont("arial", 12, bold=True).render(lbl, True, (255, 255, 255))
        surface.blit(ls, ls.get_rect(center=br.center))

    if btn_fs.collidepoint(mouse_pos) and mouse_clicked:
        audio_fx.play("click")
        toggle_fullscreen()
    elif btn_min.collidepoint(mouse_pos) and mouse_clicked:
        pygame.display.iconify()
    elif btn_cls.collidepoint(mouse_pos) and mouse_clicked:
        programm_run = False


# =========================================================================
# 16. ГЛАВНЫЙ ЦИКЛ ПРИЛОЖЕНИЯ (60 FPS + DELTA TIME)
# =========================================================================
while programm_run:
    dt = clock.tick(engine_cvars["fps_max"]) / 1000.0
    dt_clamped = min(0.05, dt) if dt > 0 else 0.016
    now_ms = pygame.time.get_ticks()

    mouse_pos = get_scaled_mouse_pos()
    mouse_state = pygame.mouse.get_pressed()
    mouse_left = mouse_state[0]
    mouse_clicked = mouse_left and not mouse_was_pressed
    mouse_was_pressed = mouse_left
    window_active = pygame.key.get_focused()
    keys_pressed = pygame.key.get_pressed()

    juicy_fx.update(dt_clamped)
    poll_serial_ports(now_ms)
    mil_diag.update(now_ms, bool(SerialRobotObj and SerialRobotObj.is_open))

    ctx = {"respawn": respawn_robot_safely, "send_manual_cmd": send_two_way_command}

    for event in pygame.event.get():
        if event.type == pygame.QUIT:
            programm_run = False
            continue
        if event.type == pygame.VIDEORESIZE and not is_fullscreen:
            screen = pygame.display.set_mode((max(800, event.w), max(500, event.h)), pygame.RESIZABLE)
        if dev_console.handle_event(event, ctx):
            continue
        if event.type == pygame.MOUSEBUTTONUP and event.button == 1:
            drag_motor_idx = None
            drag_field_obj = None
            drag_mcu_block_idx = None
        elif event.type == pygame.MOUSEWHEEL:
            if game_state == "MENU" and menu_tab == "MCU" and mcu_subtab == "SETTINGS":
                params_scroll_idx = max(0, min(len(mcu_params) - 6, params_scroll_idx - event.y))
        elif event.type == pygame.KEYDOWN:
            if event.key == pygame.K_F11:
                toggle_fullscreen()
                continue
            if event.key in (pygame.K_F1, pygame.K_F2, pygame.K_F3):
                m_num = 1 if event.key == pygame.K_F1 else (2 if event.key == pygame.K_F2 else 3)
                apply_speed_mode(m_num)
                show_toast(f"Передача скорости: {m_num} (x{engine_cvars['sv_maxspeed']})")

            # Ввод текста в редакторе КЦ или ЗАПИСЬ
            if game_state == "MENU" and menu_tab in ("CC", "RECORDS") and not modal_open:
                if event.key == pygame.K_BACKSPACE:
                    if menu_tab == "CC":
                        cc_editor_text = cc_editor_text[:-1]
                    else:
                        rec_editor_text = rec_editor_text[:-1]
                    continue
                elif event.key == pygame.K_RETURN:
                    if menu_tab == "CC":
                        cc_editor_text += "\n"
                    else:
                        rec_editor_text += "\n"
                    continue
                elif event.unicode and event.unicode.isprintable():
                    if menu_tab == "CC":
                        cc_editor_text += event.unicode
                    else:
                        rec_editor_text += event.unicode
                    continue

            # Ввод команды в Serial Monitor (вкладка МК -> Serial Port)
            if game_state == "MENU" and menu_tab == "MCU" and mcu_subtab == "SERIAL" and not modal_open:
                if event.key == pygame.K_RETURN and serial_input_text.strip():
                    msg_tx = serial_input_text.strip()
                    serial_input_text = ""
                    send_two_way_command(msg_tx, f"SERIAL TX >> {msg_tx}")
                    continue
                elif event.key == pygame.K_BACKSPACE:
                    serial_input_text = serial_input_text[:-1]
                    continue
                elif event.unicode and event.unicode.isprintable():
                    serial_input_text += event.unicode
                    continue

            # Управление в ручном режиме во вкладке МК -> Управление (Космический пульт)
            if game_state == "MENU" and menu_tab == "MCU" and mcu_subtab == "CONTROL" and not modal_open:
                if event.key == pygame.K_LEFT:
                    send_two_way_command("MOVE_LEFT_2CM", "ОТПРАВЛЕНО: ДВИЖЕНИЕ ВЛЕВО -> РОБОТ: ПРОЕХАЛ 2 СМ ВЛЕВО")
                elif event.key == pygame.K_RIGHT:
                    send_two_way_command("MOVE_RIGHT_2CM", "ОТПРАВЛЕНО: ДВИЖЕНИЕ ВПРАВО -> РОБОТ: ПРОЕХАЛ 2 СМ ВПРАВО")
                elif event.key == pygame.K_UP:
                    send_two_way_command("MOVE_FWD_5CM", "ОТПРАВЛЕНО: ДВИЖЕНИЕ ВПЕРЕД -> РОБОТ: ПРОЕХАЛ 5 СМ ВПЕРЕД")
                elif event.key == pygame.K_DOWN:
                    send_two_way_command("MOVE_REV_5CM", "ОТПРАВЛЕНО: ДВИЖЕНИЕ НАЗАД -> РОБОТ: ПРОЕХАЛ 5 СМ НАЗАД")
                elif event.key == pygame.K_SPACE:
                    mil_diag.trigger_emergency_override("ЭКСТРЕННАЯ ОСТАНОВКА ПРОБЕЛОМ")
                    send_two_way_command("ROBOT_STOP", "АВАРИЙНЫЙ СТОП! БРАТ, Я ОСТАНОВИЛСЯ")

            # Управление записью/воспроизведением на полигоне
            if game_state == "GAME":
                if event.key == pygame.K_r:
                    is_recording_demo = not is_recording_demo
                    is_playing_demo = False
                    if is_recording_demo:
                        recorded_demo_events.clear()
                        demo_record_start_ms = now_ms
                        show_toast("● ЗАПИСЬ МАРШРУТА СТАРТОВАЛА")
                    else:
                        fn = save_demo_txt(f"Запись полигона ({len(recorded_demo_events)} шагов)", recorded_demo_events)
                        saved_demos[:] = load_demos_from_txt()
                        show_toast(f"Сохранено в demo/{fn}")
                elif event.key == pygame.K_p and recorded_demo_events:
                    is_recording_demo = False
                    is_playing_demo = not is_playing_demo
                    demo_play_start_ms = now_ms
                    demo_play_cursor = 0
                elif event.key == pygame.K_t:
                    match_tracker.toggle()
                elif event.key == pygame.K_b:
                    engine_cvars["score_panel"] = not engine_cvars["score_panel"]

    # =====================================================================
    # ГЛАВНОЕ МЕНЮ (С ЛЕВОЙ ПАНЕЛЬЮ ВКЛАДОК: + ЗАПИСЬ, + ПРОВОДНИК)
    # =====================================================================
    if game_state == "MENU":
        virtual_screen.blit(tactical_bg, (0, 0))
        juicy_fx.draw_background_fx(virtual_screen)

        nav_w = 88
        nav_panel = pygame.Surface((nav_w, BASE_H - TOPBAR_H), pygame.SRCALPHA)
        nav_panel.fill((11, 18, 14, 240))
        virtual_screen.blit(nav_panel, (0, TOPBAR_H))
        pygame.draw.line(virtual_screen, UI_BORDER_DIM, (nav_w, TOPBAR_H), (nav_w, BASE_H), 1)

        nav_buttons = [
            {"id": "HOME",      "y": TOPBAR_H + 10,  "hint": "ГЛАВНАЯ"},
            {"id": "PLAY",      "y": TOPBAR_H + 84,  "hint": "МАТЧ"},
            {"id": "CFG_ROBOT", "y": TOPBAR_H + 158, "hint": "РОБОТ"},
            {"id": "CFG_FIELD", "y": TOPBAR_H + 232, "hint": "ПОЛЕ"},
            {"id": "MCU",       "y": TOPBAR_H + 306, "hint": "МК"},
            {"id": "RECORDS",   "y": TOPBAR_H + 380, "hint": "ЗАПИСЬ"},
            {"id": "CC",        "y": TOPBAR_H + 454, "hint": "КЦ"},
            {"id": "EXPLORER",  "y": TOPBAR_H + 528, "hint": "ПРОВОДНИК"},
            {"id": "SETTINGS",  "y": TOPBAR_H + 602, "hint": "ОПЦИИ"},
        ]

        target_nav_y = next((nb["y"] for nb in nav_buttons if nb["id"] == menu_tab), TOPBAR_H + 10)
        nav_indicator_y += (target_nav_y - nav_indicator_y) * min(1.0, dt_clamped * 18.0)
        pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, (0, int(nav_indicator_y) + 6, 4, 48), border_radius=2)

        for nb in nav_buttons:
            base_nb = pygame.Rect(10, nb["y"], 68, 58)
            is_act = (menu_tab == nb["id"])
            is_hov = base_nb.collidepoint(mouse_pos) and not modal_open

            if is_hov and mouse_clicked:
                if menu_tab != nb["id"]:
                    menu_tab = nb["id"]
                    audio_fx.play("click")
                    juicy_fx.spawn_click_burst(base_nb.centerx, base_nb.centery, UI_ACCENT_GREEN, count=14)
                    if menu_tab == "RECORDS":
                        saved_demos[:] = load_demos_from_txt()
                        if saved_demos:
                            selected_record_idx = 0
                            rec_editor_text = saved_demos[0]["raw_text"]
                    elif menu_tab == "CC":
                        cmd_recorder.load_all_from_dir()
                        selected_session_idx = 0
                        cc_editor_text = cmd_recorder.format_session_script(cmd_recorder.sessions[0])

            if is_act or is_hov:
                draw_cs2_card(virtual_screen, base_nb, hovered=is_hov, active=is_act, accent=UI_ACCENT_GREEN)

            cx, cy = base_nb.centerx, base_nb.centery - 7
            c_ico = (255, 255, 255) if is_act else (UI_ACCENT_LIME if is_hov else UI_TEXT_MUTED)
            if nb["id"] == "HOME":
                pygame.draw.polygon(virtual_screen, c_ico, [(cx, cy - 11), (cx - 11, cy), (cx + 11, cy)], 2)
                pygame.draw.rect(virtual_screen, c_ico, (cx - 7, cy, 14, 10), 2)
            elif nb["id"] == "PLAY":
                pygame.draw.circle(virtual_screen, c_ico, (cx, cy), 12, 2)
                pygame.draw.polygon(virtual_screen, c_ico, [(cx - 3, cy - 5), (cx - 3, cy + 5), (cx + 6, cy)])
            elif nb["id"] == "CFG_ROBOT":
                pygame.draw.rect(virtual_screen, c_ico, (cx - 9, cy - 5, 18, 12), 2, border_radius=3)
                pygame.draw.line(virtual_screen, c_ico, (cx, cy - 5), (cx, cy - 11), 2)
            elif nb["id"] == "CFG_FIELD":
                pygame.draw.rect(virtual_screen, c_ico, (cx - 10, cy - 9, 20, 18), 2)
                pygame.draw.line(virtual_screen, c_ico, (cx, cy - 9), (cx, cy + 9), 1)
            elif nb["id"] == "MCU":
                pygame.draw.rect(virtual_screen, c_ico, (cx - 8, cy - 8, 16, 16), 2, border_radius=2)
                for p_off in (-4, 0, 4):
                    pygame.draw.line(virtual_screen, c_ico, (cx - 12, cy + p_off), (cx - 8, cy + p_off), 2)
                    pygame.draw.line(virtual_screen, c_ico, (cx + 8, cy + p_off), (cx + 12, cy + p_off), 2)
            elif nb["id"] == "RECORDS":
                pygame.draw.circle(virtual_screen, UI_ACCENT_RED if is_act else c_ico, (cx, cy), 8)
                pygame.draw.circle(virtual_screen, c_ico, (cx, cy), 12, 1)
            elif nb["id"] == "CC":
                pygame.draw.rect(virtual_screen, c_ico, (cx - 10, cy - 8, 20, 16), 2, border_radius=2)
                pygame.draw.line(virtual_screen, c_ico, (cx - 5, cy - 2), (cx - 1, cy + 1), 2)
                pygame.draw.line(virtual_screen, c_ico, (cx + 1, cy + 2), (cx + 6, cy + 2), 2)
            elif nb["id"] == "EXPLORER":
                pygame.draw.rect(virtual_screen, c_ico, (cx - 11, cy - 6, 22, 14), 2, border_radius=2)
                pygame.draw.rect(virtual_screen, c_ico, (cx - 11, cy - 9, 10, 4), 2)
            elif nb["id"] == "SETTINGS":
                pygame.draw.circle(virtual_screen, c_ico, (cx, cy), 8, 2)
                pygame.draw.circle(virtual_screen, c_ico, (cx, cy), 3)

            lbl = pygame.font.SysFont("arial", 9, bold=True).render(nb["hint"], True, c_ico)
            virtual_screen.blit(lbl, lbl.get_rect(center=(cx, base_nb.bottom - 10)))

        work_x = nav_w + 22
        base_y = TOPBAR_H + 16
        work_w = BASE_W - work_x - 22

        # -----------------------------------------------------------------
        # 1. HOME (ГЛАВНЫЙ ЭКРАН С ПЛАВАЮЩИМ ЗАГОЛОВКОМ И СВЕЧЕНИЕМ)
        # -----------------------------------------------------------------
        if menu_tab == "HOME":
            float_y = math.sin(now_ms * 0.003) * 3.0
            shimmer_c = (
                int(60 + 180 * (0.5 + 0.5 * math.sin(now_ms * 0.004))),
                255,
                int(120 + 100 * (0.5 + 0.5 * math.cos(now_ms * 0.004))),
            )
            virtual_screen.blit(font_title.render("REM // EUROBOT 2027 — TACTICAL COMMAND", True, shimmer_c), (work_x, int(base_y + float_y)))
            virtual_screen.blit(font_hud.render("THE LEGEND OF CAMELOT • ПРАВИЛА 3000×2000 ММ • ФАЙЛОВАЯ СИСТЕМА .TXT", True, UI_TEXT_MUTED), (work_x, base_y + 28))

            view_area = pygame.Rect(work_x, base_y + 56, 730, 580)
            draw_cs2_card(virtual_screen, view_area, hovered=view_area.collidepoint(mouse_pos), active=True, accent=UI_ACCENT_GREEN)

            cur_r = saved_robots[active_robot_idx]
            demo_spin = {m["id"]: (now_ms * 0.004) for m in cur_r["motors"]}
            demo_load = {m["id"]: (0.45 + 0.45 * math.sin(now_ms * 0.003 + i)) for i, m in enumerate(cur_r["motors"])}
            r_showcase = render_robot_config_surface(cur_r, 2.35, spin_phases=demo_spin, motor_loads=demo_load)
            virtual_screen.blit(r_showcase, r_showcase.get_rect(center=view_area.center))

            stat_box = pygame.Rect(work_x + 748, base_y + 56, work_w - 748, 500)
            draw_cs2_card(virtual_screen, stat_box, hovered=stat_box.collidepoint(mouse_pos))
            virtual_screen.blit(font_card.render("СТАТУС СИСТЕМЫ", True, UI_ACCENT_GREEN), (stat_box.x + 16, stat_box.y + 16))

            bx_in = stat_box.x + 14
            bw_in = stat_box.w - 28
            cur_f = saved_fields[active_field_idx]
            draw_status_badge(virtual_screen, bx_in, stat_box.y + 48, bw_in, 32, "ШАССИ:", cur_r["name"][:20], UI_ACCENT_GREEN, UI_BORDER_DIM)
            draw_status_badge(virtual_screen, bx_in, stat_box.y + 86, bw_in, 32, "МОТОРЫ:", f"{len(cur_r['motors'])} ШТ.", UI_ACCENT_LIME, UI_BORDER_DIM)
            draw_status_badge(virtual_screen, bx_in, stat_box.y + 124, bw_in, 32, "ПОЛЕ:", cur_f["name"][:20], UI_ACCENT_GOLD, UI_BORDER_DIM)
            draw_status_badge(virtual_screen, bx_in, stat_box.y + 162, bw_in, 32, "ДЕМОК В ПАПКЕ:", f"{len(saved_demos)} ФАЙЛОВ", UI_ACCENT_CYAN, UI_BORDER_DIM)
            draw_status_badge(virtual_screen, bx_in, stat_box.y + 200, bw_in, 32, "ARDUINO:", robot_com_port if (SerialRobotObj and SerialRobotObj.is_open) else "ОФФЛАЙН", UI_ACCENT_GREEN if (SerialRobotObj and SerialRobotObj.is_open) else UI_ACCENT_RED, UI_BORDER_DIM)

            virtual_screen.blit(font_hud.render("БЫСТРЫЕ КЛАВИШИ:", True, UI_ACCENT_GREEN), (bx_in, stat_box.y + 248))
            f_kc = pygame.font.SysFont("consolas", 11, bold=True)
            for row_k, (k_str, desc_str) in enumerate([
                ("▲ ▼ ◄ ►", "Движение / Разворот"),
                ("[ / ]", "Чистый крабовый ход"),
                ("R / P", "Запись и повтор маршрута"),
                ("=", "Открыть консоль перехвата"),
                ("F11", "На весь экран / Окно"),
            ]):
                yk = stat_box.y + 274 + row_k * 32
                wk = draw_keycap_badge(virtual_screen, bx_in, yk, k_str, f_kc, UI_ACCENT_GREEN)
                virtual_screen.blit(font_hud.render(desc_str, True, UI_TEXT_MAIN), (bx_in + wk + 10, yk + 4))

            if btn_open_modal.update_and_draw(
                virtual_screen,
                pygame.Rect(bx_in, stat_box.bottom - 54, bw_in, 40),
                mouse_pos, mouse_clicked and not modal_open, dt_clamped, now_ms, font_card
            ):
                modal_open = True
                modal_spring.target = 1.0
                modal_spring.impulse(2.2)

        # -----------------------------------------------------------------
        # 2. PLAY (ВЫБОР РОБОТА И ПОЛЯ С ГАЛОЧКАМИ КАК В CS2)
        # -----------------------------------------------------------------
        elif menu_tab == "PLAY":
            virtual_screen.blit(font_title.render("ВЫБОР РОБОТА И ПОЛЯ (CS2 SELECTION)", True, UI_TEXT_MAIN), (work_x, base_y))
            virtual_screen.blit(font_card.render("1. ВЫБЕРИТЕ ШАССИ РОБОТА:", True, UI_ACCENT_GREEN), (work_x, base_y + 38))

            for i, r_cfg in enumerate(saved_robots[:5]):
                c_rect = pygame.Rect(work_x + i * 224, base_y + 68, 210, 250)
                is_hov = c_rect.collidepoint(mouse_pos) and not modal_open
                is_sel = (active_robot_idx == i)
                if is_hov and mouse_clicked:
                    active_robot_idx = i
                    audio_fx.play("click")
                    juicy_fx.spawn_click_burst(c_rect.centerx, c_rect.centery, UI_ACCENT_GREEN, 16)
                draw_cs2_card(virtual_screen, c_rect, hovered=is_hov, active=is_sel, accent=UI_ACCENT_GREEN, show_checkmark=True)
                r_img = render_robot_config_surface(r_cfg, 0.85)
                virtual_screen.blit(r_img, r_img.get_rect(center=(c_rect.centerx, c_rect.y + 92)))
                t_name = font_card.render(r_cfg["name"][:20], True, UI_TEXT_MAIN)
                virtual_screen.blit(t_name, t_name.get_rect(center=(c_rect.centerx, c_rect.y + 185)))
                badge_r = pygame.Rect(c_rect.centerx - 55, c_rect.y + 208, 110, 28)
                pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN if is_sel else (24, 38, 30), badge_r, border_radius=5)
                bt = font_hud.render("ВЫБРАНО" if is_sel else "ВЫБРАТЬ", True, (8, 16, 11) if is_sel else (255, 255, 255))
                virtual_screen.blit(bt, bt.get_rect(center=badge_r.center))

            virtual_screen.blit(font_card.render("2. ВЫБЕРИТЕ ПОЛЕ ДЛЯ МАТЧА:", True, UI_ACCENT_GREEN), (work_x, base_y + 340))
            for f_i, f_cfg in enumerate(saved_fields[:4]):
                f_rect = pygame.Rect(work_x + f_i * 280, base_y + 370, 266, 220)
                is_hov = f_rect.collidepoint(mouse_pos) and not modal_open
                is_sel = (active_field_idx == f_i)
                if is_hov and mouse_clicked:
                    active_field_idx = f_i
                    audio_fx.play("click")
                    juicy_fx.spawn_click_burst(f_rect.centerx, f_rect.centery, UI_ACCENT_GREEN, 16)
                draw_cs2_card(virtual_screen, f_rect, hovered=is_hov, active=is_sel, accent=UI_ACCENT_GREEN, show_checkmark=True)
                mini_f = pygame.transform.smoothscale(get_floor_surface(f_cfg.get("floor_mat", "eurobot2027")), (236, 140))
                virtual_screen.blit(mini_f, (f_rect.x + 15, f_rect.y + 16))
                fn_t = font_card.render(f_cfg["name"][:24], True, UI_TEXT_MAIN)
                virtual_screen.blit(fn_t, fn_t.get_rect(center=(f_rect.centerx, f_rect.y + 184)))

        # -----------------------------------------------------------------
        # 3. CFG_ROBOT (СОХРАНЯЕТ В ПАПКУ robot/*.txt)
        # -----------------------------------------------------------------
        elif menu_tab == "CFG_ROBOT":
            virtual_screen.blit(font_title.render("КОНСТРУКТОР РОБОТА (СОХРАНЕНИЕ В robot/*.txt)", True, UI_TEXT_MAIN), (work_x, base_y))
            left_p = pygame.Rect(work_x, base_y + 42, 240, 620)
            draw_cs2_card(virtual_screen, left_p)

            btn_add_m = pygame.Rect(left_p.x + 14, left_p.y + 20, 212, 40)
            pygame.draw.rect(virtual_screen, (26, 46, 36), btn_add_m, border_radius=6)
            pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, btn_add_m, 1, border_radius=6)
            virtual_screen.blit(font_card.render("+ ДОБАВИТЬ МОТОР", True, UI_TEXT_MAIN), (btn_add_m.x + 28, btn_add_m.y + 10))
            if btn_add_m.collidepoint(mouse_pos) and mouse_clicked and len(draft_robot["motors"]) < 5:
                used = {m["id"] for m in draft_robot["motors"]}
                nid = next(i for i in range(1, 99) if i not in used)
                draft_robot["motors"].append({"id": nid, "x": 0, "y": 0, "wheel": "omni", "angle": 0, "radius": 22})
                selected_draft_motor = len(draft_robot["motors"]) - 1

            if selected_draft_motor is not None and 0 <= selected_draft_motor < len(draft_robot["motors"]):
                cm = draft_robot["motors"][selected_draft_motor]
                btn_wt = pygame.Rect(left_p.x + 14, left_p.y + 80, 212, 40)
                pygame.draw.rect(virtual_screen, (24, 58, 44), btn_wt, border_radius=6)
                virtual_screen.blit(font_hud.render(f"КОЛЕСО: {cm['wheel'].upper()}", True, UI_ACCENT_LIME), (btn_wt.x + 36, btn_wt.y + 12))
                if btn_wt.collidepoint(mouse_pos) and mouse_clicked:
                    cm["wheel"] = "standard" if cm["wheel"] == "omni" else "omni"

                btn_del_m = pygame.Rect(left_p.x + 14, left_p.y + 132, 212, 40)
                pygame.draw.rect(virtual_screen, UI_ACCENT_RED, btn_del_m, border_radius=6)
                virtual_screen.blit(font_card.render("УДАЛИТЬ МОТОР", True, (255, 255, 255)), (btn_del_m.x + 42, btn_del_m.y + 10))
                if btn_del_m.collidepoint(mouse_pos) and mouse_clicked:
                    draft_robot["motors"].pop(selected_draft_motor)
                    selected_draft_motor = None

            wp = pygame.Rect(work_x + 256, base_y + 42, 620, 620)
            draw_tinkercad_grid(virtual_screen, wp)
            r_prev = render_robot_config_surface(draft_robot, 2.1)
            virtual_screen.blit(r_prev, r_prev.get_rect(center=wp.center))
            for idx_m, m in enumerate(draft_robot["motors"]):
                mx = wp.centerx + int(m["x"] * 2.1)
                my = wp.centery + int(m["y"] * 2.1)
                mb = pygame.Rect(mx - 28, my - 28, 56, 56)
                if selected_draft_motor == idx_m:
                    pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, mb, 2, border_radius=6)
                if mb.collidepoint(mouse_pos) and mouse_clicked:
                    selected_draft_motor = idx_m
                    drag_motor_idx = idx_m
            if drag_motor_idx is not None and mouse_left:
                draft_robot["motors"][drag_motor_idx]["x"] = round((mouse_pos[0] - wp.centerx) / 2.1 / 6) * 6
                draft_robot["motors"][drag_motor_idx]["y"] = round((mouse_pos[1] - wp.centery) / 2.1 / 6) * 6

            right_p = pygame.Rect(work_x + 892, base_y + 42, work_w - 892, 620)
            draw_cs2_card(virtual_screen, right_p)
            for s_i, (sc_code, sc_lbl) in enumerate([("square", "КВАДРАТ"), ("circle", "КРУГ"), ("rect", "ПРЯМОУГ.")]):
                sc_r = pygame.Rect(right_p.x + 14, right_p.y + 20 + s_i * 74, right_p.w - 28, 62)
                draw_cs2_card(virtual_screen, sc_r, hovered=sc_r.collidepoint(mouse_pos), active=(draft_robot["shape"] == sc_code), show_checkmark=True)
                virtual_screen.blit(font_card.render(sc_lbl, True, UI_TEXT_MAIN), (sc_r.x + 16, sc_r.y + 21))
                if sc_r.collidepoint(mouse_pos) and mouse_clicked:
                    draft_robot["shape"] = sc_code

            b_save_r = pygame.Rect(right_p.x + 14, right_p.bottom - 58, right_p.w - 28, 44)
            pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, b_save_r, border_radius=6)
            virtual_screen.blit(font_card.render("СОХРАНИТЬ В .TXT", True, (8, 16, 11)), (b_save_r.x + 34, b_save_r.y + 12))
            if b_save_r.collidepoint(mouse_pos) and mouse_clicked:
                new_r = copy.deepcopy(draft_robot)
                new_r["name"] = f"Робот #{len(saved_robots)+1}"
                fn = save_robot_txt(new_r)
                saved_robots[:] = load_robots_from_txt()
                show_toast(f"Сохранено в robot/{fn}")

        # -----------------------------------------------------------------
        # 4. CFG_FIELD (ПОЛЕ EUROBOT 2027 CAMELOT 1-В-1 + СОХРАНЕНИЕ В fields/*.txt)
        # -----------------------------------------------------------------
        elif menu_tab == "CFG_FIELD":
            virtual_screen.blit(font_title.render("РЕДАКТОР ПОЛЯ EUROBOT 2027 — CAMELOT (3000×2000 ММ)", True, UI_TEXT_MAIN), (work_x, base_y))
            lf = pygame.Rect(work_x, base_y + 42, 230, 620)
            draw_cs2_card(virtual_screen, lf)

            b_rst_eb = pygame.Rect(lf.x + 14, lf.y + 18, 202, 40)
            pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, b_rst_eb, border_radius=6)
            virtual_screen.blit(font_card.render("СБРОС EUROBOT 2027", True, (8, 16, 11)), (b_rst_eb.x + 18, b_rst_eb.y + 10))
            if b_rst_eb.collidepoint(mouse_pos) and mouse_clicked:
                draft_field["name"] = "Eurobot 2027 (Camelot)"
                draft_field["floor_mat"] = "eurobot2027"
                draft_field["objects"] = create_eurobot_2027_stones()

            b_add_st = pygame.Rect(lf.x + 14, lf.y + 70, 202, 38)
            pygame.draw.rect(virtual_screen, (28, 48, 38), b_add_st, border_radius=6)
            virtual_screen.blit(font_hud.render("+ ДОБАВИТЬ КАМЕНЬ ArUco", True, UI_TEXT_MAIN), (b_add_st.x + 18, b_add_st.y + 11))
            if b_add_st.collidepoint(mouse_pos) and mouse_clicked:
                draft_field["objects"].append({"x": 480, "y": 290, "w": 28, "h": 20, "type": "box", "mat": "stone_box", "aruco_id": 13})

            b_save_f = pygame.Rect(lf.x + 14, lf.bottom - 58, 202, 44)
            pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, b_save_f, border_radius=6)
            virtual_screen.blit(font_card.render("СОХРАНИТЬ В .TXT", True, (8, 16, 11)), (b_save_f.x + 28, b_save_f.y + 12))
            if b_save_f.collidepoint(mouse_pos) and mouse_clicked:
                nf = copy.deepcopy(draft_field)
                nf["name"] = f"Поле Camelot #{len(saved_fields)+1}"
                fn = save_field_txt(nf)
                saved_fields[:] = load_fields_from_txt()
                show_toast(f"Сохранено в fields/{fn}")

            map_r = pygame.Rect(work_x + 246, base_y + 60, 880, 528)
            fm_prev = pygame.transform.smoothscale(get_floor_surface(draft_field.get("floor_mat", "eurobot2027")), (map_r.w, map_r.h))
            virtual_screen.blit(fm_prev, map_r.topleft)
            pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, map_r, 2, border_radius=4)

            sc_f = map_r.w / float(FIELD_W)
            for f_i, obj in enumerate(draft_field["objects"]):
                o_r = pygame.Rect(map_r.x + int(obj["x"] * sc_f), map_r.y + int(obj["y"] * sc_f), max(5, int(obj["w"] * sc_f)), max(5, int(obj["h"] * sc_f)))
                pygame.draw.rect(virtual_screen, (198, 168, 124), o_r, border_radius=2)
                if obj.get("mat") == "stone_box":
                    draw_aruco_marker(virtual_screen, o_r.inflate(-4, -4), 13)
                if o_r.collidepoint(mouse_pos) and mouse_clicked:
                    drag_field_obj = f_i
            if drag_field_obj is not None and mouse_left:
                draft_field["objects"][drag_field_obj]["x"] = max(0, min(960, int((mouse_pos[0] - map_r.x) / sc_f)))
                draft_field["objects"][drag_field_obj]["y"] = max(0, min(570, int((mouse_pos[1] - map_r.y) / sc_f)))

        # -----------------------------------------------------------------
        # 5. МК — ПЕРЕРАБОТАННЫЙ КОСМИЧЕСКИЙ ПУЛЬТ + КОД (CS2 GO) + SERIAL IDE
        # -----------------------------------------------------------------
        elif menu_tab == "MCU":
            virtual_screen.blit(font_title.render("МК // ЦЕНТР УПРАВЛЕНИЯ ПОЛЕТОМ И ARDUINO", True, UI_TEXT_MAIN), (work_x, base_y))

            mcu_tabs = [
                ("CODE",     "1. КОД И ЗАГРУЗКА (GO)"),
                ("SERIAL",   "2. SERIAL PORT (ARDUINO IDE)"),
                ("CONTROL",  "3. УПРАВЛЕНИЕ (КОСМО-ПУЛЬТ)"),
                ("SETTINGS", "4. НАСТРОЙКИ И ПИНЫ"),
            ]
            for st_i, (st_id, st_lbl) in enumerate(mcu_tabs):
                sr = pygame.Rect(work_x + st_i * 282, base_y + 38, 272, 38)
                is_st = (mcu_subtab == st_id)
                draw_cs2_card(virtual_screen, sr, hovered=sr.collidepoint(mouse_pos), active=is_st, accent=UI_ACCENT_GREEN, show_checkmark=True)
                ts = font_hud.render(st_lbl, True, (255, 255, 255) if is_st else UI_TEXT_MUTED)
                virtual_screen.blit(ts, ts.get_rect(center=sr.center))
                if sr.collidepoint(mouse_pos) and mouse_clicked:
                    mcu_subtab = st_id
                    audio_fx.play("click")

            # --- ПОДВКЛАДКА 1: КОД (ВЫБОР ЗАПИСИ С ГАЛОЧКОЙ CS2 + КНОПКА ЗАГРУЗИТЬ) ---
            if mcu_subtab == "CODE":
                virtual_screen.blit(font_card.render("ВЫБЕРИТЕ ЗАПИСЬ ПОЕЗДКИ ДЛЯ ЗАГРУЗКИ В МИКРОКОНТРОЛЛЕР:", True, UI_ACCENT_LIME), (work_x, base_y + 92))
                for d_i, demo_item in enumerate(saved_demos[:8]):
                    col = d_i % 4
                    row = d_i // 4
                    b_r = pygame.Rect(work_x + col * 285, base_y + 124 + row * 210, 270, 192)
                    is_sel = (mcu_code_sel_idx == d_i)
                    is_hov = b_r.collidepoint(mouse_pos)
                    if is_hov and mouse_clicked:
                        mcu_code_sel_idx = d_i
                        audio_fx.play("click")
                        juicy_fx.spawn_click_burst(b_r.centerx, b_r.centery, UI_ACCENT_GREEN, 16)
                    draw_cs2_card(virtual_screen, b_r, hovered=is_hov, active=is_sel, accent=UI_ACCENT_GREEN, show_checkmark=True)
                    virtual_screen.blit(font_card.render(demo_item["title"][:24], True, UI_TEXT_MAIN), (b_r.x + 14, b_r.y + 16))
                    virtual_screen.blit(font_mono.render(f"Файл: {demo_item['filename'][:24]}", True, UI_ACCENT_CYAN), (b_r.x + 14, b_r.y + 46))
                    virtual_screen.blit(font_mono.render(f"Кадров Modbus: {len(demo_item['events'])}", True, UI_ACCENT_LIME), (b_r.x + 14, b_r.y + 72))
                    virtual_screen.blit(font_hud.render(demo_item["created"], True, UI_TEXT_MUTED), (b_r.x + 14, b_r.bottom - 30))

                # Большая зеленая переливающаяся кнопка ЗАГРУЗИТЬ (как GO в CS2)
                if btn_mcu_upload.update_and_draw(
                    virtual_screen,
                    pygame.Rect(BASE_W - 340, BASE_H - 92, 310, 68),
                    mouse_pos, mouse_clicked, dt_clamped, now_ms, font_btn
                ):
                    if saved_demos:
                        chosen = saved_demos[mcu_code_sel_idx]
                        recorded_demo_events[:] = copy.deepcopy(chosen["events"])
                        mil_diag.push_serial_rx(f"ПРОШИВКА ЗАГРУЖЕНА: {chosen['filename']} ({len(recorded_demo_events)} шагов)")
                        show_toast(f"Загружено в МК: {chosen['filename']}")
                        mcu_subtab = "SERIAL"

            # --- ПОДВКЛАДКА 2: SERIAL PORT (КОПИЯ ARDUINO IDE MONITOR) ---
            elif mcu_subtab == "SERIAL":
                ide_box = pygame.Rect(work_x, base_y + 90, work_w, 575)
                draw_cs2_card(virtual_screen, ide_box, active=True, accent=UI_ACCENT_CYAN)

                # Верхняя панель Arduino IDE Serial Monitor
                hdr_bar = pygame.Rect(ide_box.x + 12, ide_box.y + 12, ide_box.w - 24, 44)
                pygame.draw.rect(virtual_screen, (11, 20, 17), hdr_bar, border_radius=6)
                virtual_screen.blit(font_card.render(f"Монитор порта — {robot_com_port} ({get_param_val('baud_rate', 115200)} бод)", True, UI_ACCENT_CYAN), (hdr_bar.x + 14, hdr_bar.y + 12))

                inp_r = pygame.Rect(ide_box.x + 12, ide_box.y + 66, ide_box.w - 180, 38)
                send_r = pygame.Rect(ide_box.right - 156, ide_box.y + 66, 144, 38)
                pygame.draw.rect(virtual_screen, (9, 14, 12), inp_r, border_radius=5)
                pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, inp_r, 1, border_radius=5)
                virtual_screen.blit(font_mono.render(f"{serial_input_text}_", True, UI_TEXT_MAIN), (inp_r.x + 12, inp_r.y + 10))

                pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, send_r, border_radius=5)
                st_s = font_card.render("ОТПРАВИТЬ", True, (8, 16, 11))
                virtual_screen.blit(st_s, st_s.get_rect(center=send_r.center))
                if send_r.collidepoint(mouse_pos) and mouse_clicked and serial_input_text.strip():
                    msg_tx = serial_input_text.strip()
                    serial_input_text = ""
                    send_two_way_command(msg_tx, f"SERIAL TX >> {msg_tx}")

                out_r = pygame.Rect(ide_box.x + 12, ide_box.y + 114, ide_box.w - 24, ide_box.h - 128)
                pygame.draw.rect(virtual_screen, (7, 12, 10), out_r, border_radius=6)
                for l_i, line in enumerate(mil_diag.serial_monitor_lines[-20:]):
                    col = UI_ACCENT_LIME if "ACK" in line or "TX" in line else (UI_ACCENT_RED if "ERR" in line else UI_TEXT_MAIN)
                    virtual_screen.blit(font_mono.render(line[:115], True, col), (out_r.x + 12, out_r.y + 10 + l_i * 21))

            # --- ПОДВКЛАДКА 3: УПРАВЛЕНИЕ (КОСМИЧЕСКИЙ ПУЛЬТ + ВОЕННАЯ ДИАГНОСТИКА) ---
            elif mcu_subtab == "CONTROL":
                # 1. Левая колонка — Модуль управления (поток данных из Serial порта)
                left_c = pygame.Rect(work_x, base_y + 90, 360, 575)
                draw_cs2_card(virtual_screen, left_c, active=True, accent=UI_ACCENT_CYAN)
                virtual_screen.blit(font_card.render("МОДУЛЬ УПРАВЛЕНИЯ (SERIAL RX)", True, UI_ACCENT_CYAN), (left_c.x + 14, left_c.y + 14))
                for i_rx, rx_ln in enumerate(mil_diag.serial_rx_log[-22:]):
                    c_rx = UI_ACCENT_LIME if "ACK" in rx_ln or "ПРОЕХАЛ" in rx_ln else UI_TEXT_MAIN
                    virtual_screen.blit(font_mono.render(rx_ln[:42], True, c_rx), (left_c.x + 12, left_c.y + 46 + i_rx * 22))

                # 2. Центральная колонка — ПУЛЬТ ПЕРЕХВАТА КОСМИЧЕСКОГО КОРАБЛЯ
                mid_c = pygame.Rect(work_x + 372, base_y + 90, 396, 575)
                draw_cs2_card(virtual_screen, mid_c, active=True, accent=UI_ACCENT_GREEN)
                virtual_screen.blit(font_card.render("ПУЛЬТ РУЧНОГО ПЕРЕХВАТА", True, UI_ACCENT_GREEN), (mid_c.x + 16, mid_c.y + 14))

                # Индикатор двухсторонней связи с роботом
                fb_box = pygame.Rect(mid_c.x + 14, mid_c.y + 44, mid_c.w - 28, 64)
                pygame.draw.rect(virtual_screen, (11, 24, 18), fb_box, border_radius=6)
                pygame.draw.rect(virtual_screen, UI_ACCENT_LIME, fb_box, 1, border_radius=6)
                virtual_screen.blit(font_hud.render("ДВУХСТОРОННЯЯ СВЯЗЬ (РОБОТ <-> ОПЕРАТОР):", True, UI_ACCENT_LIME), (fb_box.x + 10, fb_box.y + 8))
                virtual_screen.blit(font_mono.render(manual_feedback_banner[:44], True, (255, 255, 255)), (fb_box.x + 10, fb_box.y + 32))

                # Кнопка экстренного перехвата ROBOT_STOP
                b_estop = pygame.Rect(mid_c.x + 14, mid_c.y + 122, mid_c.w - 28, 46)
                pygame.draw.rect(virtual_screen, UI_ACCENT_RED, b_estop, border_radius=8)
                et = font_card.render("⚠ ROBOT_STOP (ВЗЯТЬ УПРАВЛЕНИЕ НА СЕБЯ)", True, (255, 255, 255))
                virtual_screen.blit(et, et.get_rect(center=b_estop.center))
                if b_estop.collidepoint(mouse_pos) and mouse_clicked:
                    mil_diag.trigger_emergency_override("КНОПКА ROBOT_STOP НА ПУЛЬТЕ")
                    send_two_way_command("ROBOT_STOP", "АВАРИЙНЫЙ СТОП! УПРАВЛЕНИЕ У ОПЕРАТОРА")

                # Кнопка проверки связи "Брат, ты тут?"
                b_ping = pygame.Rect(mid_c.x + 14, mid_c.y + 180, mid_c.w - 28, 40)
                pygame.draw.rect(virtual_screen, (24, 52, 38), b_ping, border_radius=6)
                pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, b_ping, 1, border_radius=6)
                pt = font_card.render("📡 ЗАПРОС СВЯЗИ: «БРАТ, ТЫ ТУТ?»", True, UI_ACCENT_LIME)
                virtual_screen.blit(pt, pt.get_rect(center=b_ping.center))
                if b_ping.collidepoint(mouse_pos) and mouse_clicked:
                    send_two_way_command("PING_BRO", "TX: БРАТ ТЫ ТУТ? -> RX: ДА, Я ТУТ! ПОМЕХ НЕТ")

                # Крестовина ручного управления (совместима с клавиатурой и физическим пультом Arduino)
                cx_p, cy_p = mid_c.centerx, mid_c.y + 365
                pad_btns = [
                    (pygame.Rect(cx_p - 42, cy_p - 105, 84, 54), "▲ ВПЕРЕД", "MOVE_FWD_5CM", "ОТПРАВЛЕНО: ВПЕРЕД -> РОБОТ: ПРОЕХАЛ 5 СМ ВПЕРЕД"),
                    (pygame.Rect(cx_p - 42, cy_p + 51,  84, 54), "▼ НАЗАД",  "MOVE_REV_5CM", "ОТПРАВЛЕНО: НАЗАД -> РОБОТ: ПРОЕХАЛ 5 СМ НАЗАД"),
                    (pygame.Rect(cx_p - 145, cy_p - 27, 94, 54), "◄ ВЛЕВО",  "MOVE_LEFT_2CM", "ОТПРАВЛЕНО: ВЛЕВО -> РОБОТ: ПРОЕХАЛ 2 СМ ВЛЕВО"),
                    (pygame.Rect(cx_p + 51,  cy_p - 27, 94, 54), "ВПРАВО ►", "MOVE_RIGHT_2CM", "ОТПРАВЛЕНО: ВПРАВО -> РОБОТ: ПРОЕХАЛ 2 СМ ВПРАВО"),
                ]
                for pr_b, p_lbl, tx_c, ack_c in pad_btns:
                    hov_p = pr_b.collidepoint(mouse_pos)
                    pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN if hov_p else (24, 42, 33), pr_b, border_radius=8)
                    pygame.draw.rect(virtual_screen, UI_ACCENT_LIME, pr_b, 1, border_radius=8)
                    lt = font_hud.render(p_lbl, True, (8, 16, 11) if hov_p else (255, 255, 255))
                    virtual_screen.blit(lt, lt.get_rect(center=pr_b.center))
                    if hov_p and mouse_clicked:
                        audio_fx.play("click")
                        juicy_fx.spawn_click_burst(pr_b.centerx, pr_b.centery, UI_ACCENT_GREEN, 14)
                        send_two_way_command(tx_c, ack_c)

                virtual_screen.blit(font_hud.render(f"Пульт Arduino ({remote_com_port}): {'ПОДКЛЮЧЕН' if (SerialRemoteObj and SerialRemoteObj.is_open) else 'ОЖИДАНИЕ'}", True, UI_ACCENT_CYAN), (mid_c.x + 16, mid_c.bottom - 34))

                # 3. Правая колонка — ВОЕННАЯ СИСТЕМА ДИАГНОСТИКИ И ЗАЩИТЫ (MIL-SPEC)
                right_c = pygame.Rect(work_x + 780, base_y + 90, work_w - 780, 575)
                draw_cs2_card(virtual_screen, right_c, active=True, accent=UI_ACCENT_RED if mil_diag.override_active else UI_ACCENT_GOLD)
                virtual_screen.blit(font_card.render("MIL-SPEC ЗАЩИТА И ДИАГНОСТИКА", True, UI_ACCENT_GOLD), (right_c.x + 14, right_c.y + 14))
                virtual_screen.blit(font_hud.render(f"СТАТУС: {mil_diag.threat_level}", True, UI_ACCENT_RED if mil_diag.override_active else UI_ACCENT_LIME), (right_c.x + 14, right_c.y + 42))
                virtual_screen.blit(font_mono.render(f"PING: {mil_diag.ping_ms} ms | CRC ERR: {mil_diag.crc_errors}", True, UI_TEXT_MAIN), (right_c.x + 14, right_c.y + 66))

                for a_i, al_ln in enumerate(mil_diag.alerts[-18:]):
                    c_al = UI_ACCENT_RED if ("ERR" in al_ln or "WARN" in al_ln or "OVERRIDE" in al_ln) else UI_ACCENT_GREEN
                    virtual_screen.blit(font_mono.render(al_ln[:42], True, c_al), (right_c.x + 12, right_c.y + 96 + a_i * 22))

            # --- ПОДВКЛАДКА 4: НАСТРОЙКИ COM-ПОРТОВ РОБОТА И ПУЛЬТА + 20 ПАРАМЕТРОВ ---
            elif mcu_subtab == "SETTINGS":
                set_l = pygame.Rect(work_x, base_y + 90, 440, 575)
                draw_cs2_card(virtual_screen, set_l)
                virtual_screen.blit(font_card.render("НАСТРОЙКИ ПОДКЛЮЧЕНИЯ ARDUINO:", True, UI_ACCENT_GREEN), (set_l.x + 16, set_l.y + 16))

                b_scan = pygame.Rect(set_l.x + 16, set_l.y + 48, 200, 36)
                pygame.draw.rect(virtual_screen, (26, 48, 36), b_scan, border_radius=6)
                virtual_screen.blit(font_hud.render("ОБНОВИТЬ COM-ПОРТЫ", True, UI_TEXT_MAIN), (b_scan.x + 24, b_scan.y + 10))
                if b_scan.collidepoint(mouse_pos) and mouse_clicked:
                    available_ports[:] = scan_serial_ports()

                # Выбор COM-порта робота
                virtual_screen.blit(font_hud.render("1. COM-ПОРТ ОСНОВНОГО РОБОТА:", True, UI_ACCENT_CYAN), (set_l.x + 16, set_l.y + 98))
                for p_i, p_dev in enumerate(available_ports[:4]):
                    pr = pygame.Rect(set_l.x + 16 + p_i * 102, set_l.y + 122, 94, 34)
                    pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN if robot_com_port == p_dev else (24, 38, 30), pr, border_radius=5)
                    virtual_screen.blit(font_card.render(p_dev, True, (8, 16, 11) if robot_com_port == p_dev else (255, 255, 255)), (pr.x + 20, pr.y + 8))
                    if pr.collidepoint(mouse_pos) and mouse_clicked:
                        robot_com_port = p_dev

                is_r_open = bool(SerialRobotObj and SerialRobotObj.is_open)
                b_conn_r = pygame.Rect(set_l.x + 16, set_l.y + 166, 408, 38)
                pygame.draw.rect(virtual_screen, UI_ACCENT_RED if is_r_open else UI_ACCENT_EMERALD, b_conn_r, border_radius=6)
                virtual_screen.blit(font_card.render(f"{'ОТКЛЮЧИТЬ' if is_r_open else 'ПОДКЛЮЧИТЬ'} РОБОТА ({robot_com_port})", True, (255, 255, 255)), (b_conn_r.x + 86, b_conn_r.y + 10))
                if b_conn_r.collidepoint(mouse_pos) and mouse_clicked:
                    if is_r_open:
                        SerialRobotObj.close()
                        SerialRobotObj = None
                    elif HAS_SERIAL:
                        try:
                            SerialRobotObj = serial.Serial(robot_com_port, baudrate=int(get_param_val("baud_rate", 115200)), timeout=0.05)
                            show_toast(f"Робот подключен: {robot_com_port}")
                        except Exception as e:
                            mil_diag.push_alert(f"Ошибка порта робота: {e}")

                # Выбор COM-порта физического самодельного пульта Arduino
                virtual_screen.blit(font_hud.render("2. COM-ПОРТ САМОДЕЛЬНОГО ПУЛЬТА ARDUINO:", True, UI_ACCENT_GOLD), (set_l.x + 16, set_l.y + 224))
                for p_i, p_dev in enumerate(available_ports[:4]):
                    pr = pygame.Rect(set_l.x + 16 + p_i * 102, set_l.y + 248, 94, 34)
                    pygame.draw.rect(virtual_screen, UI_ACCENT_GOLD if remote_com_port == p_dev else (24, 38, 30), pr, border_radius=5)
                    virtual_screen.blit(font_card.render(p_dev, True, (8, 16, 11) if remote_com_port == p_dev else (255, 255, 255)), (pr.x + 20, pr.y + 8))
                    if pr.collidepoint(mouse_pos) and mouse_clicked:
                        remote_com_port = p_dev

                is_rem_open = bool(SerialRemoteObj and SerialRemoteObj.is_open)
                b_conn_rem = pygame.Rect(set_l.x + 16, set_l.y + 292, 408, 38)
                pygame.draw.rect(virtual_screen, UI_ACCENT_RED if is_rem_open else (34, 88, 118), b_conn_rem, border_radius=6)
                virtual_screen.blit(font_card.render(f"{'ОТКЛЮЧИТЬ' if is_rem_open else 'ПОДКЛЮЧИТЬ'} ПУЛЬТ ({remote_com_port})", True, (255, 255, 255)), (b_conn_rem.x + 92, b_conn_rem.y + 10))
                if b_conn_rem.collidepoint(mouse_pos) and mouse_clicked:
                    if is_rem_open:
                        SerialRemoteObj.close()
                        SerialRemoteObj = None
                    elif HAS_SERIAL:
                        try:
                            SerialRemoteObj = serial.Serial(remote_com_port, baudrate=int(get_param_val("remote_baud", 115200)), timeout=0.05)
                            show_toast(f"Пульт подключен: {remote_com_port}")
                        except Exception as e:
                            mil_diag.push_alert(f"Ошибка порта пульта: {e}")

                # Правая панель — параметры передачи данных
                set_r = pygame.Rect(work_x + 456, base_y + 90, work_w - 456, 575)
                draw_cs2_card(virtual_screen, set_r)
                virtual_screen.blit(font_card.render("ПАРАМЕТРЫ ПЕРЕДАЧИ ДАННЫХ И ЗАЩИТЫ:", True, UI_ACCENT_GREEN), (set_r.x + 16, set_r.y + 16))
                for row_i in range(6):
                    idx_p = params_scroll_idx + row_i
                    if idx_p >= len(mcu_params):
                        break
                    pr_item = mcu_params[idx_p]
                    rr = pygame.Rect(set_r.x + 16, set_r.y + 52 + row_i * 78, set_r.w - 32, 64)
                    pygame.draw.rect(virtual_screen, (20, 32, 26), rr, border_radius=6)
                    virtual_screen.blit(font_card.render(pr_item["name"], True, UI_TEXT_MAIN), (rr.x + 14, rr.y + 20))
                    b_inc = pygame.Rect(rr.right - 130, rr.y + 14, 116, 36)
                    pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, b_inc, border_radius=5)
                    vt = font_card.render(str(pr_item["val"]), True, (8, 16, 11))
                    virtual_screen.blit(vt, vt.get_rect(center=b_inc.center))
                    if b_inc.collidepoint(mouse_pos) and mouse_clicked:
                        if "options" in pr_item:
                            opts = pr_item["options"]
                            pr_item["val"] = opts[(opts.index(pr_item["val"]) + 1) % len(opts)]
                        else:
                            pr_item["val"] = pr_item["min"] if pr_item["val"] + pr_item["step"] > pr_item["max"] else pr_item["val"] + pr_item["step"]
                        save_mcu_txt()

        # -----------------------------------------------------------------
        # 6. ЗАПИСЬ (НОВАЯ ВКЛАДКА ПО АНАЛОГИИ С КЦ — ДЕМОЗАПИСИ В demo/*.txt)
        # -----------------------------------------------------------------
        elif menu_tab == "RECORDS":
            virtual_screen.blit(font_title.render("ЗАПИСЬ // АРХИВ ДЕМОЗАПИСЕЙ (ПАПКА demo/*.txt)", True, UI_TEXT_MAIN), (work_x, base_y))
            virtual_screen.blit(font_hud.render("КАЖДАЯ ПОЕЗДКА СОХРАНЯЕТСЯ В ОТДЕЛЬНЫЙ .TXT ФАЙЛ И ГОТОВА К ЗАПУСКУ", True, UI_ACCENT_LIME), (work_x, base_y + 26))

            rec_list_r = pygame.Rect(work_x, base_y + 56, 320, 610)
            draw_cs2_card(virtual_screen, rec_list_r)
            virtual_screen.blit(font_card.render("ДЕМОЗАПИСИ:", True, UI_ACCENT_GREEN), (rec_list_r.x + 14, rec_list_r.y + 14))

            for d_i, d_item in enumerate(saved_demos[:9]):
                sr = pygame.Rect(rec_list_r.x + 12, rec_list_r.y + 46 + d_i * 60, 296, 52)
                is_sel = (selected_record_idx == d_i)
                draw_cs2_card(virtual_screen, sr, hovered=sr.collidepoint(mouse_pos), active=is_sel, accent=UI_ACCENT_GREEN, show_checkmark=True)
                virtual_screen.blit(font_hud.render(f"#{d_i+1} {d_item['title'][:22]} ({len(d_item['events'])})", True, UI_ACCENT_LIME if is_sel else UI_TEXT_MAIN), (sr.x + 12, sr.y + 8))
                virtual_screen.blit(font_mono.render(d_item["filename"][:30], True, UI_TEXT_MUTED), (sr.x + 12, sr.y + 28))
                if sr.collidepoint(mouse_pos) and mouse_clicked:
                    selected_record_idx = d_i
                    rec_editor_text = d_item["raw_text"]

            ed_r = pygame.Rect(work_x + 336, base_y + 56, work_w - 336, 610)
            draw_cs2_card(virtual_screen, ed_r, active=True, accent=UI_ACCENT_GREEN)
            code_box = pygame.Rect(ed_r.x + 14, ed_r.y + 14, ed_r.w - 28, 480)
            pygame.draw.rect(virtual_screen, (7, 12, 10), code_box, border_radius=6)
            for l_i, ln in enumerate(rec_editor_text.splitlines()[:23]):
                c_l = UI_ACCENT_GREEN if ln.startswith("#") else (UI_ACCENT_CYAN if ln.startswith("[") else UI_TEXT_MAIN)
                virtual_screen.blit(font_mono.render(ln[:84], True, c_l), (code_box.x + 10, code_box.y + 10 + l_i * 19))

            b_save_rec = pygame.Rect(ed_r.x + 14, ed_r.bottom - 98, 240, 38)
            b_run_demo = pygame.Rect(ed_r.x + 14, ed_r.bottom - 50, ed_r.w - 28, 38)
            pygame.draw.rect(virtual_screen, (26, 62, 44), b_save_rec, border_radius=6)
            pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, b_run_demo, border_radius=6)
            virtual_screen.blit(font_hud.render("СОХРАНИТЬ ИЗМЕНЕНИЯ В .TXT", True, (255, 255, 255)), (b_save_rec.x + 24, b_save_rec.y + 11))
            rt_run = font_card.render("▶ ЗАПУСТИТЬ ДЕМКУ НА ПОЛЕ EUROBOT 2027", True, (8, 16, 11))
            virtual_screen.blit(rt_run, rt_run.get_rect(center=b_run_demo.center))

            if b_save_rec.collidepoint(mouse_pos) and mouse_clicked and saved_demos:
                fn = saved_demos[selected_record_idx]["filename"]
                with open(os.path.join(DIRS["demo"], fn), "w", encoding="utf-8") as f:
                    f.write(rec_editor_text)
                saved_demos[:] = load_demos_from_txt()
                show_toast(f"Файл demo/{fn} обновлен!")

            if b_run_demo.collidepoint(mouse_pos) and mouse_clicked and saved_demos:
                recorded_demo_events[:] = copy.deepcopy(saved_demos[selected_record_idx]["events"])
                launch_match_with_demo(auto_play_demo=True)

        # -----------------------------------------------------------------
        # 7. КЦ (КОМАНДНЫЙ ЦЕНТР — СЕССИИ В ПАПКЕ sessions/*.txt)
        # -----------------------------------------------------------------
        elif menu_tab == "CC":
            virtual_screen.blit(font_title.render("КОМАНДНЫЙ ЦЕНТР // СЕССИИ (sessions/*.txt)", True, UI_TEXT_MAIN), (work_x, base_y))
            sess_r = pygame.Rect(work_x, base_y + 46, 310, 620)
            draw_cs2_card(virtual_screen, sess_r)
            virtual_screen.blit(font_card.render("СЕССИИ:", True, UI_ACCENT_GREEN), (sess_r.x + 14, sess_r.y + 14))

            for s_i, sess in enumerate(cmd_recorder.sessions[:9]):
                sr = pygame.Rect(sess_r.x + 12, sess_r.y + 46 + s_i * 60, 286, 52)
                is_s = (selected_session_idx == s_i)
                draw_cs2_card(virtual_screen, sr, hovered=sr.collidepoint(mouse_pos), active=is_s, accent=UI_ACCENT_GREEN, show_checkmark=True)
                tag = "ТЕКУЩАЯ СЕССИЯ" if s_i == 0 else f"#{s_i}"
                virtual_screen.blit(font_hud.render(f"{tag} ({len(sess['commands'])})", True, UI_ACCENT_LIME if s_i == 0 else UI_ACCENT_CYAN), (sr.x + 12, sr.y + 8))
                virtual_screen.blit(font_mono.render(sess.get("filename", "")[:28], True, UI_TEXT_MAIN), (sr.x + 12, sr.y + 28))
                if sr.collidepoint(mouse_pos) and mouse_clicked:
                    selected_session_idx = s_i
                    cc_editor_text = cmd_recorder.format_session_script(sess)

            ed_p = pygame.Rect(work_x + 326, base_y + 46, work_w - 326, 620)
            draw_cs2_card(virtual_screen, ed_p, active=True, accent=UI_ACCENT_GREEN)
            c_box = pygame.Rect(ed_p.x + 14, ed_p.y + 14, ed_p.w - 28, 520)
            pygame.draw.rect(virtual_screen, (7, 12, 10), c_box, border_radius=6)
            for l_i, ln in enumerate(cc_editor_text.splitlines()[:25]):
                virtual_screen.blit(font_mono.render(ln[:84], True, UI_ACCENT_LIME), (c_box.x + 10, c_box.y + 10 + l_i * 19))

            b_save_s = pygame.Rect(ed_p.x + 14, ed_p.bottom - 54, ed_p.w - 28, 40)
            pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, b_save_s, border_radius=6)
            st_sv = font_card.render("СОХРАНИТЬ СЕССИЮ В .TXT", True, (8, 16, 11))
            virtual_screen.blit(st_sv, st_sv.get_rect(center=b_save_s.center))
            if b_save_s.collidepoint(mouse_pos) and mouse_clicked:
                fn = f"session_custom_{time.strftime('%H%M%S')}.txt"
                with open(os.path.join(DIRS["sessions"], fn), "w", encoding="utf-8") as f:
                    f.write(cc_editor_text)
                cmd_recorder.load_all_from_dir()
                show_toast(f"Сохранено в sessions/{fn}")

        # -----------------------------------------------------------------
        # 8. ПРОВОДНИК (WINDOWS-СТИЛЬ С ВКЛАДКАМИ ПАПОК И ПАНЕЛЬЮ СПРАВА)
        # -----------------------------------------------------------------
        elif menu_tab == "EXPLORER":
            virtual_screen.blit(font_title.render("ПРОВОДНИК ФАЙЛОВ СИСТЕМЫ (WINDOWS EXPLORER STYLE)", True, UI_TEXT_MAIN), (work_x, base_y))

            folders_tabs = [
                ("robot",    "📁 СБОРКИ РОБОТОВ (robot)"),
                ("fields",   "📁 ПОЛЯ (fields)"),
                ("demo",     "📁 ДЕМКИ (demo)"),
                ("sessions", "📁 СЕССИИ КЦ (sessions)"),
                ("mcu",      "📁 КОНФИГИ МК (mcu)"),
            ]
            for f_i, (fk, flbl) in enumerate(folders_tabs):
                fr = pygame.Rect(work_x + f_i * 226, base_y + 38, 218, 36)
                is_f = (explorer_folder == fk)
                draw_cs2_card(virtual_screen, fr, hovered=fr.collidepoint(mouse_pos), active=is_f, accent=UI_ACCENT_GREEN)
                ft = font_hud.render(flbl, True, (255, 255, 255) if is_f else UI_TEXT_MUTED)
                virtual_screen.blit(ft, ft.get_rect(center=fr.center))
                if fr.collidepoint(mouse_pos) and mouse_clicked:
                    explorer_folder = fk
                    explorer_sel_idx = 0
                    audio_fx.play("click")

            # Список файлов в выбранной папке
            folder_path = DIRS[explorer_folder]
            files_in_folder = sorted([fn for fn in os.listdir(folder_path) if fn.endswith(".txt")])
            if explorer_sel_idx >= len(files_in_folder):
                explorer_sel_idx = max(0, len(files_in_folder) - 1)

            grid_area = pygame.Rect(work_x, base_y + 88, 830, 580)
            draw_cs2_card(virtual_screen, grid_area)

            for idx_f, fname in enumerate(files_in_folder[:12]):
                col = idx_f % 3
                row = idx_f // 3
                tile = pygame.Rect(grid_area.x + 16 + col * 268, grid_area.y + 16 + row * 136, 254, 122)
                is_sel = (explorer_sel_idx == idx_f)
                draw_cs2_card(virtual_screen, tile, hovered=tile.collidepoint(mouse_pos), active=is_sel, accent=UI_ACCENT_GREEN, show_checkmark=True)
                pygame.draw.rect(virtual_screen, UI_ACCENT_EMERALD, (tile.x + 14, tile.y + 16, 34, 42), border_radius=4)
                virtual_screen.blit(font_hud.render(".TXT", True, (255, 255, 255)), (tile.x + 17, tile.y + 30))
                virtual_screen.blit(font_card.render(fname[:20], True, UI_TEXT_MAIN), (tile.x + 58, tile.y + 20))
                sz_kb = max(1, os.path.getsize(os.path.join(folder_path, fname)) // 1024)
                virtual_screen.blit(font_mono.render(f"Размер: ~{sz_kb} КБ", True, UI_TEXT_MUTED), (tile.x + 58, tile.y + 46))
                if tile.collidepoint(mouse_pos) and mouse_clicked:
                    explorer_sel_idx = idx_f
                    audio_fx.play("click")

            # Правая панель действий Проводника (Редактировать / Сохранить / Удалить)
            act_panel = pygame.Rect(work_x + 846, base_y + 88, work_w - 846, 580)
            draw_cs2_card(virtual_screen, act_panel, active=True, accent=UI_ACCENT_CYAN)
            virtual_screen.blit(font_card.render("СВОЙСТВА И ДЕЙСТВИЯ:", True, UI_ACCENT_CYAN), (act_panel.x + 14, act_panel.y + 16))

            if files_in_folder:
                cur_fn = files_in_folder[explorer_sel_idx]
                full_p = os.path.join(folder_path, cur_fn)
                virtual_screen.blit(font_mono.render(cur_fn[:28], True, UI_ACCENT_LIME), (act_panel.x + 14, act_panel.y + 48))

                b_edit = pygame.Rect(act_panel.x + 14, act_panel.y + 92, act_panel.w - 28, 44)
                b_save_copy = pygame.Rect(act_panel.x + 14, act_panel.y + 148, act_panel.w - 28, 44)
                b_delete = pygame.Rect(act_panel.x + 14, act_panel.y + 204, act_panel.w - 28, 44)

                pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, b_edit, border_radius=6)
                pygame.draw.rect(virtual_screen, (26, 58, 44), b_save_copy, border_radius=6)
                pygame.draw.rect(virtual_screen, UI_ACCENT_RED, b_delete, border_radius=6)

                edit_lbl = "▶ ЗАПУСТИТЬ ДЕМКУ" if explorer_folder == "demo" else "✎ РЕДАКТИРОВАТЬ / ОТКРЫТЬ"
                virtual_screen.blit(font_hud.render(edit_lbl, True, (8, 16, 11)), (b_edit.x + 18, b_edit.y + 14))
                virtual_screen.blit(font_hud.render("💾 СОХРАНИТЬ КОПИЮ (.TXT)", True, (255, 255, 255)), (b_save_copy.x + 18, b_save_copy.y + 14))
                virtual_screen.blit(font_hud.render("🗑 УДАЛИТЬ ФАЙЛ", True, (255, 255, 255)), (b_delete.x + 18, b_delete.y + 14))

                if b_edit.collidepoint(mouse_pos) and mouse_clicked:
                    if explorer_folder == "robot":
                        saved_robots[:] = load_robots_from_txt()
                        for r_obj in saved_robots:
                            if r_obj.get("_filename") == cur_fn:
                                draft_robot = copy.deepcopy(r_obj)
                        menu_tab = "CFG_ROBOT"
                    elif explorer_folder == "fields":
                        saved_fields[:] = load_fields_from_txt()
                        for f_obj in saved_fields:
                            if f_obj.get("_filename") == cur_fn:
                                draft_field = copy.deepcopy(f_obj)
                        menu_tab = "CFG_FIELD"
                    elif explorer_folder == "demo":
                        saved_demos[:] = load_demos_from_txt()
                        for d_obj in saved_demos:
                            if d_obj["filename"] == cur_fn:
                                recorded_demo_events[:] = copy.deepcopy(d_obj["events"])
                        launch_match_with_demo(auto_play_demo=True)
                    elif explorer_folder == "sessions":
                        with open(full_p, "r", encoding="utf-8") as f:
                            cc_editor_text = f.read()
                        menu_tab = "CC"
                    elif explorer_folder == "mcu":
                        menu_tab = "MCU"
                        mcu_subtab = "SETTINGS"

                if b_save_copy.collidepoint(mouse_pos) and mouse_clicked:
                    with open(full_p, "r", encoding="utf-8") as f:
                        content = f.read()
                    copy_fn = f"copy_{int(time.time())}_{cur_fn}"
                    with open(os.path.join(folder_path, copy_fn), "w", encoding="utf-8") as f:
                        f.write(content)
                    show_toast(f"Создана копия: {copy_fn}")

                if b_delete.collidepoint(mouse_pos) and mouse_clicked:
                    try:
                        os.remove(full_p)
                        show_toast(f"Удален файл: {cur_fn}")
                    except Exception as e:
                        show_toast(f"Ошибка удаления: {e}")

        # -----------------------------------------------------------------
        # 9. ОПЦИИ (ДОФАМИНОВЫЕ ПОЛЗУНКИ И ПЕРЕКЛЮЧАТЕЛИ)
        # -----------------------------------------------------------------
        elif menu_tab == "SETTINGS":
            virtual_screen.blit(font_title.render("ОПЦИИ И НАСТРОЙКИ ДВИЖКА", True, UI_TEXT_MAIN), (work_x, base_y))
            engine_cvars["ui_juice"] = slider_juice.update_and_draw(
                virtual_screen, pygame.Rect(work_x, base_y + 54, 760, 56), mouse_pos, mouse_left, mouse_clicked, dt_clamped, font_card
            )
            engine_cvars["sv_maxspeed"] = slider_speed.update_and_draw(
                virtual_screen, pygame.Rect(work_x, base_y + 124, 760, 56), mouse_pos, mouse_left, mouse_clicked, dt_clamped, font_card
            )
            engine_cvars["sound_enabled"] = toggle_sound.update_and_draw(
                virtual_screen, pygame.Rect(work_x, base_y + 194, 760, 52), mouse_pos, mouse_clicked, dt_clamped, font_card
            )
            engine_cvars["score_panel"] = toggle_score.update_and_draw(
                virtual_screen, pygame.Rect(work_x, base_y + 258, 760, 52), mouse_pos, mouse_clicked, dt_clamped, font_card
            )
            engine_cvars["snap_slots"] = toggle_snap.update_and_draw(
                virtual_screen, pygame.Rect(work_x, base_y + 322, 760, 52), mouse_pos, mouse_clicked, dt_clamped, font_card
            )

        # Кнопка запуска матча (CS2 GO Style)
        if menu_tab in ("HOME", "PLAY"):
            if btn_launch_go.update_and_draw(
                virtual_screen,
                pygame.Rect(BASE_W - 280, BASE_H - 92, 250, 68),
                mouse_pos, mouse_clicked and not modal_open, dt_clamped, now_ms, font_btn
            ):
                launch_match_with_demo(auto_play_demo=False)

        # Всплывающее пружинное модальное окно быстрых настроек
        m_val = modal_spring.update(dt_clamped)
        if modal_open or m_val > 0.02:
            dim = pygame.Surface((BASE_W, BASE_H), pygame.SRCALPHA)
            dim.fill((4, 8, 6, int(185 * min(1.0, m_val))))
            virtual_screen.blit(dim, (0, 0))
            mw = int(580 * max(0.1, m_val))
            mh = int(360 * max(0.1, m_val))
            mr = pygame.Rect(0, 0, mw, mh)
            mr.center = (BASE_W // 2, BASE_H // 2)
            draw_cs2_card(virtual_screen, mr, hovered=True, active=True, accent=UI_ACCENT_GREEN)
            if m_val > 0.75:
                virtual_screen.blit(font_title.render("БЫСТРЫЕ НАСТРОЙКИ (SPRING MODAL)", True, UI_ACCENT_GREEN), (mr.x + 24, mr.y + 20))
                engine_cvars["sound_enabled"] = toggle_sound.update_and_draw(
                    virtual_screen, pygame.Rect(mr.x + 24, mr.y + 72, mr.w - 48, 50), mouse_pos, mouse_clicked, dt_clamped, font_card
                )
                engine_cvars["sv_maxspeed"] = slider_speed.update_and_draw(
                    virtual_screen, pygame.Rect(mr.x + 24, mr.y + 138, mr.w - 48, 56), mouse_pos, mouse_left, mouse_clicked, dt_clamped, font_card
                )
                if btn_close_modal.update_and_draw(
                    virtual_screen, pygame.Rect(mr.centerx - 90, mr.bottom - 66, 180, 46),
                    mouse_pos, mouse_clicked, dt_clamped, now_ms, font_card
                ):
                    modal_open = False
                    modal_spring.target = 0.0

    # =====================================================================
    # ЭКРАН ЗАГРУЗКИ ПОЛЯ
    # =====================================================================
    elif game_state == "LOADING":
        virtual_screen.blit(tactical_bg, (0, 0))
        elapsed = now_ms - load_start_ticks
        progress = min(1.0, elapsed / 650.0)
        big_r = render_robot_config_surface(saved_robots[active_robot_idx], 2.0)
        virtual_screen.blit(big_r, big_r.get_rect(center=(BASE_W // 2, BASE_H // 2 - 60)))
        lt = font_title.render("ЗАГРУЗКА ПОЛЯ EUROBOT 2027 (CAMELOT)...", True, UI_ACCENT_GREEN)
        virtual_screen.blit(lt, lt.get_rect(center=(BASE_W // 2, BASE_H // 2 + 80)))
        bar_r = pygame.Rect(BASE_W // 2 - 240, BASE_H // 2 + 120, 480, 22)
        pygame.draw.rect(virtual_screen, UI_PANEL_CARD, bar_r, border_radius=5)
        pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, (bar_r.x + 3, bar_r.y + 3, int((bar_r.w - 6) * progress), bar_r.h - 6), border_radius=4)
        if elapsed >= 650:
            cur_fld = saved_fields[active_field_idx]
            live_field_objects = [
                {"rect": pygame.Rect(o["x"], o["y"], o["w"], o["h"]), "type": o["type"], "mat": o.get("mat", "stone_box"), "aruco_id": o.get("aruco_id", 13)}
                for o in cur_fld.get("objects", [])
            ]
            respawn_robot_safely()
            game_state = "GAME"

    # =====================================================================
    # ПОЛИГОН EUROBOT 2027 (ЗАПИСЬ ДЕМОК, ТАЙМЕР, БАЛЛЫ И УПРАВЛЕНИЕ)
    # =====================================================================
    elif game_state == "GAME":
        virtual_screen.blit(tactical_bg, (0, 0))
        match_tracker.update(dt_clamped)
        cur_robot_cfg = saved_robots[active_robot_idx]
        cur_field_cfg = saved_fields[active_field_idx]

        # Центрируем поле 1000x600 на холсте 1280x800
        field_off_x = (BASE_W - FIELD_W) // 2
        field_off_y = TOPBAR_H + 46

        virtual_screen.blit(get_floor_surface(cur_field_cfg.get("floor_mat", "eurobot2027")), (field_off_x, field_off_y))
        for obj in live_field_objects:
            draw_o = obj["rect"].move(field_off_x, field_off_y)
            pygame.draw.rect(virtual_screen, (198, 168, 124), draw_o, border_radius=3)
            pygame.draw.rect(virtual_screen, (40, 32, 22), draw_o, 1, border_radius=3)
            if obj.get("mat") == "stone_box":
                ar_m = pygame.Rect(0, 0, 12, 12)
                ar_m.center = draw_o.center
                draw_aruco_marker(virtual_screen, ar_m, obj.get("aruco_id", 13))

        if window_active and not dev_console.is_open:
            if keys_pressed[pygame.K_m]:
                game_state = "MENU"
                is_recording_demo = False
                is_playing_demo = False
            if keys_pressed[pygame.K_z]:
                respawn_robot_safely()

        remote_buttons = build_fixed_remote_buttons(cur_robot_cfg)
        hud_pad = pygame.Rect(BASE_W - 310, BASE_H - 196, 296, 186)
        active_buttons_now = []
        for btn in remote_buttons:
            b_r = pygame.Rect(hud_pad.x + btn["x"] - 15, hud_pad.y + btn["y"] - 15, 30, 30)
            kd = False
            if window_active and not dev_console.is_open:
                try:
                    kd = bool(keys_pressed[pygame.key.key_code(btn["key"])])
                except Exception:
                    kd = False
            if kd or (mouse_left and b_r.collidepoint(mouse_pos)):
                active_buttons_now.append(btn)

        max_omega_mot = 13.5 * engine_cvars["sv_maxspeed"]
        motors_list = cur_robot_cfg["motors"]
        motor_target_omega = {m["id"]: 0.0 for m in motors_list}
        actuator_state = {1: 0, 2: 0, 3: 0}
        crab_dir = 0.0

        if is_playing_demo and recorded_demo_events:
            el_play = now_ms - demo_play_start_ms
            while demo_play_cursor + 1 < len(recorded_demo_events) and recorded_demo_events[demo_play_cursor + 1]["t_ms"] <= el_play:
                demo_play_cursor += 1
            step_d = recorded_demo_events[demo_play_cursor]
            for mid_s, p_val in step_d["motors"].items():
                if int(mid_s) in motor_target_omega:
                    motor_target_omega[int(mid_s)] = (p_val / 255.0) * max_omega_mot
            if el_play > recorded_demo_events[-1]["t_ms"] + 250:
                is_playing_demo = False
        else:
            for btn in active_buttons_now:
                if btn["kind"] == "drive":
                    act = btn["action"]
                    if act == "fwd":
                        for m in motors_list: motor_target_omega[m["id"]] += max_omega_mot
                    elif act == "rev":
                        for m in motors_list: motor_target_omega[m["id"]] -= max_omega_mot
                    elif act == "tank_left":
                        for m in motors_list: motor_target_omega[m["id"]] += (-max_omega_mot if m["y"] < 0 else max_omega_mot)
                    elif act == "tank_right":
                        for m in motors_list: motor_target_omega[m["id"]] += (max_omega_mot if m["y"] < 0 else -max_omega_mot)
                    elif act == "crab_left":
                        crab_dir = 1.0
                        for m in motors_list: motor_target_omega[m["id"]] += max_omega_mot * (-1.0 if (m["x"] * m["y"]) >= 0 else 1.0)
                    elif act == "crab_right":
                        crab_dir = -1.0
                        for m in motors_list: motor_target_omega[m["id"]] += max_omega_mot * (1.0 if (m["x"] * m["y"]) >= 0 else -1.0)
                elif btn["kind"] == "motor":
                    m_idx = btn["motor_idx"]
                    if 0 <= m_idx < len(motors_list):
                        motor_target_omega[motors_list[m_idx]["id"]] += max_omega_mot * btn["dir"]
                elif btn["kind"] == "actuator":
                    actuator_state[btn["act_idx"]] = btn["dir"]

        robot_pos, robot_theta = robot_physics.step(
            robot_pos, robot_theta, motors_list, motor_target_omega, dt_clamped, live_field_objects, crab_override_dir=crab_dir
        )

        # Запись кадров в оперативный буфер при активном [R]
        if is_recording_demo:
            t_rel = now_ms - demo_record_start_ms
            if not recorded_demo_events or (t_rel - recorded_demo_events[-1]["t_ms"] >= 40):
                snap = {}
                frames = []
                for idx_m, m in enumerate(motors_list):
                    pwm = int(round(max(-1.0, min(1.0, motor_target_omega[m["id"]] / max(0.1, max_omega_mot))) * 210))
                    snap[str(m["id"])] = pwm
                    frames.append(ModbusAsciiProtocol.build_motor_frame(1, idx_m + 1, pwm, ""))
                recorded_demo_events.append({
                    "t_ms": t_rel, "motors": snap,
                    "acts": {str(k): v for k, v in actuator_state.items()}, "frames": frames
                })

        r_surf = render_robot_config_surface(cur_robot_cfg, 0.85, robot_physics.wheel_spin_phases, robot_physics.wheel_loads)
        r_rot = pygame.transform.rotozoom(r_surf, math.degrees(robot_theta), 1.0)
        virtual_screen.blit(r_rot, r_rot.get_rect(center=(round(robot_pos.x) + field_off_x, round(robot_pos.y) + field_off_y)))

        # Верхний HUD полигона: Таймер и Баллы
        top_hud = font_hud.render(f"{cur_robot_cfg['name']} | [R] Запись | [P] Повтор | [Z] Тронный зал | [M] Меню | [=] Консоль", True, UI_TEXT_MAIN)
        virtual_screen.blit(top_hud, (field_off_x, TOPBAR_H + 14))

        t_box = pygame.Rect(BASE_W - 260, TOPBAR_H + 8, 246, 34)
        draw_cs2_card(virtual_screen, t_box, active=match_tracker.running, accent=UI_ACCENT_GREEN)
        virtual_screen.blit(font_mono.render(f"ТАЙМЕР: {match_tracker.remaining_sec:05.1f}s | БАЛЛЫ: {match_tracker.score}", True, UI_ACCENT_LIME), (t_box.x + 10, t_box.y + 9))

        # Мини-пульт в углу полигона
        draw_cs2_card(virtual_screen, hud_pad, hovered=hud_pad.collidepoint(mouse_pos))
        for btn in remote_buttons:
            br = pygame.Rect(hud_pad.x + btn["x"] - 14, hud_pad.y + btn["y"] - 14, 28, 28)
            act_b = btn in active_buttons_now
            pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN if act_b else (24, 38, 30), br, border_radius=5)
            tb = font_hud.render(btn["label"], True, (8, 16, 11) if act_b else (255, 255, 255))
            virtual_screen.blit(tb, tb.get_rect(center=br.center))

        # Кнопки Запись / Повтор / Сохранить в .txt
        rec_bar = pygame.Rect(14, BASE_H - 52, 560, 40)
        draw_cs2_card(virtual_screen, rec_bar)
        b_rec = pygame.Rect(rec_bar.x + 8, rec_bar.y + 5, 175, 30)
        b_ply = pygame.Rect(rec_bar.x + 191, rec_bar.y + 5, 175, 30)
        b_sav = pygame.Rect(rec_bar.x + 374, rec_bar.y + 5, 178, 30)
        pygame.draw.rect(virtual_screen, UI_ACCENT_RED if is_recording_demo else (24, 42, 33), b_rec, border_radius=5)
        pygame.draw.rect(virtual_screen, UI_ACCENT_EMERALD if is_playing_demo else (24, 42, 33), b_ply, border_radius=5)
        pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, b_sav, border_radius=5)
        virtual_screen.blit(font_hud.render(f"● ЗАПИСЬ ({len(recorded_demo_events)}) [R]", True, (255, 255, 255)), (b_rec.x + 12, b_rec.y + 7))
        virtual_screen.blit(font_hud.render("▶ ПОВТОР [P]", True, (255, 255, 255)), (b_ply.x + 42, b_ply.y + 7))
        virtual_screen.blit(font_hud.render("💾 В ПАПКУ DEMO", True, (8, 16, 11)), (b_sav.x + 28, b_sav.y + 7))

        if b_rec.collidepoint(mouse_pos) and mouse_clicked:
            is_recording_demo = not is_recording_demo
            is_playing_demo = False
            if is_recording_demo:
                recorded_demo_events.clear()
                demo_record_start_ms = now_ms
        if b_ply.collidepoint(mouse_pos) and mouse_clicked and recorded_demo_events:
            is_playing_demo = not is_playing_demo
            demo_play_start_ms = now_ms
            demo_play_cursor = 0
        if b_sav.collidepoint(mouse_pos) and mouse_clicked and recorded_demo_events:
            fn = save_demo_txt(f"Маршрут Camelot ({len(recorded_demo_events)})", recorded_demo_events)
            saved_demos[:] = load_demos_from_txt()
            show_toast(f"Сохранено в demo/{fn}")

    # Уведомления (Toast)
    if toast_text and now_ms - toast_timer < 2400:
        t_bg = pygame.Rect(BASE_W // 2 - 210, BASE_H - 46, 420, 32)
        pygame.draw.rect(virtual_screen, UI_ACCENT_GREEN, t_bg, border_radius=6)
        ts = font_card.render(toast_text, True, (8, 16, 11))
        virtual_screen.blit(ts, ts.get_rect(center=t_bg.center))

    juicy_fx.draw_foreground_fx(virtual_screen)
    telemetry = f"X:{int(robot_pos.x*3)}mm Y:{int(robot_pos.y*3.33)}mm | θ:{int(math.degrees(robot_theta))%360}°"
    dev_console.draw(virtual_screen)
    draw_topbar(virtual_screen, clock.get_fps(), telemetry, mouse_pos, mouse_clicked)

    # Применяем микро-тряску экрана при кликах
    sx, sy = juicy_fx.get_shake_offset()
    if sx != 0 or sy != 0:
        shaken = pygame.Surface((BASE_W, BASE_H))
        shaken.fill(UI_BG_DARK)
        shaken.blit(virtual_screen, (sx, sy))
        virtual_screen.blit(shaken, (0, 0))

    present_virtual_screen()

cmd_recorder.track_drive_state(None, pygame.time.get_ticks())
pygame.quit()
if SerialRobotObj is not None and SerialRobotObj.is_open:
    SerialRobotObj.close()
if SerialRemoteObj is not None and SerialRemoteObj.is_open:
    SerialRemoteObj.close()