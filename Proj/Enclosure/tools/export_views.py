# -*- coding: utf-8 -*-
"""
Запускается во FreeCAD (freecadcmd). Строит детали макросом DoorCamEnclosure.FCMacro
и выгружает в _build/:
  views.json - 2D проекции видов для чертежа (видимые/невидимые линии, сечения) и параметры
  mesh.json  - сетки деталей и компонентов для 3D превью
"""
import os, json, math
import FreeCAD as App
import Part, TechDraw
from FreeCAD import Vector as V

HERE = os.path.dirname(os.path.abspath(__file__)) if '__file__' in globals() else os.getcwd()
ROOT = os.path.dirname(HERE) if os.path.basename(HERE) == 'tools' else HERE
BUILD = os.path.join(ROOT, '_build')
os.makedirs(BUILD, exist_ok=True)

# Параметры и построители деталей берем из макроса, не запуская main()
src = open(os.path.join(ROOT, 'DoorCamEnclosure.FCMacro'), encoding='utf-8').read()
src = src.rsplit('\nmain()', 1)[0]
ns = {'__name__': 'doorcam_params'}
exec(compile(src, 'DoorCamEnclosure.FCMacro', 'exec'), ns)

shell = ns['make_shell']()
lid = ns['make_lid']()
comps = ns['make_components']()


def basis(f, u):
    f = V(*f); u = V(*u)
    r = f.cross(u)
    return r, u, f

def to_view(shape, f, u):
    r, u, f = basis(f, u)
    m = App.Matrix(r.x, r.y, r.z, 0, u.x, u.y, u.z, 0, -f.x, -f.y, -f.z, 0, 0, 0, 0, 1)
    s = shape.copy()
    s.transformShape(m)
    return s, (r, u, f)

def pt2(p, ruf):
    r, u, f = ruf
    return [round(p.dot(r), 4), round(p.dot(u), 4)]

def edge_poly(e):
    if isinstance(e.Curve, Part.Line) or e.Curve.TypeId == 'Part::GeomLine':
        pts = [e.Vertexes[0].Point, e.Vertexes[-1].Point]
    else:
        n = max(8, int(e.Length / 0.25))
        pts = e.discretize(n)
    return [[round(p.x, 4), round(p.y, 4)] for p in pts]

def project(shape, f, u, hidden=False):
    s, ruf = to_view(shape, f, u)
    res = TechDraw.projectEx(s, V(0, 0, 1))
    out = {'vis': [], 'smooth': [], 'hid': []}
    def add(key, comp):
        if comp is None or comp.isNull():
            return
        for e in comp.Edges:
            out[key].append(edge_poly(e))
    add('vis', res[0]); add('vis', res[3]); add('smooth', res[1])
    if hidden:
        add('hid', res[5]); add('hid', res[8])
    bb = s.optimalBoundingBox() if hasattr(s, 'optimalBoundingBox') else s.BoundBox
    out['bbox'] = [bb.XMin, bb.XMax, bb.YMin, bb.YMax]
    out['R'] = [[c.x, c.y, c.z] for c in ruf]
    return out

def section_faces(shape, axis, val, f, u):
    """Плоские грани в плоскости сечения -> многоугольники в координатах вида."""
    ruf = basis(f, u)
    polys = []
    for face in shape.Faces:
        if all(abs(getattr(vx.Point, axis) - val) < 1e-4 for vx in face.Vertexes):
            for w in face.Wires:
                pts = []
                for e in w.OrderedEdges:
                    n = 2 if isinstance(e.Curve, Part.Line) else max(8, int(e.Length / 0.25))
                    seg = [pt2(p, ruf) for p in e.discretize(n)]
                    if pts:   # ребра в контуре могут быть направлены навстречу: сшиваем по ближнему концу
                        d0 = math.hypot(seg[0][0] - pts[-1][0], seg[0][1] - pts[-1][1])
                        d1 = math.hypot(seg[-1][0] - pts[-1][0], seg[-1][1] - pts[-1][1])
                        if d1 < d0:
                            seg.reverse()
                    elif len(w.OrderedEdges) > 1:
                        e2 = w.OrderedEdges[1]
                        q = [pt2(e2.Vertexes[0].Point, ruf), pt2(e2.Vertexes[-1].Point, ruf)]
                        if min(math.hypot(seg[0][0] - a[0], seg[0][1] - a[1]) for a in q) < \
                           min(math.hypot(seg[-1][0] - a[0], seg[-1][1] - a[1]) for a in q):
                            seg.reverse()
                    pts += seg
                polys.append(pts)
    return polys

def half(shape, x0=0.0):
    """Часть детали с x <= x0."""
    big = 1000
    b = Part.makeBox(big, big, big, V(x0 - big, -big / 2, -big / 2))
    return shape.common(b)

def slab(shape, z0, t=0.4):
    """Тонкий слой под плоскостью z = z0: для сечений без деталей за плоскостью."""
    big = 1000
    return shape.common(Part.makeBox(big, big, t, V(-big / 2, -big / 2, z0 - t)))

views = {}
FRONT = ((0, 1, 0), (0, 0, 1))      # наблюдатель спереди
LEFT = ((1, 0, 0), (0, 0, 1))       # вид слева (наблюдатель со стороны -X)
BACK = ((0, -1, 0), (0, 0, 1))      # вид сзади
BOTTOM = ((0, 0, 1), (0, -1, 0))    # вид снизу
SECT = ((-1, 0, 0), (0, 0, 1))      # разрез по X=0, смотрим со стороны +X

views['front'] = project(shell, *FRONT)
views['right'] = project(shell, *SECT)          # вид справа: наружная стенка отсека антенны
# разрез Б-Б: в отсеке антенны, между перегородкой и угловыми стойками (стойки не задевает)
XB = (ns['BAY_X0'] + ns['BOSS_XS'][1] - ns['BOSS_R']) / 2
sh_b = half(shell, XB)
views['secB'] = project(sh_b, *SECT)
views['secB']['hatch'] = section_faces(sh_b, 'x', XB, *SECT)
# разрез В-В: левая стенка с креплением усилителя (плоскость - по толщине его платы)
XV = (ns['A_X0'] + ns['A_X1']) / 2
sh_v = half(shell, XV)
views['secV'] = project(sh_v, *SECT)
views['secV']['hatch'] = section_faces(sh_v, 'x', XV, *SECT)
# сечения Г-Г (паз усилителя) и Д-Д (крепление динамика): вид сверху, лицо внизу
TOP = ((0, 0, -1), (0, 1, 0))
ZG, ZD = ns['A_HZ'], ns['S_Z0'] + ns['S_CL_DZ']
for key, z0 in (('cutG', ZG), ('cutD', ZD)):
    s1, s2 = slab(shell, z0), slab(lid, z0)
    views[key] = project(Part.makeCompound([s1, s2]), *TOP)
    views[key]['hatch'] = section_faces(s1, 'z', z0, *TOP)
    views[key]['hatch2'] = section_faces(s2, 'z', z0, *TOP)
    parts = [slab(s, z0) for s in comps.values()]
    views[key]['comp'] = project(Part.makeCompound([c for c in parts if c.Volume > 0]), *TOP)['vis']
views['back'] = project(shell, *BACK)
views['bottom'] = project(shell, *BOTTOM)
sh_half = half(shell)
views['secA'] = project(sh_half, *SECT)
views['secA']['hatch'] = section_faces(sh_half, 'x', 0.0, *SECT)

views['lid_in'] = project(lid, *FRONT)
views['lid_out'] = project(lid, *BACK)
views['lid_side'] = project(lid, *LEFT)

lid_half = half(lid)
comp_half = [half(s) for s in comps.values()]
asm = Part.makeCompound([sh_half, lid_half] + [c for c in comp_half if not c.isNull() and c.Volume > 0])
views['asm'] = project(asm, *SECT)
views['asm']['hatch'] = section_faces(sh_half, 'x', 0.0, *SECT)
views['asm']['hatch2'] = section_faces(lid_half, 'x', 0.0, *SECT)
# центры компонентов (для выносок позиций) в координатах вида
ruf = basis(*SECT)
views['asm']['comp_centers'] = {k: pt2(s.BoundBox.Center, ruf) for k, s in comps.items()}
views['asm']['comp_bbox'] = {k: [s.BoundBox.XMin, s.BoundBox.XMax, s.BoundBox.YMin, s.BoundBox.YMax,
                                 s.BoundBox.ZMin, s.BoundBox.ZMax] for k, s in comps.items()}

# центры отверстий решетки (тот же алгоритм, что в макросе)
P = ns
a, b = P['S_CONE_A'] - 1.2, P['S_CONE_B'] - 1.2
grille = []
row = 0; z = -a
while z <= a + 1e-6:
    off = (P['GRILLE_P'] / 2) if row % 2 else 0.0
    x = -b + off
    while x <= b + 1e-6:
        if (z / a) ** 2 + (x / b) ** 2 <= 1.0:
            grille.append([x, P['S_ZC'] + z])
        x += P['GRILLE_P']
    z += P['GRILLE_P'] * math.sqrt(3) / 2
    row += 1

params = {k: v for k, v in ns.items() if k.isupper() and isinstance(v, (int, float, tuple, list, str))}
obb = shell.optimalBoundingBox()
params['_outer'] = [obb.XLength, obb.YLength, obb.ZLength]
lbb = lid.optimalBoundingBox()
params['_lid'] = [lbb.XLength, lbb.YLength, lbb.ZLength]
params['_grille'] = grille
params['_XB'] = XB
params['_XV'], params['_ZG'], params['_ZD'] = XV, ZG, ZD
params['_vol'] = [shell.Volume, lid.Volume]

json.dump({'views': views, 'params': params}, open(os.path.join(BUILD, 'views.json'), 'w'))

mesh = {}
for k, s in [('Shell', shell), ('Lid', lid)] + list(comps.items()):
    pts, tri = s.tessellate(0.08)
    mesh[k] = {'p': [[round(v.x, 3), round(v.y, 3), round(v.z, 3)] for v in pts], 't': tri}
json.dump(mesh, open(os.path.join(BUILD, 'mesh.json'), 'w'))
App.Console.PrintMessage("export_views: %d видов, %d отверстий решетки -> %s\n" % (len(views), len(grille), BUILD))
