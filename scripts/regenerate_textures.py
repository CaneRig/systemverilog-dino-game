import os
from pathlib import Path
import dataclasses
import subprocess

PROJ_PTH = Path(__file__).parent.parent.resolve()
SPRITE_SRC_PTH = PROJ_PTH / 'model/sprites'
SPRITE_DST_PTH = PROJ_PTH / 'rtl/renderer/textures'

SCRIPT_PTH = PROJ_PTH / 'scripts/sprite_gen.py'

@dataclasses.dataclass
class Entry:
    src: Path
    dst: Path
    module: str
    sources: list[str]


entries = [
    Entry(
        'dino', '', 'dino',
        [
            'dino_stand.png', 'dino_blink.png', 'dino_run_1.png', 'dino_run_2.png', 'dino_ahui.png' 
        ]
    ),
    Entry(
        'numbers', '', 'numbers',
        [
            '0.png', '1.png', '2.png', '3.png', '4.png', '5.png', '6.png', '7.png', '8.png', '9.png', 'H.png', 'I.png'
        ]
    )
]

if __name__ == '__main__':
    for e in entries:
        # python3 sprite_gen.py run0.png run1.png run2.png -o out -n dino  
        sources = [SPRITE_SRC_PTH / i for i in e.sources]

        args = [
            'python', SCRIPT_PTH, *sources, '-o', SPRITE_DST_PTH / e.dst, '-n', e.module
        ]

        print('Executing: ', *args)
        p = subprocess.run(args)