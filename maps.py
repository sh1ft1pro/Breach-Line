import os
from ursina import Entity, Vec3, DirectionalLight, AmbientLight, color, destroy


def rgb255(r, g, b, a=255):
    return color.rgba(r / 255.0, g / 255.0, b / 255.0, a / 255.0)


class MapBuilder:
    SUPPORTED_MAPS = [
        'Dust 2 (Mid & Site A)',
        'Mirage',
        'Inferno',
        'Cobblestone',
        'Cache',
        'Overpass',
        'Nuke',
        'Train'
    ]

    def __init__(self):
        self.map_root = None

    def clear(self):
        if self.map_root:
            destroy(self.map_root)
            self.map_root = None

    def load_map(self, map_name, enable_shadows=True):
        self.clear()
        self.map_root = Entity()

        sun = DirectionalLight(parent=self.map_root, shadows=enable_shadows)
        sun.look_at(Vec3(1.2, -2.5, 0.85))
        sun.color = rgb255(255, 240, 210)
        AmbientLight(parent=self.map_root, color=rgb255(135, 145, 165, 240))

        # Небо
        Entity(parent=self.map_root, model='sphere', scale=-450, color=rgb255(78, 124, 178), unlit=True)

        slug = map_name.split(' ')[0].lower()
        ext_path = f'assets/models/map_{slug}.glb'
        if os.path.exists(ext_path):
            Entity(parent=self.map_root, model=ext_path, collider='mesh')
            return

        # Разные цветовые палитры под выбранную карту
        themes = {
            'Dust': (rgb255(194, 168, 126), rgb255(212, 192, 156), rgb255(145, 96, 48)),
            'Mirage': (rgb255(186, 166, 138), rgb255(218, 184, 142), rgb255(132, 88, 52)),
            'Inferno': (rgb255(142, 134, 124), rgb255(196, 152, 118), rgb255(120, 74, 42)),
            'Cobblestone': (rgb255(118, 122, 116), rgb255(148, 152, 146), rgb255(110, 76, 48)),
            'Cache': (rgb255(124, 128, 126), rgb255(162, 168, 164), rgb255(68, 92, 72)),
            'Overpass': (rgb255(115, 118, 122), rgb255(168, 172, 176), rgb255(58, 98, 132)),
            'Nuke': (rgb255(108, 114, 122), rgb255(188, 194, 202), rgb255(48, 86, 138)),
            'Train': (rgb255(98, 102, 108), rgb255(144, 148, 154), rgb255(142, 54, 48)),
        }
        key = map_name.split(' ')[0]
        c_floor, c_wall, c_crate = themes.get(key, themes['Dust'])
        c_trim = rgb255(96, 86, 74)
        c_metal = rgb255(62, 70, 78)

        # Пол с правильным масштабом плитки (texture_scale устраняет размытие!)
        Entity(
            parent=self.map_root,
            model='plane',
            scale=(64, 1, 104),
            texture='white_cube',
            texture_scale=(32, 52),
            color=c_floor,
            collider='box'
        )

        # Периметр стен с кирпичной кладкой нормального масштаба
        perim = [
            ((0, 4.5, 52), (64, 9, 2), (16, 3)),
            ((0, 4.5, -52), (64, 9, 2), (16, 3)),
            ((32, 4.5, 0), (2, 9, 104), (26, 3)),
            ((-32, 4.5, 0), (2, 9, 104), (26, 3)),
        ]
        for pos, sc, t_sc in perim:
            Entity(parent=self.map_root, model='cube', position=pos, scale=sc, texture='brick', texture_scale=t_sc, color=c_wall, collider='box')
            # Карниз сверху стены для объёма
            Entity(parent=self.map_root, model='cube', position=(pos[0], 9.15, pos[2]), scale=(sc[0] + 0.3, 0.35, sc[2] + 0.3), color=c_trim)

        # Внутренние стены (Мид / Лонг / Плент А)
        inner_walls = [
            ((-14, 3.8, -12), (2.2, 7.6, 34), (9, 2)),
            ((14, 3.8, 12), (2.2, 7.6, 34), (9, 2)),
            ((-4.6, 2.5, 0), (5.2, 5.0, 1.0), (2, 2)),
            ((4.6, 2.5, 0), (5.2, 5.0, 1.0), (2, 2)),
        ]
        for pos, sc, t_sc in inner_walls:
            Entity(parent=self.map_root, model='cube', position=pos, scale=sc, texture='brick', texture_scale=t_sc, color=c_wall, collider='box')
            Entity(parent=self.map_root, model='cube', position=(pos[0], 0.3, pos[2]), scale=(sc[0] + 0.16, 0.6, sc[2] + 0.16), color=c_trim)

        # Простреливаемые ворота на Миду (Double Doors)
        Entity(parent=self.map_root, model='cube', position=(-1.15, 2.1, 0), scale=(0.16, 4.2, 1.45), rotation_y=26, color=c_metal, collider='box')
        Entity(parent=self.map_root, model='cube', position=(1.15, 2.1, 0), scale=(0.16, 4.2, 1.45), rotation_y=-24, color=c_metal, collider='box')
        Entity(parent=self.map_root, model='cube', position=(0, 5.2, 0), scale=(14.4, 0.55, 1.3), color=c_trim)

        # Ящики с окантовкой (чтобы не выглядели как голые кубы)
        crates = [
            ((0, 0.85, -14), (2.6, 1.7, 2.6)),
            ((0, 2.2, -14.6), (1.4, 1.0, 1.4)),
            ((22, 1.0, 28), (3.0, 2.0, 3.0)),
            ((25, 1.0, 25), (2.4, 2.0, 2.4)),
            ((19, 0.65, 31), (2.2, 1.3, 2.2)),
            ((-8, 1.0, -32), (3.2, 2.0, 2.2)),
            ((8, 1.0, -32), (3.2, 2.0, 2.2)),
            ((-8, 1.0, 32), (3.2, 2.0, 2.2)),
            ((6, 1.0, 34), (2.5, 2.0, 2.5)),
        ]
        for pos, sc in crates:
            box = Entity(parent=self.map_root, model='cube', position=pos, scale=sc, texture='white_cube', color=c_crate, collider='box')
            Entity(parent=box, model='cube', position=(0, 0.46, 0), scale=(1.02, 0.08, 1.02), color=c_trim)
            Entity(parent=box, model='cube', position=(0, -0.46, 0), scale=(1.02, 0.08, 1.02), color=c_trim)

        # Возвышенность на пленте А с пандусом
        Entity(parent=self.map_root, model='cube', position=(23, 0.75, 36), scale=(14, 1.5, 10), texture='white_cube', texture_scale=(4, 3), color=c_trim, collider='box')
        Entity(parent=self.map_root, model='cube', position=(13.5, 0.38, 36), scale=(5.5, 0.75, 4.0), rotation_z=-15, color=c_floor, collider='box')