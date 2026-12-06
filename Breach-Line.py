import math
import random
import time
import wave
import struct
import os
import socket
import threading
from ursina import *

try:
    import serial
    HAS_SERIAL = True
except ImportError:
    HAS_SERIAL = False


def rgb255(r, g, b, a=255):
    return color.rgba(r / 255.0, g / 255.0, b / 255.0, a / 255.0)


# =====================================================================
# 1. ПРОЦЕДУРНЫЕ ЗВУКИ (ВЫСТРЕЛЫ, ПЕРЕЗАРЯДКА, ХЭДШОТ, МОЛИК, ДЫМ)
# =====================================================================
def generate_sfx():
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

    write_wav('rifle.wav', [
        (random.uniform(-1, 1) * 0.72 + math.sin(2 * math.pi * 115 * math.exp(-i / sr * 14) * (i / sr)) * 0.55) * math.exp(-i / sr * 25)
        for i in range(int(sr * 0.16))
    ])
    write_wav('heavy.wav', [
        (random.uniform(-1, 1) * 0.78 + math.sin(2 * math.pi * 72 * math.exp(-i / sr * 9) * (i / sr)) * 0.75) * math.exp(-i / sr * 14)
        for i in range(int(sr * 0.28))
    ])
    write_wav('headshot.wav', [
        (math.sin(2 * math.pi * 1480 * (i / sr)) * 0.55 + math.sin(2 * math.pi * 2220 * (i / sr)) * 0.45) * math.exp(-i / sr * 15)
        for i in range(int(sr * 0.24))
    ])
    write_wav('boom.wav', [
        (random.uniform(-1, 1) * 0.9 + math.sin(2 * math.pi * 55 * (i / sr)) * 0.8) * math.exp(-i / sr * 6)
        for i in range(int(sr * 0.55))
    ])
    write_wav('mag_out.wav', [
        (random.uniform(-0.7, 0.7) + math.sin(2 * math.pi * 420 * (i / sr)) * 0.4) * math.exp(-i / sr * 40)
        for i in range(int(sr * 0.10))
    ])
    write_wav('mag_in.wav', [
        (random.uniform(-0.85, 0.85) + math.sin(2 * math.pi * 680 * (i / sr)) * 0.5) * math.exp(-i / sr * 35)
        for i in range(int(sr * 0.12))
    ])
    write_wav('bolt.wav', [
        (random.uniform(-0.8, 0.8) + math.sin(2 * math.pi * 950 * (i / sr)) * 0.6) * math.exp(-i / sr * 30)
        for i in range(int(sr * 0.14))
    ])

generate_sfx()

app = Ursina()
window.title = 'Counter-Strike 2: Python Edition'
window.borderless = False
window.exit_button.visible = False
window.fps_counter.enabled = True
window.color = rgb255(26, 32, 42)


# =====================================================================
# 2. УНИВЕРСАЛЬНЫЙ СЕТЕВОЙ МОСТ (ПРЯМОЙ РАДИОМОДУЛЬ / ARDUINO / LAN)
# =====================================================================
class RadioSerialNetwork:
    """
    Работает как с прямым радиомодулем (HC-12 / E32 LoRa / USB-TTL),
    так и с радиомодулем через Arduino (nRF24L01 / LoRa) по COM-порту.
    Размер пакета строго 16 байт для совместимости с радиомодулями.
    """
    def __init__(self):
        self.mode = 'OFFLINE'
        self.active = False
        self.ser = None
        self.sock = None
        self.peer_addr = None

        self.remote_pos = Vec3(0, 0, 42)
        self.remote_yaw = 180.0
        self.remote_crouch = False
        self.remote_alive = True
        self.events = []
        self.lock = threading.Lock()

    def connect_serial(self, port, baudrate=115200):
        if not HAS_SERIAL:
            return False, "Библиотека pyserial не установлена"
        try:
            self.ser = serial.Serial(port, int(baudrate), timeout=0.01)
            time.sleep(1.5)  # Пауза на случай автосброса Arduino
            self.ser.reset_input_buffer()
            self.mode = 'SERIAL'
            self.active = True
            threading.Thread(target=self._serial_worker, daemon=True).start()
            return True, f"Подключено к {port} ({baudrate} бод)"
        except Exception as e:
            return False, str(e)

    def connect_lan_host(self, port=27015):
        self.mode = 'LAN_HOST'
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(('0.0.0.0', port))
        self.sock.settimeout(0.05)
        self.active = True
        threading.Thread(target=self._udp_worker, daemon=True).start()

    def connect_lan_client(self, ip, port=27015):
        self.mode = 'LAN_CLIENT'
        self.peer_addr = (ip, port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.settimeout(0.05)
        self.active = True
        threading.Thread(target=self._udp_worker, daemon=True).start()

    def send_state(self, pos, yaw, crouch, alive):
        if not self.active:
            return
        flags = (1 if crouch else 0) | ((1 if alive else 0) << 1)
        pkt = struct.pack('<2sBfffhB', b'\xAA\x55', 1, pos.x, pos.y, pos.z, int(yaw) % 360, flags)
        self._transmit(pkt)

    def send_hit(self, dmg, is_hs):
        if not self.active:
            return
        pkt = struct.pack('<2sBB12x', b'\xAA\x55', 2, int(min(255, dmg)), 1 if is_hs else 0)
        self._transmit(pkt)

    def _transmit(self, pkt):
        try:
            if self.mode == 'SERIAL' and self.ser and self.ser.is_open:
                self.ser.write(pkt)
            elif self.mode in ('LAN_HOST', 'LAN_CLIENT') and self.peer_addr:
                self.sock.sendto(pkt, self.peer_addr)
        except Exception:
            pass

    def _serial_worker(self):
        buf = bytearray()
        while self.active:
            try:
                data = self.ser.read(64)
                if data:
                    buf.extend(data)
                    while len(buf) >= 16:
                        idx = buf.find(b'\xAA\x55')
                        if idx == -1:
                            buf.clear()
                            break
                        if idx > 0:
                            del buf[:idx]
                        if len(buf) < 16:
                            break
                        pkt = bytes(buf[:16])
                        del buf[:16]
                        self._decode(pkt)
            except Exception:
                time.sleep(0.01)

    def _udp_worker(self):
        while self.active:
            try:
                data, addr = self.sock.recvfrom(64)
                if self.peer_addr is None:
                    self.peer_addr = addr
                if len(data) >= 16 and data[:2] == b'\xAA\x55':
                    self._decode(data[:16])
            except Exception:
                pass

    def _decode(self, pkt):
        _, ptype = struct.unpack('<2sB', pkt[:3])
        if ptype == 1:
            _, _, x, y, z, yaw, flags = struct.unpack('<2sBfffhB', pkt)
            with self.lock:
                self.remote_pos = Vec3(x, y, z)
                self.remote_yaw = float(yaw)
                self.remote_crouch = bool(flags & 1)
                self.remote_alive = bool((flags >> 1) & 1)
        elif ptype == 2:
            _, _, dmg, is_hs = struct.unpack('<2sBB12x', pkt)
            with self.lock:
                self.events.append(('HIT', dmg, bool(is_hs)))


# =====================================================================
# 3. КАРТА AIM_MAP ИЗ МАСТЕРСКОЙ (КУБИКИ ВПЕРЕДИ + ЦЕНТРАЛЬНЫЙ ПОМОСТ)
# =====================================================================
class WorkshopAimMap:
    def __init__(self):
        sun = DirectionalLight()
        sun.look_at(Vec3(1, -2.4, 1))
        sun.color = rgb255(255, 248, 235)
        AmbientLight(color=rgb255(125, 132, 145, 220))

        # Небо-купол
        Entity(model='sphere', scale=-350, color=rgb255(52, 68, 92), unlit=True)

        # Пол арены (60x100) с разметкой
        Entity(model='plane', scale=(60, 1, 100), texture='white_cube', texture_scale=(30, 50), color=rgb255(58, 62, 70), collider='box')

        c_gray = rgb255(95, 102, 112)
        c_dark = rgb255(44, 48, 56)
        c_orange = rgb255(235, 110, 20)
        c_wood = rgb255(145, 95, 50)

        # Стены по периметру
        for pos, sc in [((0, 5, 50), (60, 10, 1.5)), ((0, 5, -50), (60, 10, 1.5)), ((30, 5, 0), (1.5, 10, 100)), ((-30, 5, 0), (1.5, 10, 100))]:
            Entity(model='cube', position=pos, scale=sc, texture='brick', color=c_gray, collider='box')
            Entity(model='cube', position=(pos[0], 1.65, pos[2]), scale=(sc[0] + 0.15, 0.25, sc[2] + 0.15), color=c_orange)

        # --- ПЕРЕДНЯЯ ЛИНИЯ КУБИКОВ (КАК В AIM_MAP ИЗ МАСТЕРСКОЙ) ---
        # Сторона T (Z = -28) и сторона CT (Z = +28)
        for z_line in (-28, 28):
            # Ряд из 5 тактических кубиков разной высоты для пиков и приседаний
            cubes_row = [
                (-16, 0.75, z_line, (3.2, 1.5, 2.5), c_orange),  # Низкий куб (хедглитч / присед)
                (-8, 1.25, z_line, (3.2, 2.5, 2.5), c_gray),     # Высокий куб в полный рост
                (0, 0.65, z_line, (4.0, 1.3, 2.5), c_orange),    # Центральный куб под присед
                (8, 1.25, z_line, (3.2, 2.5, 2.5), c_gray),      # Высокий куб
                (16, 0.75, z_line, (3.2, 1.5, 2.5), c_orange),   # Низкий куб
            ]
            for x, y, z, sc, col in cubes_row:
                Entity(model='cube', position=(x, y, z), scale=sc, texture='white_cube', color=col, collider='box')

        # --- ВТОРАЯ ЛИНИЯ КУБИКОВ ДЛЯ ЗАПРЫГА (Z = -14 и Z = +14) ---
        for z_mid in (-14, 14):
            Entity(model='cube', position=(-11, 0.55, z_mid), scale=(2.8, 1.1, 2.8), texture='white_cube', color=c_orange, collider='box')
            Entity(model='cube', position=(-11, 1.35, z_mid + (2.8 if z_mid < 0 else -2.8)), scale=(2.8, 2.7, 2.8), texture='white_cube', color=c_dark, collider='box')

            Entity(model='cube', position=(11, 0.55, z_mid), scale=(2.8, 1.1, 2.8), texture='white_cube', color=c_orange, collider='box')
            Entity(model='cube', position=(11, 1.35, z_mid + (2.8 if z_mid < 0 else -2.8)), scale=(2.8, 2.7, 2.8), texture='white_cube', color=c_dark, collider='box')

        # --- ЦЕНТРАЛЬНЫЙ ПОМОСТ (ВОЗВЫШЕННОСТЬ С РАМПАМИ ПО ЦЕНТРУ КАРТЫ) ---
        # Главная платформа помоста в центре (Z = 0)
        Entity(model='cube', position=(0, 1.1, 0), scale=(16, 2.2, 10), texture='white_cube', color=c_wood, collider='box')
        # Ограждения-кубики на самом помосте
        Entity(model='cube', position=(-5.5, 2.85, 0), scale=(2.2, 1.3, 2.2), color=c_orange, collider='box')
        Entity(model='cube', position=(5.5, 2.85, 0), scale=(2.2, 1.3, 2.2), color=c_orange, collider='box')
        Entity(model='cube', position=(0, 3.2, 0), scale=(2.4, 2.0, 2.4), color=c_dark, collider='box')

        # Четыре широкие рампы для захода на помост со стороны T и CT
        Entity(model='cube', position=(-4.5, 0.55, -7.8), scale=(5.5, 1.1, 6.2), rotation_x=21, color=c_gray, collider='box')
        Entity(model='cube', position=(4.5, 0.55, -7.8), scale=(5.5, 1.1, 6.2), rotation_x=21, color=c_gray, collider='box')
        Entity(model='cube', position=(-4.5, 0.55, 7.8), scale=(5.5, 1.1, 6.2), rotation_x=-21, color=c_gray, collider='box')
        Entity(model='cube', position=(4.5, 0.55, 7.8), scale=(5.5, 1.1, 6.2), rotation_x=-21, color=c_gray, collider='box')

        # Боковые мостики/помосты у стен
        for sx in (-25, 25):
            Entity(model='cube', position=(sx, 1.2, 0), scale=(6, 2.4, 22), color=c_dark, collider='box')
            Entity(model='cube', position=(sx, 0.6, -13.5), scale=(6, 1.2, 6.5), rotation_x=21, color=c_orange, collider='box')
            Entity(model='cube', position=(sx, 0.6, 13.5), scale=(6, 1.2, 6.5), rotation_x=-21, color=c_orange, collider='box')


# =====================================================================
# 4. АРСЕНАЛ И ДЕТАЛИЗИРОВАННЫЙ VIEWMODEL С ПОДВИЖНЫМ МАГАЗИНОМ И РУКОЙ
# =====================================================================
class WeaponCatalog:
    ITEMS = {
        'glock': {
            'name': 'Glock-18', 'slot': 'secondary', 'price': 200,
            'damage': 28, 'armor_pen': 0.47, 'hs_mult': 4.0,
            'fire_rate': 0.14, 'mag': 20, 'reserve': 120,
            'auto': False, 'speed_mult': 0.96, 'sound': 'assets_sfx/rifle.wav',
            'recoil': [(0, 1.0), (0.15, 1.2), (-0.15, 1.3)]
        },
        'usp': {
            'name': 'USP-S', 'slot': 'secondary', 'price': 200,
            'damage': 35, 'armor_pen': 0.505, 'hs_mult': 4.0,
            'fire_rate': 0.16, 'mag': 12, 'reserve': 24,
            'auto': False, 'speed_mult': 0.96, 'sound': 'assets_sfx/bolt.wav',
            'recoil': [(0, 0.9), (0.1, 1.1), (-0.1, 1.2)]
        },
        'deagle': {
            'name': 'Desert Eagle', 'slot': 'secondary', 'price': 700,
            'damage': 55, 'armor_pen': 0.932, 'hs_mult': 4.0,
            'fire_rate': 0.25, 'mag': 7, 'reserve': 35,
            'auto': False, 'speed_mult': 0.92, 'sound': 'assets_sfx/heavy.wav',
            'recoil': [(0, 2.8), (0.4, 3.2), (-0.45, 3.5)]
        },
        'ak47': {
            'name': 'AK-47', 'slot': 'primary', 'price': 2700,
            'damage': 36, 'armor_pen': 0.775, 'hs_mult': 4.0,
            'fire_rate': 0.10, 'mag': 30, 'reserve': 90,
            'auto': True, 'speed_mult': 0.86, 'sound': 'assets_sfx/rifle.wav',
            'recoil': [
                (0, 0.55), (0.08, 1.0), (-0.08, 1.45), (0.2, 1.8), (0.5, 2.0),
                (1.1, 1.9), (1.6, 1.65), (1.2, 1.25), (-0.85, 1.05), (-1.75, 0.9),
                (-1.95, 0.8), (-1.2, 0.7), (0.95, 0.65), (1.8, 0.6), (1.4, 0.5)
            ]
        },
        'm4a1s': {
            'name': 'M4A1-S', 'slot': 'primary', 'price': 2900,
            'damage': 33, 'armor_pen': 0.70, 'hs_mult': 4.0,
            'fire_rate': 0.10, 'mag': 20, 'reserve': 80,
            'auto': True, 'speed_mult': 0.90, 'sound': 'assets_sfx/rifle.wav',
            'recoil': [
                (0, 0.4), (0.05, 0.7), (-0.05, 0.95), (0.15, 1.15), (0.45, 1.25),
                (0.85, 1.15), (0.95, 0.95), (-0.6, 0.85), (-1.0, 0.75), (-0.8, 0.65)
            ]
        },
        'awp': {
            'name': 'AWP', 'slot': 'primary', 'price': 4750,
            'damage': 115, 'armor_pen': 0.975, 'hs_mult': 4.0,
            'fire_rate': 1.25, 'mag': 5, 'reserve': 30,
            'auto': False, 'speed_mult': 0.80, 'sound': 'assets_sfx/heavy.wav',
            'recoil': [(0, 4.2)]
        },
        'knife': {
            'name': 'Karambit', 'slot': 'melee', 'price': 0,
            'damage': 40, 'armor_pen': 0.85, 'hs_mult': 1.0,
            'fire_rate': 0.40, 'mag': 1, 'reserve': 0,
            'auto': False, 'speed_mult': 1.0, 'sound': 'assets_sfx/bolt.wav',
            'recoil': [(0, 0)]
        },
        'flash': {'name': 'Flashbang (Q)', 'slot': 'grenade', 'price': 200, 'damage': 0, 'armor_pen': 0, 'hs_mult': 1, 'fire_rate': 0.7, 'mag': 1, 'reserve': 0, 'auto': False, 'speed_mult': 0.98, 'sound': 'assets_sfx/mag_out.wav', 'recoil': [(0, 0)]},
        'molotov': {'name': 'Molotov (X)', 'slot': 'grenade', 'price': 400, 'damage': 40, 'armor_pen': 0.9, 'hs_mult': 1, 'fire_rate': 0.7, 'mag': 1, 'reserve': 0, 'auto': False, 'speed_mult': 0.98, 'sound': 'assets_sfx/mag_out.wav', 'recoil': [(0, 0)]},
        'smoke': {'name': 'Smoke (C)', 'slot': 'grenade', 'price': 300, 'damage': 0, 'armor_pen': 0, 'hs_mult': 1, 'fire_rate': 0.7, 'mag': 1, 'reserve': 0, 'auto': False, 'speed_mult': 0.98, 'sound': 'assets_sfx/mag_out.wav', 'recoil': [(0, 0)]},
        'he': {'name': 'HE Grenade (T)', 'slot': 'grenade', 'price': 300, 'damage': 95, 'armor_pen': 0.6, 'hs_mult': 1, 'fire_rate': 0.7, 'mag': 1, 'reserve': 0, 'auto': False, 'speed_mult': 0.98, 'sound': 'assets_sfx/mag_out.wav', 'recoil': [(0, 0)]},
    }

    @staticmethod
    def build_viewmodel(parent_cam, key):
        """
        Собирает модель оружия с отдельными узлами:
        - mag_node (магазин, который вытаскивается и вставляется рукой при перезарядке)
        - left_hand (левая рука в перчатке, которая берет магазин и дергает затвор)
        - bolt_node (затвор, который откатывается при выстреле и взводится при перезарядке)
        """
        root = Entity(parent=parent_cam, position=(0.33, -0.27, 0.56))
        c_metal = rgb255(44, 48, 54)
        c_dark = rgb255(22, 24, 28)
        c_wood = rgb255(152, 78, 30)
        c_glove = rgb255(48, 52, 46)
        c_skin = rgb255(215, 170, 135)

        mag_node = Entity(parent=root, position=(0, -0.06, 0.12))
        bolt_node = Entity(parent=root, position=(0.038, 0.04, 0.06))
        left_hand = Entity(parent=root, position=(-0.03, -0.04, 0.34))
        Entity(parent=left_hand, model='cube', scale=(0.075, 0.075, 0.13), color=c_glove)
        Entity(parent=left_hand, model='cube', position=(0, 0, -0.10), scale=(0.065, 0.065, 0.14), color=rgb255(58, 65, 55))

        right_hand = Entity(parent=root, position=(0.02, -0.09, -0.06))
        Entity(parent=right_hand, model='cube', scale=(0.072, 0.082, 0.12), color=c_glove)

        if key == 'ak47':
            Entity(parent=root, model='cube', position=(0, 0.02, 0.05), scale=(0.07, 0.09, 0.42), color=c_metal)
            Entity(parent=root, model='cube', position=(0, 0.015, 0.35), scale=(0.065, 0.075, 0.24), color=c_wood)
            Entity(parent=root, model='cube', position=(0, -0.02, -0.28), scale=(0.055, 0.11, 0.26), rotation_x=8, color=c_wood)
            Entity(parent=root, model='cube', position=(0, 0.03, 0.62), scale=(0.022, 0.022, 0.34), color=c_dark)
            Entity(parent=root, model='cube', position=(0, 0.058, 0.42), scale=(0.02, 0.02, 0.22), color=c_metal)
            # Затвор АК-47
            Entity(parent=bolt_node, model='cube', scale=(0.025, 0.018, 0.08), color=rgb255(180, 185, 190))
            # Изогнутый рыжий бакелитовый магазин АК-47
            Entity(parent=mag_node, model='cube', position=(0, -0.05, 0.0), scale=(0.048, 0.17, 0.09), rotation_x=18, color=rgb255(185, 85, 28))
            Entity(parent=mag_node, model='cube', position=(0, -0.17, 0.05), scale=(0.048, 0.15, 0.09), rotation_x=32, color=rgb255(185, 85, 28))
            muzzle_pos = (0, 0.03, 0.82)

        elif key == 'm4a1s':
            Entity(parent=root, model='cube', position=(0, 0.02, 0.05), scale=(0.068, 0.095, 0.40), color=c_dark)
            Entity(parent=root, model='cube', position=(0, 0.02, 0.35), scale=(0.068, 0.075, 0.25), color=c_metal)
            Entity(parent=root, model='cube', position=(0, 0.0, -0.27), scale=(0.05, 0.11, 0.25), color=c_dark)
            Entity(parent=root, model='cylinder', position=(0, 0.025, 0.68), scale=(0.042, 0.42, 0.042), rotation_x=90, color=c_dark)
            Entity(parent=bolt_node, model='cube', scale=(0.02, 0.02, 0.07), color=c_metal)
            Entity(parent=mag_node, model='cube', position=(0, -0.06, 0.02), scale=(0.045, 0.19, 0.085), rotation_x=12, color=c_metal)
            muzzle_pos = (0, 0.025, 0.92)

        elif key == 'awp':
            c_awp = rgb255(48, 84, 48)
            Entity(parent=root, model='cube', position=(0, 0.01, 0.05), scale=(0.075, 0.10, 0.55), color=c_awp)
            Entity(parent=root, model='cube', position=(0, -0.01, -0.32), scale=(0.06, 0.12, 0.30), color=c_awp)
            Entity(parent=root, model='cylinder', position=(0, 0.03, 0.68), scale=(0.028, 0.65, 0.028), rotation_x=90, color=c_dark)
            Entity(parent=root, model='cylinder', position=(0, 0.11, 0.08), scale=(0.052, 0.34, 0.052), rotation_x=90, color=c_dark)
            Entity(parent=bolt_node, model='sphere', scale=0.032, color=rgb255(200, 200, 200))
            Entity(parent=mag_node, model='cube', position=(0, -0.05, 0.02), scale=(0.05, 0.11, 0.10), color=c_dark)
            muzzle_pos = (0, 0.03, 1.02)

        elif key in ('glock', 'usp', 'deagle'):
            col = rgb255(205, 210, 218) if key == 'deagle' else c_dark
            length = 0.34 if key == 'deagle' else 0.25
            # Затворная рама пистолета
            bolt_node.position = (0, 0.04, 0.12)
            Entity(parent=bolt_node, model='cube', scale=(0.052, 0.066, length), color=col)
            if key == 'usp':
                Entity(parent=root, model='cylinder', position=(0, 0.04, 0.34), scale=(0.034, 0.22, 0.034), rotation_x=90, color=c_metal)
            # Рукоятка пистолета
            Entity(parent=root, model='cube', position=(0, -0.05, 0.02), scale=(0.046, 0.13, 0.072), rotation_x=-16, color=c_dark)
            # Магазин внутри рукоятки
            mag_node.position = (0, -0.06, 0.02)
            Entity(parent=mag_node, model='cube', scale=(0.038, 0.14, 0.058), rotation_x=-16, color=rgb255(120, 125, 130))
            left_hand.position = (-0.02, -0.065, 0.04)
            muzzle_pos = (0, 0.04, 0.36)

        elif key in ('flash', 'molotov', 'smoke', 'he'):
            left_hand.enabled = False
            mag_node.enabled = False
            if key == 'molotov':
                Entity(parent=root, model='cylinder', position=(0, -0.02, 0.12), scale=(0.075, 0.16, 0.075), color=rgb255(160, 95, 35))
                Entity(parent=root, model='cube', position=(0, 0.08, 0.12), scale=(0.03, 0.06, 0.03), color=color.orange)
            else:
                g_col = color.light_gray if key == 'smoke' else (rgb255(65, 105, 55) if key == 'he' else color.white)
                Entity(parent=root, model='cylinder', position=(0, -0.02, 0.12), scale=(0.08, 0.15, 0.08), color=g_col)
                Entity(parent=root, model='cube', position=(0, 0.07, 0.12), scale=(0.04, 0.03, 0.04), color=color.orange)
            muzzle_pos = (0, 0, 0.2)

        else:  # Нож Karambit
            left_hand.enabled = False
            mag_node.enabled = False
            Entity(parent=root, model='cube', position=(0, -0.02, 0.04), scale=(0.035, 0.045, 0.15), rotation_y=-25, color=c_dark)
            Entity(parent=root, model='cube', position=(-0.05, -0.01, 0.18), scale=(0.012, 0.042, 0.19), rotation_y=-25, color=rgb255(235, 95, 25))
            muzzle_pos = (0, 0, 0.25)

        muzzle = Entity(parent=root, model='sphere', scale=0.09, color=color.yellow, position=muzzle_pos, enabled=False)
        return {
            'root': root,
            'muzzle': muzzle,
            'mag': mag_node,
            'left_hand': left_hand,
            'bolt': bolt_node,
            'muzzle_pos': muzzle_pos
        }


# =====================================================================
# 5. ТРАССЕРЫ ПУЛЬ И ФИЗИКА ГРАНАТ (ДЫМ, МОЛИК, ФЛЕШКА, ХАЕШКА)
# =====================================================================
class BulletTracer(Entity):
    """Светящийся след от пули от дула оружия до точки попадания."""
    def __init__(self, start_pos, end_pos):
        mid = (start_pos + end_pos) * 0.5
        dist = distance(start_pos, end_pos)
        super().__init__(
            model='cube',
            position=mid,
            scale=(0.018, 0.018, max(0.2, dist)),
            color=rgb255(255, 230, 120, 210),
            unlit=True
        )
        self.look_at(end_pos)
        self.animate_color(rgb255(255, 230, 120, 0), duration=0.14)
        destroy(self, delay=0.15)


class FireZone(Entity):
    """Зона огня от коктейля Молотова (действует 7 секунд, наносит периодический урон)."""
    def __init__(self, pos, gm):
        super().__init__(position=pos)
        self.gm = gm
        self.life = 7.0
        self.tick = 0.0
        # Визуальные языки пламени
        for _ in range(10):
            ox = random.uniform(-2.6, 2.6)
            oz = random.uniform(-2.6, 2.6)
            flame = Entity(parent=self, model='sphere', position=(ox, 0.35, oz), scale=(1.2, 0.7, 1.2), color=rgb255(255, random.randint(70, 140), 10, 210), unlit=True)
            flame.animate_scale((1.4, 1.1, 1.4), duration=0.4, loop=True)

    def update(self):
        self.life -= time.dt
        self.tick -= time.dt
        if self.tick <= 0:
            self.tick = 0.35
            for bot in self.gm.bots:
                if bot.alive and distance(self.position, bot.position) < 3.6:
                    bot.take_damage(16, 'legs', 'Molotov', self.gm)
            if self.gm.player.alive and distance(self.position, self.gm.player.position) < 3.4:
                self.gm.player.take_damage(12, self.gm)
        if self.life <= 0:
            destroy(self)


class ThrownGrenade(Entity):
    def __init__(self, g_type, start_pos, velocity, gm):
        col = color.light_gray if g_type == 'smoke' else (rgb255(235, 110, 20) if g_type == 'molotov' else (rgb255(75, 110, 60) if g_type == 'he' else color.white))
        super().__init__(model='sphere', position=start_pos, scale=0.22, color=col)
        self.g_type = g_type
        self.vel = velocity
        self.gm = gm
        self.fuse = 1.7 if g_type in ('he', 'flash') else 2.2
        self.detonated = False

    def update(self):
        if self.detonated:
            return
        self.fuse -= time.dt
        self.vel.y -= 19.5 * time.dt
        step = self.vel * time.dt

        if step.length() > 0:
            hit = raycast(self.position, step.normalized(), distance=step.length() + 0.12, ignore=[self, self.gm.player])
            if hit.hit:
                # Молик взрывается сразу при ударе об пол
                if self.g_type == 'molotov' and hit.world_normal.y > 0.5:
                    self.position = hit.world_point
                    self.detonate()
                    return
                self.vel = self.vel - 2 * self.vel.dot(hit.world_normal) * hit.world_normal
                self.vel *= 0.52
                self.position = hit.world_point + hit.world_normal * 0.13
            else:
                self.position += step

        if self.fuse <= 0:
            self.detonate()

    def detonate(self):
        self.detonated = True
        Audio('assets_sfx/boom.wav', volume=0.65, autoplay=True)

        if self.g_type == 'smoke':
            cloud = Entity(model='sphere', position=self.position + Vec3(0, 1.5, 0), scale=0.6, color=rgb255(205, 210, 216, 238))
            cloud.animate_scale(7.8, duration=0.8)
            destroy(cloud, delay=14.0)

        elif self.g_type == 'molotov':
            FireZone(Vec3(self.position.x, 0.05, self.position.z), self.gm)

        elif self.g_type == 'he':
            boom = Entity(model='sphere', position=self.position, scale=1.0, color=color.orange, unlit=True)
            boom.animate_scale(5.5, duration=0.2)
            destroy(boom, delay=0.22)
            for bot in self.gm.bots:
                if bot.alive:
                    d = distance(self.position, bot.position + Vec3(0, 1, 0))
                    if d < 10.0:
                        bot.take_damage(int(95 * (1.0 - d / 10.0)), 'chest', 'HE Grenade', self.gm)

        elif self.g_type == 'flash':
            to_f = (self.position - camera.world_position).normalized()
            if camera.forward.dot(to_f) > 0.25 and distance(self.position, camera.world_position) < 35:
                self.gm.trigger_flashbang()
            for bot in self.gm.bots:
                if bot.alive and distance(self.position, bot.position) < 18:
                    bot.shoot_cooldown = 3.5

        destroy(self)


# =====================================================================
# 6. ИГРОК (ПЕРЕЗАРЯДКА CS2 РУКОЙ, СПРЕЙ-КОНТРОЛЬ, ПРИСЕД, ЗАПРЫГИ)
# =====================================================================
class Player(Entity):
    def __init__(self):
        super().__init__(position=(0, 0.5, -43))
        self.collider = BoxCollider(self, center=Vec3(0, 0.9, 0), size=Vec3(0.8, 1.8, 0.8))

        self.camera_pivot = Entity(parent=self, y=1.65)
        camera.parent = self.camera_pivot
        camera.position = Vec3(0, 0, 0)
        camera.rotation = Vec3(0, 0, 0)
        camera.fov = 90

        # Ноги от первого лица
        self.legs_root = Entity(parent=self, position=(0, 0, 0.12))
        self.left_leg = Entity(parent=self.legs_root, position=(-0.15, 0.45, 0))
        Entity(parent=self.left_leg, model='cube', scale=(0.16, 0.78, 0.18), color=rgb255(45, 52, 62))
        Entity(parent=self.left_leg, model='cube', position=(0, -0.4, 0.06), scale=(0.17, 0.12, 0.28), color=rgb255(22, 22, 26))

        self.right_leg = Entity(parent=self.legs_root, position=(0.15, 0.45, 0))
        Entity(parent=self.right_leg, model='cube', scale=(0.16, 0.78, 0.18), color=rgb255(45, 52, 62))
        Entity(parent=self.right_leg, model='cube', position=(0, -0.4, 0.06), scale=(0.17, 0.12, 0.28), color=rgb255(22, 22, 26))

        self.hp = 100
        self.armor = 100
        self.has_helmet = True
        self.money = 16000  # Сразу $16000 чтобы тестировать любые пушки и гранаты
        self.alive = True

        self.inventory = {
            'primary': 'ak47',
            'secondary': 'deagle',
            'melee': 'knife',
            'grenades': {'flash': 1, 'molotov': 1, 'smoke': 1, 'he': 1}
        }
        self.ammo = {k: [v['mag'], v['reserve']] for k, v in WeaponCatalog.ITEMS.items()}
        self.current_key = 'ak47'
        self.vm = None

        self.velocity = Vec3(0, 0, 0)
        self.max_speed = 8.2
        self.accel = 62.0
        self.friction = 8.5
        self.gravity = 22.0
        self.grounded = False
        self.is_crouching = False

        self.bob_timer = 0.0
        self.spray_index = 0
        self.last_shot_time = 0.0
        self.is_reloading = False
        self.is_inspecting = False
        self.is_scoped = False
        self.recoil_recovery = Vec2(0, 0)

        self.equip('ak47')

    def equip(self, key):
        if key is None or self.is_reloading:
            return
        self.current_key = key
        self.spray_index = 0
        self.is_inspecting = False
        self.set_scope(False)
        if self.vm:
            destroy(self.vm['root'])
        self.vm = WeaponCatalog.build_viewmodel(camera, key)
        root = self.vm['root']
        root.position = (0.33, -0.52, 0.48)
        root.animate_position((0.33, -0.27, 0.56), duration=0.16)

    def set_scope(self, state):
        if self.current_key != 'awp':
            state = False
        self.is_scoped = state
        camera.fov = 28 if state else 90
        if self.vm:
            self.vm['root'].visible = not state

    def inspect_weapon(self):
        if self.is_reloading or self.is_inspecting or self.is_scoped:
            return
        self.is_inspecting = True
        root = self.vm['root']
        root.animate_position((0.12, -0.18, 0.50), duration=0.35)
        root.animate_rotation((18, -58, 28), duration=0.35)
        invoke(self._end_inspect, delay=1.4)

    def _end_inspect(self):
        if not self.is_inspecting:
            return
        root = self.vm['root']
        root.animate_position((0.33, -0.27, 0.56), duration=0.3)
        root.animate_rotation((0, 0, 0), duration=0.3)
        invoke(setattr, self, 'is_inspecting', False, delay=0.3)

    # --- ПОЭТАПНАЯ АНИМАЦИЯ ПЕРЕЗАРЯДКИ КАК В CS2 (ВЫТАЩИЛ -> ВСТАВИЛ -> ПЕРЕДЕРНУЛ ЗАТВОР) ---
    def reload(self):
        w = WeaponCatalog.ITEMS[self.current_key]
        if self.is_reloading or w['slot'] in ('melee', 'grenade'):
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

        orig_mag_pos = Vec3(mag_node.position)
        orig_hand_pos = Vec3(l_hand.position)
        orig_bolt_pos = Vec3(bolt.position)

        # Этап 1 (0.0с): Поднимаем и наклоняем оружие, левая рука тянется к магазину
        root.animate_rotation((22, 18, -32), duration=0.22)
        root.animate_position((0.26, -0.22, 0.52), duration=0.22)
        l_hand.animate_position((0.0, -0.14, 0.12), duration=0.22)

        # Этап 2 (0.25с): Выдергиваем магазин вниз вместе с рукой
        def step_mag_out():
            if not self.is_reloading:
                return
            Audio('assets_sfx/mag_out.wav', autoplay=True)
            mag_node.animate_position(orig_mag_pos + Vec3(0, -0.35, -0.05), duration=0.25)
            l_hand.animate_position(orig_mag_pos + Vec3(0, -0.35, -0.05), duration=0.25)

        # Этап 3 (0.65с): Вставляем новый магазин со щелчком
        def step_mag_in():
            if not self.is_reloading:
                return
            Audio('assets_sfx/mag_in.wav', autoplay=True)
            mag_node.animate_position(orig_mag_pos, duration=0.22)
            l_hand.animate_position(orig_mag_pos, duration=0.22)

        # Этап 4 (0.95с): Левая рука передергивает затвор (как у АК-47 / M4 / Deagle в CS2)
        def step_bolt_pull():
            if not self.is_reloading:
                return
            Audio('assets_sfx/bolt.wav', autoplay=True)
            l_hand.animate_position(orig_bolt_pos + Vec3(0.02, 0, 0), duration=0.14)
            bolt.animate_position(orig_bolt_pos + Vec3(0, 0, -0.09), duration=0.14)
            invoke(bolt.animate_position, orig_bolt_pos, duration=0.10, delay=0.15)

        # Этап 5 (1.28с): Возврат оружия и руки в боевое положение
        def step_finish():
            if not self.is_reloading:
                return
            l_hand.animate_position(orig_hand_pos, duration=0.18)
            root.animate_rotation((0, 0, 0), duration=0.18)
            root.animate_position((0.33, -0.27, 0.56), duration=0.18)
            take = min(w['mag'] - mag, res)
            self.ammo[self.current_key] = [mag + take, res - take]
            self.is_reloading = False

        invoke(step_mag_out, delay=0.25)
        invoke(step_mag_in, delay=0.65)
        invoke(step_bolt_pull, delay=0.95)
        invoke(step_finish, delay=1.28)

    def update_physics(self, freeze_time=False, locked_ui=False):
        if not locked_ui and mouse.locked:
            sens = 18 if self.is_scoped else 45
            self.rotation_y += mouse.velocity[0] * sens
            self.camera_pivot.rotation_x = clamp(self.camera_pivot.rotation_x - mouse.velocity[1] * sens, -89, 89)

        self.legs_root.z = 0.05 if self.camera_pivot.rotation_x > 50 else 0.14

        if freeze_time or not self.alive:
            return

        # Проверка опоры под ногами (5 лучей для четких запрыгов на кубики и помост)
        offsets = [Vec3(0, 0, 0), Vec3(0.28, 0, 0.28), Vec3(-0.28, 0, -0.28), Vec3(0.28, 0, -0.28), Vec3(-0.28, 0, 0.28)]
        self.grounded = any(
            raycast(self.position + off + Vec3(0, 0.25, 0), Vec3(0, -1, 0), distance=0.33, ignore=[self]).hit
            for off in offsets
        )

        # Приседание (Ctrl) и Crouch-Jump для запрыга на высокие ящики
        prev_crouch = self.is_crouching
        self.is_crouching = bool(held_keys['left control'])
        if self.is_crouching and not prev_crouch and not self.grounded:
            self.y += 0.38

        target_cam_y = 1.02 if self.is_crouching else 1.65
        self.camera_pivot.y = lerp(self.camera_pivot.y, target_cam_y, time.dt * 14)
        self.legs_root.scale_y = 0.62 if self.is_crouching else 1.0

        w_mult = WeaponCatalog.ITEMS[self.current_key]['speed_mult']
        speed_limit = self.max_speed * w_mult
        if self.is_crouching:
            speed_limit *= 0.45
        elif held_keys['left shift']:
            speed_limit *= 0.55

        # Стрейфы WASD
        wish_dir = Vec3(held_keys['d'] - held_keys['a'], 0, held_keys['w'] - held_keys['s'])
        if wish_dir.length() > 0:
            wish_dir = (self.forward * wish_dir.z + self.right * wish_dir.x).normalized()

        horiz_vel = Vec3(self.velocity.x, 0, self.velocity.z)

        if self.grounded:
            # Контр-стрейфы (мгновенная остановка при нажатии противоположной клавиши)
            is_counter = (wish_dir.length() > 0 and horiz_vel.length() > 0.4 and wish_dir.dot(horiz_vel.normalized()) < -0.25)
            fric = self.friction * (2.8 if is_counter else 1.0)
            spd = horiz_vel.length()
            if spd > 0 and not held_keys['space']:
                drop = spd * fric * time.dt
                horiz_vel *= max(spd - drop, 0) / spd

            if wish_dir.length() > 0:
                curr = horiz_vel.dot(wish_dir)
                add = speed_limit - curr
                if add > 0:
                    horiz_vel += wish_dir * min(self.accel * time.dt * speed_limit, add)
        else:
            if wish_dir.length() > 0:
                air_cap = 2.6
                curr = horiz_vel.dot(wish_dir)
                add = air_cap - curr
                if add > 0:
                    horiz_vel += wish_dir * min(self.accel * 1.8 * time.dt * speed_limit, add)

        if held_keys['space'] and self.grounded:
            self.velocity.y = 8.1
            self.grounded = False

        if not self.grounded:
            self.velocity.y -= self.gravity * time.dt
        elif self.velocity.y < 0:
            self.velocity.y = 0

        self.velocity.x = horiz_vel.x
        self.velocity.z = horiz_vel.z

        # Коллизии с автоматическим подъемом на ступеньки/рампы высотой до 0.42м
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
                    self.y += 0.35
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
                    self.y += 0.35
            else:
                self.velocity.z = 0

        self.y += delta.y
        if self.y < 0:
            self.y = 0
            self.velocity.y = 0

        # Покачивание оружия и ног
        spd = Vec2(self.velocity.x, self.velocity.z).length()
        root = self.vm['root']
        if spd > 0.5 and self.grounded:
            self.bob_timer += time.dt * spd * 1.4
            if not self.is_reloading and not self.is_inspecting and time.time() - self.last_shot_time > 0.12:
                root.x = lerp(root.x, 0.33 + math.cos(self.bob_timer) * 0.012, time.dt * 12)
                root.y = lerp(root.y, -0.27 - abs(math.sin(self.bob_timer)) * 0.012, time.dt * 12)
            self.left_leg.rotation_x = math.sin(self.bob_timer) * 28
            self.right_leg.rotation_x = -math.sin(self.bob_timer) * 28
        else:
            self.left_leg.rotation_x = lerp(self.left_leg.rotation_x, 0, time.dt * 10)
            self.right_leg.rotation_x = lerp(self.right_leg.rotation_x, 0, time.dt * 10)

        # Плавный возврат отдачи после окончания спрея
        if time.time() - self.last_shot_time > 0.22:
            self.spray_index = 0
            if self.recoil_recovery.length() > 0.01:
                rx = lerp(self.recoil_recovery.x, 0, time.dt * 8)
                ry = lerp(self.recoil_recovery.y, 0, time.dt * 8)
                self.camera_pivot.rotation_x += (self.recoil_recovery.y - ry)
                self.rotation_y -= (self.recoil_recovery.x - rx)
                self.recoil_recovery = Vec2(rx, ry)

    def get_inaccuracy(self):
        spd = Vec2(self.velocity.x, self.velocity.z).length()
        if not self.grounded:
            return 0.08
        if self.current_key == 'awp' and not self.is_scoped:
            return 0.06
        if spd > 2.2:
            return 0.032 * (spd / self.max_speed)
        if self.is_crouching:
            return 0.0002
        return 0.0008

    def fire(self, gm, right_click=False):
        if not self.alive or self.is_reloading or gm.buy_menu.enabled:
            return
        w = WeaponCatalog.ITEMS[self.current_key]
        now = time.time()
        if now - self.last_shot_time < w['fire_rate']:
            return

        self.is_inspecting = False
        root = self.vm['root']
        root.rotation = Vec3(0, 0, 0)

        # Бросок гранаты
        if w['slot'] == 'grenade':
            self.last_shot_time = now
            power = 11.0 if right_click else 24.5
            vel = camera.forward * power + Vec3(0, 4.5, 0) + self.velocity * 0.4
            ThrownGrenade(self.current_key, camera.world_position + camera.forward * 0.6, vel, gm)
            self.inventory['grenades'][self.current_key] = max(0, self.inventory['grenades'].get(self.current_key, 0) - 1)
            self.equip(self.inventory['primary'] or self.inventory['secondary'])
            return

        # Удар ножом
        if self.current_key == 'knife':
            self.last_shot_time = now
            Audio(w['sound'], autoplay=True)
            root.animate_position((0.18, -0.20, 0.85), duration=0.08)
            invoke(root.animate_position, (0.33, -0.27, 0.56), duration=0.16, delay=0.08)
            hit = raycast(camera.world_position, camera.forward, distance=2.8, ignore=[self, root])
            if hit.hit:
                bot = getattr(hit.entity, 'bot_owner', None)
                if bot:
                    bot.take_damage(85 if right_click else 40, 'chest', w['name'], gm)
                elif getattr(hit.entity, 'is_remote_enemy', False):
                    gm.net.send_hit(85 if right_click else 40, False)
                    gm.show_hitmarker(False)
            return

        # Огнестрельное оружие
        mag, res = self.ammo[self.current_key]
        if mag <= 0:
            self.reload()
            return

        self.ammo[self.current_key][0] -= 1
        self.last_shot_time = now
        Audio(w['sound'], autoplay=True)

        # Вспышка, отдача viewmodel и откат затвора при каждом выстреле
        muzzle = self.vm['muzzle']
        bolt = self.vm['bolt']
        muzzle.enabled = True
        invoke(setattr, muzzle, 'enabled', False, delay=0.04)
        root.position = (0.33, -0.25, 0.45)
        root.animate_position((0.33, -0.27, 0.56), duration=0.09)

        b_orig = Vec3(bolt.position)
        bolt.position = b_orig + Vec3(0, 0, -0.06)
        bolt.animate_position(b_orig, duration=0.08)

        # Контроль спрея: чем дольше зажим, тем сильнее паттерн отдачи
        pattern = w['recoil']
        px, py = pattern[min(self.spray_index, len(pattern) - 1)]
        self.spray_index += 1

        spread = self.get_inaccuracy()
        shoot_dir = (
            camera.forward
            + camera.up * (py * 0.017 + random.uniform(-spread, spread))
            + camera.right * (px * 0.017 + random.uniform(-spread, spread))
        ).normalized()

        pitch_kick = py * 0.45
        yaw_kick = px * 0.35
        self.camera_pivot.rotation_x = clamp(self.camera_pivot.rotation_x - pitch_kick, -89, 89)
        self.rotation_y += yaw_kick
        self.recoil_recovery += Vec2(yaw_kick, pitch_kick)

        if self.current_key == 'awp' and self.is_scoped:
            self.set_scope(False)

        # Рейкаст + Трассер пули
        start_tracer = muzzle.world_position if not self.is_scoped else (camera.world_position + camera.down * 0.1)
        hit = raycast(camera.world_position, shoot_dir, distance=140, ignore=[self, root, muzzle])
        end_point = hit.world_point if hit.hit else (camera.world_position + shoot_dir * 100)
        BulletTracer(start_tracer, end_point)

        if hit.hit:
            bot = getattr(hit.entity, 'bot_owner', None)
            if bot and bot.alive:
                part = getattr(hit.entity, 'hitbox_part', 'chest')
                mult = w['hs_mult'] if part == 'head' else (0.75 if part == 'legs' else 1.0)
                if part == 'head' and bot.has_helmet:
                    dmg = int(w['damage'] * mult * w['armor_pen'] * 1.28)
                elif bot.armor > 0:
                    dmg = int(w['damage'] * mult * w['armor_pen'])
                else:
                    dmg = int(w['damage'] * mult)
                bot.take_damage(dmg, part, w['name'], gm)
            elif getattr(hit.entity, 'is_remote_enemy', False):
                part = getattr(hit.entity, 'hitbox_part', 'chest')
                mult = w['hs_mult'] if part == 'head' else (0.75 if part == 'legs' else 1.0)
                gm.net.send_hit(int(w['damage'] * mult), part == 'head')
                gm.show_hitmarker(part == 'head')
            else:
                decal = Entity(model='quad', position=hit.world_point + hit.world_normal * 0.012, scale=0.11, color=rgb255(15, 15, 15))
                decal.look_at(decal.position + hit.world_normal)
                destroy(decal, delay=8)

    def take_damage(self, raw_dmg, gm):
        if not self.alive:
            return
        if self.armor > 0:
            final_dmg = int(raw_dmg * 0.65)
            self.armor = max(0, self.armor - int(raw_dmg * 0.3))
        else:
            final_dmg = raw_dmg
        self.hp = max(0, self.hp - final_dmg)
        camera.shake(duration=0.15, magnitude=0.55)
        if self.hp <= 0:
            self.alive = False
            self.set_scope(False)
            self.camera_pivot.y = 0.35
            gm.on_round_end(player_won=False)


# =====================================================================
# 7. ИИ-БОТ И СЕТЕВОЙ ПРОТИВНИК
# =====================================================================
class Bot(Entity):
    def __init__(self, name, pos, is_remote=False):
        super().__init__(position=pos)
        self.bot_name = name
        self.is_remote = is_remote
        self.hp = 100
        self.armor = 100
        self.has_helmet = True
        self.alive = True

        self.legs = Entity(parent=self, model='cube', position=(0, 0.42, 0), scale=(0.62, 0.84, 0.42), color=rgb255(42, 48, 60), collider='box')
        self.legs.hitbox_part = 'legs'
        self.legs.bot_owner = None if is_remote else self
        self.legs.is_remote_enemy = is_remote

        self.body = Entity(parent=self, model='cube', position=(0, 1.18, 0), scale=(0.74, 0.72, 0.44), color=rgb255(45, 95, 175), collider='box')
        self.body.hitbox_part = 'chest'
        self.body.bot_owner = None if is_remote else self
        self.body.is_remote_enemy = is_remote

        self.head = Entity(parent=self, model='sphere', position=(0, 1.74, 0), scale=(0.38, 0.38, 0.38), color=rgb255(220, 75, 65), collider='sphere')
        self.head.hitbox_part = 'head'
        self.head.bot_owner = None if is_remote else self
        self.head.is_remote_enemy = is_remote

        self.gun = Entity(parent=self.body, model='cube', position=(0.35, 0.08, 0.45), scale=(0.11, 0.14, 0.85), color=rgb255(28, 30, 34))
        self.hp_bg = Entity(parent=self, model='quad', position=(0, 2.15, 0), scale=(0.9, 0.1), color=rgb255(40, 40, 40), billboard=True, enabled=not is_remote)
        self.hp_bar = Entity(parent=self.hp_bg, model='quad', position=(0, 0, -0.01), scale=(0.96, 0.75), color=color.green)

        self.strafe_dir = random.choice([-1, 1])
        self.move_timer = random.uniform(1.0, 2.5)
        self.shoot_cooldown = random.uniform(0.6, 1.4)

    def take_damage(self, amount, part, weapon_name, gm):
        if not self.alive:
            return
        self.hp = max(0, self.hp - amount)
        self.hp_bar.scale_x = max(0.01, (self.hp / 100.0) * 0.96)
        self.hp_bar.color = color.red if self.hp < 35 else color.green

        orig = self.body.color
        self.body.color = color.white
        invoke(setattr, self.body, 'color', orig, delay=0.08)

        is_hs = (part == 'head')
        gm.show_hitmarker(is_hs)
        if is_hs:
            Audio('assets_sfx/headshot.wav', autoplay=True)

        if self.hp <= 0:
            self.alive = False
            self.visible = False
            self.legs.collider = None
            self.body.collider = None
            self.head.collider = None
            gm.player.money = min(16000, gm.player.money + (1500 if weapon_name == 'Karambit' else 300))
            gm.add_killfeed(f"You  [{weapon_name}{' + HS' if is_hs else ''}]  {self.bot_name}")
            gm.check_bots_alive()

    def update_ai(self, player, gm):
        if self.is_remote or not self.alive or not player.alive or gm.phase != 'ACTIVE':
            return
        self.look_at(Vec3(player.x, self.y, player.z))

        eye = self.position + Vec3(0, 1.6, 0)
        to_p = (player.position + Vec3(0, 1.3, 0)) - eye
        dist = to_p.length()
        los = raycast(eye, to_p.normalized(), distance=dist, ignore=[self, self.legs, self.body, self.head, self.gun])
        can_see = (los.hit and los.entity == player)

        self.move_timer -= time.dt
        if self.move_timer <= 0:
            self.strafe_dir = random.choice([-1, 0, 1])
            self.move_timer = random.uniform(0.9, 2.2)

        move_vec = ((self.forward * 0.7 + self.right * self.strafe_dir).normalized() * 4.5 * time.dt) if (not can_see or dist > 26) else (self.right * self.strafe_dir * 2.2 * time.dt)
        if move_vec.length() > 0:
            if not raycast(self.position + Vec3(0, 0.9, 0), move_vec.normalized(), distance=0.8, ignore=[self, self.legs, self.body, self.head]).hit:
                self.position += move_vec
            else:
                self.strafe_dir *= -1

        self.shoot_cooldown -= time.dt
        if can_see and self.shoot_cooldown <= 0:
            self.shoot_cooldown = random.uniform(0.45, 0.95)
            Audio('assets_sfx/rifle.wav', volume=0.4, autoplay=True)
            BulletTracer(self.gun.world_position, player.position + Vec3(random.uniform(-0.5, 0.5), 1.2, 0))
            if random.random() < 0.28:
                player.take_damage(random.randint(12, 22), gm)


# =====================================================================
# 8. РАБОЧЕЕ МЕНЮ ЗАКУПКИ CS2 (КЛАВИША B — БЕЗ БАГОВ ЗАМЫКАНИЯ)
# =====================================================================
class BuyButton(Button):
    def __init__(self, buy_menu, item_code, **kwargs):
        super().__init__(**kwargs)
        self.buy_menu = buy_menu
        self.item_code = item_code

    def on_click(self):
        self.buy_menu.buy_item(self.item_code, self)


class BuyMenu(Entity):
    def __init__(self, player, gm):
        super().__init__(parent=camera.ui, enabled=False)
        self.player = player
        self.gm = gm

        Entity(parent=self, model='quad', scale=(1.15, 0.78), color=rgb255(14, 18, 24, 240))
        Text(parent=self, text='ЗАКУПОЧНОЕ МЕНЮ CS2  [B / Esc - Закрыть]', origin=(0, 0), position=(0, 0.34), scale=1.35, color=color.orange)
        self.bal_text = Text(parent=self, text='Баланс: $16000', origin=(0, 0), position=(0, 0.27), scale=1.25, color=color.green)

        Text(parent=self, text='ПИСТОЛЕТЫ', origin=(0, 0), position=(-0.36, 0.20), scale=1.0, color=color.light_gray)
        Text(parent=self, text='ВИНТОВКИ / AWP', origin=(0, 0), position=(0.0, 0.20), scale=1.0, color=color.light_gray)
        Text(parent=self, text='БРОНЯ И ГРАНАТЫ', origin=(0, 0), position=(0.36, 0.20), scale=1.0, color=color.light_gray)

        columns = [
            (-0.36, [
                ("Glock-18 ($200)", 'glock'),
                ("USP-S ($200)", 'usp'),
                ("Desert Eagle ($700)", 'deagle'),
            ]),
            (0.0, [
                ("AK-47 ($2700)", 'ak47'),
                ("M4A1-S ($2900)", 'm4a1s'),
                ("AWP ($4750)", 'awp'),
            ]),
            (0.36, [
                ("Кевлар + Шлем ($1000)", 'armor_2'),
                ("Flashbang [Q] ($200)", 'flash'),
                ("Molotov [X] ($400)", 'molotov'),
                ("Smoke [C] ($300)", 'smoke'),
                ("HE Grenade [T] ($300)", 'he'),
            ])
        ]

        for col_x, entries in columns:
            for idx, (label, code) in enumerate(entries):
                y_pos = 0.12 - idx * 0.088
                btn = BuyButton(
                    buy_menu=self,
                    item_code=code,
                    parent=self,
                    text=label,
                    position=(col_x, y_pos),
                    scale=(0.33, 0.066),
                    color=rgb255(38, 44, 54),
                    highlight_color=rgb255(65, 78, 95)
                )
                btn.text_entity.scale = 0.72

    def toggle(self, force=None):
        state = (not self.enabled) if force is None else force
        self.enabled = state
        mouse.locked = not state
        if state:
            self.bal_text.text = f"Ваш баланс: ${self.player.money}"

    def _flash(self, btn, ok):
        btn.color = rgb255(40, 145, 65) if ok else rgb255(185, 35, 35)
        Audio('assets_sfx/mag_in.wav' if ok else 'assets_sfx/mag_out.wav', autoplay=True)
        invoke(setattr, btn, 'color', rgb255(38, 44, 54), delay=0.25)

    def buy_item(self, code, btn):
        if code == 'armor_2':
            if self.player.money >= 1000:
                self.player.money -= 1000
                self.player.armor = 100
                self.player.has_helmet = True
                self._flash(btn, True)
            else:
                self._flash(btn, False)
        else:
            w = WeaponCatalog.ITEMS[code]
            if self.player.money >= w['price']:
                self.player.money -= w['price']
                if w['slot'] == 'grenade':
                    self.player.inventory['grenades'][code] = self.player.inventory['grenades'].get(code, 0) + 1
                    self.player.equip(code)
                else:
                    self.player.inventory[w['slot']] = code
                    self.player.ammo[code] = [w['mag'], w['reserve']]
                    self.player.equip(code)
                self._flash(btn, True)
            else:
                self._flash(btn, False)
        self.bal_text.text = f"Ваш баланс: ${self.player.money}"


# =====================================================================
# 9. ГЛАВНОЕ МЕНЮ CS2 (ВЫБОР РЕЖИМА: ОФФЛАЙН / РАДИО-COM / LAN)
# =====================================================================
class MainMenu(Entity):
    def __init__(self, on_start_game):
        super().__init__(parent=camera.ui)
        self.on_start_game = on_start_game
        self.selected_mode = 'OFFLINE'

        Entity(parent=self, model='quad', scale=(3, 2), color=rgb255(16, 21, 30))

        Text(parent=self, text='COUNTER-STRIKE 2', origin=(0, 0), position=(0, 0.41), scale=2.0, color=color.orange)
        Text(parent=self, text='PYTHON EDITION', origin=(0, 0), position=(0, 0.35), scale=1.0, color=color.light_gray)
        self.mode_label = Text(parent=self, text='Режим: ОФФЛАЙН (4 БОТА НА AIM MAP)', origin=(0, 0), position=(0, 0.27), scale=1.05, color=color.cyan)

        modes = [
            ("1. ОФФЛАЙН С БОТАМИ (AIM MAP)", 'OFFLINE', 0.18),
            ("2. РАДИОМОДУЛЬ / ARDUINO (COM-ПОРТ)", 'SERIAL', 0.10),
            ("3. ОНЛАЙН: СОЗДАТЬ СЕРВЕР (LAN HOST)", 'LAN_HOST', 0.02),
            ("4. ОНЛАЙН: ПОДКЛЮЧИТЬСЯ (LAN CLIENT)", 'LAN_CLIENT', -0.06),
        ]
        self.mode_buttons = {}
        for label, m_key, y in modes:
            b = Button(parent=self, text=label, position=(0, y), scale=(0.78, 0.060), color=rgb255(36, 44, 56))
            b.text_entity.scale = 0.72
            b.on_click = lambda k=m_key: self.select_mode(k)
            self.mode_buttons[m_key] = b

        # Поле ввода COM-порта / IP и скорости бод
        self.param_input = InputField(parent=self, default_value='COM3', position=(-0.14, -0.15), scale=(0.48, 0.055), enabled=False)
        self.baud_input = InputField(parent=self, default_value='115200', position=(0.25, -0.15), scale=(0.26, 0.055), enabled=False)

        play_btn = Button(parent=self, text='ИГРАТЬ', position=(-0.16, -0.26), scale=(0.44, 0.08), color=rgb255(42, 145, 65), highlight_color=rgb255(55, 175, 80))
        play_btn.text_entity.scale = 1.1
        play_btn.on_click = self.launch

        quit_btn = Button(parent=self, text='ВЫХОД', position=(0.24, -0.26), scale=(0.30, 0.08), color=rgb255(145, 40, 40))
        quit_btn.text_entity.scale = 1.0
        quit_btn.on_click = application.quit

        Text(
            parent=self,
            text='1/2/3 - Оружие | Q - Flash | X - Molotov | C - Smoke | T - HE | R - Перезарядка | F - Осмотр | B - Магазин',
            origin=(0, 0),
            position=(0, -0.39),
            scale=0.78,
            color=color.light_gray
        )
        self.select_mode('OFFLINE')

    def select_mode(self, m_key):
        self.selected_mode = m_key
        for k, b in self.mode_buttons.items():
            b.color = rgb255(225, 105, 20) if k == m_key else rgb255(36, 44, 56)

        if m_key == 'OFFLINE':
            self.mode_label.text = 'Режим: ОФФЛАЙН (4 БОТА НА AIM MAP)'
            self.param_input.enabled = False
            self.baud_input.enabled = False
        elif m_key == 'SERIAL':
            self.mode_label.text = 'Слева COM-порт (COM3), справа скорость (9600 для радио / 115200 для Arduino)'
            self.param_input.text = 'COM3'
            self.baud_input.text = '115200'
            self.param_input.enabled = True
            self.baud_input.enabled = True
        elif m_key == 'LAN_HOST':
            self.mode_label.text = 'Режим: ОНЛАЙН ХОСТ (Порт 27015)'
            self.param_input.enabled = False
            self.baud_input.enabled = False
        elif m_key == 'LAN_CLIENT':
            self.mode_label.text = 'Режим: ОНЛАЙН КЛИЕНТ (Введите IP хоста)'
            self.param_input.text = '127.0.0.1'
            self.param_input.enabled = True
            self.baud_input.enabled = False

    def launch(self):
        self.enabled = False
        self.on_start_game(self.selected_mode, self.param_input.text.strip(), self.baud_input.text.strip())


# =====================================================================
# 10. ИГРОВОЙ МЕНЕДЖЕР
# =====================================================================
class GameManager:
    def __init__(self):
        self.started = False
        self.net = RadioSerialNetwork()
        self.map = WorkshopAimMap()
        self.player = Player()
        self.buy_menu = BuyMenu(self.player, self)
        self.bots = []
        self.remote_enemy = None

        self.t_score = 0
        self.ct_score = 0
        self.phase = 'FREEZE'
        self.round_timer = 4.0
        self.last_net_send = 0.0

        self.hud_root = Entity(parent=camera.ui, enabled=False)
        self.crosshair = [
            Entity(parent=self.hud_root, model='quad', scale=(0.014, 0.0025), color=color.green),
            Entity(parent=self.hud_root, model='quad', scale=(0.014, 0.0025), color=color.green),
            Entity(parent=self.hud_root, model='quad', scale=(0.0025, 0.014), color=color.green),
            Entity(parent=self.hud_root, model='quad', scale=(0.0025, 0.014), color=color.green),
        ]
        self.scope_h = Entity(parent=self.hud_root, model='quad', scale=(2, 0.002), color=color.black, enabled=False)
        self.scope_v = Entity(parent=self.hud_root, model='quad', scale=(0.002, 2), color=color.black, enabled=False)
        self.flash_overlay = Entity(parent=self.hud_root, model='quad', scale=(2, 2), color=rgb255(255, 255, 255, 0), enabled=False)

        self.hitmarker = Text(parent=self.hud_root, text='X', origin=(0, 0), position=(0, 0), scale=1.5, color=color.red, enabled=False)
        self.top_hud = Text(parent=self.hud_root, text='T 0 : 0 CT  |  00:04', origin=(0, 0), position=(0, 0.46), scale=1.5)
        self.hp_hud = Text(parent=self.hud_root, text='HP: 100   AP: 100+', position=(-0.55, -0.43), scale=1.6)
        self.money_hud = Text(parent=self.hud_root, text='$16000  [B] Магазин', position=(-0.55, 0.42), scale=1.25, color=color.green)
        self.ammo_hud = Text(parent=self.hud_root, text='AK-47  |  30 / 90', position=(0.22, -0.43), scale=1.6)
        self.grenade_hud = Text(parent=self.hud_root, text='[Q] Flash | [X] Molotov | [C] Smoke | [T] HE', position=(0.05, -0.36), scale=0.95, color=color.cyan)
        self.killfeed_lines = []
        self.killfeed_hud = Text(parent=self.hud_root, text='', position=(0.22, 0.42), scale=1.05, color=color.orange)
        self.banner_hud = Text(parent=self.hud_root, text='', origin=(0, 0), position=(0, 0.25), scale=1.5, color=color.yellow)

        self.main_menu = MainMenu(self.start_session)

    def start_session(self, mode, param, baud):
        if mode == 'SERIAL':
            ok, msg = self.net.connect_serial(param or 'COM3', baud or '115200')
            self.show_banner(msg, color.green if ok else color.red)
        elif mode == 'LAN_HOST':
            self.net.connect_lan_host()
            self.show_banner("Сервер запущен (порт 27015)", color.green)
        elif mode == 'LAN_CLIENT':
            self.net.connect_lan_client(param or '127.0.0.1')
            self.show_banner(f"Подключение к {param}", color.green)

        self.hud_root.enabled = True
        self.started = True
        mouse.locked = True
        self.start_round()

    def trigger_flashbang(self):
        self.flash_overlay.enabled = True
        self.flash_overlay.color = rgb255(255, 255, 255, 245)
        self.flash_overlay.animate_color(rgb255(255, 255, 255, 0), duration=2.8)
        invoke(setattr, self.flash_overlay, 'enabled', False, delay=2.85)

    def show_banner(self, msg, col=color.yellow):
        self.banner_hud.text = msg
        self.banner_hud.color = col
        invoke(setattr, self.banner_hud, 'text', '', delay=2.5)

    def show_hitmarker(self, is_hs):
        self.hitmarker.color = color.red if is_hs else color.white
        self.hitmarker.enabled = True
        invoke(setattr, self.hitmarker, 'enabled', False, delay=0.12)

    def add_killfeed(self, line):
        self.killfeed_lines.append(line)
        if len(self.killfeed_lines) > 4:
            self.killfeed_lines.pop(0)
        self.killfeed_hud.text = '\n'.join(self.killfeed_lines)

    def spawn_enemies(self):
        for b in self.bots:
            destroy(b)
        self.bots.clear()
        if self.remote_enemy:
            destroy(self.remote_enemy)
            self.remote_enemy = None

        if self.net.active:
            self.remote_enemy = Bot('Player 2 (Radio/LAN)', Vec3(0, 0, 42), is_remote=True)
        else:
            coords = [Vec3(-14, 0, 42), Vec3(-5, 0, 44), Vec3(5, 0, 44), Vec3(14, 0, 42)]
            names = ['BOT Albert', 'BOT Fergus', 'BOT Connor', 'BOT Vitaliy']
            for i, pos in enumerate(coords):
                self.bots.append(Bot(names[i], pos))

    def start_round(self):
        self.phase = 'FREEZE'
        self.round_timer = 4.0
        self.player.hp = 100
        self.player.alive = True
        self.player.velocity = Vec3(0, 0, 0)
        self.player.position = Vec3(0, 0.5, -43)
        self.player.rotation_y = 0
        self.player.camera_pivot.rotation_x = 0
        self.spawn_enemies()
        self.show_banner("FREEZE TIME — Нажмите [B] для закупки!", color.cyan)

    def check_bots_alive(self):
        if not self.net.active and self.phase == 'ACTIVE' and all(not b.alive for b in self.bots):
            self.on_round_end(player_won=True)

    def on_round_end(self, player_won):
        if self.phase == 'END':
            return
        self.phase = 'END'
        self.round_timer = 3.0
        self.buy_menu.toggle(force=False)
        if player_won:
            self.t_score += 1
            self.player.money = min(16000, self.player.money + 3250)
            self.show_banner("РАУНД ВЫИГРАН! (+$3250)", color.green)
        else:
            self.ct_score += 1
            self.player.money = min(16000, self.player.money + 1900)
            self.show_banner("РАУНД ПРОИГРАН! (+$1900)", color.red)

    def update(self):
        if not self.started:
            return

        # Синхронизация по радиомодулю / COM-порту / LAN
        if self.net.active:
            with self.net.lock:
                evs = list(self.net.events)
                self.net.events.clear()
                r_pos, r_yaw, r_crouch, r_alive = self.net.remote_pos, self.net.remote_yaw, self.net.remote_crouch, self.net.remote_alive
            for ev in evs:
                if ev[0] == 'HIT':
                    self.player.take_damage(ev[1], self)
            if self.remote_enemy:
                self.remote_enemy.position = lerp(self.remote_enemy.position, r_pos, time.dt * 18)
                self.remote_enemy.rotation_y = r_yaw
                self.remote_enemy.scale_y = 0.65 if r_crouch else 1.0
                if not r_alive and self.remote_enemy.visible:
                    self.remote_enemy.visible = False
                    self.on_round_end(player_won=True)

            now = time.time()
            if now - self.last_net_send >= 0.035:
                self.last_net_send = now
                self.net.send_state(self.player.position, self.player.rotation_y, self.player.is_crouching, self.player.alive)

        self.round_timer -= time.dt
        if self.phase == 'FREEZE' and self.round_timer <= 0:
            self.phase = 'ACTIVE'
            self.round_timer = 115.0
            self.show_banner("БОЙ НАЧАЛСЯ!", color.orange)
        elif self.phase == 'ACTIVE' and self.round_timer <= 0:
            self.on_round_end(player_won=False)
        elif self.phase == 'END' and self.round_timer <= 0:
            self.start_round()

        p = self.player
        p.update_physics(freeze_time=(self.phase == 'FREEZE'), locked_ui=self.buy_menu.enabled)
        if held_keys['left mouse'] and WeaponCatalog.ITEMS[p.current_key]['auto']:
            p.fire(self)

        for bot in self.bots:
            bot.update_ai(p, self)

        self.scope_h.enabled = p.is_scoped
        self.scope_v.enabled = p.is_scoped
        for line in self.crosshair:
            line.enabled = not p.is_scoped

        gap = 0.011 + Vec2(p.velocity.x, p.velocity.z).length() * 0.0028 + (0.025 if not p.grounded else 0) + p.spray_index * 0.0015
        self.crosshair[0].x = -gap
        self.crosshair[1].x = gap
        self.crosshair[2].y = gap
        self.crosshair[3].y = -gap

        mins = int(max(0, self.round_timer) // 60)
        secs = int(max(0, self.round_timer) % 60)
        self.top_hud.text = f"T {self.t_score} : {self.ct_score} CT  |  {'FREEZE' if self.phase == 'FREEZE' else f'{mins:02d}:{secs:02d}'}"
        self.hp_hud.text = f"HP: {p.hp}   AP: {p.armor}{'+' if p.has_helmet else ''}"
        self.hp_hud.color = color.red if p.hp <= 30 else color.white
        self.money_hud.text = f"${p.money}  [B] Магазин"

        w = WeaponCatalog.ITEMS[p.current_key]
        mag, res = p.ammo[p.current_key]
        self.ammo_hud.text = "ПЕРЕЗАРЯДКА..." if p.is_reloading else f"{w['name']}  |  {mag} / {res}"
        g = p.inventory['grenades']
        self.grenade_hud.text = f"[Q] Flash:{g.get('flash',0)} | [X] Molotov:{g.get('molotov',0)} | [C] Smoke:{g.get('smoke',0)} | [T] HE:{g.get('he',0)}"


gm = GameManager()

def input(key):
    if not gm.started:
        return
    p = gm.player
    # Бинды оружия и гранат как в CS2
    if key == '1':
        p.equip(p.inventory['primary'])
    elif key == '2':
        p.equip(p.inventory['secondary'])
    elif key == '3':
        p.equip(p.inventory['melee'])
    elif key == 'q' and p.inventory['grenades'].get('flash', 0) > 0:
        p.equip('flash')
    elif key == 'x' and p.inventory['grenades'].get('molotov', 0) > 0:
        p.equip('molotov')
    elif key == 'c' and p.inventory['grenades'].get('smoke', 0) > 0:
        p.equip('smoke')
    elif key == 't' and p.inventory['grenades'].get('he', 0) > 0:
        p.equip('he')
    elif key == 'r':
        p.reload()
    elif key == 'f':
        p.inspect_weapon()
    elif key == 'b':
        gm.buy_menu.toggle()
    elif key == 'f1':
        p.money = 16000
        gm.show_banner("Баланс пополнен до $16000", color.green)
    elif key == 'left mouse down' and not WeaponCatalog.ITEMS[p.current_key]['auto']:
        p.fire(gm, right_click=False)
    elif key == 'right mouse down':
        if p.current_key == 'awp':
            p.set_scope(not p.is_scoped)
        elif p.current_key in ('knife', 'flash', 'molotov', 'smoke', 'he'):
            p.fire(gm, right_click=True)
    elif key == 'escape':
        if gm.buy_menu.enabled:
            gm.buy_menu.toggle(force=False)
        else:
            mouse.locked = False
            gm.hud_root.enabled = False
            gm.started = False
            gm.main_menu.enabled = True

def update():
    gm.update()

app.run()