import re
from pathlib import Path
import sys

ident = r'[a-zA-Z0-9_]+'
arith = r'[a-zA-Z0-9_\+\-\*\/]+'
arg_decl_type = r'[a-zA-Z0-9_]+|\[' + arith + r'\s*\:\s*' + arith + r'\]'
arg_decl = r'(input|output)\s*((?:' + arg_decl_type + r')*)?\s*(\b' + ident + r')\,?'


def process(s: str) -> tuple[str, list[tuple[str, str, str]]] | None:
    s += '\n'
    while (b:=s.find('//')) != -1:
        e = s.find('\n', b)
        s = s[:b] + s[e+1:]

    b = s.find('module')
    mname = re.search(r'module\s*(' + ident + r')', s[b:])
    if not mname:
        return None 
    
    if '#(' in s and s.find('#(') == s.find('(') - 1:
        s = s[s.find('#(') + 2 :]
        s = s[s.find(')') + 1 :]

    mname = mname.group(1)

    s_ = s[s.find('(', b)+1: s.find(');', b)].splitlines()

    ret = []

    for i in s_:
        if i:=i.strip():
            m = re.search(arg_decl, i)
            io, t, n = m.groups()
            ret.append((n, t, io))
    return (mname, ret)

p = sys.argv[1]

d = []

for i in Path(p).glob('**/**.sv'):
    i = i.absolute()
    print('IN ', i, flush=True)
    X = process(open(i).read())
    if X:
        print('-> ADD ', i)
        d.append(X)
    else:
        print('-> SKP ', i)

with open('.modules.txt', 'w') as f:
    for n, i in d:
        f.write('=' * 20 + f'{n:^30}' + '=' * 20 + '\n')
        for m, t, io in i:
            f.write(' '*5 + f'{m:20}; {t:45}; {io[:3]}\n')
        f.write('\n'*5)