import math
import random
import time
import wave
import struct
import os
from ursina import Entity, Vec2, Vec3, Audio, camera, raycast, clamp, color, invoke, destroy


def rgb255(r, g, b, a=255):
    return color.rgba(r / 255.0, g / 255.0, b / 255.0, a / 255.0)


def ensure_sfx():
    os.makedirs('assets_sfx', exist_ok=True)
    sr = 22050

    def write_wav(name, samples):
        path = os.path.join('assets_sfx', name)
        if os.path.exists(path):
            return
        with wave.open(path, 'w') as wf:
            wf.setnchannels(1)
            wf.setsampwidth(2)
            wf.setframerate(sr)
            buf = bytearray()
            for s in samples:
                buf.extend(struct.pack('<h', int(max(-32767, min(32767, s * 32767)))))
            wf.writeframes(buf)

    write_wav('rifle.wav', [(random.uniform(-1, 1) * 0.72 + math.sin(2 * math.pi * 115 * math.exp(-i / sr * 14) * (i / sr)) * 0.55) * math.exp(-i / sr * 25) for i in range(int(sr * 0.16))])
    write_wav('heavy.wav', [(random.uniform(-1, 1) * 0.78 + math.sin(2 * math.pi * 72 * math.exp(-i / sr * 9) * (i / sr)) * 0.75) * math.exp(-i / sr * 14) for i in range(int(sr * 0.28))])
    write_wav('headshot.wav', [(math.sin(2 * math.pi * 1480 * (i / sr)) * 0.55 + math.sin(2 * math.pi * 2220 * (i / sr)) * 0.45) * math.exp(-i / sr * 15) for i in range(int(sr * 0.24))])
    write_wav('boom.wav', [(random.uniform(-1, 1) * 0.9 + math.sin(2 * math.pi * 55 * (i / sr)) * 0.8) * math.exp(-i / sr * 6) for i in range(int(sr * 0.55))])
    write_wav('mag_out.wav', [(random.uniform(-0.7, 0.7) + math.sin(2 * math.pi * 420 * (i / sr)) * 0.4) * math.exp(-i / sr * 40) for i in range(int(sr * 0.10))])
    write_wav('mag_in.wav', [(random.uniform(-0.85, 0.85) + math.sin(2 * math.pi * 680 * (i / sr)) * 0.5) * math.exp(-i / sr * 35) for i in range(int(sr * 0.12))])
    write_wav('bolt.wav', [(random.uniform(-0.8, 0.8) + math.sin(2 * math.pi * 950 * (i / sr)) * 0.6) * math.exp(-i / sr * 30) for i in range(int(sr * 0.14))])


class BulletTracer(Entity):
    def __init__(self, start_pos, end_pos):
        mid = (start_pos + end_pos) * 0.5
        dist = (end_pos - start_pos).length()
        super().__init__(
            model='cube',
            position=mid,
            scale=(0.018, 0.018, max(0.2, dist)),
            color=rgb255(255, 225, 110, 220),
            unlit=True
        )
        self.look_at(end_pos)
        self.animate_color(rgb255(255, 225, 110, 0), duration=0.14)
        destroy(self, delay=0.15)


class ThrownGrenade(Entity):
    def __init__(self, g_type, start_pos, velocity, session):
        col = color.light_gray if g_type == 'smoke' else (rgb255(235, 110, 20) if g_type == 'molotov' else (rgb255(75, 110, 60) if g_type == 'he' else color.white))
        super().__init__(model='sphere', position=start_pos, scale=0.22, color=col)
        self.g_type = g_type
        self.vel = velocity
        self.session = session
        self.fuse = 1.8
        self.detonated = False

    def update(self):
        if self.detonated:
            return
        from ursina import time
        self.fuse -= time.dt
        self.vel.y -= 19.5 * time.dt
        step = self.vel * time.dt
        if step.length() > 0:
            hit = raycast(self.position, step.normalized(), distance=step.length() + 0.12, ignore=[self, self.session.player])
            if hit.hit:
                self.vel = (self.vel - 2 * self.vel.dot(hit.world_normal) * hit.world_normal) * 0.52
                self.position = hit.world_point + hit.world_normal * 0.13
            else:
                self.position += step
        if self.fuse <= 0:
            self.detonate()

    def detonate(self):
        self.detonated = True
        Audio('assets_sfx/boom.wav', volume=0.6, autoplay=True)
        if self.g_type == 'smoke':
            cloud = Entity(model='sphere', position=self.position + Vec3(0, 1.5, 0), scale=0.6, color=rgb255(205, 210, 216, 238))
            cloud.animate_scale(7.5, duration=0.8)
            destroy(cloud, delay=14.0)
        elif self.g_type in ('he', 'molotov'):
            boom = Entity(model='sphere', position=self.position, scale=1.0, color=color.orange, unlit=True)
            boom.animate_scale(5.5, duration=0.25)
            destroy(boom, delay=0.28)
            for bot in self.session.bots:
                if bot.alive:
                    d = (self.position - bot.position).length()
                    if d < 10.0:
                        bot.take_damage(int(95 * (1.0 - d / 10.0)), 'chest', self.g_type.upper(), self.session)
        elif self.g_type == 'flash':
            self.session.trigger_flashbang()
        destroy(self)


class WeaponSystem:
    CATALOG = {
        'glock': {'name': 'Glock-18', 'slot': 'secondary', 'price': 200, 'damage': 28, 'armor_pen': 0.47, 'hs_mult': 4.0, 'fire_rate': 0.14, 'mag': 20, 'reserve': 120, 'auto': False, 'speed_mult': 0.96, 'sound': 'assets_sfx/rifle.wav', 'recoil': [(0, 1.0), (0.15, 1.2), (-0.15, 1.3)]},
        'usp': {'name': 'USP-S', 'slot': 'secondary', 'price': 200, 'damage': 35, 'armor_pen': 0.505, 'hs_mult': 4.0, 'fire_rate': 0.16, 'mag': 12, 'reserve': 24, 'auto': False, 'speed_mult': 0.96, 'sound': 'assets_sfx/bolt.wav', 'recoil': [(0, 0.9), (0.1, 1.1), (-0.1, 1.2)]},
        'deagle': {'name': 'Desert Eagle', 'slot': 'secondary', 'price': 700, 'damage': 55, 'armor_pen': 0.932, 'hs_mult': 4.0, 'fire_rate': 0.25, 'mag': 7, 'reserve': 35, 'auto': False, 'speed_mult': 0.92, 'sound': 'assets_sfx/heavy.wav', 'recoil': [(0, 2.8), (0.4, 3.2), (-0.45, 3.5)]},
        'ak47': {'name': 'AK-47 | Case Hardened', 'slot': 'primary', 'price': 2700, 'damage': 36, 'armor_pen': 0.775, 'hs_mult': 4.0, 'fire_rate': 0.10, 'mag': 30, 'reserve': 90, 'auto': True, 'speed_mult': 0.86, 'sound': 'assets_sfx/rifle.wav', 'recoil': [(0, 0.55), (0.08, 1.0), (-0.08, 1.45), (0.2, 1.8), (0.5, 2.0), (1.1, 1.9), (1.6, 1.65), (1.2, 1.25), (-0.85, 1.05), (-1.75, 0.9), (-1.95, 0.8), (-1.2, 0.7), (0.95, 0.65), (1.8, 0.6), (1.4, 0.5)]},
        'm4a1s': {'name': 'M4A1-S', 'slot': 'primary', 'price': 2900, 'damage': 33, 'armor_pen': 0.70, 'hs_mult': 4.0, 'fire_rate': 0.10, 'mag': 20, 'reserve': 80, 'auto': True, 'speed_mult': 0.90, 'sound': 'assets_sfx/rifle.wav', 'recoil': [(0, 0.4), (0.05, 0.7), (-0.05, 0.95), (0.15, 1.15), (0.45, 1.25), (0.85, 1.15), (0.95, 0.95), (-0.6, 0.85), (-1.0, 0.75), (-0.8, 0.65)]},
        'awp': {'name': 'AWP', 'slot': 'primary', 'price': 4750, 'damage': 115, 'armor_pen': 0.975, 'hs_mult': 4.0, 'fire_rate': 1.25, 'mag': 5, 'reserve': 30, 'auto': False, 'speed_mult': 0.80, 'sound': 'assets_sfx/heavy.wav', 'recoil': [(0, 4.2)]},
        'knife': {'name': 'Karambit | Fade', 'slot': 'melee', 'price': 0, 'damage': 40, 'armor_pen': 0.85, 'hs_mult': 1.0, 'fire_rate': 0.40, 'mag': 1, 'reserve': 0, 'auto': False, 'speed_mult': 1.0, 'sound': 'assets_sfx/bolt.wav', 'recoil': [(0, 0)]},
        'flash': {'name': 'Flashbang', 'slot': 'grenade', 'price': 200, 'damage': 0, 'armor_pen': 0, 'hs_mult': 1, 'fire_rate': 0.7, 'mag': 1, 'reserve': 0, 'auto': False, 'speed_mult': 0.98, 'sound': 'assets_sfx/mag_out.wav', 'recoil': [(0, 0)]},
        'molotov': {'name': 'Molotov', 'slot': 'grenade', 'price': 400, 'damage': 40, 'armor_pen': 0.9, 'hs_mult': 1, 'fire_rate': 0.7, 'mag': 1, 'reserve': 0, 'auto': False, 'speed_mult': 0.98, 'sound': 'assets_sfx/mag_out.wav', 'recoil': [(0, 0)]},
        'smoke': {'name': 'Smoke Grenade', 'slot': 'grenade', 'price': 300, 'damage': 0, 'armor_pen': 0, 'hs_mult': 1, 'fire_rate': 0.7, 'mag': 1, 'reserve': 0, 'auto': False, 'speed_mult': 0.98, 'sound': 'assets_sfx/mag_out.wav', 'recoil': [(0, 0)]},
        'he': {'name': 'HE Grenade', 'slot': 'grenade', 'price': 300, 'damage': 95, 'armor_pen': 0.6, 'hs_mult': 1, 'fire_rate': 0.7, 'mag': 1, 'reserve': 0, 'auto': False, 'speed_mult': 0.98, 'sound': 'assets_sfx/mag_out.wav', 'recoil': [(0, 0)]},
    }

    def __init__(self, player):
        ensure_sfx()
        self.player = player
        self.inventory = {
            'primary': 'ak47',
            'secondary': 'deagle',
            'melee': 'knife',
            'grenades': {'flash': 1, 'molotov': 1, 'smoke': 1, 'he': 1}
        }
        self.ammo = {k: [v['mag'], v['reserve']] for k, v in self.CATALOG.items()}
        self.current_key = 'ak47'
        self.vm = None

        self.spray_index = 0
        self.last_shot_time = 0.0
        self.is_reloading = False
        self.is_inspecting = False
        self.recoil_recovery = Vec2(0, 0)
        self.bob_timer = 0.0

    def build_viewmodel(self, key):
        root = Entity(parent=camera, position=(0.32, -0.26, 0.54))
        c_metal = rgb255(44, 48, 54)
        c_dark = rgb255(22, 24, 28)
        c_wood = rgb255(152, 78, 30)
        c_glove = rgb255(48, 52, 46)

        mag_node = Entity(parent=root, position=(0, -0.06, 0.12))
        bolt_node = Entity(parent=root, position=(0.038, 0.04, 0.06))
        left_hand = Entity(parent=root, position=(-0.03, -0.04, 0.34))
        Entity(parent=left_hand, model='cube', scale=(0.075, 0.075, 0.13), color=c_glove)
        Entity(parent=left_hand, model='cube', position=(0, 0, -0.10), scale=(0.065, 0.065, 0.14), color=rgb255(58, 65, 55))

        right_hand = Entity(parent=root, position=(0.02, -0.09, -0.06))
        Entity(parent=right_hand, model='cube', scale=(0.072, 0.082, 0.12), color=c_glove)

        if key == 'ak47':
            rx = Entity(parent=root, model='cube', position=(0, 0.02, 0.05), scale=(0.07, 0.09, 0.42), color=rgb255(42, 95, 142))
            Entity(parent=rx, model='cube', position=(0.005, 0.01, 0.05), scale=(0.062, 0.072, 0.12), color=rgb255(215, 148, 22))
            Entity(parent=root, model='cube', position=(0, 0.015, 0.35), scale=(0.065, 0.075, 0.24), color=c_wood)
            Entity(parent=root, model='cube', position=(0, -0.02, -0.28), scale=(0.055, 0.11, 0.26), rotation_x=8, color=c_wood)
            Entity(parent=root, model='cube', position=(0, 0.03, 0.62), scale=(0.022, 0.022, 0.34), color=c_dark)
            Entity(parent=bolt_node, model='cube', scale=(0.025, 0.018, 0.08), color=rgb255(180, 185, 190))
            Entity(parent=mag_node, model='cube', position=(0, -0.05, 0.0), scale=(0.048, 0.17, 0.09), rotation_x=18, color=rgb255(185, 85, 28))
            Entity(parent=mag_node, model='cube', position=(0, -0.17, 0.05), scale=(0.048, 0.15, 0.09), rotation_x=32, color=rgb255(185, 85, 28))
            muzzle_pos = (0, 0.03, 0.82)
        elif key == 'm4a1s':
            Entity(parent=root, model='cube', position=(0, 0.02, 0.05), scale=(0.068, 0.095, 0.40), color=c_dark)
            Entity(parent=root, model='cube', position=(0, 0.02, 0.35), scale=(0.068, 0.075, 0.25), color=c_metal)
            Entity(parent=root, model='cylinder', position=(0, 0.025, 0.68), scale=(0.042, 0.42, 0.042), rotation_x=90, color=c_dark)
            Entity(parent=bolt_node, model='cube', scale=(0.02, 0.02, 0.07), color=c_metal)
            Entity(parent=mag_node, model='cube', position=(0, -0.06, 0.02), scale=(0.045, 0.19, 0.085), rotation_x=12, color=c_metal)
            muzzle_pos = (0, 0.025, 0.92)
        elif key == 'awp':
            c_awp = rgb255(48, 84, 48)
            Entity(parent=root, model='cube', position=(0, 0.01, 0.05), scale=(0.075, 0.10, 0.55), color=c_awp)
            Entity(parent=root, model='cylinder', position=(0, 0.03, 0.68), scale=(0.028, 0.65, 0.028), rotation_x=90, color=c_dark)
            Entity(parent=root, model='cylinder', position=(0, 0.11, 0.08), scale=(0.052, 0.34, 0.052), rotation_x=90, color=c_dark)
            Entity(parent=bolt_node, model='sphere', scale=0.032, color=rgb255(200, 200, 200))
            Entity(parent=mag_node, model='cube', position=(0, -0.05, 0.02), scale=(0.05, 0.11, 0.10), color=c_dark)
            muzzle_pos = (0, 0.03, 1.02)
        elif key in ('glock', 'usp', 'deagle'):
            col = rgb255(205, 210, 218) if key == 'deagle' else c_dark
            length = 0.34 if key == 'deagle' else 0.25
            bolt_node.position = (0, 0.04, 0.12)
            Entity(parent=bolt_node, model='cube', scale=(0.052, 0.066, length), color=col)
            if key == 'usp':
                Entity(parent=root, model='cylinder', position=(0, 0.04, 0.34), scale=(0.034, 0.22, 0.034), rotation_x=90, color=c_metal)
            Entity(parent=root, model='cube', position=(0, -0.05, 0.02), scale=(0.046, 0.13, 0.072), rotation_x=-16, color=c_dark)
            mag_node.position = (0, -0.06, 0.02)
            Entity(parent=mag_node, model='cube', scale=(0.038, 0.14, 0.058), rotation_x=-16, color=rgb255(120, 125, 130))
            left_hand.position = (-0.02, -0.065, 0.04)
            muzzle_pos = (0, 0.04, 0.36)
        elif key in ('flash', 'molotov', 'smoke', 'he'):
            left_hand.enabled = False
            mag_node.enabled = False
            g_col = color.light_gray if key == 'smoke' else (rgb255(235, 110, 20) if key == 'molotov' else (rgb255(65, 105, 55) if key == 'he' else color.white))
            Entity(parent=root, model='cylinder', position=(0, -0.02, 0.12), scale=(0.08, 0.15, 0.08), color=g_col)
            muzzle_pos = (0, 0, 0.2)
        else:
            left_hand.enabled = False
            mag_node.enabled = False
            Entity(parent=root, model='cube', position=(0, -0.02, 0.04), scale=(0.035, 0.045, 0.15), rotation_y=-25, color=c_dark)
            Entity(parent=root, model='cube', position=(-0.05, -0.01, 0.18), scale=(0.012, 0.042, 0.19), rotation_y=-25, color=rgb255(235, 95, 25))
            muzzle_pos = (0, 0, 0.25)

        muzzle = Entity(parent=root, model='sphere', scale=0.09, color=color.yellow, position=muzzle_pos, enabled=False)
        return {'root': root, 'muzzle': muzzle, 'mag': mag_node, 'left_hand': left_hand, 'bolt': bolt_node}

    def equip(self, key):
        if not key or self.is_reloading:
            return
        self.current_key = key
        self.spray_index = 0
        self.is_inspecting = False
        self.set_scope(False)
        if self.vm:
            destroy(self.vm['root'])
        self.vm = self.build_viewmodel(key)
        self.vm['root'].visible = self.player.enabled
        self.vm['root'].position = (0.32, -0.50, 0.46)
        self.vm['root'].animate_position((0.32, -0.26, 0.54), duration=0.15)

    def set_visible(self, state):
        if self.vm:
            self.vm['root'].visible = state and not self.player.is_scoped

    def set_scope(self, state):
        if self.current_key != 'awp':
            state = False
        self.player.is_scoped = state
        camera.fov = 28 if state else 90
        if self.vm:
            self.vm['root'].visible = self.player.enabled and not state

    def inspect(self):
        if self.is_reloading or self.is_inspecting or self.player.is_scoped or not self.vm:
            return
        self.is_inspecting = True
        root = self.vm['root']
        root.animate_position((0.12, -0.18, 0.48), duration=0.35)
        root.animate_rotation((18, -58, 28), duration=0.35)
        invoke(self._end_inspect, delay=1.35)

    def _end_inspect(self):
        if not self.is_inspecting or not self.vm:
            return
        root = self.vm['root']
        root.animate_position((0.32, -0.26, 0.54), duration=0.28)
        root.animate_rotation((0, 0, 0), duration=0.28)
        invoke(setattr, self, 'is_inspecting', False, delay=0.28)

    def reload(self):
        w = self.CATALOG[self.current_key]
        if self.is_reloading or w['slot'] in ('melee', 'grenade') or not self.vm:
            return
        mag, res = self.ammo[self.current_key]
        if mag == w['mag'] or res <= 0:
            return

        self.is_reloading = True
        self.is_inspecting = False
        self.set_scope(False)

        root = self.vm['root']
        mag_node = self.vm['mag']
        l_hand = self.vm['left_hand']
        bolt = self.vm['bolt']
        orig_mag = Vec3(mag_node.position)
        orig_hand = Vec3(l_hand.position)
        orig_bolt = Vec3(bolt.position)

        root.animate_rotation((22, 18, -32), duration=0.22)
        l_hand.animate_position((0.0, -0.14, 0.12), duration=0.22)

        def step1():
            if not self.is_reloading:
                return
            Audio('assets_sfx/mag_out.wav', autoplay=True)
            mag_node.animate_position(orig_mag + Vec3(0, -0.35, -0.05), duration=0.24)
            l_hand.animate_position(orig_mag + Vec3(0, -0.35, -0.05), duration=0.24)

        def step2():
            if not self.is_reloading:
                return
            Audio('assets_sfx/mag_in.wav', autoplay=True)
            mag_node.animate_position(orig_mag, duration=0.22)
            l_hand.animate_position(orig_mag, duration=0.22)

        def step3():
            if not self.is_reloading:
                return
            Audio('assets_sfx/bolt.wav', autoplay=True)
            bolt.animate_position(orig_bolt + Vec3(0, 0, -0.09), duration=0.14)
            invoke(bolt.animate_position, orig_bolt, duration=0.10, delay=0.15)

        def finish():
            if not self.is_reloading:
                return
            l_hand.animate_position(orig_hand, duration=0.18)
            root.animate_rotation((0, 0, 0), duration=0.18)
            take = min(w['mag'] - mag, res)
            self.ammo[self.current_key] = [mag + take, res - take]
            self.is_reloading = False

        invoke(step1, delay=0.24)
        invoke(step2, delay=0.62)
        invoke(step3, delay=0.92)
        invoke(finish, delay=1.24)

    def update(self):
        from ursina import time, lerp
        if not self.vm or not self.player.enabled:
            return
        spd = self.player.velocity.xz.length()
        root = self.vm['root']
        if spd > 0.5 and self.player.grounded and not self.is_reloading and not self.is_inspecting and time.time() - self.last_shot_time > 0.12:
            self.bob_timer += time.dt * spd * 1.4
            root.x = lerp(root.x, 0.32 + math.cos(self.bob_timer) * 0.012, time.dt * 12)
            root.y = lerp(root.y, -0.26 - abs(math.sin(self.bob_timer)) * 0.012, time.dt * 12)

        if time.time() - self.last_shot_time > 0.22:
            self.spray_index = 0
            if self.recoil_recovery.length() > 0.01:
                rx = lerp(self.recoil_recovery.x, 0, time.dt * 8)
                ry = lerp(self.recoil_recovery.y, 0, time.dt * 8)
                self.player.camera_pivot.rotation_x += (self.recoil_recovery.y - ry)
                self.player.rotation_y -= (self.recoil_recovery.x - rx)
                self.recoil_recovery = Vec2(rx, ry)

    def fire(self, session, right_click=False):
        if not self.player.alive or self.is_reloading or session.buy_open:
            return
        w = self.CATALOG[self.current_key]
        now = time.time()
        if now - self.last_shot_time < w['fire_rate']:
            return

        self.is_inspecting = False
        root = self.vm['root']
        root.rotation = Vec3(0, 0, 0)

        if w['slot'] == 'grenade':
            self.last_shot_time = now
            power = 11.0 if right_click else 24.5
            vel = camera.forward * power + Vec3(0, 4.5, 0) + self.player.velocity * 0.4
            ThrownGrenade(self.current_key, camera.world_position + camera.forward * 0.6, vel, session)
            self.inventory['grenades'][self.current_key] = max(0, self.inventory['grenades'].get(self.current_key, 0) - 1)
            self.equip(self.inventory['primary'] or self.inventory['secondary'])
            return

        if self.current_key == 'knife':
            self.last_shot_time = now
            Audio(w['sound'], autoplay=True)
            root.animate_position((0.18, -0.20, 0.85), duration=0.08)
            invoke(root.animate_position, (0.32, -0.26, 0.54), duration=0.16, delay=0.08)
            hit = raycast(camera.world_position, camera.forward, distance=2.8, ignore=[self.player, root])
            if hit.hit:
                bot = getattr(hit.entity, 'bot_owner', None)
                if bot:
                    bot.take_damage(85 if right_click else 40, 'chest', w['name'], session)
                elif getattr(hit.entity, 'is_remote_enemy', False):
                    session.net.send_hit(85 if right_click else 40, False)
                    session.show_hitmarker(False)
            return

        mag, _ = self.ammo[self.current_key]
        if mag <= 0:
            self.reload()
            return

        self.ammo[self.current_key][0] -= 1
        self.last_shot_time = now
        Audio(w['sound'], autoplay=True)

        muzzle = self.vm['muzzle']
        bolt = self.vm['bolt']
        muzzle.enabled = True
        invoke(setattr, muzzle, 'enabled', False, delay=0.04)
        root.position = (0.32, -0.24, 0.44)
        root.animate_position((0.32, -0.26, 0.54), duration=0.09)

        b_orig = Vec3(bolt.position)
        bolt.position = b_orig + Vec3(0, 0, -0.06)
        bolt.animate_position(b_orig, duration=0.08)

        pattern = w['recoil']
        px, py = pattern[min(self.spray_index, len(pattern) - 1)]
        self.spray_index += 1

        spd = self.player.velocity.xz.length()
        spread = 0.075 if not self.player.grounded else (0.03 * (spd / self.player.max_speed) if spd > 2.2 else 0.0008)
        shoot_dir = (camera.forward + camera.up * (py * 0.017 + random.uniform(-spread, spread)) + camera.right * (px * 0.017 + random.uniform(-spread, spread))).normalized()

        pitch_kick = py * 0.45
        yaw_kick = px * 0.35
        self.player.camera_pivot.rotation_x = clamp(self.player.camera_pivot.rotation_x - pitch_kick, -89, 89)
        self.player.rotation_y += yaw_kick
        self.recoil_recovery += Vec2(yaw_kick, pitch_kick)

        if self.current_key == 'awp' and self.player.is_scoped:
            self.set_scope(False)

        start_tr = muzzle.world_position if not self.player.is_scoped else (camera.world_position + camera.down * 0.1)
        hit = raycast(camera.world_position, shoot_dir, distance=140, ignore=[self.player, root, muzzle])
        end_pt = hit.world_point if hit.hit else (camera.world_position + shoot_dir * 100)
        BulletTracer(start_tr, end_pt)

        if hit.hit:
            bot = getattr(hit.entity, 'bot_owner', None)
            if bot and bot.alive:
                part = getattr(hit.entity, 'hitbox_part', 'chest')
                mult = w['hs_mult'] if part == 'head' else (0.75 if part == 'legs' else 1.0)
                dmg = int(w['damage'] * mult * (w['armor_pen'] * 1.28 if part == 'head' else w['armor_pen']))
                bot.take_damage(dmg, part, w['name'], session)
            elif getattr(hit.entity, 'is_remote_enemy', False):
                part = getattr(hit.entity, 'hitbox_part', 'chest')
                mult = w['hs_mult'] if part == 'head' else (0.75 if part == 'legs' else 1.0)
                session.net.send_hit(int(w['damage'] * mult), part == 'head')
                session.show_hitmarker(part == 'head')
            else:
                decal = Entity(model='quad', position=hit.world_point + hit.world_normal * 0.012, scale=0.11, color=rgb255(18, 18, 18))
                decal.look_at(decal.position + hit.world_normal)
                destroy(decal, delay=8)