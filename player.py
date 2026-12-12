import math
import random
from ursina import Entity, Vec3, BoxCollider, Audio, camera, held_keys, mouse, raycast, clamp, lerp, time, color, invoke
from weapons import WeaponSystem, BulletTracer


def rgb255(r, g, b, a=255):
    return color.rgba(r / 255.0, g / 255.0, b / 255.0, a / 255.0)


class AgentModel(Entity):
    def __init__(self, team='CT', with_hitboxes=True, bot_owner=None, is_remote=False, **kwargs):
        super().__init__(**kwargs)
        self.team = team
        self.breath_time = 0.0

        c_uniform = rgb255(42, 68, 112) if team == 'CT' else rgb255(118, 98, 72)
        c_vest = rgb255(28, 34, 42) if team == 'CT' else rgb255(62, 54, 44)
        c_head = rgb255(36, 48, 68) if team == 'CT' else rgb255(175, 48, 42)

        self.legs = Entity(parent=self, model='cube', position=(0, 0.44, 0), scale=(0.56, 0.88, 0.36), color=c_uniform)
        self.torso = Entity(parent=self, model='cube', position=(0, 1.22, 0), scale=(0.68, 0.72, 0.40), color=c_vest)
        self.head = Entity(parent=self, model='sphere', position=(0, 1.78, 0), scale=(0.36, 0.38, 0.36), color=c_head)
        Entity(parent=self.head, model='cube', position=(0, 0.05, 0.42), scale=(0.68, 0.22, 0.25), color=rgb255(20, 22, 26))

        self.arms = Entity(parent=self.torso, position=(0, 0.05, 0.25))
        Entity(parent=self.arms, model='cube', position=(-0.38, -0.05, 0.1), scale=(0.16, 0.16, 0.48), rotation_y=25, color=c_uniform)
        Entity(parent=self.arms, model='cube', position=(0.35, -0.05, 0.05), scale=(0.16, 0.16, 0.42), rotation_y=-15, color=c_uniform)
        gun_col = rgb255(32, 36, 40) if team == 'CT' else rgb255(142, 74, 28)
        self.gun = Entity(parent=self.arms, model='cube', position=(0.05, -0.05, 0.35), scale=(0.08, 0.12, 0.95), rotation_y=-18, color=gun_col)

        if with_hitboxes:
            for part_ent, p_name, col_type in [(self.legs, 'legs', 'box'), (self.torso, 'chest', 'box'), (self.head, 'head', 'sphere')]:
                part_ent.collider = col_type
                part_ent.hitbox_part = p_name
                part_ent.bot_owner = bot_owner
                part_ent.is_remote_enemy = is_remote

    def animate_idle(self):
        self.breath_time += time.dt * 2.2
        offset = math.sin(self.breath_time) * 0.025
        self.torso.y = 1.22 + offset
        self.head.y = 1.78 + offset * 1.2


class EnemyBot(AgentModel):
    def __init__(self, name, team, pos):
        super().__init__(team=team, with_hitboxes=True, bot_owner=self, is_remote=False, position=pos)
        self.bot_name = name
        self.hp = 100
        self.alive = True
        self.strafe_dir = random.choice([-1, 1])
        self.move_timer = random.uniform(1.0, 2.2)
        self.shoot_cd = random.uniform(0.6, 1.4)

    def take_damage(self, amount, part, weapon_name, session):
        if not self.alive:
            return
        self.hp = max(0, self.hp - amount)
        orig = self.torso.color
        self.torso.color = color.white
        invoke(setattr, self.torso, 'color', orig, delay=0.08)

        is_hs = (part == 'head')
        session.show_hitmarker(is_hs)
        if is_hs:
            Audio('assets_sfx/headshot.wav', autoplay=True)

        if self.hp <= 0:
            self.alive = False
            self.visible = False
            self.legs.collider = None
            self.torso.collider = None
            self.head.collider = None
            session.player.money = min(16000, session.player.money + 300)
            session.show_banner(f"Убит {self.bot_name} ({weapon_name}{'+HS' if is_hs else ''})", color.orange)
            session.check_bots_alive()

    def update_ai(self, player, session):
        if not self.alive or not player.alive or session.buy_open:
            return
        self.look_at(Vec3(player.x, self.y, player.z))

        eye = self.position + Vec3(0, 1.6, 0)
        to_p = (player.position + Vec3(0, 1.3, 0)) - eye
        dist = to_p.length()
        los = raycast(eye, to_p.normalized(), distance=dist, ignore=[self, self.legs, self.torso, self.head, self.gun])
        can_see = (los.hit and los.entity == player)

        self.move_timer -= time.dt
        if self.move_timer <= 0:
            self.strafe_dir = random.choice([-1, 0, 1])
            self.move_timer = random.uniform(0.9, 2.0)

        move_vec = ((self.forward * 0.65 + self.right * self.strafe_dir).normalized() * 4.2 * time.dt) if (not can_see or dist > 26) else (self.right * self.strafe_dir * 2.2 * time.dt)
        if move_vec.length() > 0:
            if not raycast(self.position + Vec3(0, 0.9, 0), move_vec.normalized(), distance=0.8, ignore=[self, self.legs, self.torso, self.head]).hit:
                self.position += move_vec
            else:
                self.strafe_dir *= -1

        self.shoot_cd -= time.dt
        if can_see and self.shoot_cd <= 0:
            self.shoot_cd = random.uniform(0.55, 1.05)
            Audio('assets_sfx/rifle.wav', volume=0.35, autoplay=True)
            BulletTracer(self.gun.world_position, player.position + Vec3(random.uniform(-0.5, 0.5), 1.2, 0))
            if random.random() < 0.25:
                player.take_damage(random.randint(10, 18), session)


class PlayerController(Entity):
    def __init__(self, settings_mgr):
        super().__init__(position=(0, 0.5, -40))
        self.settings = settings_mgr
        self.collider = BoxCollider(self, center=Vec3(0, 0.9, 0), size=Vec3(0.75, 1.8, 0.75))

        self.camera_pivot = Entity(parent=self, y=1.65)
        camera.parent = self.camera_pivot
        camera.position = Vec3(0, 0, 0)
        camera.rotation = Vec3(0, 0, 0)

        self.hp = 100
        self.armor = 100
        self.has_helmet = True
        self.money = 16000
        self.alive = True
        self.team = 'T'

        self.velocity = Vec3(0, 0, 0)
        self.max_speed = 8.0
        self.accel = 60.0
        self.friction = 8.2
        self.gravity = 22.0
        self.grounded = False
        self.is_crouching = False
        self.is_scoped = False

        self.weapons = WeaponSystem(self)
        self.weapons.equip('ak47')
        self.weapons.set_visible(False)

    def set_active(self, state):
        self.enabled = state
        self.weapons.set_visible(state)

    def handle_mouse_look(self, ui_open=False):
        if ui_open or not mouse.locked or not self.alive:
            return
        sens = self.settings.data['zoom_sensitivity'] if self.is_scoped else self.settings.data['sensitivity']
        inv = -1.0 if self.settings.data['invert_y'] else 1.0
        self.rotation_y += mouse.velocity[0] * sens
        self.camera_pivot.rotation_x = clamp(self.camera_pivot.rotation_x - mouse.velocity[1] * sens * inv, -89, 89)

    def update_movement(self, freeze_time=False, ui_open=False):
        self.handle_mouse_look(ui_open=ui_open)
        self.weapons.update()
        if freeze_time or not self.alive:
            return

        binds = self.settings.data['keybinds']
        offsets = [Vec3(0, 0, 0), Vec3(0.26, 0, 0.26), Vec3(-0.26, 0, -0.26), Vec3(0.26, 0, -0.26), Vec3(-0.26, 0, 0.26)]
        self.grounded = any(
            raycast(self.position + off + Vec3(0, 0.25, 0), Vec3(0, -1, 0), distance=0.33, ignore=[self]).hit
            for off in offsets
        )

        prev_crouch = self.is_crouching
        self.is_crouching = bool(held_keys[binds['crouch']])
        if self.is_crouching and not prev_crouch and not self.grounded:
            self.y += 0.36

        target_eye = 1.02 if self.is_crouching else 1.65
        self.camera_pivot.y = lerp(self.camera_pivot.y, target_eye, time.dt * 14)

        w_mult = WeaponSystem.CATALOG[self.weapons.current_key]['speed_mult']
        speed_limit = self.max_speed * w_mult
        if self.is_crouching:
            speed_limit *= 0.45
        elif held_keys[binds['walk']]:
            speed_limit *= 0.54

        f_in = (1 if held_keys[binds['forward']] else 0) - (1 if held_keys[binds['backward']] else 0)
        r_in = (1 if held_keys[binds['right']] else 0) - (1 if held_keys[binds['left']] else 0)
        wish_dir = Vec3(r_in, 0, f_in)
        if wish_dir.length() > 0:
            wish_dir = (self.forward * wish_dir.z + self.right * wish_dir.x).normalized()

        horiz_vel = Vec3(self.velocity.x, 0, self.velocity.z)

        if self.grounded:
            is_counter = (wish_dir.length() > 0 and horiz_vel.length() > 0.4 and wish_dir.dot(horiz_vel.normalized()) < -0.25)
            fric = self.friction * (2.8 if is_counter else 1.0)
            spd = horiz_vel.length()
            if spd > 0 and not held_keys[binds['jump']]:
                drop = spd * fric * time.dt
                horiz_vel *= max(spd - drop, 0) / spd

            if wish_dir.length() > 0:
                curr = horiz_vel.dot(wish_dir)
                add = speed_limit - curr
                if add > 0:
                    horiz_vel += wish_dir * min(self.accel * time.dt * speed_limit, add)
        else:
            if wish_dir.length() > 0:
                air_cap = 2.5
                curr = horiz_vel.dot(wish_dir)
                add = air_cap - curr
                if add > 0:
                    horiz_vel += wish_dir * min(self.accel * 1.7 * time.dt * speed_limit, add)

        if held_keys[binds['jump']] and self.grounded:
            self.velocity.y = 8.0
            self.grounded = False

        if not self.grounded:
            self.velocity.y -= self.gravity * time.dt
        elif self.velocity.y < 0:
            self.velocity.y = 0

        self.velocity.x = horiz_vel.x
        self.velocity.z = horiz_vel.z

        delta = self.velocity * time.dt
        body_h = 1.15 if self.is_crouching else 1.75
        if delta.x != 0:
            dx = math.copysign(1, delta.x)
            hit_foot = raycast(self.position + Vec3(0, 0.15, 0), Vec3(dx, 0, 0), distance=0.45 + abs(delta.x), ignore=[self])
            hit_knee = raycast(self.position + Vec3(0, 0.48, 0), Vec3(dx, 0, 0), distance=0.45 + abs(delta.x), ignore=[self])
            hit_head = raycast(self.position + Vec3(0, body_h, 0), Vec3(dx, 0, 0), distance=0.45 + abs(delta.x), ignore=[self])
            if not hit_knee.hit and not hit_head.hit:
                self.x += delta.x
                if hit_foot.hit and self.grounded:
                    self.y += 0.34
            else:
                self.velocity.x = 0

        if delta.z != 0:
            dz = math.copysign(1, delta.z)
            hit_foot = raycast(self.position + Vec3(0, 0.15, 0), Vec3(0, 0, dz), distance=0.45 + abs(delta.z), ignore=[self])
            hit_knee = raycast(self.position + Vec3(0, 0.48, 0), Vec3(0, 0, dz), distance=0.45 + abs(delta.z), ignore=[self])
            hit_head = raycast(self.position + Vec3(0, body_h, 0), Vec3(0, 0, dz), distance=0.45 + abs(delta.z), ignore=[self])
            if not hit_knee.hit and not hit_head.hit:
                self.z += delta.z
                if hit_foot.hit and self.grounded:
                    self.y += 0.34
            else:
                self.velocity.z = 0

        self.y += delta.y
        if self.y < 0:
            self.y = 0
            self.velocity.y = 0

    def trigger_bhop_jump(self):
        if self.grounded and self.alive:
            self.velocity.y = 8.0
            self.grounded = False

    def take_damage(self, raw_dmg, session):
        if not self.alive:
            return
        final_dmg = int(raw_dmg * 0.65) if self.armor > 0 else raw_dmg
        self.armor = max(0, self.armor - int(raw_dmg * 0.3))
        self.hp = max(0, self.hp - final_dmg)
        camera.shake(duration=0.14, magnitude=0.45)
        if self.hp <= 0:
            self.alive = False
            self.weapons.set_scope(False)
            self.camera_pivot.y = 0.35
            session.show_banner("ВЫ ПОГИБЛИ! Возрождение через 3 сек...", color.red)
            invoke(session.respawn_round, delay=3.0)