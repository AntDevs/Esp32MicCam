# -*- coding: utf-8 -*-
"""
3D превью корпуса с размерами: preview.png (внешний вид) и preview_inside.png (внутренности).
Читает _build/mesh.json и _build/views.json (их пишет tools/export_views.py во FreeCAD).
Запуск: python3 tools/previews.py
Размеры в мм; '*' - размер зависит от параметров, помеченных (!) в макросе.
"""
import os, json, math
import numpy as np
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
M = json.load(open(os.path.join(ROOT, '_build', 'mesh.json')))
P = json.load(open(os.path.join(ROOT, '_build', 'views.json')))['params']
FONT = '/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'
FONT_B = '/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf'

COL = {'Shell': (225, 222, 212), 'Lid': (150, 155, 165), 'XIAO_ESP32S3_Sense': (60, 60, 60),
       'USB_C_plug': (90, 90, 90), 'HLK_LD2410C': (40, 80, 200), 'Speaker_3070': (70, 40, 40),
       'NS4168_amp': (30, 140, 60), 'WiFi_FPC': (215, 150, 30)}
DIM = (200, 30, 30)       # цвет размеров
NOTE = (20, 70, 160)      # цвет выносок
SS = 2                    # суперсэмплинг


def fmt(v):
    s = ('%.2f' % abs(v)).rstrip('0').rstrip('.')
    return s.replace('.', ',')


def rot(yaw, pitch):
    a, b = math.radians(yaw), math.radians(pitch)
    Rz = np.array([[math.cos(a), -math.sin(a), 0], [math.sin(a), math.cos(a), 0], [0, 0, 1]])
    Rx = np.array([[1, 0, 0], [0, math.cos(b), -math.sin(b)], [0, math.sin(b), math.cos(b)]])
    return Rx @ Rz


class Dim:
    """Размер между p1 и p2 вдоль оси axis, размерная линия смещена на off от p1."""
    def __init__(self, p1, p2, axis, off, text=None, star=False):
        p1, p2, a, o = (np.array(v, float) for v in (p1, p2, axis, off))
        a = a / np.linalg.norm(a)
        L = float((p2 - p1) @ a)
        self.p1, self.p2 = p1, p2
        self.d1 = p1 + o
        self.d2 = p1 + o + a * L
        self.text = (text if text is not None else fmt(L)) + ('*' if star else '')

    def points(self):
        return [self.p1, self.p2, self.d1, self.d2]


class Note:
    """Выноска от точки p на (dx, dy) пикселей экрана (dy вниз)."""
    def __init__(self, p, dx, dy, text):
        self.p, self.dx, self.dy, self.text = np.array(p, float), dx, dy, text

    def points(self):
        return [self.p]


def clip_tris(V, ax, val, keep):
    """Обрезка треугольников V (n, 3, 3) плоскостью: ax-координата <= val ('lt') или >= val ('gt')."""
    d = (val - V[:, :, ax]) * (1 if keep == 'lt' else -1)      # >= 0 - остается
    full = V[(d >= 0).all(1)]
    out = []
    for t, e in zip(V[(d > 0).any(1) & (d < 0).any(1)], d[(d > 0).any(1) & (d < 0).any(1)]):
        poly = []
        for i in range(3):
            j = (i + 1) % 3
            if e[i] >= 0:
                poly.append(t[i])
            if e[i] * e[j] < 0:
                poly.append(t[i] + (t[j] - t[i]) * e[i] / (e[i] - e[j]))
        out += [(poly[0], poly[k], poly[k + 1]) for k in range(1, len(poly) - 1)]
    return np.concatenate([full, np.array(out)]) if out else full


def render(names, yaw, pitch, clip=None, size=(560, 820), title='', anno=(), margin=60):
    W, H = size[0] * SS, size[1] * SS
    R = rot(yaw, pitch)
    tris, cols = [], []
    for n in names:
        Pm = np.array(M[n]['p']); T = np.array(M[n]['t'])
        V = Pm[T]
        if clip is not None:
            V = clip_tris(V, *clip)
        tris.append(V); cols += [COL.get(n, (128, 128, 128))] * len(V)
    V = np.concatenate(tris); cols = np.array(cols, float)
    Q = V @ R.T
    # габарит кадра: модель + все точки размеров
    extra = [p for a in anno for p in a.points()]
    allp = np.concatenate([Q.reshape(-1, 3)] + ([np.array(extra) @ R.T] if extra else []))
    mn, mx = allp.min(0), allp.max(0)
    m = margin * SS
    top = 34 * SS
    sc = min((W - 2 * m) / (mx[0] - mn[0]), (H - 2 * m - top) / (mx[2] - mn[2]))
    ox = (W - (mx[0] - mn[0]) * sc) / 2 - mn[0] * sc
    oy = top + (H - top - (mx[2] - mn[2]) * sc) / 2 + mx[2] * sc

    def proj(p):
        q = np.asarray(p, float) @ R.T
        return np.array([ox + q[0] * sc, oy - q[2] * sc])

    sx = ox + Q[:, :, 0] * sc; sy = oy - Q[:, :, 2] * sc; dz = Q[:, :, 1]
    nrm = np.cross(Q[:, 1] - Q[:, 0], Q[:, 2] - Q[:, 0])
    nrm /= (np.linalg.norm(nrm, axis=1) + 1e-12)[:, None]
    Lv = np.array([-0.4, -0.8, 0.45]); Lv /= np.linalg.norm(Lv)
    sh = 0.35 + 0.65 * np.abs(nrm @ Lv)
    img = np.full((H, W, 3), 255.0); zb = np.full((H, W), np.inf)
    for i in range(len(Q)):
        x = sx[i]; y = sy[i]; z = dz[i]
        x0 = max(int(x.min()), 0); x1 = min(int(x.max()) + 1, W - 1)
        y0 = max(int(y.min()), 0); y1 = min(int(y.max()) + 1, H - 1)
        if x1 < x0 or y1 < y0:
            continue
        d = (y[1] - y[2]) * (x[0] - x[2]) + (x[2] - x[1]) * (y[0] - y[2])
        if abs(d) < 1e-9:
            continue
        gx, gy = np.meshgrid(np.arange(x0, x1 + 1) + 0.5, np.arange(y0, y1 + 1) + 0.5)
        a = ((y[1] - y[2]) * (gx - x[2]) + (x[2] - x[1]) * (gy - y[2])) / d
        b = ((y[2] - y[0]) * (gx - x[2]) + (x[0] - x[2]) * (gy - y[2])) / d
        c = 1 - a - b
        msk = (a >= -1e-6) & (b >= -1e-6) & (c >= -1e-6)
        if not msk.any():
            continue
        zz = a * z[0] + b * z[1] + c * z[2]
        sub = zb[y0:y1 + 1, x0:x1 + 1]; upd = msk & (zz < sub)
        sub[upd] = zz[upd]; img[y0:y1 + 1, x0:x1 + 1][upd] = cols[i] * sh[i]
    im = Image.fromarray(img.clip(0, 255).astype(np.uint8))
    dr = ImageDraw.Draw(im)
    f = ImageFont.truetype(FONT, 14 * SS)
    ft = ImageFont.truetype(FONT_B, 15 * SS)
    lw = max(1, int(1.2 * SS))

    def label(c, t, col, box=True):
        bb = dr.textbbox((0, 0), t, font=f)
        w, h = bb[2] - bb[0], bb[3] - bb[1]
        x0, y0 = c[0] - w / 2, c[1] - h / 2 - bb[1]
        if box:
            dr.rectangle((x0 - 3 * SS, c[1] - h / 2 - 3 * SS, x0 + w + 3 * SS, c[1] + h / 2 + 3 * SS),
                         fill=(255, 255, 255), outline=col, width=1)
        dr.text((x0, y0), t, font=f, fill=col)

    def arrow(tip, d, col):
        d = d / (np.linalg.norm(d) + 1e-9); n = np.array([-d[1], d[0]])
        L, w = 9 * SS, 3 * SS
        b = tip - d * L
        dr.polygon([tuple(tip), tuple(b + n * w), tuple(b - n * w)], fill=col)

    for a in anno:
        if isinstance(a, Dim):
            p1, p2, d1, d2 = (proj(v) for v in a.points())
            for p, d in ((p1, d1), (p2, d2)):
                v = d - p; Lp = np.linalg.norm(v)
                if Lp > 1:
                    u = v / Lp
                    dr.line([tuple(p + u * 2 * SS), tuple(d + u * 6 * SS)], fill=DIM, width=lw)
            v = d2 - d1; Lp = np.linalg.norm(v)
            if Lp < 1:
                continue
            u = v / Lp
            if Lp > 26 * SS:
                dr.line([tuple(d1), tuple(d2)], fill=DIM, width=lw)
                arrow(d1, -u, DIM); arrow(d2, u, DIM)
            else:
                dr.line([tuple(d1 - u * 16 * SS), tuple(d2 + u * 16 * SS)], fill=DIM, width=lw)
                arrow(d1, u, DIM); arrow(d2, -u, DIM)
            label((d1 + d2) / 2, a.text, DIM)
        else:
            p = proj(a.p)
            q = p + np.array([a.dx, a.dy]) * SS
            dr.ellipse((p[0] - 3 * SS, p[1] - 3 * SS, p[0] + 3 * SS, p[1] + 3 * SS), fill=NOTE)
            dr.line([tuple(p), tuple(q)], fill=NOTE, width=lw)
            lines = a.text.split('\n')
            bbs = [dr.textbbox((0, 0), t, font=f) for t in lines]
            w = max(b[2] - b[0] for b in bbs); lh = 18 * SS
            x0 = q[0] + 3 * SS if a.dx >= 0 else q[0] - w - 3 * SS
            dr.line([(q[0], q[1]), (x0 + w if a.dx >= 0 else x0, q[1])], fill=NOTE, width=lw)
            y0 = q[1] - lh * len(lines) - 1 * SS
            dr.rectangle((x0 - 2 * SS, y0, x0 + w + 2 * SS, q[1] - 2 * SS), fill=(255, 255, 255))
            for i, t in enumerate(lines):
                dr.text((x0, y0 + i * lh), t, font=f, fill=NOTE)
    dr.text((10 * SS, 8 * SS), title, font=ft, fill=(0, 0, 0))
    return im.resize((W // SS, H // SS), Image.LANCZOS)


# =============================================================================
g = P
OW, OD, OH = P['_outer']
FT, WALL, LT, LG = g['FRONT_T'], g['WALL'], g['LID_T'], g['LID_GAP']
IW, ID, IH = g['IN_W'], g['IN_D'], g['IN_H']
X0, X1 = g['XL_OUT'], g['XR_OUT']          # камера на x = 0, отсек антенны справа
BX0, BX1 = g['BAY_X0'], g['BAY_X1']
YF, YB = -FT, ID + LT
ZB, ZT = -WALL, IH + WALL
CAMX, CAMZ = g['CAM_X'], g['CAM_Z']
MICX, MICZ = g['X_X'] + g['MIC_DX'], g['X_Z0'] + g['MIC_DZ']
GR = P['_grille']
GXM = max(abs(p[0]) for p in GR); GZ0 = min(p[1] for p in GR) - g['GRILLE_D'] / 2
GZ1 = max(p[1] for p in GR) + g['GRILLE_D'] / 2
SZC, SZ0, SZ1 = g['S_ZC'], g['S_Z0'], g['S_Z1']
RZ0, RZ1, RY0 = g['R_Z0'], g['R_Z1'], g['R_Y0']
(BXL, BXR), BZ0, BZ1 = g['BOSS_XS'], g['BOSS_ZS'][0], g['BOSS_ZS'][1]
USBY, UW, UH = g['USB_Y'], g['USB_HOLE_W'], g['USB_HOLE_H']
IXL = g['IN_XL']                             # левая внутренняя стенка (ниша усилителя)
LXL, LXR = IXL + LG, BX1 - LG
KZ = g['KEY_Z']
AHZ = g['A_HZ']
AT0, AT1 = g['A_X1'] - g['A_H'], g['A_X1'] + g['A_BOT']   # усилитель: вся толщина с разъемами
XZ0, XZ1 = g['X_Z0'], g['X_Z1']
X_, Y_, Z_ = (1, 0, 0), (0, 1, 0), (0, 0, 1)


def cen(n):
    p = np.array(M[n]['p']); return (p.min(0) + p.max(0)) / 2


def bb(n):
    p = np.array(M[n]['p']); return p.min(0), p.max(0)


comp = [k for k in M if k not in ('Shell', 'Lid')]
FPC = (g['ANT_FPC_Y0'], g['ANT_FPC_Y0'] + g['ANT_FPC_W'], g['ANT_FPC_Z0'], g['ANT_FPC_Z0'] + g['ANT_FPC_L'])
CBL = (g['CBL_Y'], g['CBL_Z'] + g['CBL_H'] / 2)


def front():
    a = math.radians(45); r = g['LENS_CONE'] / 2
    return render(['Shell'], 0, 0, title='Спереди', anno=[
        Dim((X0, YF, ZB), (X1, YF, ZB), X_, (0, 0, -10)),
        Dim((X0, YF, ZB), (X0, YF, ZT), Z_, (-10, 0, 0)),
        Dim((X1, YF, ZB), (CAMX + r, YF, CAMZ), Z_, (8, 0, 0), text=fmt(CAMZ + WALL), star=True),
        Dim((X1, YF, ZB), (GXM, YF, SZC), Z_, (17, 0, 0), text=fmt(SZC + WALL)),
        Dim((-GXM, YF, GZ0), (-GXM, YF, GZ1), Z_, (-6, 0, 0)),
        Note((CAMX - r * math.cos(a), YF, CAMZ + r * math.sin(a)), -40, -60,
             'объектив\nØ%s / Ø%s' % (fmt(g['LENS_CONE']), fmt(g['LENS_HOLE']))),
        Note((MICX, YF, MICZ), 70, -45, 'микрофон\n3×Ø%s*' % fmt(g['MIC_HOLE'])),
        Note((GXM - 2, YF, GZ1 - 6), 30, -40, '%d×Ø%s\nшаг %s' % (len(GR), fmt(g['GRILLE_D']), fmt(g['GRILLE_P']))),
        Note((g['R_W'] / 2 - 2, YF, RZ1), 30, -30, 'радар\nстенка %s' % fmt(FT + g['R_PAD'])),
    ])


def front_iso():
    return render(['Shell'], -35, 20, title='Спереди, изометрия', anno=[
        Dim((X0, YF, ZB), (X1, YF, ZB), X_, (0, 0, -10)),
        Dim((X1, YF, ZB), (X1, YB, ZB), Y_, (0, 0, -10)),
        Dim((X0, YF, ZB), (X0, YF, ZT), Z_, (-10, 0, 0)),
        Note((0, YF + UW * 0, ZB), -60, 40, 'окно USB-C\n%s×%s* снизу' % (fmt(UW), fmt(UH))),
    ])


def back_comps():
    xc, rc, sc_, ac = (cen(n) for n in ('XIAO_ESP32S3_Sense', 'HLK_LD2410C', 'Speaker_3070', 'NS4168_amp'))
    return render(['Shell'] + comp, 180 + 35, 20, size=(640, 820), margin=70, title='Сзади, без крышки', anno=[
        Dim((IXL, ID, IH), (IW / 2, ID, IH), X_, (0, 0, 10)),
        Dim((BX0, ID, IH), (BX1, ID, IH), X_, (0, 0, 22)),
        Dim((IXL, ID, 0), (IXL, ID, IH), Z_, (-10, 0, 0)),
        Dim((X1, YF, ZT), (X1, YB, ZT), Y_, (0, 0, 10)),
        Note((xc[0], bb('XIAO_ESP32S3_Sense')[1][1], xc[2]), -90, 50, 'XIAO ESP32S3\nSense'),
        Note((rc[0], bb('HLK_LD2410C')[1][1], rc[2]), -100, 30, 'HLK-LD2410C'),
        Note((sc_[0], bb('Speaker_3070')[1][1], SZ1 - 6), -100, -30, 'динамик 3070'),
        Note((g['A_X1'], bb('NS4168_amp')[1][1], g['A_Z0'] + 30), 40, -60, 'ЦАП-усилитель\nна левой стенке'),
    ])


def lid_inner():
    return render(['Lid'], -30, 20, title='Крышка изнутри: деталей на ней нет', anno=[
        Dim((LXL, ID, LG), (LXR, ID, LG), X_, (0, 0, -10)),
        Dim((LXL, ID, LG), (LXL, ID, IH - LG), Z_, (-10, 0, 0)),
        Dim((BXL, ID, BZ1), (BXR, ID, BZ1), X_, (0, 0, 12)),
        Dim((LXR, ID, BZ0), (LXR, ID, BZ1), Z_, (10, 0, 0)),
        Note((0, ID - 4.3, KZ[0] + 4), 15, 70, 'карманы под\nголовки винтов'),
        Note((BXR, ID, BZ0), 40, 30, '4×Ø%s\nзенк. Ø%s' % (fmt(g['SCREW_D']), fmt(g['CSK_D']))),
    ])


def lid_wall():
    return render(['Lid'], 180 + 30, 15, title='Крышка, сторона к стене', anno=[
        Dim((LXL, YB, LG), (LXR, YB, LG), X_, (0, 0, -10)),
        Dim((LXL, YB, LG), (LXL, YB, IH - LG), Z_, (-10, 0, 0)),
        Dim((0, YB, KZ[0]), (0, YB, KZ[1]), Z_, (LXR + 8, 0, 0)),
        Dim((0, YB, LG), (0, YB, KZ[0]), Z_, (LXR + 8, 0, 0), text=fmt(KZ[0] - LG)),
        Dim((LXL, YB, IH - LG), (LXL, ID, IH - LG), Y_, (0, 0, 8)),
        Note((g['KEY_HEAD'] / 2 * 0.7, YB, KZ[1] - 3), 45, -30,
             'паз Ø%s + %s\nголовка ≤8, шейка ≤4' % (fmt(g['KEY_HEAD']), fmt(g['KEY_SLOT']))),
    ])


def section():
    xc, rc, sc_, ac = (cen(n) for n in ('XIAO_ESP32S3_Sense', 'HLK_LD2410C', 'Speaker_3070', 'NS4168_amp'))
    return render(['Shell', 'Lid'] + comp, -90, 0, clip=(0, 0.0, 'lt'), size=(760, 1500),
                  title='Разрез по оси X=0 (лицевая сторона слева)', anno=[
        Dim((0, YF, ZT), (0, YB, ZT), Y_, (0, 0, 10)),
        Dim((0, YB, ZB), (0, YB, ZT), Z_, (0, 10, 0)),
        Dim((0, YF, ZB), (0, YF, CAMZ), Z_, (0, -10, 0), text=fmt(CAMZ + WALL), star=True),
        Dim((0, YF, RZ1), (0, g['R_PAD'], RZ1), Y_, (0, 0, 5), text=fmt(FT + g['R_PAD'])),
        Dim((0, g['R_PAD'], RZ0), (0, RY0, RZ0), Y_, (0, 0, -5)),
        Dim((0, 0, SZ0 + 6), (0, g['S_GAP'], SZ0 + 6), Y_, (0, 0, 0)),
        Dim((0, YF, ZB), (0, 0, ZB), Y_, (0, 0, -6)),
        Dim((0, ID, ZB), (0, YB, ZB), Y_, (0, 0, -6)),
        Note((0, xc[1], xc[2]), 140, 20, 'XIAO ESP32S3 Sense'),
        Note((0, RY0 + 0.6, rc[2]), 150, -10, 'HLK-LD2410C'),
        Note((0, sc_[1], sc_[2] + 15), 150, -20, 'динамик 3070'),
        Note((0, g['A_Y1'] - 2, g['A_Z0'] + 25), 60, -60, 'ЦАП-усилитель\n(на левой стенке)'),
        Note((0, USBY, ZB - 8), 80, 20, 'USB-C'),
    ])


def lower_back(with_comps):
    names = ['Shell'] + ([c for c in comp if c not in ('WiFi_FPC', 'NS4168_amp', 'Speaker_3070')] if with_comps else [])
    an = [Dim((IXL, ID, 0), (IW / 2, ID, 0), X_, (0, 0, -6)),
          Dim((BX0, ID, 0), (BX1, ID, 0), X_, (0, 0, -6))]
    if with_comps:
        xc, rc = cen('XIAO_ESP32S3_Sense'), cen('HLK_LD2410C')
        an += [Dim((BXL, ID, BZ0), (BXR, ID, BZ0), X_, (0, 0, -12)),
               Note((xc[0] + 3, bb('XIAO_ESP32S3_Sense')[1][1], xc[2]), 70, 40, 'XIAO + радиатор'),
               Note((rc[0] - 6, g['R_Y1'] + 1.8, RZ0 + 4), -90, -50, 'HLK-LD2410C')]
        title = 'Низ корпуса сзади, с компонентами'
    else:
        hw = g['X_W'] / 2 + g['FIT']; rw = g['R_W'] / 2 + g['FIT']
        an += [Dim((-hw, 0, XZ1), (hw, 0, XZ1), X_, (0, 0, 4)),
               Dim((-rw, 0, RZ1), (rw, 0, RZ1), X_, (0, 0, 5)),
               Dim((-UW / 2, USBY + UH / 2, 0), (UW / 2, USBY + UH / 2, 0), X_, (0, 3, 0), star=True),
               Dim((BXL, ID, BZ0), (BXR, ID, BZ0), X_, (0, 0, -12)),
               Note((-hw - 1.2, 6, (XZ0 + XZ1) / 2), -80, 60, 'защелки XIAO'),
               Note((-rw - 1.2, 6, RZ0 + 8), -70, -60, 'защелки радара'),
               Note((IW / 2, CBL[0], CBL[1]), 70, -50, 'окно кабеля\nантенны'),
               Note((g['UFL_SIDE'] * (g['X_W'] / 2 - 0.3 - g['UFL_W'] / 2), (g['PCB_Y1'] + g['SHIELD_Y']) / 2,
                     XZ1 + g['FIT'] + 2.6), -110, -10, 'вырез под U.FL')]
        title = 'Низ корпуса сзади, без компонентов'
    return render(names, 180 - 25, 30, clip=(2, 42.9, 'lt'), size=(760, 900), title=title, anno=an)


def bay():
    vy = (g['SHIELD_Y'] + ID - 3) / 2
    vz = g['X_Z0'] + 4 + (g['X_L'] - 8) / 2 + g['VENT_DZ']
    return render(['Shell', 'WiFi_FPC'], 90, 0, clip=(0, P['_XB'], 'gt'), size=(600, 1500),
                  title='Отсек антенны: стенка изнутри (лицо справа)', anno=[
        Dim((BX1, YF, ZB), (BX1, YB, ZB), Y_, (0, 0, -10)),
        Dim((BX1, YB, ZB), (BX1, YB, ZT), Z_, (0, 10, 0)),
        Dim((BX1, FPC[0], FPC[3]), (BX1, FPC[1], FPC[3]), Y_, (0, 0, 6)),
        Dim((BX1, FPC[1], FPC[2]), (BX1, FPC[1], FPC[3]), Z_, (0, 5, 0)),
        Dim((BX1, YF, ZB), (BX1, YF, FPC[2]), Z_, (0, -8, 0), text=fmt(FPC[2] + WALL)),
        Dim((BX1, YF, FPC[2]), (BX1, FPC[0], FPC[2]), Y_, (0, 0, -5), text=fmt(FPC[0] + FT)),
        Note((BX1, (FPC[0] + FPC[1]) / 2, FPC[3] - 8), 90, 60,
             'антенна Wi-Fi FPC %s×%s\nна клей, вертикально' % (fmt(g['ANT_FPC_L']), fmt(g['ANT_FPC_W']))),
        Note((BX1, vy, vz), 90, 40, 'вентиляция'),
    ])


def amp_wall():
    yc, z0 = g['A_YC'], g['A_Z0']
    return render(['Shell', 'NS4168_amp'], -90 - 28, 22, clip=(0, -12.8, 'lt'), size=(700, 1500),
                  title='ЦАП-усилитель на левой стенке', anno=[
        Dim((AT0, yc, z0), (AT1, yc, z0), X_, (0, 0, -16), star=True),
        Dim((g['A_X1'], g['A_Y1'], z0), (g['A_X1'], g['A_Y1'], z0 + g['A_L']), Z_, (0, 12, 0)),
        Dim((g['A_X1'], g['A_Y0'], z0 + g['A_L']), (g['A_X1'], g['A_Y1'], z0 + g['A_L']), Y_, (0, 0, 8)),
        Dim((g['A_X1'], YF, ZB), (g['A_X1'], YF, z0), Z_, (0, -8, 0), text=fmt(z0 + WALL)),
        Note((AT1, yc, z0 - 2), -60, 90, 'белый разъем\nснизу платы*'),
        Note((g['A_X1'] + 0.5, yc + g['A_HOLE_X'], AHZ), 70, -70, 'защелка\nв отверстии'),
        Note((g['A_X1'] + 2.7, g['A_Y0'] + 6, AHZ), -40, -90, 'паз для платы'),
        Note((g['S_CL_X'], 6.8, g['S_Z1'] - g['S_CL_DZ']), 60, -50, 'винт M3 с шайбой:\nприжим динамика'),
    ])


def sheet(views, fn):
    Wt = sum(v.width for v in views); Ht = max(v.height for v in views)
    s = Image.new('RGB', (Wt, Ht + 26), 'white'); x = 0
    for v in views:
        s.paste(v, (x, 0)); x += v.width
    d = ImageDraw.Draw(s)
    d.text((10, Ht + 4), 'Размеры в мм. Габарит %s × %s × %s. * — уточнить по компонентам (параметры (!) в макросе).'
           % (fmt(OW), fmt(OD), fmt(OH)), font=ImageFont.truetype(FONT, 14), fill=(60, 60, 60))
    s.save(os.path.join(ROOT, fn)); print(fn, s.size)


VIEWS = {
    'preview.png': ['front()', 'front_iso()', 'back_comps()', 'lid_inner()', 'lid_wall()'],
    'preview_inside.png': ['section()', 'lower_back(True)', 'lower_back(False)', 'amp_wall()', 'bay()'],
}


def one(expr):
    return eval(expr)


if __name__ == '__main__':
    # виды независимы: считаем параллельно, оставляя системе хотя бы одно ядро
    from multiprocessing import Pool
    todo = [v for vs in VIEWS.values() for v in vs]
    with Pool(max(1, min(6, (os.cpu_count() or 2) - 1))) as pool:
        done = dict(zip(todo, pool.map(one, todo, chunksize=1)))
    for fn, vs in VIEWS.items():
        sheet([done[v] for v in vs], fn)
