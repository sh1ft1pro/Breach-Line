from ursina import Entity, Button, Text, InputField, Audio, camera, color, mouse, held_keys, application, invoke, destroy
from maps import MapBuilder, rgb255
from player import AgentModel
from weapons import WeaponSystem


class BuyMenuUI(Entity):
    def __init__(self, player):
        super().__init__(parent=camera.ui, enabled=False)
        self.player = player

        Entity(parent=self, model='quad', scale=(1.12, 0.76), color=rgb255(14, 18, 24, 240))
        Text(parent=self, text='МАГАЗИН ОРУЖИЯ CS2  [B / Esc - Закрыть]', origin=(0, 0), position=(0, 0.33, -0.2), scale=1.25, color=color.orange)
        self.bal_text = Text(parent=self, text='Баланс: $16000', origin=(0, 0), position=(0, 0.26, -0.2), scale=1.15, color=color.green)

        cols = [
            (-0.35, [('Glock-18 ($200)', 'glock'), ('USP-S ($200)', 'usp'), ('Desert Eagle ($700)', 'deagle')]),
            (0.0, [('AK-47 ($2700)', 'ak47'), ('M4A1-S ($2900)', 'm4a1s'), ('AWP ($4750)', 'awp')]),
            (0.35, [('Кевлар + Шлем ($1000)', 'armor'), ('Flashbang [Q] ($200)', 'flash'), ('Molotov [X] ($400)', 'molotov'), ('Smoke [C] ($300)', 'smoke'), ('HE Grenade [T] ($300)', 'he')])
        ]
        for cx, entries in cols:
            for idx, (lbl, code) in enumerate(entries):
                b = Button(parent=self, text=lbl, position=(cx, 0.14 - idx * 0.085, -0.2), scale=(0.32, 0.062), color=rgb255(36, 44, 56))
                b.text_entity.z = -0.05
                b.text_entity.scale = 0.70
                b.on_click = lambda c=code, btn=b: self.buy(c, btn)

    def toggle(self, force=None):
        st = (not self.enabled) if force is None else force
        self.enabled = st
        mouse.locked = not st
        if st:
            self.bal_text.text = f"Баланс: ${self.player.money}"

    def buy(self, code, btn):
        ok = False
        if code == 'armor' and self.player.money >= 1000:
            self.player.money -= 1000
            self.player.armor = 100
            ok = True
        elif code in WeaponSystem.CATALOG:
            w = WeaponSystem.CATALOG[code]
            if self.player.money >= w['price']:
                self.player.money -= w['price']
                if w['slot'] == 'grenade':
                    self.player.weapons.inventory['grenades'][code] = self.player.weapons.inventory['grenades'].get(code, 0) + 1
                    self.player.weapons.equip(code)
                else:
                    self.player.weapons.inventory[w['slot']] = code
                    self.player.weapons.ammo[code] = [w['mag'], w['reserve']]
                    self.player.weapons.equip(code)
                ok = True
        btn.color = rgb255(40, 145, 65) if ok else rgb255(180, 35, 35)
        Audio('assets_sfx/mag_in.wav' if ok else 'assets_sfx/mag_out.wav', autoplay=True)
        invoke(setattr, btn, 'color', rgb255(36, 44, 56), delay=0.22)
        self.bal_text.text = f"Баланс: ${self.player.money}"


class CSGOMainMenu(Entity):
    def __init__(self, settings_mgr, on_start_match):
        super().__init__(parent=camera.ui)
        self.settings = settings_mgr
        self.on_start_match = on_start_match

        self.selected_map = MapBuilder.SUPPORTED_MAPS[0]
        self.selected_net_mode = 'OFFLINE'
        self.selected_team = 'CT'
        self.rebinding_action = None

        # 3D-подиум строго в поле зрения камеры (камера в 0,0,0 смотрит в +Z)
        self.showcase_root = Entity()
        Entity(parent=self.showcase_root, model='cylinder', position=(1.25, -1.05, 4.2), scale=(1.6, 0.12, 1.6), color=rgb255(36, 42, 52))
        self.agent_preview = AgentModel(team='CT', with_hitboxes=False, parent=self.showcase_root, position=(1.25, -0.99, 4.2), rotation_y=155)

        # Боковая панель строго внутри безопасных координат (-0.65 .. +0.05)
        Entity(parent=self, model='quad', position=(-0.28, 0, 0.1), scale=(0.72, 1.05), color=rgb255(14, 18, 24, 232))

        Text(parent=self, text='COUNTER-STRIKE 2', origin=(-0.5, 0), position=(-0.60, 0.43, -0.2), scale=1.55, color=color.orange)
        Text(parent=self, text='RADIO & LAN EDITION', origin=(-0.5, 0), position=(-0.60, 0.38, -0.2), scale=0.80, color=color.light_gray)

        self.tabs = {}
        for t_id, t_label, tx in [('PLAY', 'ИГРАТЬ', -0.51), ('INVENTORY', 'ИНВЕНТАРЬ', -0.33), ('SETTINGS', 'НАСТРОЙКИ', -0.15)]:
            btn = Button(parent=self, text=t_label, position=(tx, 0.30, -0.2), scale=(0.17, 0.048), color=rgb255(34, 42, 54), highlight_color=rgb255(225, 105, 20))
            btn.text_entity.z = -0.05
            btn.text_entity.scale = 0.72
            btn.on_click = lambda tid=t_id: self.switch_tab(tid)
            self.tabs[t_id] = btn

        exit_btn = Button(parent=self, text='ВЫХОД', position=(0.0, 0.30, -0.2), scale=(0.11, 0.048), color=rgb255(145, 38, 38))
        exit_btn.text_entity.z = -0.05
        exit_btn.text_entity.scale = 0.68
        exit_btn.on_click = application.quit

        self.panel_play = Entity(parent=self)
        self.panel_inventory = Entity(parent=self, enabled=False)
        self.panel_settings = Entity(parent=self, enabled=False)

        self._build_play_tab()
        self._build_inventory_tab()
        self._build_settings_tab()

        self.team_btn = Button(parent=self, text='Сторона: Спецназ (CT)', position=(0.35, -0.39, -0.2), scale=(0.34, 0.05), color=rgb255(38, 65, 110))
        self.team_btn.text_entity.z = -0.05
        self.team_btn.text_entity.scale = 0.76
        self.team_btn.on_click = self.toggle_preview_team

        Text(parent=self, text='Зажмите ЛКМ справа чтобы вращать бойца', origin=(0, 0), position=(0.35, -0.44, -0.2), scale=0.68, color=color.light_gray)
        self.switch_tab('PLAY')

    def _build_play_tab(self):
        p = self.panel_play
        Text(parent=p, text='1. РЕЖИМ ПОДКЛЮЧЕНИЯ:', origin=(-0.5, 0), position=(-0.60, 0.22, -0.2), scale=0.85, color=color.cyan)

        net_modes = [
            ('OFFLINE', 'Оффлайн с ботами', -0.44, 0.16),
            ('RADIO', 'Радиомост HC-12 (COM)', -0.11, 0.16),
            ('LAN_HOST', 'LAN Сервер (Хост)', -0.44, 0.095),
            ('LAN_CLIENT', 'LAN Клиент (по IP)', -0.11, 0.095),
        ]
        self.net_btns = {}
        for m_key, m_txt, bx, by in net_modes:
            b = Button(parent=p, text=m_txt, position=(bx, by, -0.2), scale=(0.31, 0.048), color=rgb255(36, 44, 56))
            b.text_entity.z = -0.05
            b.text_entity.scale = 0.66
            b.on_click = lambda k=m_key: self.select_net_mode(k)
            self.net_btns[m_key] = b

        self.param_label = Text(parent=p, text='COM-порт Arduino:', origin=(-0.5, 0), position=(-0.60, 0.03, -0.2), scale=0.78, color=color.white)
        self.param_input = InputField(parent=p, default_value=self.settings.data['com_port'], position=(-0.22, 0.03, -0.2), scale=(0.32, 0.045))

        Text(parent=p, text='2. ВЫБОР КАРТЫ:', origin=(-0.5, 0), position=(-0.60, -0.04, -0.2), scale=0.85, color=color.cyan)
        self.map_btns = {}
        for idx, m_name in enumerate(MapBuilder.SUPPORTED_MAPS):
            col = idx % 2
            row = idx // 2
            bx = -0.44 + col * 0.33
            by = -0.10 - row * 0.056
            mb = Button(parent=p, text=m_name, position=(bx, by, -0.2), scale=(0.31, 0.046), color=rgb255(36, 44, 56))
            mb.text_entity.z = -0.05
            mb.text_entity.scale = 0.62
            mb.on_click = lambda mn=m_name: self.select_map(mn)
            self.map_btns[m_name] = mb

        start_btn = Button(parent=p, text='НАЧАТЬ МАТЧ', position=(-0.28, -0.40, -0.2), scale=(0.64, 0.072), color=rgb255(42, 148, 65), highlight_color=rgb255(58, 180, 82))
        start_btn.text_entity.z = -0.05
        start_btn.text_entity.scale = 1.05
        start_btn.on_click = self.launch_game

        self.select_net_mode('OFFLINE')
        self.select_map(self.selected_map)

    def _build_inventory_tab(self):
        p = self.panel_inventory
        Text(parent=p, text='АРСЕНАЛ (ОТКРЫТЬ МАГАЗИН В БОЮ: КЛАВИША [B])', origin=(-0.5, 0), position=(-0.60, 0.21, -0.2), scale=0.78, color=color.orange)
        items = [
            "1 - Основное: AK-47, M4A1-S, AWP (прицел на ПКМ)",
            "2 - Пистолеты: Desert Eagle, USP-S, Glock-18",
            "3 - Нож: Karambit | Fade (осмотр на клавишу F)",
            "Q / X / C / T - Гранаты: Flash, Molotov, Smoke, HE",
            "R - Поэтапная перезарядка со снятием магазина"
        ]
        for idx, line in enumerate(items):
            Text(parent=p, text=f"• {line}", origin=(-0.5, 0), position=(-0.60, 0.13 - idx * 0.065, -0.2), scale=0.68, color=color.white)

    def _build_settings_tab(self):
        p = self.panel_settings
        Text(parent=p, text='ГРАФИКА И УПРАВЛЕНИЕ', origin=(-0.5, 0), position=(-0.60, 0.22, -0.2), scale=0.85, color=color.cyan)

        self.res_btn = Button(parent=p, text=f"Экран: {self.settings.data['resolution'][0]}x{self.settings.data['resolution'][1]}", position=(-0.44, 0.15, -0.2), scale=(0.31, 0.048), color=rgb255(36, 44, 56))
        self.res_btn.text_entity.z = -0.05
        self.res_btn.text_entity.scale = 0.65
        self.res_btn.on_click = self.cycle_resolution

        self.aspect_btn = Button(parent=p, text=f"Формат: {self.settings.data['aspect_mode']}", position=(-0.11, 0.15, -0.2), scale=(0.31, 0.048), color=rgb255(36, 44, 56))
        self.aspect_btn.text_entity.z = -0.05
        self.aspect_btn.text_entity.scale = 0.65
        self.aspect_btn.on_click = self.toggle_aspect

        self.fs_btn = Button(parent=p, text=f"Полный экран: {'ДА' if self.settings.data['fullscreen'] else 'НЕТ'}", position=(-0.44, 0.085, -0.2), scale=(0.31, 0.048), color=rgb255(36, 44, 56))
        self.fs_btn.text_entity.z = -0.05
        self.fs_btn.text_entity.scale = 0.65
        self.fs_btn.on_click = self.toggle_fullscreen

        self.sens_btn = Button(parent=p, text=f"Сенса мыши: {self.settings.data['sensitivity']}", position=(-0.11, 0.085, -0.2), scale=(0.31, 0.048), color=rgb255(36, 44, 56))
        self.sens_btn.text_entity.z = -0.05
        self.sens_btn.text_entity.scale = 0.65
        self.sens_btn.on_click = self.cycle_sensitivity

        self.bind_btns = {}
        bind_list = [('jump', 'Прыжок'), ('jump_wheel', 'Колесо'), ('crouch', 'Присед'), ('reload', 'Перезарядка'), ('inspect', 'Осмотр'), ('buy', 'Магазин')]
        for idx, (act_key, act_name) in enumerate(bind_list):
            col = idx % 2
            row = idx // 2
            bx = -0.44 + col * 0.33
            by = -0.01 - row * 0.056
            val = self.settings.data['keybinds'][act_key]
            bb = Button(parent=p, text=f"{act_name}: [{val}]", position=(bx, by, -0.2), scale=(0.31, 0.046), color=rgb255(36, 44, 56))
            bb.text_entity.z = -0.05
            bb.text_entity.scale = 0.62
            bb.on_click = lambda k=act_key, n=act_name: self.start_rebind(k, n)
            self.bind_btns[act_key] = (bb, act_name)

        apply_btn = Button(parent=p, text='СОХРАНИТЬ НАСТРОЙКИ', position=(-0.28, -0.28, -0.2), scale=(0.64, 0.06), color=rgb255(42, 130, 185))
        apply_btn.text_entity.z = -0.05
        apply_btn.text_entity.scale = 0.85
        apply_btn.on_click = self.apply_and_save

    def switch_tab(self, tab_id):
        self.panel_play.enabled = (tab_id == 'PLAY')
        self.panel_inventory.enabled = (tab_id == 'INVENTORY')
        self.panel_settings.enabled = (tab_id == 'SETTINGS')
        for tid, b in self.tabs.items():
            b.color = rgb255(225, 105, 20) if tid == tab_id else rgb255(34, 42, 54)

    def select_net_mode(self, m_key):
        self.selected_net_mode = m_key
        for k, b in self.net_btns.items():
            b.color = rgb255(225, 105, 20) if k == m_key else rgb255(36, 44, 56)
        if m_key == 'RADIO':
            self.param_label.enabled = True
            self.param_input.enabled = True
            self.param_label.text = 'COM-порт Arduino:'
            self.param_input.text = self.settings.data['com_port']
        elif m_key == 'LAN_CLIENT':
            self.param_label.enabled = True
            self.param_input.enabled = True
            self.param_label.text = 'IP адрес хоста:'
            self.param_input.text = '127.0.0.1'
        else:
            self.param_label.enabled = False
            self.param_input.enabled = False

    def select_map(self, map_name):
        self.selected_map = map_name
        for mn, b in self.map_btns.items():
            b.color = rgb255(45, 135, 195) if mn == map_name else rgb255(36, 44, 56)

    def toggle_preview_team(self):
        self.selected_team = 'T' if self.selected_team == 'CT' else 'CT'
        rot = self.agent_preview.rotation_y
        destroy(self.agent_preview)
        self.agent_preview = AgentModel(team=self.selected_team, with_hitboxes=False, parent=self.showcase_root, position=(1.25, -0.99, 4.2), rotation_y=rot)
        self.team_btn.text = 'Сторона: Спецназ (CT)' if self.selected_team == 'CT' else 'Сторона: Террористы (T)'
        self.team_btn.color = rgb255(38, 65, 110) if self.selected_team == 'CT' else rgb255(145, 92, 34)

    def cycle_resolution(self):
        presets = [[1280, 960], [1024, 768], [1920, 1080], [1600, 900]]
        curr = self.settings.data['resolution']
        nxt = presets[(presets.index(curr) + 1) % len(presets)] if curr in presets else presets[0]
        self.settings.data['resolution'] = nxt
        self.res_btn.text = f"Экран: {nxt[0]}x{nxt[1]}"

    def toggle_aspect(self):
        curr = self.settings.data['aspect_mode']
        nxt = '16:9' if curr == '4:3_stretch' else '4:3_stretch'
        self.settings.data['aspect_mode'] = nxt
        self.aspect_btn.text = f"Формат: {nxt}"

    def toggle_fullscreen(self):
        self.settings.data['fullscreen'] = not self.settings.data['fullscreen']
        self.fs_btn.text = f"Полный экран: {'ДА' if self.settings.data['fullscreen'] else 'НЕТ'}"

    def cycle_sensitivity(self):
        vals = [25.0, 35.0, 42.0, 55.0, 70.0]
        curr = self.settings.data['sensitivity']
        nxt = vals[(vals.index(curr) + 1) % len(vals)] if curr in vals else 42.0
        self.settings.data['sensitivity'] = nxt
        self.sens_btn.text = f"Сенса мыши: {nxt}"

    def start_rebind(self, act_key, act_name):
        self.rebinding_action = (act_key, act_name)
        btn, _ = self.bind_btns[act_key]
        btn.text = f"{act_name}: [...]"
        btn.color = rgb255(225, 105, 20)

    def handle_rebind_input(self, key):
        if not self.rebinding_action:
            return False
        act_key, act_name = self.rebinding_action
        self.settings.data['keybinds'][act_key] = key
        btn, _ = self.bind_btns[act_key]
        btn.text = f"{act_name}: [{key}]"
        btn.color = rgb255(36, 44, 56)
        self.rebinding_action = None
        return True

    def apply_and_save(self):
        self.settings.save()
        self.settings.apply_graphics(in_match=False)

    def update(self):
        if not self.enabled:
            return
        self.agent_preview.animate_idle()
        if held_keys['left mouse'] and mouse.x > 0.08:
            self.agent_preview.rotation_y -= mouse.velocity[0] * 180

    def set_visible(self, visible):
        self.enabled = visible
        self.showcase_root.enabled = visible

    def launch_game(self):
        param = self.param_input.text.strip()
        if self.selected_net_mode == 'RADIO' and param:
            self.settings.data['com_port'] = param
            self.settings.save()
        self.set_visible(False)
        self.on_start_match(self.selected_net_mode, param, self.selected_map, self.selected_team)