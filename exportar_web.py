"""Converte os assets do Poly Haven (baixados por baixar_assets.py) para a cena 3D do navegador.

Uso:
  Blender -b --python exportar_web.py -- --assets PASTA_ASSETS --out assets

Gera em --out:
  arvore-glb.txt         árvore com folhas reduzidas, em base64 (leve o bastante para celular)
  plantas-glb.txt        arbustos, tufos de grama e flores do campo, em base64
  ceu-<horario>.jpg      fundo 4096×2048 já com tom de tela
  luz-<horario>-hdr.txt  mapa de luz 1024×512 para iluminação, em base64
  <material>-diff/nor/rough.jpg  texturas 1024 px de gramado, tablado, madeira, juta e linho
"""
import argparse
import os
import random
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Vector

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument('--assets', required=True)
ap.add_argument('--out', required=True)
args = ap.parse_args(argv)
A, OUT = args.assets, os.path.abspath(args.out)
os.makedirs(OUT, exist_ok=True)
rnd = random.Random(3)
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene


def append(name, filt):
    path = os.path.join(A, 'models', name, f'{name}.blend')
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = [n for n in src.objects if filt(n)]
    objs = [o for o in dst.objects if o]
    tex = os.path.join(A, 'models', name, 'textures')
    for o in objs:
        for sl in o.material_slots:
            for n in (sl.material.node_tree.nodes if sl.material else []):
                if n.type == 'TEX_IMAGE' and n.image and not os.path.exists(bpy.path.abspath(n.image.filepath)):
                    cand = os.path.join(tex, os.path.basename(n.image.filepath))
                    if os.path.exists(cand):
                        n.image.filepath = cand
                        n.image.reload()
        scene.collection.objects.link(o)
        o.location = (0, 0, 0)
        o.rotation_euler = (0, 0, 0)
    return objs


def img_pixels(im):
    w, h = im.size
    a = np.empty(w * h * 4, dtype=np.float32)
    im.pixels.foreach_get(a)
    return a.reshape(h, w, 4)


def rgba_image(name, diff, alpha):
    """Junta cor e transparência numa imagem só (o glTF lê a transparência do canal alfa)."""
    d, a = img_pixels(diff), img_pixels(alpha)
    if a.shape != d.shape:
        alpha.scale(diff.size[0], diff.size[1])
        a = img_pixels(alpha)
    d[:, :, 3] = a[:, :, 0]
    im = bpy.data.images.new(name, diff.size[0], diff.size[1], alpha=True)
    im.pixels.foreach_set(d.ravel())
    im.filepath_raw = os.path.join(bpy.app.tempdir, name + '.png')
    im.file_format = 'PNG'
    im.save()
    return im


def rebuild(mat):
    """Troca o material do Poly Haven por um Principled simples que o exportador glTF entende."""
    if mat.get('_ok'):
        return
    imgs = {}
    for n in mat.node_tree.nodes:
        if n.type == 'TEX_IMAGE' and n.image:
            nm = n.image.name.lower()
            if 'dry' in nm or 'mask' in nm:
                continue
            for key in ('alpha', 'diff', 'rough', 'nor'):
                if key in nm and key not in imgs:
                    imgs[key] = n.image
    nt = mat.node_tree
    nt.nodes.clear()
    out = nt.nodes.new('ShaderNodeOutputMaterial')
    b = nt.nodes.new('ShaderNodeBsdfPrincipled')
    nt.links.new(b.outputs[0], out.inputs['Surface'])

    def tex(im, noncolor=False):
        t = nt.nodes.new('ShaderNodeTexImage')
        t.image = im
        if noncolor:
            im.colorspace_settings.name = 'Non-Color'
        return t

    if 'diff' in imgs:
        if 'alpha' in imgs:
            t = tex(rgba_image(mat.name + '_rgba', imgs['diff'], imgs['alpha']))
            nt.links.new(t.outputs['Alpha'], b.inputs['Alpha'])
        else:
            t = tex(imgs['diff'])
        nt.links.new(t.outputs['Color'], b.inputs['Base Color'])
    if 'rough' in imgs:
        nt.links.new(tex(imgs['rough'], True).outputs['Color'], b.inputs['Roughness'])
    if 'nor' in imgs:
        nm = nt.nodes.new('ShaderNodeNormalMap')
        nt.links.new(tex(imgs['nor'], True).outputs['Color'], nm.inputs['Color'])
        nt.links.new(nm.outputs['Normal'], b.inputs['Normal'])
    b.inputs['Specular IOR Level'].default_value = 0.3
    mat['_ok'] = True


def export(path, objs):
    bpy.ops.object.select_all(action='DESELECT')
    for o in objs:
        o.select_set(True)
        for sl in o.material_slots:
            if sl.material:
                rebuild(sl.material)
    kw = dict(filepath=path, export_format='GLB', use_selection=True, export_apply=True, export_yup=True,
              export_texcoords=True, export_normals=True, export_materials='EXPORT')
    try:
        bpy.ops.export_scene.gltf(**kw, export_image_format='WEBP', export_image_quality=82)
    except TypeError:
        bpy.ops.export_scene.gltf(**kw)
    print('salvo', path, round(os.path.getsize(path) / 1e6, 2), 'MB', flush=True)
    for o in objs:
        bpy.data.objects.remove(o)


# ---------------------------------------------------------------- árvore com folhas reduzidas
tree = append('island_tree_02', lambda n: n == 'island_tree_02_LOD1')[0]
tree.name = 'arvore'
bm = bmesh.new()
bm.from_mesh(tree.data)
bm.faces.ensure_lookup_table()
seen, drop = set(), []
for f in bm.faces:
    if f.index in seen or f.material_index == 0:
        continue
    island, stack = [], [f]
    seen.add(f.index)
    while stack:
        g = stack.pop()
        island.append(g)
        for e in g.edges:
            for h in e.link_faces:
                if h.index not in seen:
                    seen.add(h.index)
                    stack.append(h)
    keep = 0.34 if f.material_index == 1 else 0.55
    if rnd.random() > keep:
        drop.extend(island)
    elif f.material_index == 1:
        verts = {v for g in island for v in g.verts}
        c = sum((v.co for v in verts), Vector()) / len(verts)
        for v in verts:
            v.co = c + (v.co - c) * 1.45
bmesh.ops.delete(bm, geom=drop, context='FACES')
bm.to_mesh(tree.data)
bm.free()
print('árvore: vértices', len(tree.data.vertices), 'faces', len(tree.data.polygons))
export(os.path.join(OUT, 'arvore.glb'), [tree])

# ---------------------------------------------------------------- arbustos, grama e flores
plants = []
plants += append('shrub_02', lambda n: n.endswith('_LOD2'))
plants += append('shrub_03', lambda n: n.endswith('_LOD2'))
plants += append('shrub_04', lambda n: n.endswith('_LOD2'))
plants += append('grass_bermuda_01', lambda n: n.startswith('grass_bermuda_01_') and 'geometry' not in n and ('small' in n or 'medium' in n))
plants += append('celandine_01', lambda n: n.endswith('_LOD2') and 'geonodes' not in n)
plants += append('dandelion_01', lambda n: n.endswith('_LOD3'))
for o in plants:
    o.name = o.name.replace('_LOD2', '').replace('_LOD3', '')
print('plantas:', [o.name for o in plants])
export(os.path.join(OUT, 'plantas.glb'), plants)


# ---------------------------------------------------------------- texturas do cenário (1024 px)
def save_jpg(arr, path, q=85):
    h, w = arr.shape[:2]
    im = bpy.data.images.new('tmp', w, h)
    im.pixels.foreach_set(np.ascontiguousarray(arr, dtype=np.float32).ravel())
    im.filepath_raw = path
    im.file_format = 'JPEG'
    scene.render.image_settings.quality = q
    im.save()
    bpy.data.images.remove(im)


def texture(src, dst, recolor=None):
    for kind in ('diff', 'nor', 'rough'):
        im = bpy.data.images.load(os.path.join(A, 'tex', src, f'{kind}.jpg'))
        if kind != 'diff':
            im.colorspace_settings.name = 'Non-Color'
        im.scale(1024, 1024)
        px = img_pixels(im).copy()
        if kind == 'diff' and recolor:
            px[:, :, :3] = recolor(px[:, :, :3])
        save_jpg(np.clip(px, 0, 1), os.path.join(OUT, f'{dst}-{kind}.jpg'))
        bpy.data.images.remove(im)
    print('textura', dst, flush=True)


def green(rgb):
    lum = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    t = np.clip((lum - 0.15) / 0.4, 0, 1)[..., None]
    c0, c1 = np.array([0.19, 0.27, 0.13]), np.array([0.37, 0.48, 0.22])
    return (c0 + (c1 - c0) * t) * 0.82 + rgb * 0.18


def desat(s, v, tint=(1, 1, 1)):
    def f(rgb):
        lum = (rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32))[..., None]
        return (lum + (rgb - lum) * s) * v * np.array(tint, dtype=np.float32)
    return f


texture('leafy_grass', 'gramado', green)
texture('wood_floor_deck', 'tablado', desat(0.35, 1.6, (1.0, 0.95, 0.88)))
texture('rough_wood', 'madeira', desat(0.9, 1.08, (1.06, 1.0, 0.9)))
texture('hessian_230', 'juta', desat(0.9, 1.3, (1.04, 0.96, 0.84)))
texture('rough_linen', 'linho', desat(0.0, 1.12, (1.04, 1.02, 0.97)))

# ---------------------------------------------------------------- céu e luz
scene.view_settings.view_transform = 'Standard'
scene.view_settings.look = 'None'
scene.render.image_settings.file_format = 'JPEG'
scene.render.image_settings.quality = 84
for hdri, name in (('spaichingen_hill', 'tarde'), ('bryanston_park_sunrise', 'noite')):
    im = bpy.data.images.load(os.path.join(A, 'hdri', f'{hdri}.hdr'))
    w, h = im.size
    px = img_pixels(im)
    lum = px[:, :, :3].sum(axis=2)
    row, col = np.unravel_index(int(np.argmax(lum)), lum.shape)
    print(f'{name}: sol em u={col / w:.4f} v={row / h:.4f}', flush=True)
    scene.view_settings.exposure = 0.0 if name == 'tarde' else 0.6
    im.save_render(os.path.join(OUT, f'ceu-{name}.jpg'), scene=scene)
    im.scale(1024, 512)
    im.filepath_raw = os.path.join(OUT, f'luz-{name}.hdr')
    im.file_format = 'HDR'
    im.save()
    print('céu', name, flush=True)

# ---------------------------------------------------------------- binários viram texto (base64)
# A página carrega .txt: funciona no GitHub Pages (que comprime) e em hospedagens que só aceitam tipos comuns.
import base64
for f in ('arvore.glb', 'plantas.glb', 'luz-tarde.hdr', 'luz-noite.hdr'):
    src = os.path.join(OUT, f)
    with open(src, 'rb') as fh, open(os.path.join(OUT, f.replace('.', '-') + '.txt'), 'w') as out:
        out.write(base64.b64encode(fh.read()).decode())
    os.remove(src)
print('base64 ok', flush=True)
