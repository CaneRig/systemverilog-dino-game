import os
from pathlib import Path
import dataclasses
import subprocess
from itertools import chain
import argparse
import json
import math
import re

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
            'stand.png', 'blink.png', 'run_1.png', 'run_2.png', 'duck_1.png', 'duck_2.png', 'ahui.png' 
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
            'flat.png', 'single.png', 'up_down.png', 'up_up.png'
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


def generate_enum(entry: Entry):
    width = int(math.ceil(math.log2(len(entry.sources))))

    if width == 1:
        return '' # signle image, skip
    
    type = 'logic'
    name = f'TEX_ANIM_{entry.module.upper()}'

    sources = []
    rule = r'[a-zA-Z0-9_]+'
    for i in entry.sources:
        j = str(i).split('.')[0]
        if not re.fullmatch(rule, j):
            raise Exception(f'File from {entry.module}: \"{i}\" has invalid name')
        
        sources.append(f'{j.upper()}')
    
    mlen = max(map(len, sources))
    for i, v in enumerate(sources):
        sources[i] = f'{v}{' '*(mlen - len(v))} = {width}\'d{i}'

    content = [f'{name}_{i}' for i in sources]

    if width == 2:
        pass # we can get with the single wire
    else:
        type += f'[{width}: 0]'
    
    code = f'''
    typedef enum {type} {{
        {',\n        '.join(content)}
    }} {name};
    '''

    return code
# typedef enum logic {  } name; 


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

        print(generate_enum(e))
    js = json.dumps(ls, indent=3, default=str)
    # print(js)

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