"""Baixa do Poly Haven (CC0) os céus, plantas e texturas usados por cena_blender.py.

Uso: python3 baixar_assets.py PASTA_ASSETS   (cerca de 190 MB)
"""
import json, os, sys, urllib.request
UA = {'User-Agent': 'wedding-scene-render/1.0'}
OUT = sys.argv[1]
def get(url): return urllib.request.urlopen(urllib.request.Request(url, headers=UA)).read()
def api(i): return json.loads(get(f"https://api.polyhaven.com/files/{i}"))
def save(url, path):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    if os.path.exists(path): return 0
    data = get(url); open(path, 'wb').write(data); return len(data)
total = 0
MODELS = {'island_tree_02': '1k', 'shrub_02': '1k', 'shrub_03': '1k', 'shrub_04': '1k', 'grass_medium_02': '1k',
          'grass_bermuda_01': '1k', 'celandine_01': '1k', 'dandelion_01': '1k', 'tree_stump_01': '1k'}
for m, res in MODELS.items():
    f = api(m)['blend'][res]['blend']; d = os.path.join(OUT, 'models', m)
    total += save(f['url'], os.path.join(d, f"{m}.blend"))
    for rel, inc in f.get('include', {}).items(): total += save(inc['url'], os.path.join(d, rel))
    print('model', m, flush=True)
TEX = ['leafy_grass', 'wood_floor_deck', 'rough_wood', 'hessian_230', 'rough_linen']
for t in TEX:
    f = api(t)
    for key, name in [('Diffuse', 'diff'), ('nor_gl', 'nor'), ('Rough', 'rough')]:
        if key in f: total += save(f[key]['2k']['jpg']['url'], os.path.join(OUT, 'tex', t, f"{name}.jpg"))
    print('tex', t, sorted(f.keys()), flush=True)
for h in ['spaichingen_hill', 'bryanston_park_sunrise']:
    total += save(api(h)['hdri']['4k']['hdr']['url'], os.path.join(OUT, 'hdri', f"{h}.hdr")); print('hdri', h, flush=True)
print('downloaded MB', round(total / 1e6, 1))
