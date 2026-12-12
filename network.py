import socket
import struct
import threading
import time

try:
    import serial
    HAS_SERIAL = True
except ImportError:
    HAS_SERIAL = False


class RadioAndLanBridge:
    """
    Сетевой мост:
    1) RADIO_SERIAL: ПК (115200 бод) <-> Arduino (Serial/Serial1) <-> Радиомодуль HC-12 (9600 бод)
    2) LAN_HOST / LAN_CLIENT: Резервный UDP-режим по локальной сети
    """
    HEADER = b'\xAA\x55'
    PACKET_SIZE = 16

    def __init__(self):
        self.mode = 'OFFLINE'
        self.active = False
        self.ser = None
        self.sock = None
        self.peer_addr = None

        self.remote_pos = [0.0, 0.5, 38.0]
        self.remote_yaw = 180.0
        self.remote_crouch = False
        self.remote_alive = True
        self.remote_team = 'CT'

        self.events = []
        self.lock = threading.Lock()
        self.last_rx_time = 0.0

    def connect_radio(self, port='COM3', baud=115200):
        if not HAS_SERIAL:
            return False, "Ошибка: не установлен pyserial (pip install pyserial)"
        self.disconnect()
        try:
            self.ser = serial.Serial(port, int(baud), timeout=0.01, write_timeout=0.05)
            # Ждём перезагрузку Arduino Leonardo/Mega и настройку AT+C001
            time.sleep(1.5)
            self.ser.reset_input_buffer()
            self.ser.reset_output_buffer()
            self.mode = 'RADIO_SERIAL'
            self.active = True
            threading.Thread(target=self._serial_loop, daemon=True).start()
            return True, f"Радиомост активен: {port} @ {baud} бод"
        except Exception as e:
            return False, f"Ошибка COM-порта: {e}"

    def connect_lan_host(self, port=27015):
        self.disconnect()
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.bind(('0.0.0.0', port))
            self.sock.setblocking(False)
            self.mode = 'LAN_HOST'
            self.active = True
            threading.Thread(target=self._udp_loop, daemon=True).start()
            return True, f"LAN Хост запущен (порт {port})"
        except Exception as e:
            return False, str(e)

    def connect_lan_client(self, ip, port=27015):
        self.disconnect()
        try:
            self.peer_addr = (ip, port)
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            self.sock.setblocking(False)
            self.mode = 'LAN_CLIENT'
            self.active = True
            threading.Thread(target=self._udp_loop, daemon=True).start()
            return True, f"Подключение к {ip}:{port}"
        except Exception as e:
            return False, str(e)

    def disconnect(self):
        self.active = False
        if self.ser:
            try:
                self.ser.close()
            except Exception:
                pass
            self.ser = None
        if self.sock:
            try:
                self.sock.close()
            except Exception:
                pass
            self.sock = None
        self.mode = 'OFFLINE'

    def send_player_state(self, pos, yaw, crouch, alive, team='T'):
        if not self.active:
            return
        flags = (1 if crouch else 0) | ((1 if alive else 0) << 1) | ((1 if team == 'CT' else 0) << 2)
        # 16 байт: Header(2) + Type(1) + X,Y,Z(12? нет: h=2байта -> 2+1+4+4+4+2+1 = 18? Делаем ровно 16 байт!)
        # Используем int16 (умножаем координаты на 100, точность 1 см!) -> 2+1+2+2+2+2+1+4pad = 16 байт!
        ix = max(-32000, min(32000, int(pos.x * 100)))
        iy = max(-32000, min(32000, int(pos.y * 100)))
        iz = max(-32000, min(32000, int(pos.z * 100)))
        iyaw = int(yaw) % 360
        pkt = struct.pack('<2sBhhhhB4x', self.HEADER, 1, ix, iy, iz, iyaw, flags)
        self._raw_send(pkt)

    def send_hit(self, damage, is_headshot):
        if not self.active:
            return
        pkt = struct.pack('<2sBBB11x', self.HEADER, 2, min(255, int(damage)), 1 if is_headshot else 0)
        self._raw_send(pkt)

    def _raw_send(self, pkt):
        try:
            if self.mode == 'RADIO_SERIAL' and self.ser and self.ser.is_open:
                self.ser.write(pkt)
                self.ser.flush()
            elif self.mode in ('LAN_HOST', 'LAN_CLIENT') and self.peer_addr:
                self.sock.sendto(pkt, self.peer_addr)
        except Exception:
            pass

    def _serial_loop(self):
        rx_buf = bytearray()
        while self.active:
            try:
                if self.ser and self.ser.in_waiting > 0:
                    chunk = self.ser.read(self.ser.in_waiting)
                    if chunk:
                        rx_buf.extend(chunk)
                        if len(rx_buf) > 128:
                            del rx_buf[:-32]
                        while len(rx_buf) >= self.PACKET_SIZE:
                            idx = rx_buf.find(self.HEADER)
                            if idx == -1:
                                rx_buf.clear()
                                break
                            if idx > 0:
                                del rx_buf[:idx]
                            if len(rx_buf) < self.PACKET_SIZE:
                                break
                            pkt = bytes(rx_buf[:self.PACKET_SIZE])
                            del rx_buf[:self.PACKET_SIZE]
                            self._parse_packet(pkt)
                else:
                    time.sleep(0.005)
            except Exception:
                time.sleep(0.01)

    def _udp_loop(self):
        while self.active:
            try:
                data, addr = self.sock.recvfrom(64)
                if self.peer_addr is None:
                    self.peer_addr = addr
                if len(data) >= self.PACKET_SIZE and data[:2] == self.HEADER:
                    self._parse_packet(data[:self.PACKET_SIZE])
            except BlockingIOError:
                time.sleep(0.005)
            except Exception:
                time.sleep(0.01)

    def _parse_packet(self, pkt):
        self.last_rx_time = time.time()
        ptype = pkt[2]
        if ptype == 1:
            _, _, ix, iy, iz, iyaw, flags = struct.unpack('<2sBhhhhB4x', pkt)
            with self.lock:
                self.remote_pos = [ix / 100.0, iy / 100.0, iz / 100.0]
                self.remote_yaw = float(iyaw)
                self.remote_crouch = bool(flags & 1)
                self.remote_alive = bool((flags >> 1) & 1)
                self.remote_team = 'CT' if (flags >> 2) & 1 else 'T'
        elif ptype == 2:
            _, _, dmg, is_hs = struct.unpack('<2sBBB11x', pkt)
            with self.lock:
                self.events.append(('HIT', dmg, bool(is_hs)))