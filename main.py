import time
from ursina import Ursina, Entity, Text, Vec3, window, camera, mouse, held_keys, color, lerp, invoke, destroy

app = Ursina()
Text.default_resolution = 1080 * Text.size
window.title = 'Counter-Strike 2: Radio & LAN Edition'
window.exit_button.visible = False
window.fps_counter.enabled = True

from settings import SettingsManager
from network import RadioAndLanBridge
from maps import MapBuilder, rgb255
from player import PlayerController, AgentModel, EnemyBot
from weapons import WeaponSystem
from ui_menu import CSGOMainMenu, BuyMenuUI


class GameSession:
    def __init__(self):
        self.settings = SettingsManager()
        self.settings.apply_graphics(in_match=False)

        self.net = RadioAndLanBridge()
        self.map_builder = MapBuilder()
        self.player = PlayerController(self.settings)
        self.player.set_active(False)

        self.buy_menu = BuyMenuUI(self.player)
        self.bots = []
        self.remote_enemy = None
        self.in_match = False
        self.last_radio_tx = 0.0
        self.current_map = MapBuilder.SUPPORTED_MAPS[0]

        # Игровой HUD
        self.hud = Entity(parent=camera.ui, enabled=False)
        self.crosshair = [
            Entity(parent=self.hud, model='quad', scale=(0.014, 0.0024), color=color.green),
            Entity(parent=self.hud, model='quad', scale=(0.014, 0.0024), color=color.green),
            Entity(parent=self.hud, model='quad', scale=(0.0024, 0.014), color=color.green),
            Entity(parent=self.hud, model='quad', scale=(0.0024, 0.014), color=color.green),
        ]
        self.scope_h = Entity(parent=self.hud, model='quad', scale=(2, 0.002), color=color.black, enabled=False)
        self.scope_v = Entity(parent=self.hud, model='quad', scale=(0.002, 2), color=color.black, enabled=False)
        self.flash_overlay = Entity(parent=self.hud, model='quad', scale=(2, 2), color=rgb255(255, 255, 255, 0), enabled=False)

        self.hitmarker = Text(parent=self.hud, text='X', origin=(0, 0), position=(0, 0, -0.2), scale=1.4, color=color.red, enabled=False)
        self.hp_text = Text(parent=self.hud, text='HP: 100   AP: 100+', origin=(-0.5, 0), position=(-0.60, -0.43, -0.2), scale=1.45)
        self.money_text = Text(parent=self.hud, text='$16000  [B] Магазин', origin=(-0.5, 0), position=(-0.60, 0.42, -0.2), scale=1.15, color=color.green)
        self.ammo_text = Text(parent=self.hud, text='AK-47 | 30 / 90', origin=(0.5, 0), position=(0.60, -0.43, -0.2), scale=1.45)
        self.status_text = Text(parent=self.hud, text='', origin=(0, 0), position=(0, 0.44, -0.2), scale=1.05, color=color.cyan)
        self.banner_text = Text(parent=self.hud, text='', origin=(0, 0), position=(0, 0.25, -0.2), scale=1.35, color=color.yellow)

        self.menu = CSGOMainMenu(self.settings, self.start_match)

    @property
    def buy_open(self):
        return self.buy_menu.enabled

    def show_banner(self, msg, col=color.yellow):
        self.banner_text.text = msg
        self.banner_text.color = col
        invoke(setattr, self.banner_text, 'text', '', delay=2.8)

    def show_hitmarker(self, is_hs):
        self.hitmarker.color = color.red if is_hs else color.white
        self.hitmarker.enabled = True
        invoke(setattr, self.hitmarker, 'enabled', False, delay=0.12)

    def trigger_flashbang(self):
        self.flash_overlay.enabled = True
        self.flash_overlay.color = rgb255(255, 255, 255, 245)
        self.flash_overlay.animate_color(rgb255(255, 255, 255, 0), duration=2.6)
        invoke(setattr, self.flash_overlay, 'enabled', False, delay=2.65)

    def _clear_entities(self):
        for b in self.bots:
            destroy(b)
        self.bots.clear()
        if self.remote_enemy:
            destroy(self.remote_enemy)
            self.remote_enemy = None

    def _spawn_bots(self, enemy_team):
        self._clear_entities()
        coords = [Vec3(-12, 0.5, 36), Vec3(-4, 0.5, 40), Vec3(6, 0.5, 38), Vec3(16, 0.5, 34)]
        names = ['BOT Albert', 'BOT Fergus', 'BOT Connor', 'BOT Vitaliy']
        for i, pos in enumerate(coords):
            self.bots.append(EnemyBot(names[i], enemy_team, pos))

    def check_bots_alive(self):
        if not self.net.active and all(not b.alive for b in self.bots):
            self.show_banner("ВСЕ БОТЫ УНИЧТОЖЕНЫ! Новый раунд через 3 сек...", color.green)
            invoke(self.respawn_round, delay=3.0)

    def respawn_round(self):
        if not self.in_match:
            return
        self.player.hp = 100
        self.player.alive = True
        self.player.camera_pivot.y = 1.65
        self.player.position = Vec3(0, 0.5, -38) if self.player.team == 'T' else Vec3(0, 0.5, 38)
        if not self.net.active:
            enemy_team = 'CT' if self.player.team == 'T' else 'T'
            self._spawn_bots(enemy_team)

    def start_match(self, net_mode, param, map_name, team):
        self.current_map = map_name
        self.settings.apply_graphics(in_match=True)
        camera.position = Vec3(0, 0, 0)
        camera.rotation = Vec3(0, 0, 0)

        self.map_builder.load_map(map_name, enable_shadows=self.settings.data['shadows'])
        self.player.set_active(True)
        self.player.team = team
        self.player.hp = 100
        self.player.alive = True
        self.player.position = Vec3(0, 0.5, -38) if team == 'T' else Vec3(0, 0.5, 38)
        self.player.rotation_y = 0 if team == 'T' else 180

        self._clear_entities()
        enemy_team = 'CT' if team == 'T' else 'T'

        if net_mode == 'RADIO':
            ok, msg = self.net.connect_radio(param, self.settings.data['com_baud'])
            self.show_banner(msg, color.green if ok else color.red)
            self.remote_enemy = AgentModel(team=enemy_team, with_hitboxes=True, is_remote=True, position=(0, 0.5, 38))
        elif net_mode == 'LAN_HOST':
            ok, msg = self.net.connect_lan_host()
            self.show_banner(msg, color.green if ok else color.red)
            self.remote_enemy = AgentModel(team=enemy_team, with_hitboxes=True, is_remote=True, position=(0, 0.5, 38))
        elif net_mode == 'LAN_CLIENT':
            ok, msg = self.net.connect_lan_client(param)
            self.show_banner(msg, color.green if ok else color.red)
            self.remote_enemy = AgentModel(team=enemy_team, with_hitboxes=True, is_remote=True, position=(0, 0.5, -38))
        else:
            self._spawn_bots(enemy_team)
            self.show_banner(f"Карта: {map_name} | Нажмите [B] для покупки оружия", color.cyan)

        self.hud.enabled = True
        self.in_match = True
        mouse.locked = True

    def return_to_menu(self):
        self.in_match = False
        self.buy_menu.toggle(force=False)
        self.hud.enabled = False
        self.player.weapons.set_scope(False)
        self.player.set_active(False)
        self.net.disconnect()
        self.map_builder.clear()
        self._clear_entities()

        self.settings.apply_graphics(in_match=False)
        camera.parent = None
        camera.position = Vec3(0, 0, 0)
        camera.rotation = Vec3(0, 0, 0)
        mouse.locked = False
        self.menu.set_visible(True)

    def update(self):
        if not self.in_match:
            return

        p = self.player
        p.update_movement(ui_open=self.buy_open)

        # Зажим ЛКМ для автоматического оружия (AK-47, M4A1-S)
        if held_keys['left mouse'] and WeaponSystem.CATALOG[p.weapons.current_key]['auto']:
            p.weapons.fire(self)

        for bot in self.bots:
            bot.update_ai(p, self)

        if self.net.active:
            now = time.time()
            if now - self.last_radio_tx >= 0.065:
                self.last_radio_tx = now
                self.net.send_player_state(p.position, p.rotation_y, p.is_crouching, p.alive, p.team)

            with self.net.lock:
                r_pos = Vec3(*self.net.remote_pos)
                r_yaw = self.net.remote_yaw
                r_crouch = self.net.remote_crouch
                r_alive = self.net.remote_alive
                evs = list(self.net.events)
                self.net.events.clear()

            if self.remote_enemy:
                self.remote_enemy.position = lerp(self.remote_enemy.position, r_pos, 0.28)
                self.remote_enemy.rotation_y = r_yaw
                self.remote_enemy.scale_y = 0.65 if r_crouch else 1.0
                self.remote_enemy.visible = r_alive

            for ev in evs:
                if ev[0] == 'HIT':
                    p.take_damage(ev[1], self)

            link_ok = (now - self.net.last_rx_time) < 1.5
            self.status_text.text = f"СВЯЗЬ ({self.net.mode}): {'АКТИВНА' if link_ok else 'ОЖИДАНИЕ ВТОРОГО ИГРОКА...'}"
            self.status_text.color = color.green if link_ok else color.orange
        else:
            alive_cnt = sum(1 for b in self.bots if b.alive)
            self.status_text.text = f"{self.current_map}  |  Ботов осталось: {alive_cnt}"

        # HUD обновления
        self.scope_h.enabled = p.is_scoped
        self.scope_v.enabled = p.is_scoped
        for line in self.crosshair:
            line.enabled = not p.is_scoped

        self.hp_text.text = f"HP: {p.hp}   AP: {p.armor}+"
        self.money_text.text = f"${p.money}  [B] Магазин"
        w = WeaponSystem.CATALOG[p.weapons.current_key]
        mag, res = p.weapons.ammo[p.weapons.current_key]
        self.ammo_text.text = "ПЕРЕЗАРЯДКА..." if p.weapons.is_reloading else f"{w['name']}  |  {mag} / {res}"

        gap = 0.011 + p.velocity.xz.length() * 0.0025 + p.weapons.spray_index * 0.0014
        self.crosshair[0].x = -gap
        self.crosshair[1].x = gap
        self.crosshair[2].y = gap
        self.crosshair[3].y = -gap


session = GameSession()


def input(key):
    if not session.in_match:
        session.menu.handle_rebind_input(key)
        return

    p = session.player
    binds = session.settings.data['keybinds']

    if key == binds['jump_wheel']:
        p.trigger_bhop_jump()
    elif key == '1':
        p.weapons.equip(p.weapons.inventory['primary'])
    elif key == '2':
        p.weapons.equip(p.weapons.inventory['secondary'])
    elif key == '3':
        p.weapons.equip(p.weapons.inventory['melee'])
    elif key == 'q' and p.weapons.inventory['grenades'].get('flash', 0) > 0:
        p.weapons.equip('flash')
    elif key == 'x' and p.weapons.inventory['grenades'].get('molotov', 0) > 0:
        p.weapons.equip('molotov')
    elif key == 'c' and p.weapons.inventory['grenades'].get('smoke', 0) > 0:
        p.weapons.equip('smoke')
    elif key == 't' and p.weapons.inventory['grenades'].get('he', 0) > 0:
        p.weapons.equip('he')
    elif key == binds['reload']:
        p.weapons.reload()
    elif key == binds['inspect']:
        p.weapons.inspect()
    elif key == binds['buy']:
        session.buy_menu.toggle()
    elif key == 'left mouse down' and not WeaponSystem.CATALOG[p.weapons.current_key]['auto']:
        p.weapons.fire(session, right_click=False)
    elif key == 'right mouse down':
        if p.weapons.current_key == 'awp':
            p.weapons.set_scope(not p.is_scoped)
        elif p.weapons.current_key in ('knife', 'flash', 'molotov', 'smoke', 'he'):
            p.weapons.fire(session, right_click=True)
    elif key == 'escape':
        if session.buy_open:
            session.buy_menu.toggle(force=False)
        else:
            session.return_to_menu()


def update():
    session.update()


app.run()