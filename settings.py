import json
import os
from ursina import window, camera

CONFIG_PATH = 'config.json'

DEFAULT_SETTINGS = {
    'resolution': [1280, 960],
    'fullscreen': False,
    'aspect_mode': '4:3_stretch',  # '16:9' или '4:3_stretch'
    'shadows': True,
    'render_distance': 250,
    'sensitivity': 42.0,
    'zoom_sensitivity': 18.0,
    'invert_y': False,
    'com_port': 'COM3',
    'com_baud': 115200,
    'keybinds': {
        'forward': 'w',
        'backward': 's',
        'left': 'a',
        'right': 'd',
        'jump': 'space',
        'jump_wheel': 'scroll up',
        'crouch': 'left control',
        'walk': 'left shift',
        'reload': 'r',
        'inspect': 'f',
        'buy': 'b',
    }
}


class SettingsManager:
    def __init__(self):
        self.data = json.loads(json.dumps(DEFAULT_SETTINGS))
        self.load()

    def load(self):
        if os.path.exists(CONFIG_PATH):
            try:
                with open(CONFIG_PATH, 'r', encoding='utf-8') as f:
                    loaded = json.load(f)
                    for k, v in loaded.items():
                        if isinstance(v, dict) and k in self.data:
                            self.data[k].update(v)
                        else:
                            self.data[k] = v
            except Exception:
                pass
        self.save()

    def save(self):
        with open(CONFIG_PATH, 'w', encoding='utf-8') as f:
            json.dump(self.data, f, indent=4, ensure_ascii=False)

    def apply_graphics(self, in_match=False):
        res = self.data['resolution']
        window.size = (res[0], res[1])
        window.fullscreen = self.data['fullscreen']
        camera.clip_plane_far = self.data['render_distance']

        # В меню держим родное соотношение окна, чтобы кнопки не обрезались
        if in_match and self.data['aspect_mode'] == '4:3_stretch':
            camera.aspect_ratio = 4.0 / 3.0
        else:
            camera.aspect_ratio = res[0] / float(res[1])
        camera.fov = 90