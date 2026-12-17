"""Monta e renderiza o casamento ao ar livre (100 convidados) no Blender com Cycles.

Uso:
  Blender -b -noaudio --python cena_blender.py -- --assets PASTA_ASSETS --out PASTA_SAIDA [--shots geral-tarde,entrada-noite] [--res 100] [--samples 256]

PASTA_ASSETS é a pasta criada por baixar_assets.py (Poly Haven, CC0).
Eixos: X para a direita de quem entra, Y em direção ao altar, Z para cima. Medidas em metros.
"""
import argparse
import math
import os
import random
import sys

import bmesh
import bpy
import numpy as np
from mathutils import Euler, Matrix, Vector, noise

argv = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
ap = argparse.ArgumentParser()
ap.add_argument('--assets', required=True)
ap.add_argument('--out', required=True)
ap.add_argument('--shots', default='all')
ap.add_argument('--res', type=float, default=100)
ap.add_argument('--samples', type=int, default=256)
ap.add_argument('--grass', type=float, default=1.0, help='multiplicador da densidade da grama')
ap.add_argument('--save-blend', default='')
args = ap.parse_args(argv)
A = args.assets
os.makedirs(args.out, exist_ok=True)
rnd = random.Random(7)
R = rnd.uniform

bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
C = scene.collection


# ---------------------------------------------------------------- utilidades
def link(ob, coll=None):
    (coll or C).objects.link(ob)
    return ob


def new_coll(name, exclude=False):
    c = bpy.data.collections.new(name)
    C.children.link(c)
    if exclude:
        bpy.context.view_layer.layer_collection.children[name].exclude = True
    return c


def to_obj(name, bm, mats=(), coll=None, smooth=False):
    me = bpy.data.meshes.new(name)
    if smooth:
        for f in bm.faces:
            f.smooth = True
    bm.to_mesh(me)
    bm.free()
    for m in mats:
        me.materials.append(m)
    return link(bpy.data.objects.new(name, me), coll)


def bm_box(bm, size, loc=(0, 0, 0), rot=(0, 0, 0), mat=0):
    r = bmesh.ops.create_cube(bm, size=1.0)
    M = Matrix.Translation(loc) @ Euler(rot).to_matrix().to_4x4() @ Matrix.Diagonal((*size, 1))
    bmesh.ops.transform(bm, matrix=M, verts=r['verts'])
    for f in {f for v in r['verts'] for f in v.link_faces}:
        f.material_index = mat
    return r['verts']


def bm_cyl(bm, r1, r2, h, loc=(0, 0, 0), seg=24, rot=(0, 0, 0), mat=0, caps=True):
    r = bmesh.ops.create_cone(bm, cap_ends=caps, cap_tris=False, segments=seg, radius1=r1, radius2=r2, depth=h)
    M = Matrix.Translation(loc) @ Euler(rot).to_matrix().to_4x4()
    bmesh.ops.transform(bm, matrix=M, verts=r['verts'])
    for f in {f for v in r['verts'] for f in v.link_faces}:
        f.material_index = mat
    return r['verts']


def bevel(bm, w, seg=2):
    bmesh.ops.bevel(bm, geom=list(bm.edges), offset=w, segments=seg, profile=0.5, affect='EDGES', clamp_overlap=True)


def place(src, loc, rot=(0, 0, 0), scale=1.0, coll=None, name=None):
    o = src.copy()
    if name:
        o.name = name
    o.location = loc
    o.rotation_euler = rot
    o.scale = (scale,) * 3 if isinstance(scale, (int, float)) else scale
    return link(o, coll)


def look_at(ob, target):
    d = Vector(target) - ob.location
    ob.rotation_euler = d.to_track_quat('-Z', 'Y').to_euler()


def sock(coll, name, typ=None):
    for s in coll:
        if s.name == name and getattr(s, 'enabled', True) and not getattr(s, 'is_unavailable', False) and (typ is None or s.type == typ):
            return s
    raise KeyError(name)


# ---------------------------------------------------------------- materiais
def new_mat(name):
    m = bpy.data.materials.new(name)
    try:
        m.use_nodes = True
    except Exception:
        pass
    return m


def bsdf(m):
    return next(n for n in m.node_tree.nodes if n.type == 'BSDF_PRINCIPLED')


def setin(node, name, value):
    if name in node.inputs:
        node.inputs[name].default_value = value


def principled(name, color, rough=0.5, metal=0.0, **kw):
    m = new_mat(name)
    b = bsdf(m)
    b.inputs['Base Color'].default_value = (*color, 1)
    b.inputs['Roughness'].default_value = rough
    b.inputs['Metallic'].default_value = metal
    for k, v in kw.items():
        setin(b, k.replace('_', ' '), v)
    return m


def load_img(path, noncolor=False):
    im = bpy.data.images.load(path, check_existing=True)
    if noncolor:
        im.colorspace_settings.name = 'Non-Color'
    return im


def textured(name, tex, tile, tint=(1, 1, 1), rough_add=0.0, bump=0.25, proj='BOX', coord='Object', rot=0.0, spec=None, sat=1.0, val=1.0):
    """Material PBR do Poly Haven com projeção em caixa (dispensa UV)."""
    m = new_mat(name)
    nt, b = m.node_tree, bsdf(m)
    N, L = nt.nodes, nt.links
    tc = N.new('ShaderNodeTexCoord')
    mp = N.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (1 / tile,) * 3
    mp.inputs['Rotation'].default_value = (0, 0, rot)
    L.new(tc.outputs[coord], mp.inputs['Vector'])

    def img(f, nc):
        t = N.new('ShaderNodeTexImage')
        t.image = load_img(os.path.join(A, 'tex', tex, f), nc)
        t.projection = proj
        if proj == 'BOX':
            t.projection_blend = 0.3
        L.new(mp.outputs['Vector'], t.inputs['Vector'])
        return t

    d, r = img('diff.jpg', False), img('rough.jpg', True)
    if spec is not None:
        setin(b, 'Specular IOR Level', spec)
    mix = N.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    mix.blend_type = 'MULTIPLY'
    sock(mix.inputs, 'Factor', 'VALUE').default_value = 1
    col = d.outputs['Color']
    if sat != 1.0 or val != 1.0:
        hs = N.new('ShaderNodeHueSaturation')
        hs.inputs['Saturation'].default_value = sat
        hs.inputs['Value'].default_value = val
        L.new(col, hs.inputs['Color'])
        col = hs.outputs['Color']
    L.new(col, sock(mix.inputs, 'A', 'RGBA'))
    sock(mix.inputs, 'B', 'RGBA').default_value = (*tint, 1)
    L.new(sock(mix.outputs, 'Result', 'RGBA'), b.inputs['Base Color'])
    ra = N.new('ShaderNodeMath')
    ra.operation = 'ADD'
    ra.use_clamp = True
    ra.inputs[1].default_value = rough_add
    L.new(r.outputs['Color'], ra.inputs[0])
    L.new(ra.outputs[0], b.inputs['Roughness'])
    if bump:
        bw = N.new('ShaderNodeRGBToBW')
        bp = N.new('ShaderNodeBump')
        bp.inputs['Strength'].default_value = bump
        bp.inputs['Distance'].default_value = 0.01
        L.new(d.outputs['Color'], bw.inputs[0])
        L.new(bw.outputs[0], bp.inputs['Height'])
        L.new(bp.outputs['Normal'], b.inputs['Normal'])
    return m


def glass(name, color=(1, 1, 1), ior=1.5, rough=0.02):
    m = principled(name, color, rough)
    setin(bsdf(m), 'Transmission Weight', 1.0)
    setin(bsdf(m), 'IOR', ior)
    return m


def emissive(name, color, strength):
    m = principled(name, (1, 0.95, 0.85), 0.4)
    setin(bsdf(m), 'Emission Color', (*color, 1))
    setin(bsdf(m), 'Emission Strength', strength)
    return m


def wood_slice_mat():
    """Toco de madeira: casca nas laterais, anéis no topo."""
    m = new_mat('toco')
    nt, b = m.node_tree, bsdf(m)
    N, L = nt.nodes, nt.links
    geo = N.new('ShaderNodeNewGeometry')
    sep = N.new('ShaderNodeSeparateXYZ')
    L.new(geo.outputs['Normal'], sep.inputs[0])
    top = N.new('ShaderNodeMath')
    top.operation = 'GREATER_THAN'
    top.inputs[1].default_value = 0.6
    L.new(sep.outputs['Z'], top.inputs[0])
    tc = N.new('ShaderNodeTexCoord')
    wave = N.new('ShaderNodeTexWave')
    wave.wave_type = 'RINGS'
    wave.rings_direction = 'Z'
    wave.inputs['Scale'].default_value = 22
    wave.inputs['Distortion'].default_value = 2.5
    wave.inputs['Detail'].default_value = 3
    L.new(tc.outputs['Object'], wave.inputs['Vector'])
    ring = N.new('ShaderNodeValToRGB')
    ring.color_ramp.elements[0].color = (0.42, 0.27, 0.15, 1)
    ring.color_ramp.elements[1].color = (0.72, 0.55, 0.36, 1)
    L.new(wave.outputs['Fac'], ring.inputs[0])
    nz = N.new('ShaderNodeTexNoise')
    nz.inputs['Scale'].default_value = 9
    nz.inputs['Detail'].default_value = 8
    nz.inputs['Roughness'].default_value = 0.7
    mp = N.new('ShaderNodeMapping')
    mp.inputs['Scale'].default_value = (4, 4, 0.6)
    L.new(tc.outputs['Object'], mp.inputs['Vector'])
    L.new(mp.outputs['Vector'], nz.inputs['Vector'])
    bark = N.new('ShaderNodeValToRGB')
    bark.color_ramp.elements[0].color = (0.07, 0.05, 0.035, 1)
    bark.color_ramp.elements[1].color = (0.33, 0.25, 0.18, 1)
    L.new(nz.outputs['Fac'], bark.inputs[0])
    mix = N.new('ShaderNodeMix')
    mix.data_type = 'RGBA'
    L.new(top.outputs[0], sock(mix.inputs, 'Factor', 'VALUE'))
    L.new(bark.outputs['Color'], sock(mix.inputs, 'A', 'RGBA'))
    L.new(ring.outputs['Color'], sock(mix.inputs, 'B', 'RGBA'))
    L.new(sock(mix.outputs, 'Result', 'RGBA'), b.inputs['Base Color'])
    bp = N.new('ShaderNodeBump')
    bp.inputs['Strength'].default_value = 0.6
    L.new(nz.outputs['Fac'], bp.inputs['Height'])
    L.new(bp.outputs['Normal'], b.inputs['Normal'])
    b.inputs['Roughness'].default_value = 0.85
    return m


M = {
    'chair': principled('cadeira', (0.86, 0.85, 0.82), 0.3, Coat_Weight=0.15),
    'deck': textured('tablado', 'wood_floor_deck', 1.6, tint=(1.0, 0.94, 0.86), bump=0.3, sat=0.4, val=1.3, rough_add=0.25),
    'wood': textured('madeira', 'rough_wood', 1.2, tint=(1.1, 1.0, 0.86), bump=0.35),
    'wood_dark': textured('madeira_escura', 'rough_wood', 1.0, tint=(0.45, 0.33, 0.25), bump=0.3),
    'jute': textured('juta', 'hessian_230', 0.45, tint=(1.05, 0.92, 0.74), bump=0.45, proj='FLAT'),
    'jute_t': textured('juta_mesa', 'hessian_230', 0.45, bump=0.4),
    'linen': textured('linho', 'rough_linen', 0.8, tint=(1.12, 1.08, 1.0), bump=0.2),
    'metal': principled('metal_escuro', (0.05, 0.05, 0.05), 0.4, 1.0),
    'zinc': principled('zinco', (0.62, 0.64, 0.66), 0.32, 1.0),
    'soil': principled('terra', (0.06, 0.045, 0.03), 0.95),
    'wire': principled('fio', (0.015, 0.015, 0.015), 0.45),
    'socket': principled('soquete', (0.03, 0.03, 0.03), 0.35, 0.6),
    'glass': glass('vidro', (0.97, 1.0, 0.99)),
    'water': glass('agua', (0.95, 1.0, 1.0), 1.33),
    'lemonade': glass('limonada', (1.0, 0.86, 0.42), 1.34, 0.05),
    'bulb_glass': glass('vidro_lampada', (1.0, 0.92, 0.8), 1.5, 0.08),
    'filament': emissive('filamento', (1.0, 0.62, 0.28), 4.0),
    'flame': emissive('chama', (1.0, 0.55, 0.2), 6.0),
    'candle': principled('vela', (0.92, 0.88, 0.8), 0.45, Subsurface_Weight=0.4),
    'petal_w': principled('petala_branca', (0.92, 0.91, 0.88), 0.45, Subsurface_Weight=0.25),
    'petal_p': principled('petala_rosa', (0.93, 0.68, 0.66), 0.45, Subsurface_Weight=0.25),
    'center': principled('miolo', (0.85, 0.6, 0.08), 0.7),
    'stem': principled('haste', (0.12, 0.22, 0.07), 0.55),
    'leaf': principled('folha', (0.11, 0.2, 0.09), 0.45, Subsurface_Weight=0.1),
    'euca': principled('eucalipto', (0.26, 0.36, 0.3), 0.5),
    'twine': principled('barbante', (0.5, 0.38, 0.24), 0.9),
    'kraft': principled('kraft', (0.45, 0.3, 0.17), 0.8),
    'paper': principled('papel', (0.92, 0.9, 0.85), 0.75),
    'ink': principled('tinta', (0.08, 0.075, 0.07), 0.6),
    'board': principled('placa', (0.93, 0.92, 0.88), 0.7),
    'stump': wood_slice_mat(),
}
fab = new_mat('voal')
_n, _l = fab.node_tree.nodes, fab.node_tree.links
_b = bsdf(fab)
_b.inputs['Base Color'].default_value = (0.95, 0.95, 0.94, 1)
_b.inputs['Roughness'].default_value = 0.75
setin(_b, 'Sheen Weight', 0.6)
_tr = _n.new('ShaderNodeBsdfTranslucent')
_tr.inputs['Color'].default_value = (0.9, 0.9, 0.88, 1)
_tp = _n.new('ShaderNodeBsdfTransparent')
_m1 = _n.new('ShaderNodeMixShader')
_m1.inputs[0].default_value = 0.35
_m2 = _n.new('ShaderNodeMixShader')
_m2.inputs[0].default_value = 0.35
_out = next(n for n in _n if n.type == 'OUTPUT_MATERIAL')
_l.new(_b.outputs[0], _m1.inputs[1])
_l.new(_tr.outputs[0], _m1.inputs[2])
_l.new(_m1.outputs[0], _m2.inputs[1])
_l.new(_tp.outputs[0], _m2.inputs[2])
_l.new(_m2.outputs[0], _out.inputs['Surface'])
M['fabric'] = fab


# ---------------------------------------------------------------- assets do Poly Haven
def append(name, filt=None):
    path = os.path.join(A, 'models', name, f'{name}.blend')
    with bpy.data.libraries.load(path, link=False) as (src, dst):
        dst.objects = [n for n in src.objects if filt is None or filt(n)]
    objs = [o for o in dst.objects if o]
    tex_dir = os.path.join(A, 'models', name, 'textures')
    for o in objs:
        for slot in o.material_slots:
            if slot.material and slot.material.node_tree:
                for n in slot.material.node_tree.nodes:
                    if n.type == 'TEX_IMAGE' and n.image and not os.path.exists(bpy.path.abspath(n.image.filepath)):
                        cand = os.path.join(tex_dir, os.path.basename(n.image.filepath))
                        if os.path.exists(cand):
                            n.image.filepath = cand
                            n.image.reload()
    return objs


SRC = new_coll('fontes', exclude=True)


def src_coll(name, objs):
    c = bpy.data.collections.new(name)
    SRC.children.link(c)
    for o in objs:
        o.location = (0, 0, 0)
        o.rotation_euler = (0, 0, 0)
        c.objects.link(o)
    return c


tree = append('island_tree_02', lambda n: n == 'island_tree_02_LOD1')[0]
SRC.objects.link(tree)
shrubs_big = append('shrub_02', lambda n: n.endswith('_LOD1'))
shrubs_small = append('shrub_03', lambda n: n.endswith('_LOD1')) + append('shrub_04', lambda n: n.endswith('_LOD1'))
for o in shrubs_big + shrubs_small:
    SRC.objects.link(o)
grass_c = src_coll('grama', append('grass_medium_02', lambda n: n[-2:] in ('_a', '_b', '_c', '_d', '_e')))
fine_c = src_coll('grama_fina', append('grass_bermuda_01', lambda n: n.startswith('grass_bermuda_01_') and 'geometry' not in n and ('small' in n or 'medium' in n or 'single' in n)))
flower_c = src_coll('flores_campo', append('celandine_01', lambda n: n.endswith('_LOD1') and 'geonodes' not in n) + append('dandelion_01', lambda n: n.endswith('_LOD2')))
stump_big = append('tree_stump_01')[0]
for c in (grass_c, fine_c, flower_c):
    for o in c.objects:
        for sl in o.material_slots:
            if sl.material:
                for n in sl.material.node_tree.nodes:
                    if n.type == 'BSDF_PRINCIPLED':
                        setin(n, 'Specular IOR Level', 0.25)
SRC.objects.link(stump_big)


# ---------------------------------------------------------------- terreno
def terrain_h(x, y):
    d = math.hypot(x, y + 3.5)
    t = min(1.0, max(0.0, (d - 40) / 60))
    return t * t * (noise.noise(Vector((x * 0.02, y * 0.02, 0.3))) * 0.8)


bm = bmesh.new()
bmesh.ops.create_grid(bm, x_segments=220, y_segments=220, size=320, calc_uvs=True)
for v in bm.verts:
    v.co.y -= 3.5
    v.co.z = terrain_h(v.co.x, v.co.y)
ground_mat = textured('gramado', 'leafy_grass', 2.2, bump=0.15, proj='FLAT', rough_add=0.5, spec=0.15)
# gramado verde: o relevo da foto vira tons de verde, com manchas grandes para quebrar a repetição
_gn, _gl = ground_mat.node_tree.nodes, ground_mat.node_tree.links
_mix = next(n for n in _gn if n.type == 'MIX')
_dif = next(n for n in _gn if n.type == 'TEX_IMAGE' and n.image.name.startswith('diff'))
_bw = _gn.new('ShaderNodeRGBToBW')
_gl.new(_dif.outputs['Color'], _bw.inputs[0])
_g = _gn.new('ShaderNodeValToRGB')
_g.color_ramp.elements[0].position = 0.15
_g.color_ramp.elements[0].color = (0.03, 0.06, 0.015, 1)
_g.color_ramp.elements[1].position = 0.55
_g.color_ramp.elements[1].color = (0.11, 0.19, 0.04, 1)
_gl.new(_bw.outputs[0], _g.inputs[0])
_gl.new(_g.outputs['Color'], sock(_mix.inputs, 'A', 'RGBA'))
_tc2 = _gn.new('ShaderNodeTexCoord')
_nz = _gn.new('ShaderNodeTexNoise')
_nz.inputs['Scale'].default_value = 0.06
_nz.inputs['Detail'].default_value = 4
_gl.new(_tc2.outputs['Object'], _nz.inputs['Vector'])
_cr = _gn.new('ShaderNodeValToRGB')
_cr.color_ramp.elements[0].position = 0.35
_cr.color_ramp.elements[0].color = (0.8, 0.85, 0.75, 1)
_cr.color_ramp.elements[1].position = 0.72
_cr.color_ramp.elements[1].color = (1.15, 1.08, 0.8, 1)
_gl.new(_nz.outputs['Fac'], _cr.inputs[0])
_gl.new(_cr.outputs['Color'], sock(_mix.inputs, 'B', 'RGBA'))
ground = to_obj('chao', bm, [ground_mat], smooth=True)


def scatter_obj(name, size, seg, weight_fn, coll, density, smin, smax, seed, tilt=0.18):
    """Grade invisível que espalha instâncias (geometry nodes) com densidade por vértice."""
    bm = bmesh.new()
    bmesh.ops.create_grid(bm, x_segments=seg, y_segments=seg, size=size / 2)
    for v in bm.verts:
        v.co.y -= 3.5
        v.co.z = terrain_h(v.co.x, v.co.y)
    ob = to_obj(name, bm)
    vg = ob.vertex_groups.new(name='dens')
    for v in ob.data.vertices:
        w = weight_fn(v.co.x, v.co.y)
        if w > 0:
            vg.add([v.index], min(1.0, w), 'REPLACE')
    ng = bpy.data.node_groups.new(name, 'GeometryNodeTree')
    ng.interface.new_socket('Geometry', in_out='INPUT', socket_type='NodeSocketGeometry')
    ng.interface.new_socket('Geometry', in_out='OUTPUT', socket_type='NodeSocketGeometry')
    N, L = ng.nodes, ng.links
    gi, go = N.new('NodeGroupInput'), N.new('NodeGroupOutput')
    dp = N.new('GeometryNodeDistributePointsOnFaces')
    dp.distribute_method = 'RANDOM'
    sock(dp.inputs, 'Seed').default_value = seed
    L.new(gi.outputs[0], sock(dp.inputs, 'Mesh'))
    na = N.new('GeometryNodeInputNamedAttribute')
    na.data_type = 'FLOAT'
    na.inputs['Name'].default_value = 'dens'
    mul = N.new('ShaderNodeMath')
    mul.operation = 'MULTIPLY'
    mul.inputs[1].default_value = density
    L.new(sock(na.outputs, 'Attribute'), mul.inputs[0])
    L.new(mul.outputs[0], sock(dp.inputs, 'Density'))
    ci = N.new('GeometryNodeCollectionInfo')
    ci.inputs['Collection'].default_value = coll
    ci.inputs['Separate Children'].default_value = True
    ci.inputs['Reset Children'].default_value = True
    io = N.new('GeometryNodeInstanceOnPoints')
    io.inputs['Pick Instance'].default_value = True
    L.new(sock(dp.outputs, 'Points'), io.inputs['Points'])
    L.new(ci.outputs[0], io.inputs['Instance'])
    rr = N.new('FunctionNodeRandomValue')
    rr.data_type = 'FLOAT_VECTOR'
    sock(rr.inputs, 'Min', 'VECTOR').default_value = (-tilt, -tilt, 0)
    sock(rr.inputs, 'Max', 'VECTOR').default_value = (tilt, tilt, 6.283)
    sock(rr.inputs, 'Seed').default_value = seed + 1
    L.new(sock(rr.outputs, 'Value', 'VECTOR'), io.inputs['Rotation'])
    rs = N.new('FunctionNodeRandomValue')
    rs.data_type = 'FLOAT'
    sock(rs.inputs, 'Min', 'VALUE').default_value = smin
    sock(rs.inputs, 'Max', 'VALUE').default_value = smax
    sock(rs.inputs, 'Seed').default_value = seed + 2
    L.new(sock(rs.outputs, 'Value', 'VALUE'), io.inputs['Scale'])
    ri = N.new('FunctionNodeRandomValue')
    ri.data_type = 'INT'
    sock(ri.inputs, 'Min', 'INT').default_value = 0
    sock(ri.inputs, 'Max', 'INT').default_value = 999
    sock(ri.inputs, 'Seed').default_value = seed + 3
    L.new(sock(ri.outputs, 'Value', 'INT'), io.inputs['Instance Index'])
    L.new(io.outputs['Instances'], go.inputs[0])
    ob.modifiers.new(name, 'NODES').node_group = ng
    return ob


def lawn_w(x, y):
    if abs(x) < 0.62 and -10.85 < y < 2.75:    # passadeira
        return 0
    if abs(x) < 1.95 and 2.4 < y < 5.0:        # tablado do altar
        return 0
    d = math.hypot(x, y + 3.5)
    return 1.0 if d < 30 else max(0.0, 1 - (d - 30) / 16)


g = args.grass
scatter_obj('grama', 96, 384, lawn_w, grass_c, 110 * g, 0.3, 0.5, 3)
scatter_obj('grama_fina', 48, 192, lambda x, y: lawn_w(x, y) if math.hypot(x, y + 3.5) < 20 else 0, fine_c, 90 * g, 0.9, 1.4, 11, 0.3)
scatter_obj('flores', 70, 140, lambda x, y: 0 if math.hypot(x, y + 3.5) < 13 else min(1, (math.hypot(x, y + 3.5) - 13) / 6) * (0.5 + noise.noise(Vector((x * .15, y * .15, 1)))), flower_c, 0.9 * g, 0.7, 1.1, 21, 0.1)

# ---------------------------------------------------------------- 100 cadeiras
bm = bmesh.new()
for sx in (-1, 1):
    bm_box(bm, (0.026, 0.026, 0.45), (sx * 0.2, 0.17, 0.225))                    # pernas da frente
    bm_box(bm, (0.026, 0.03, 0.86), (sx * 0.2, -0.17, 0.43), (0.05, 0, 0))      # pernas de trás / encosto
    bm_box(bm, (0.018, 0.34, 0.018), (sx * 0.2, 0.0, 0.13))                      # travessa lateral
    bm_box(bm, (0.02, 0.36, 0.03), (sx * 0.195, 0.0, 0.43))                      # apoio do assento
for y in (-0.135, -0.045, 0.045, 0.135):
    bm_box(bm, (0.42, 0.08, 0.018), (0, y, 0.455))                               # ripas do assento
for z in (0.62, 0.76):
    bm_box(bm, (0.38, 0.016, 0.07), (0, -0.17 - (z - 0.43) * 0.05, z), (0.05, 0, 0))  # ripas do encosto
bm_box(bm, (0.38, 0.018, 0.018), (0, 0.17, 0.12))
bm_box(bm, (0.38, 0.018, 0.018), (0, -0.17, 0.12))
bevel(bm, 0.004, 2)
chair = to_obj('cadeira_base', bm, [M['chair']], coll=SRC)
CH = new_coll('cadeiras')
for r in range(10):
    for s in (-1, 1):
        for k in range(5):
            place(chair, (s * (1.08 + k * 0.56) + R(-0.012, 0.012), -r * 0.95 + R(-0.015, 0.015), 0), (0, 0, R(-0.025, 0.025)), coll=CH)
assert len(CH.objects) == 100

# ---------------------------------------------------------------- corredor
bm = bmesh.new()
bm_box(bm, (0.9, 13.3, 0.006), (0, -4.0, 0.004))
to_obj('passadeira', bm, [M['jute']])

# ---------------------------------------------------------------- altar
bm = bmesh.new()
bm_box(bm, (3.4, 2.2, 0.12), (0, 3.7, 0.06))
bevel(bm, 0.008, 2)
to_obj('tablado', bm, [M['deck']])
AY = 4.2
bm = bmesh.new()
for sx in (-1, 1):
    bm_box(bm, (0.1, 0.1, 2.56), (sx * 1.1, AY, 0.12 + 1.28))
    bm_box(bm, (0.065, 0.065, 0.46), (sx * 0.93, AY, 2.43), (0, -sx * math.pi / 4, 0))
bm_box(bm, (2.75, 0.14, 0.13), (0, AY, 2.74))
bevel(bm, 0.006, 2)
to_obj('arco', bm, [M['wood']])

# voal drapeado na frente do arco
pts = [(-1.27, 1.05), (-1.21, 1.85), (-1.1, 2.66), (-0.55, 2.36), (0, 2.26), (0.55, 2.36), (1.1, 2.66), (1.19, 1.9), (1.25, 0.95)]
curve_pts = [Vector((x, AY - 0.1, z)) for x, z in pts]


def catmull(p, t):
    n = len(p) - 1
    f = t * n
    i = min(int(f), n - 1)
    u = f - i
    p0, p1, p2, p3 = p[max(i - 1, 0)], p[i], p[i + 1], p[min(i + 2, n)]
    return 0.5 * ((2 * p1) + (-p0 + p2) * u + (2 * p0 - 5 * p1 + 4 * p2 - p3) * u * u + (-p0 + 3 * p1 - 3 * p2 + p3) * u ** 3)


bm = bmesh.new()
NU, NV = 240, 14
rows = []
for i in range(NU + 1):
    t = i / NU
    p = catmull(curve_pts, t)
    tg = (catmull(curve_pts, min(1, t + 0.002)) - catmull(curve_pts, max(0, t - 0.002))).normalized()
    w = tg.cross(Vector((0, 1, 0))).normalized()
    width = 0.36 + 0.12 * math.sin(t * math.pi)
    row = []
    for j in range(NV + 1):
        v = j / NV - 0.5
        q = p + w * v * width
        q.y += -0.04 * math.sin(t * 75 + v * 2) * (1 - abs(v)) - 0.025 * math.sin(v * 9 + t * 33)
        row.append(bm.verts.new(q))
    rows.append(row)
for i in range(NU):
    for j in range(NV):
        bm.faces.new((rows[i][j], rows[i + 1][j], rows[i + 1][j + 1], rows[i][j + 1]))
voal = to_obj('voal', bm, [M['fabric']], smooth=True)
voal.modifiers.new('esp', 'SOLIDIFY').thickness = 0.0015

# ---------------------------------------------------------------- flores (margaridas, mosquitinho, folhagem)
FL = new_coll('flores')


def daisy_src(name, petal_mat, n=16, r=0.03):
    bm = bmesh.new()
    for i in range(n):
        a = i / n * 2 * math.pi + R(-0.08, 0.08)
        v = bm_cyl(bm, 0.5, 0.5, 1.0, seg=8, mat=0)
        M_ = Matrix.Rotation(a, 4, 'Z') @ Matrix.Translation((r * 0.55, 0, 0.002)) @ Matrix.Rotation(R(0.1, 0.25), 4, 'Y') @ Matrix.Diagonal((r * 0.9, r * 0.26, 0.0025, 1))
        bmesh.ops.transform(bm, matrix=M_, verts=v)
    s = bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=8, radius=r * 0.3)
    bmesh.ops.transform(bm, matrix=Matrix.Translation((0, 0, 0.004)) @ Matrix.Diagonal((1, 1, 0.55, 1)), verts=s['verts'])
    for f in {f for v in s['verts'] for f in v.link_faces}:
        f.material_index = 1
    return to_obj(name, bm, [petal_mat, M['center']], coll=SRC, smooth=True)


daisy_w = daisy_src('margarida', M['petal_w'])
daisy_p = daisy_src('margarida_rosa', M['petal_p'], 14, 0.026)

bm = bmesh.new()
for i in range(26):
    s = bmesh.ops.create_icosphere(bm, subdivisions=1, radius=R(0.0035, 0.0055))
    bmesh.ops.translate(bm, vec=(R(-0.035, 0.035), R(-0.035, 0.035), R(-0.02, 0.025)), verts=s['verts'])
gyps = to_obj('mosquitinho', bm, [M['petal_w']], coll=SRC, smooth=True)

bm = bmesh.new()
for i in range(7):
    s = bmesh.ops.create_uvsphere(bm, u_segments=10, v_segments=6, radius=1)
    t = i / 6
    bmesh.ops.transform(bm, matrix=Matrix.Translation((R(-0.01, 0.01), 0, t * 0.12)) @ Matrix.Rotation(R(-0.5, 0.5) + (1 if i % 2 else -1) * 0.9, 4, 'Y') @ Matrix.Translation((0.018, 0, 0)) @ Matrix.Diagonal((0.018, 0.016, 0.0015, 1)), verts=s['verts'])
bm_cyl(bm, 0.0015, 0.0015, 0.13, (0, 0, 0.05), seg=5, mat=1)
euca = to_obj('eucalipto', bm, [M['euca'], M['stem']], coll=SRC, smooth=True)

bm = bmesh.new()
s = bmesh.ops.create_uvsphere(bm, u_segments=12, v_segments=6, radius=1)
bmesh.ops.transform(bm, matrix=Matrix.Diagonal((0.035, 0.016, 0.0015, 1)), verts=s['verts'])
leafo = to_obj('folha', bm, [M['leaf']], coll=SRC, smooth=True)


def stem(a, b, r=0.0016):
    d = b - a
    bm = bmesh.new()
    bm_cyl(bm, r, r, d.length, (0, 0, d.length / 2), seg=5)
    ob = to_obj('haste', bm, [M['stem']], coll=FL)
    ob.location = a
    ob.rotation_euler = d.to_track_quat('Z', 'Y').to_euler()


def flower_at(p, s=1.0, pink=False, up=None):
    up = up or Vector((R(-0.4, 0.4), R(-0.4, 0.4), 1)).normalized()
    o = place(daisy_p if pink else daisy_w, p, up.to_track_quat('Z', 'Y').to_euler(), s * R(0.85, 1.15), FL)
    o.rotation_euler.rotate_axis('Z', R(0, 6.28))


def bouquet(x, y, z, s=1.0, pink=0.25):
    base = Vector((x, y, z + 0.02))
    for i in range(7):
        a, r = R(0, 6.28), R(0.0, 0.07) * s
        top = Vector((x + math.cos(a) * r, y + math.sin(a) * r, z + R(0.17, 0.27) * s))
        stem(base + Vector((R(-0.02, 0.02), R(-0.02, 0.02), 0)) * s, top)
        flower_at(top, s, rnd.random() < pink, (top - base).normalized())
    for i in range(4):
        a = R(0, 6.28)
        top = Vector((x + math.cos(a) * 0.06 * s, y + math.sin(a) * 0.06 * s, z + R(0.2, 0.3) * s))
        stem(base, top, 0.0008)
        place(gyps, top, (R(0, 6), R(0, 6), R(0, 6)), s * R(0.9, 1.4), FL)
    for i in range(4):
        a = R(0, 6.28)
        place(euca, (x, y, z + 0.05 * s), (math.cos(a) * 0.5, math.sin(a) * 0.5, R(0, 6.28)), s * R(1.0, 1.4), FL)


def jar(x, y, z, s=1.0):
    bm = bmesh.new()
    bm_cyl(bm, 0.05, 0.052, 0.13, (0, 0, 0.065), seg=32, caps=False)
    bmesh.ops.create_circle(bm, cap_ends=True, segments=32, radius=0.05)
    j = to_obj('pote', bm, [M['glass']], FL, smooth=True)
    j.modifiers.new('esp', 'SOLIDIFY').thickness = 0.003
    j.location, j.scale = (x, y, z), (s,) * 3
    bm = bmesh.new()
    bm_cyl(bm, 0.046, 0.046, 0.05, (0, 0, 0.028), seg=32)
    w = to_obj('agua', bm, [M['water']], FL, smooth=True)
    w.location, w.scale = (x, y, z), (s,) * 3
    bm = bmesh.new()
    r = bmesh.ops.create_cone(bm, cap_ends=False, segments=32, radius1=0.0535, radius2=0.0535, depth=0.012)
    t = to_obj('barbante', bm, [M['twine']], FL, smooth=True)
    t.location, t.scale = (x, y, z + 0.1 * s), (s,) * 3
    bouquet(x, y, z, s)


def wood_stump(x, y, h, r=0.13):
    bm = bmesh.new()
    bm_cyl(bm, r * 1.05, r * 0.96, h, (0, 0, h / 2), seg=28)
    bevel(bm, 0.008, 2)
    o = to_obj('toco', bm, [M['stump']])
    o.location = (x, y, 0)
    o.rotation_euler.z = R(0, 6.28)
    return h


for r in (0, 2, 4, 6, 8):
    for s in (-1, 1):
        jar(s * 0.64, -r * 0.95, wood_stump(s * 0.64, -r * 0.95, 0.3))
for s in (-1, 1):
    jar(s * 1.98, 2.45, wood_stump(s * 1.98, 2.45, 0.46, 0.15), 1.35)

# arranjo discreto no canto do arco e guirlanda de folhagem
for i in range(60):
    p = Vector((-1.02 + R(-0.32, 0.36), AY - 0.12 + R(-0.06, 0.05), 2.72 + R(-0.12, 0.12)))
    if i < 22:
        flower_at(p, 1.25, rnd.random() < 0.3, Vector((R(-0.3, 0.3), -1, R(-0.2, 0.5))).normalized())
    elif i < 34:
        place(gyps, p, (R(0, 6), R(0, 6), R(0, 6)), 1.6, FL)
    else:
        place(euca, p, (R(-1.6, -0.6), R(-0.5, 0.5), R(0, 6.28)), R(1.4, 2.0), FL)
for i in range(30):
    p = Vector((-1.13 + R(-0.06, 0.06), AY - 0.1 + R(-0.05, 0.05), R(2.1, 2.62)))
    if i < 8:
        flower_at(p, 1.15, False, Vector((R(-0.4, 0.2), -1, 0.2)).normalized())
    else:
        place(euca, p, (R(-1.8, -1.2), 0, R(0, 6.28)), R(1.3, 1.8), FL)
for i in range(40):
    place(euca, (R(-1.3, 0.1), AY + R(-0.08, 0.08), 2.8), (R(-0.4, 0.4), R(1.2, 1.9) * rnd.choice((-1, 1)), R(0, 6.28)), R(1.4, 2.0), FL)
for i in range(16):
    p = Vector((1.15 + R(-0.05, 0.05), AY - 0.1 + R(-0.05, 0.04), 1.55 + R(-0.12, 0.12)))
    if i < 6:
        flower_at(p, 1.1, False, Vector((R(0, 0.4), -1, 0)).normalized())
    else:
        place(euca, p, (R(-1.8, -1.2), 0, R(0, 6.28)), 1.5, FL)

# pétalas soltas na passadeira
bm = bmesh.new()
s = bmesh.ops.create_uvsphere(bm, u_segments=8, v_segments=4, radius=1)
bmesh.ops.transform(bm, matrix=Matrix.Diagonal((0.014, 0.01, 0.0012, 1)), verts=s['verts'])
petal_w = to_obj('petala', bm, [M['petal_w']], coll=SRC, smooth=True)
petal_p = petal_w.copy()
petal_p.data = petal_w.data.copy()
petal_p.data.materials[0] = M['petal_p']
for i in range(220):
    y = 2.5 - (rnd.random() ** 1.7) * 7
    x = rnd.choice((-1, 1)) * R(0.12, 0.44)
    place(petal_p if rnd.random() < 0.3 else petal_w, (x, y, 0.009), (R(-0.2, 0.2), R(-0.2, 0.2), R(0, 6.28)), R(0.8, 1.2), FL)


# ---------------------------------------------------------------- mesas de apoio
def rect_table(x, y, w=1.8, d=0.75):
    bm = bmesh.new()
    for sx in (-1, 1):
        for sy in (-1, 1):
            bm_box(bm, (0.032, 0.032, 0.74), (sx * (w / 2 - 0.08), sy * (d / 2 - 0.08), 0.37))
    bevel(bm, 0.003, 1)
    o = to_obj('pes_mesa', bm, [M['metal']])
    o.location = (x, y, 0)
    bm = bmesh.new()
    bm_box(bm, (w + 0.08, d + 0.08, 0.34), (0, 0, 0.6))
    bevel(bm, 0.025, 4)
    o = to_obj('toalha', bm, [M['linen']])
    o.location = (x, y, 0)
    bm = bmesh.new()
    bm_box(bm, (0.36, d + 0.1, 0.004), (0, 0, 0.772))
    o = to_obj('trilho', bm, [M['jute_t']])
    o.location = (x, y, 0)
    return 0.774


def lantern(x, y, z, s=1.0):
    bm = bmesh.new()
    bm_box(bm, (0.15, 0.15, 0.02), (0, 0, 0.01))
    bm_box(bm, (0.15, 0.15, 0.02), (0, 0, 0.25))
    bm_box(bm, (0.06, 0.06, 0.03), (0, 0, 0.275))
    for sx in (-1, 1):
        for sy in (-1, 1):
            bm_box(bm, (0.014, 0.014, 0.23), (sx * 0.065, sy * 0.065, 0.13))
    bevel(bm, 0.002, 1)
    o = to_obj('lanterna', bm, [M['wood_dark']])
    o.location, o.scale = (x, y, z), (s,) * 3
    bm = bmesh.new()
    bm_box(bm, (0.118, 0.118, 0.22), (0, 0, 0.13))
    o = to_obj('lanterna_vidro', bm, [M['glass']])
    o.location, o.scale = (x, y, z), (s,) * 3
    bm = bmesh.new()
    bm_cyl(bm, 0.026, 0.026, 0.08, (0, 0, 0.06), seg=20)
    o = to_obj('vela', bm, [M['candle']], smooth=True)
    o.location, o.scale = (x, y, z), (s,) * 3
    bm = bmesh.new()
    sp = bmesh.ops.create_uvsphere(bm, u_segments=10, v_segments=8, radius=1)
    bmesh.ops.transform(bm, matrix=Matrix.Translation((0, 0, 0.112)) @ Matrix.Diagonal((0.006, 0.006, 0.014, 1)), verts=sp['verts'])
    o = to_obj('chama', bm, [M['flame']], smooth=True)
    o.location, o.scale = (x, y, z), (s,) * 3


def text(body, font, size, loc, rot, mat, align='CENTER'):
    cu = bpy.data.curves.new('txt', 'FONT')
    cu.body = body
    try:
        cu.font = bpy.data.fonts.load(font, check_existing=True)
    except Exception:
        pass
    cu.size = size
    cu.align_x = align
    cu.align_y = 'CENTER'
    cu.extrude = 0.0004
    o = link(bpy.data.objects.new('txt', cu))
    o.data.materials.append(mat)
    o.location, o.rotation_euler = loc, rot
    return o


SNELL = '/System/Library/Fonts/Supplemental/SnellRoundhand.ttc'
BASK = '/System/Library/Fonts/Supplemental/Baskerville.ttc'

# recepção: livro de recados, porta-retrato com recado, flores e lanterna
z = rect_table(-4.4, -12)
bm = bmesh.new()
bm_box(bm, (0.3, 0.22, 0.035), (0, 0, 0.0175))
bevel(bm, 0.004, 2)
o = to_obj('livro', bm, [M['kraft']])
o.location, o.rotation_euler.z = (-4.5, -12, z), 0.08
bm = bmesh.new()
bm_box(bm, (0.28, 0.2, 0.006), (0, 0, 0.038))
o = to_obj('folhas', bm, [M['paper']])
o.location, o.rotation_euler.z = (-4.5, -12, z), 0.08
bm = bmesh.new()
bm_cyl(bm, 0.004, 0.004, 0.14, (0, 0, 0), seg=8, rot=(0, math.pi / 2, 0))
o = to_obj('caneta', bm, [M['metal']])
o.location, o.rotation_euler.z = (-4.42, -12.02, z + 0.045), 0.6
fr = bpy.data.objects.new('porta_retrato', None)
link(fr)
fr.location, fr.rotation_euler = (-3.95, -11.98, z), (0, 0, 0.2)
tilt = link(bpy.data.objects.new('inclinacao', None))
tilt.parent = fr
tilt.rotation_euler.x = -0.15
bm = bmesh.new()
bm_box(bm, (0.22, 0.02, 0.28), (0, 0, 0.14))
bevel(bm, 0.003, 1)
o = to_obj('moldura', bm, [M['wood_dark']])
o.parent = tilt
bm = bmesh.new()
bm_box(bm, (0.18, 0.002, 0.23), (0, -0.011, 0.14))
o = to_obj('papel_recado', bm, [M['paper']])
o.parent = tilt
for body, zz in (('Deixe seu', 0.165), ('recado', 0.125)):
    t = text(body, SNELL, 0.034, (0, -0.0135, zz), (math.pi / 2, 0, 0), M['ink'])
    t.parent = tilt
jar(-5.05, -12.05, z, 1.1)
lantern(-3.6, -12.1, z)

# bebidas: suqueira de vidro, copos e flores
z = rect_table(4.4, -12)
bm = bmesh.new()
bm_box(bm, (0.24, 0.24, 0.12), (0, 0, 0.06))
bevel(bm, 0.004, 2)
o = to_obj('base_suqueira', bm, [M['wood_dark']])
o.location = (4.0, -12, z)
bm = bmesh.new()
bm_cyl(bm, 0.105, 0.105, 0.32, (0, 0, 0.16), seg=40, caps=False)
bmesh.ops.create_circle(bm, cap_ends=True, segments=40, radius=0.105)
o = to_obj('suqueira', bm, [M['glass']], smooth=True)
o.modifiers.new('esp', 'SOLIDIFY').thickness = 0.004
o.location = (4.0, -12, z + 0.12)
bm = bmesh.new()
bm_cyl(bm, 0.099, 0.099, 0.23, (0, 0, 0.12), seg=40)
o = to_obj('limonada', bm, [M['lemonade']], smooth=True)
o.location = (4.0, -12, z + 0.12)
bm = bmesh.new()
bm_cyl(bm, 0.112, 0.112, 0.02, (0, 0, 0.33), seg=40)
bm_box(bm, (0.03, 0.05, 0.03), (0, -0.12, 0.04))
o = to_obj('tampa', bm, [M['zinc']], smooth=True)
o.location = (4.0, -12, z + 0.12)
for i in range(5):
    for j in range(2):
        bm = bmesh.new()
        bm_cyl(bm, 0.025, 0.031, 0.095, (0, 0, 0.0475), seg=28, caps=False)
        bmesh.ops.create_circle(bm, cap_ends=True, segments=28, radius=0.025)
        o = to_obj('copo', bm, [M['glass']], smooth=True)
        o.modifiers.new('esp', 'SOLIDIFY').thickness = 0.002
        o.location = (4.4 + i * 0.1, -12.1 + j * 0.17, z)
jar(4.95, -11.85, z, 1.05)

# mesinha redonda ao lado do altar
bm = bmesh.new()
bm_cyl(bm, 0.47, 0.42, 0.75, (0, 0, 0.375), seg=64)
bevel(bm, 0.02, 3)
o = to_obj('mesa_redonda', bm, [M['linen']], smooth=True)
o.location = (2.75, 4.0, 0)
lantern(2.65, 4.05, 0.75, 1.1)
jar(2.92, 3.9, 0.75, 0.95)

# cavalete com placa de boas-vindas
ea = bpy.data.objects.new('cavalete', None)
link(ea)
ea.location, ea.rotation_euler = (-1.45, -11.1, 0), (0, 0, 0.3)
bm = bmesh.new()
for x, y, rx, ry in ((-0.28, -0.05, -0.1, 0.1), (0.28, -0.05, -0.1, -0.1), (0, 0.32, 0.3, 0)):
    bm_box(bm, (0.035, 0.035, 1.7), (x, y, 0.83), (rx, ry, 0))
bm_box(bm, (0.64, 0.07, 0.025), (0, -0.1, 0.625))
bevel(bm, 0.004, 1)
o = to_obj('pernas_cavalete', bm, [M['wood']])
o.parent = ea
brd = bpy.data.objects.new('placa_grupo', None)
link(brd)
brd.parent = ea
brd.location, brd.rotation_euler = (0, -0.12, 1.06), (-0.1, 0, 0)
bm = bmesh.new()
bm_box(bm, (0.6, 0.025, 0.84), (0, 0, 0))
bevel(bm, 0.004, 2)
o = to_obj('placa', bm, [M['board']])
o.parent = brd
bm = bmesh.new()
bm_box(bm, (0.56, 0.004, 0.8), (0, -0.012, 0))
o = to_obj('moldura_placa', bm, [M['wood_dark']])
o.parent = brd
bm = bmesh.new()
bm_box(bm, (0.54, 0.002, 0.78), (0, -0.0145, 0))
o = to_obj('placa_frente', bm, [M['board']])
o.parent = brd
for body, zz, sz, f in (('Sejam', 0.13, 0.11, SNELL), ('bem-vindos', 0.0, 0.11, SNELL), ('ao nosso casamento', -0.12, 0.032, BASK)):
    t = text(body, f, sz, (0, -0.017, zz), (math.pi / 2, 0, 0), M['ink'])
    t.parent = brd
for zz in (0.28, -0.24):
    for i in range(9):
        place(euca, (R(-0.1, 0.1), -0.02, zz), (math.pi / 2 + R(-0.2, 0.2), 0, -math.pi / 2 + R(-0.6, 0.6) + (0 if i % 2 else math.pi)), 1.0, FL).parent = brd

# ---------------------------------------------------------------- cordões de lâmpadas
LT = new_coll('luzes')
POLES = [(x, y) for x in (-5, 5) for y in (2, -4, -10)]
for x, y in POLES:
    bm = bmesh.new()
    bm_box(bm, (0.09, 0.09, 3.6), (0, 0, 1.8))
    bevel(bm, 0.006, 2)
    o = to_obj('poste', bm, [M['wood']], LT)
    o.location = (x, y, 0)
    bm = bmesh.new()
    bm_cyl(bm, 0.14, 0.17, 0.32, (0, 0, 0.16), seg=36, caps=False)
    bmesh.ops.create_circle(bm, cap_ends=True, segments=36, radius=0.14)
    for zz in (0.08, 0.24):
        bm_cyl(bm, 0.147 + zz * 0.09, 0.147 + zz * 0.09, 0.012, (0, 0, zz), seg=36, caps=False)
    o = to_obj('balde', bm, [M['zinc']], LT, smooth=True)
    o.modifiers.new('esp', 'SOLIDIFY').thickness = 0.004
    o.location = (x, y, 0)
    bm = bmesh.new()
    bm_cyl(bm, 0.162, 0.162, 0.02, (0, 0, 0.29), seg=36)
    o = to_obj('terra_balde', bm, [M['soil']], LT)
    o.location = (x, y, 0)
    for i in range(3):
        place(rnd.choice(shrubs_small), (x + R(-0.08, 0.08), y + R(-0.08, 0.08), 0.29), (0, 0, R(0, 6.28)), R(0.8, 1.1), LT)


def P(x, y):
    return Vector((x, y, 3.45))


spans = [(P(-5, y), P(5, y), 0.5) for y in (2, -4, -10)]
spans += [(P(x, a), P(x, b), 0.28) for x in (-5, 5) for a, b in ((2, -4), (-4, -10))]
for a, b in ((2, -4), (-4, -10)):
    spans += [(P(-5, a), P(5, b), 0.6), (P(5, a), P(-5, b), 0.6)]

bm = bmesh.new()
bm_cyl(bm, 0.012, 0.014, 0.045, (0, 0, 0.0225), seg=16)
sockt = to_obj('soquete', bm, [M['socket']], coll=SRC, smooth=True)
bm = bmesh.new()
sp = bmesh.ops.create_uvsphere(bm, u_segments=20, v_segments=14, radius=1)
bmesh.ops.transform(bm, matrix=Matrix.Translation((0, 0, -0.035)) @ Matrix.Diagonal((0.029, 0.029, 0.037, 1)), verts=sp['verts'])
bulb = to_obj('lampada', bm, [M['bulb_glass']], coll=SRC, smooth=True)
bm = bmesh.new()
sp = bmesh.ops.create_uvsphere(bm, u_segments=8, v_segments=6, radius=1)
bmesh.ops.transform(bm, matrix=Matrix.Translation((0, 0, -0.035)) @ Matrix.Diagonal((0.006, 0.006, 0.012, 1)), verts=sp['verts'])
fil = to_obj('filamento', bm, [M['filament']], coll=SRC, smooth=True)


def at(a, b, sag, t):
    return a.lerp(b, t) - Vector((0, 0, sag * 4 * t * (1 - t)))


BULB_LIGHT = bpy.data.lights.new('luz_lampada', 'POINT')
BULB_LIGHT.color = (1.0, 0.62, 0.3)
BULB_LIGHT.shadow_soft_size = 0.03
n_bulbs = 0
for a, b, sag in spans:
    cu = bpy.data.curves.new('fio', 'CURVE')
    cu.dimensions = '3D'
    cu.bevel_depth = 0.004
    cu.bevel_resolution = 2
    pl = cu.splines.new('POLY')
    pl.points.add(40)
    for i in range(41):
        p = at(a, b, sag, i / 40)
        pl.points[i].co = (*p, 1)
    o = link(bpy.data.objects.new('fio', cu), LT)
    o.data.materials.append(M['wire'])
    n = round((a - b).length / 0.6)
    for i in range(1, n):
        p = at(a, b, sag, i / n) - Vector((0, 0, 0.045))
        for src in (sockt, bulb, fil):
            place(src, p, (0, 0, 0), 1.0, LT)
        link(bpy.data.objects.new('luz', BULB_LIGHT), LT).location = p - Vector((0, 0, 0.035))
        n_bulbs += 1
print('lâmpadas:', n_bulbs)

# ---------------------------------------------------------------- árvores, arbustos e tocos
NT = new_coll('natureza')
for x, y, s in ((-10.5, 9.0, 2.6), (11.5, 12.0, 2.3), (-15.5, -9.0, 2.2), (16.0, -2.0, 2.5), (-7.0, 21.0, 2.8), (6.5, 24.0, 2.4),
                (-22.0, 6.0, 2.7), (23.0, 16.0, 2.6), (-14.0, -26.0, 2.3), (17.0, -30.0, 2.5), (0.0, 30.0, 2.9), (-26.0, -14.0, 2.4)):
    place(tree, (x, y, terrain_h(x, y) - 0.05), (0, 0, R(0, 6.28)), s * R(0.92, 1.08), NT)
for i in range(26):
    a, d = R(0, 6.28), R(12.5, 20)
    x, y = math.cos(a) * d, -3.5 + math.sin(a) * d * 1.15
    if abs(x) < 7 and y < -14:
        continue
    place(rnd.choice(shrubs_big), (x, y, 0), (0, 0, R(0, 6.28)), R(0.9, 1.5), NT)
for x in (-4.2, -2.7, 2.9, 4.4):
    place(rnd.choice(shrubs_big), (x, 7.6 + R(-0.4, 0.4), 0), (0, 0, R(0, 6.28)), R(1.0, 1.3), NT)
place(stump_big, (-9.2, 6.6, -0.05), (0, 0, 1.2), 0.9, NT)
for i in range(40):
    a, d = R(0, 6.28), R(7.5, 13)
    x, y = math.cos(a) * d, -3.5 + math.sin(a) * d * 1.2
    if abs(x) < 6.2 and -13.5 < y < 5.5:
        continue
    place(rnd.choice(shrubs_small), (x, y, 0), (0, 0, R(0, 6.28)), R(0.9, 1.6), NT)

# ---------------------------------------------------------------- câmeras, luz e render
SHOTS = {
    'geral':    dict(loc=(12.6, -20.6, 7.4), tgt=(-0.6, -3.6, 0.2), lens=30),
    'entrada':  dict(loc=(0.0, -16.3, 1.55), tgt=(0.0, 4.0, 1.25), lens=30),
    'altar':    dict(loc=(0.0, 8.9, 1.72), tgt=(0.0, -6.0, 0.95), lens=26),
    'aerea':    dict(loc=(0.0, -3.9, 36.0), tgt=None, lens=35),
    'detalhe':  dict(loc=(-0.18, -3.45, 0.72), tgt=(-0.62, -1.9, 0.5), lens=58, fstop=2.2),
}
TIMES = {
    'tarde': dict(hdri='spaichingen_hill', sun_az=math.radians(-168), strength=1.0, exposure=0.25, fil=3.0, flame=4.0, watts=0.0),
    'noite': dict(hdri='bryanston_park_sunrise', sun_az=math.radians(100), strength=0.22, exposure=0.0, fil=90.0, flame=40.0, watts=9.0, glare=True),
}
cam_data = bpy.data.cameras.new('cam')
cam = link(bpy.data.objects.new('cam', cam_data))
scene.camera = cam


def find_sun_az(img):
    w, h = img.size
    px = np.empty(w * h * 4, dtype=np.float32)
    img.pixels.foreach_get(px)
    lum = px.reshape(h, w, 4)[:, :, :3].sum(axis=2)
    row, col = np.unravel_index(int(np.argmax(lum)), lum.shape)
    return (0.5 - col / w) * 2 * math.pi, (row / h - 0.5) * math.pi


world = bpy.data.worlds.new('mundo')
scene.world = world
try:
    world.use_nodes = True
except Exception:
    pass
WN, WL = world.node_tree.nodes, world.node_tree.links
WN.clear()
w_tc, w_mp = WN.new('ShaderNodeTexCoord'), WN.new('ShaderNodeMapping')
w_env, w_bg, w_out = WN.new('ShaderNodeTexEnvironment'), WN.new('ShaderNodeBackground'), WN.new('ShaderNodeOutputWorld')
WL.new(w_tc.outputs['Generated'], w_mp.inputs['Vector'])
WL.new(w_mp.outputs['Vector'], w_env.inputs['Vector'])
WL.new(w_env.outputs['Color'], w_bg.inputs['Color'])
WL.new(w_bg.outputs['Background'], w_out.inputs['Surface'])


def set_time(k):
    T = TIMES[k]
    img = bpy.data.images.load(os.path.join(A, 'hdri', T['hdri'] + '.hdr'), check_existing=True)
    w_env.image = img
    az, el = find_sun_az(img)
    w_mp.inputs['Rotation'].default_value = (0, 0, az - T['sun_az'])
    w_bg.inputs['Strength'].default_value = T['strength']
    scene.view_settings.exposure = T['exposure']
    setin(bsdf(M['filament']), 'Emission Strength', T['fil'])
    setin(bsdf(M['flame']), 'Emission Strength', T['flame'])
    BULB_LIGHT.energy = T['watts']
    scene.render.use_compositing = bool(T.get('glare')) and GLARE is not None
    print(f'{k}: sol no HDRI az={math.degrees(az):.0f} el={math.degrees(el):.0f}')


def set_shot(k):
    S = SHOTS[k]
    cam.location = S['loc']
    if S['tgt']:
        look_at(cam, S['tgt'])
    else:
        cam.rotation_euler = (0, 0, 0)
    cam_data.lens = S['lens']
    cam_data.clip_end = 2000
    cam_data.dof.use_dof = 'fstop' in S
    if 'fstop' in S:
        cam_data.dof.focus_distance = (Vector(S['tgt']) - Vector(S['loc'])).length
        cam_data.dof.aperture_fstop = S['fstop']


sc = scene.cycles
scene.render.engine = 'CYCLES'
try:
    pr = bpy.context.preferences.addons['cycles'].preferences
    pr.compute_device_type = 'METAL'
    pr.get_devices()
    for d in pr.devices:
        d.use = True
    sc.device = 'GPU'
except Exception as e:
    print('GPU indisponível:', e)
sc.samples = args.samples
scene.render.use_persistent_data = True
sc.use_adaptive_sampling = True
sc.adaptive_threshold = 0.015
sc.use_denoising = True
try:
    sc.denoiser = 'OPENIMAGEDENOISE'
except Exception:
    pass
sc.max_bounces = 10
sc.transparent_max_bounces = 24
sc.transmission_bounces = 12
sc.caustics_reflective = False
sc.caustics_refractive = False
sc.blur_glossy = 1.0
scene.render.resolution_x, scene.render.resolution_y = 1920, 1080
scene.render.resolution_percentage = int(args.res)
scene.render.image_settings.file_format = 'JPEG'
scene.render.image_settings.quality = 90
vs = scene.view_settings
vs.view_transform = 'AgX'
for look in ('AgX - Medium High Contrast', 'Medium High Contrast'):
    try:
        vs.look = look
        break
    except Exception:
        pass

def setup_glare():
    """Brilho suave em volta das lâmpadas (só no anoitecer)."""
    try:
        ng = bpy.data.node_groups.new('composicao', 'CompositorNodeTree')
        ng.interface.new_socket('Image', in_out='OUTPUT', socket_type='NodeSocketColor')
        rl = ng.nodes.new('CompositorNodeRLayers')
        gl = ng.nodes.new('CompositorNodeGlare')
        out = ng.nodes.new('NodeGroupOutput')
        for prop, val in (('glare_type', 'BLOOM'), ('quality', 'HIGH')):
            if hasattr(gl, prop):
                try:
                    setattr(gl, prop, val)
                except Exception:
                    pass
        for name, val in (('Type', 'Bloom'), ('Quality', 'High'), ('Threshold', 1.5), ('Strength', 0.6), ('Size', 0.6), ('Smoothness', 0.4)):
            if name in gl.inputs:
                try:
                    gl.inputs[name].default_value = val
                except Exception:
                    pass
        ng.links.new(rl.outputs['Image'], gl.inputs['Image'])
        ng.links.new(gl.outputs['Image'], out.inputs[0])
        scene.compositing_node_group = ng
        return gl
    except Exception as e:
        print('sem glare:', e)
        return None


GLARE = setup_glare()

if args.save_blend:
    bpy.ops.wm.save_as_mainfile(filepath=args.save_blend)

wanted = [s.strip() for s in args.shots.split(',')] if args.shots != 'all' else [
    'geral-tarde', 'entrada-tarde', 'altar-tarde', 'aerea-tarde', 'detalhe-tarde', 'geral-noite', 'entrada-noite']
for name in wanted:
    shot, t = name.split('-')
    set_time(t)
    set_shot(shot)
    scene.render.filepath = os.path.join(args.out, f'{name}.jpg')
    bpy.ops.render.render(write_still=True)
    print('salvo', scene.render.filepath, flush=True)
