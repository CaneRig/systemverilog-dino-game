import os
from pathlib import Path
import dataclasses
import subprocess
from itertools import chain
import argparse
import json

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

    def get_src_path(self) -> Path:
        return SPRITE_SRC_PTH / self.src 
    
    def get_dst_path(self) -> Path:
        return SPRITE_DST_PTH / self.dst

    def get_sources(self) -> list[Path]:
        return [(self.get_src_path() / i).absolute() for i in self.sources]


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


def args_list():
    ls = []
    for e in entries:
        js = dataclasses.asdict(e)
        js = {
            'src': e.get_src_path(),
            'dst': e.get_dst_path(),
            'module': f'tex_{e.module}',
            'sources': e.get_sources()
        }
        js['sources'] = e.get_sources()
        
        ls.append(js)
    js = json.dumps(ls, indent=3, default=str)
    print(js)

def args_clean():
    def rm_tree(f: Path):
        if f.is_file(follow_symlinks=False):
            print(f'Removing: {f}')
            f.unlink()
        else:
            for c in f.iterdir():
                rm_tree(c)
            print(f'Removing: {f}')
            f.rmdir()

    rm_tree(SPRITE_DST_PTH)

def main():
    parser = argparse.ArgumentParser()

    parser.add_argument('--clean', action='store_true', help='Remove previous textures')
    parser.add_argument('-l', '--list', action='store_true', help='List registered textures')

    args = parser.parse_args()

    if args.list:
        args_list()
        return

    if args.clean:
        args_clean()
    SPRITE_DST_PTH.mkdir(exist_ok=True)

    for e in entries:
        # python3 sprite_gen.py run0.png run1.png run2.png -o out -n dino  
        sources = e.get_sources()

        for i in sources:
            if not i.exists():
                raise FileNotFoundError(f'File not exists: \"{i}\"')

        args = [
            'python', SCRIPT_PTH, *sources, '-o', e.get_dst_path(), '-n', f'tex_{e.module}'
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


if __name__ == '__main__':
    main()