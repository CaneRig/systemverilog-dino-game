import os
from pathlib import Path
import dataclasses
import subprocess
from itertools import chain

PROJ_PTH = Path(__file__).parent.parent.resolve()
SPRITE_SRC_PTH = PROJ_PTH / 'model/sprites'
SPRITE_DST_PTH = PROJ_PTH / 'rtl/renderer/textures'

SPRITE_DST_PTH.mkdir(exist_ok=True)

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
            'dino_stand.png', 'dino_blink.png', 'dino_run_1.png', 'dino_run_2.png', 'dino_duck_1.png', 'dino_duck_2.png', 'dino_ahui.png' 
        ]
    ),
    Entry(
        'number', '', 'number',
        [
            '0.png', '1.png', '2.png', '3.png', '4.png', '5.png', '6.png', '7.png', '8.png', '9.png', 'H.png', 'I.png'
        ]
    ),
    Entry(
        'moon', '', 'moon',
        [
            '0.png', '1.png', '2.png', '3.png', '4.png', '5.png', '6.png', '7.png'
        ]
    ),
    Entry(
        'horizon', '', 'horizon',
        [
            'flat.png', 'single.png', 'up-down.png', 'up-up.png'
        ]
    ),
    Entry(
        'ptero', '', 'ptero',
        [
            'ptero_1.png', 'ptero_2.png'
        ]
    ),
    Entry(
        'star', '', 'star',
        [
            '0.png', '1.png', '2.png'
        ]
    ),
]


if __name__ == '__main__':
    for e in entries:
        # python3 sprite_gen.py run0.png run1.png run2.png -o out -n dino  
        sources = [SPRITE_SRC_PTH / e.src / i for i in e.sources]

        for i in sources:
            if not i.exists():
                raise FileNotFoundError(f'File not exists: \"{i}\"')

        args = [
            'python', SCRIPT_PTH, *sources, '-o', SPRITE_DST_PTH / e.dst, '-n', f'tex_{e.module}'
        ]

        print('Executing: ', *args)
        p = subprocess.run(args)
        
    def clean_file(i):
        if i.is_file(follow_symlinks=False):
            print(f'Removing: {i}')
            i.unlink()

    print('Cleanup:')
    for i in chain( SPRITE_DST_PTH.glob('*.json'), 
                    SPRITE_DST_PTH.glob('*.png')):
        clean_file(i)