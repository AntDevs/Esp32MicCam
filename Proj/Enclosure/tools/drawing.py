# -*- coding: utf-8 -*-
"""
Инженерный чертеж корпуса (A3, 1:1) из _build/views.json -> PDF (3 листа), SVG и PNG.
Запуск: python3 tools/drawing.py   (после tools/export_views.py во FreeCAD)
"""
import os, json, math, datetime
import cairo

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = json.load(open(os.path.join(ROOT, '_build', 'views.json')))
VW, P = DATA['views'], DATA['params']
OUT = os.path.join(ROOT, 'drawing')
os.makedirs(OUT, exist_ok=True)

MM = 72 / 25.4
SW, SH = 420, 297
FONT = 'DejaVu Sans'
LW_VIS, LW_THIN = 0.5, 0.18


def fmt(v):
    s = '%.2f' % abs(v)
    s = s.rstrip('0').rstrip('.')
    return s.replace('.', ',')   # десятичная запятая по ГОСТ


class Sheet:
    def __init__(self, ctx):
        self.c = ctx

    # ------------------------------------------------------------ примитивы
    def lw(self, w, dash=None):
        self.c.set_line_width(w)
        self.c.set_dash(dash or [])

    def line(self, a, b, w=LW_THIN, dash=None):
        self.lw(w, dash)
        self.c.move_to(*a); self.c.line_to(*b); self.c.stroke()

    def poly(self, pts, w=LW_VIS, dash=None, close=False):
        if len(pts) < 2:
            return
        self.lw(w, dash)
        self.c.move_to(*pts[0])
        for p in pts[1:]:
            self.c.line_to(*p)
        if close:
            self.c.close_path()
        self.c.stroke()

    def text(self, x, y, s, size=3.5, angle=0.0, anchor='c', bold=False):
        c = self.c
        c.select_font_face(FONT, cairo.FONT_SLANT_NORMAL,
                           cairo.FONT_WEIGHT_BOLD if bold else cairo.FONT_WEIGHT_NORMAL)
        c.set_font_size(size)
        ext = c.text_extents(s)
        dx = {'c': -ext.x_advance / 2, 'l': 0, 'r': -ext.x_advance}[anchor]
        c.save(); c.translate(x, y); c.rotate(angle); c.move_to(dx, 0); c.show_text(s); c.restore()
        return ext.x_advance

    def text_w(self, s, size=3.5):
        self.c.select_font_face(FONT, cairo.FONT_SLANT_NORMAL, cairo.FONT_WEIGHT_NORMAL)
        self.c.set_font_size(size)
        return self.c.text_extents(s).x_advance

    def arrow(self, tip, d):
        """Стрелка размерной линии: острие tip, направление d (единичный вектор, куда смотрит острие)."""
        L, Wd = 2.5, 0.45
        bx, by = tip[0] - d[0] * L, tip[1] - d[1] * L
        nx, ny = -d[1] * Wd, d[0] * Wd
        c = self.c
        c.move_to(*tip); c.line_to(bx + nx, by + ny); c.line_to(bx - nx, by - ny); c.close_path(); c.fill()

    def wrap(self, x, y, s, width, size=2.8, lead=1.45):
        words = s.split(' ')
        line = ''
        for w in words:
            t = (line + ' ' + w).strip()
            if self.text_w(t, size) > width and line:
                self.text(x, y, line, size, anchor='l'); y += size * lead; line = w
            else:
                line = t
        if line:
            self.text(x, y, line, size, anchor='l'); y += size * lead
        return y

    # ------------------------------------------------------------ рамка и основная надпись
    def frame(self, title, code, sheet_no, sheets, material='PLA Pro+ (Alma)'):
        self.lw(0.25); self.c.rectangle(0, 0, SW, SH); self.c.stroke()
        self.lw(0.7); self.c.rectangle(20, 5, SW - 25, SH - 10); self.c.stroke()
        x0, y0, w, h = SW - 5 - 185, SH - 5 - 40, 185, 40
        self.lw(0.7); self.c.rectangle(x0, y0, w, h); self.c.stroke()
        # графы
        for yy in (y0 + 8, y0 + 16, y0 + 24, y0 + 32):
            self.line((x0, yy), (x0 + 65, yy), 0.25)
        for xx in (x0 + 17, x0 + 40, x0 + 55):
            self.line((xx, y0), (xx, y0 + 40), 0.25)
        self.line((x0 + 65, y0), (x0 + 65, y0 + 40), 0.7)
        self.line((x0 + 65, y0 + 15), (x0 + 185, y0 + 15), 0.7)
        self.line((x0 + 135, y0 + 15), (x0 + 135, y0 + 40), 0.7)
        self.line((x0 + 135, y0 + 23), (x0 + 185, y0 + 23), 0.25)
        self.line((x0 + 135, y0 + 31), (x0 + 185, y0 + 31), 0.25)
        for xx in (x0 + 152, x0 + 168):
            self.line((xx, y0 + 15), (xx, y0 + 31), 0.25)
        rows = [('Разраб.', '', ''), ('Пров.', '', ''), ('Т.контр.', '', ''), ('Н.контр.', '', ''),
                ('Утв.', '', datetime.date.today().strftime('%d.%m.%y'))]
        for i, (a, b, d) in enumerate(rows):
            yy = y0 + 5.8 + i * 8
            self.text(x0 + 1.5, yy, a, 2.5, anchor='l')
            if d:
                self.text(x0 + 60, yy, d, 1.9)
        self.text(x0 + 125, y0 + 10, code, 6, bold=True)
        self.text(x0 + 100, y0 + 23, title, 4.2)
        self.text(x0 + 100, y0 + 30, 'для XIAO ESP32S3 Sense', 3)
        self.text(x0 + 100, y0 + 36.5, material, 3)
        self.text(x0 + 143.5, y0 + 20.5, 'Лит.', 2.5); self.text(x0 + 160, y0 + 20.5, 'Масса', 2.5)
        self.text(x0 + 176.5, y0 + 20.5, 'Масштаб', 2.5)
        self.text(x0 + 176.5, y0 + 28.5, '1:1', 3.5)
        self.text(x0 + 160, y0 + 28.5, '—', 3)
        self.text(x0 + 150, y0 + 36, 'Лист %d' % sheet_no, 2.8)
        self.text(x0 + 172, y0 + 36, 'Листов %d' % sheets, 2.8)
        # графа обозначения сверху слева (повернутая)
        self.lw(0.7); self.c.rectangle(20, 5, 70, 14); self.c.stroke()
        self.text(55, 14, code, 5, angle=0, bold=True)


class View:
    """Вид в масштабе 1:1: (vx, vy) координаты вида -> лист (ox + vx, oy - vy)."""
    def __init__(self, sh, key, ox, oy, mirror_hatch=False):
        self.s, self.d, self.ox, self.oy = sh, VW[key], ox, oy

    def S(self, x, y):
        return (self.ox + x, self.oy - y)

    def draw(self, smooth=True, hatch_keys=('hatch',), hatch_angles=(45, -45)):
        for k, ang in zip(hatch_keys, hatch_angles):
            if self.d.get(k):
                self.hatch(self.d[k], ang)
        self.s.c.set_source_rgb(0, 0, 0)
        if smooth:
            for pl in self.d['smooth']:
                self.s.poly([self.S(*p) for p in pl], LW_THIN)
        for pl in self.d['vis']:
            self.s.poly([self.S(*p) for p in pl], LW_VIS)
        for pl in self.d.get('comp', []):
            self.s.poly([self.S(*p) for p in pl], 0.25)
        for pl in self.d.get('hid', []):
            self.s.poly([self.S(*p) for p in pl], LW_THIN, [1.5, 1])

    def hatch(self, polys, ang, step=1.6):
        c = self.s.c
        c.save()
        c.new_path()
        xs, ys = [], []
        for pl in polys:
            pts = [self.S(*p) for p in pl]
            c.move_to(*pts[0])
            for p in pts[1:]:
                c.line_to(*p)
            c.close_path()
            xs += [p[0] for p in pts]; ys += [p[1] for p in pts]
        c.set_fill_rule(cairo.FILL_RULE_EVEN_ODD)
        c.clip()
        x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
        t = math.tan(math.radians(ang))
        span = (y1 - y0) * abs(t) + (x1 - x0)
        n = int(span / step) + 4
        self.s.lw(0.13)
        for i in range(-2, n):
            xa = x0 - (y1 - y0) * abs(t) + i * step
            if ang > 0:
                c.move_to(xa, y1); c.line_to(xa + (y1 - y0) * t, y0)
            else:
                c.move_to(xa, y0); c.line_to(xa - (y1 - y0) * t, y1)
        c.stroke()
        c.restore()

    def title(self, s, dy=10):
        bb = self.d['bbox']
        x, _ = self.S((bb[0] + bb[1]) / 2, 0)
        _, y = self.S(0, bb[3])
        self.s.text(x, y - dy, s, 3.5)

    # ------------------------------------------------------------ размеры
    def hdim(self, x1, x2, y1, y2, yd, text=None, star=False, below_text=False):
        s = self.s
        A, B = self.S(x1, y1), self.S(x2, y2)
        d = self.S(0, yd)[1]
        for P_ in (A, B):
            sg = 1 if d > P_[1] else -1
            s.line((P_[0], P_[1] + sg * 0.8), (P_[0], d + sg * 1.5))
        xa, xb = sorted((A[0], B[0]))
        t = (text if text is not None else fmt(x2 - x1)) + ('*' if star else '')
        tw = s.text_w(t)
        if xb - xa >= 7.5:
            s.line((xa, d), (xb, d))
            s.arrow((xa, d), (-1, 0)); s.arrow((xb, d), (1, 0))
            if tw + 2 < xb - xa:
                s.text((xa + xb) / 2, d - 0.9, t)
            else:
                s.line((xb, d), (xb + tw + 2, d)); s.text(xb + 1, d - 0.9, t, anchor='l')
        else:
            s.line((xa - 5, d), (xb + 5 + tw, d))
            s.arrow((xa, d), (1, 0)); s.arrow((xb, d), (-1, 0))
            s.text(xb + 4.5, d - 0.9, t, anchor='l')

    def vdim(self, y1, y2, x1, x2, xd, text=None, star=False):
        s = self.s
        A, B = self.S(x1, y1), self.S(x2, y2)
        d = self.S(xd, 0)[0]
        for P_ in (A, B):
            sg = 1 if d > P_[0] else -1
            s.line((P_[0] + sg * 0.8, P_[1]), (d + sg * 1.5, P_[1]))
        ya, yb = sorted((A[1], B[1]))
        t = (text if text is not None else fmt(y2 - y1)) + ('*' if star else '')
        tw = s.text_w(t)
        if yb - ya >= 7.5:
            s.line((d, ya), (d, yb))
            s.arrow((d, ya), (0, -1)); s.arrow((d, yb), (0, 1))
            if tw + 2 < yb - ya:
                s.text(d - 0.9, (ya + yb) / 2, t, angle=-math.pi / 2)
            else:
                s.line((d, ya), (d, ya - tw - 2)); s.text(d - 0.9, ya - 1, t, angle=-math.pi / 2, anchor='l')
        else:
            s.line((d, ya - 5 - tw), (d, yb + 5))
            s.arrow((d, ya), (0, 1)); s.arrow((d, yb), (0, -1))
            s.text(d - 0.9, ya - 4.5, t, angle=-math.pi / 2, anchor='l')

    def leader(self, x, y, dx, dy, text, dot=False):
        """Выноска: от точки (x, y) вида на (dx, dy) мм листа (dy вверх), полка с текстом."""
        s = self.s
        a = self.S(x, y)
        b = (a[0] + dx, a[1] - dy)
        s.line(a, b)
        lines = text.split('\n')
        tw = max(s.text_w(t, 3) for t in lines) + 1
        sgn = 1 if dx >= 0 else -1
        s.line(b, (b[0] + sgn * tw, b[1]))
        for i, t in enumerate(lines):
            s.text(b[0] + sgn * 0.5 if sgn > 0 else b[0] - 0.5, b[1] - 0.9 + i * 4.2, t, 3,
                   anchor='l' if sgn > 0 else 'r')
        if dot:
            s.c.arc(a[0], a[1], 0.5, 0, 2 * math.pi); s.c.fill()
        else:
            d = (a[0] - b[0], a[1] - b[1]); L = math.hypot(*d)
            s.arrow(a, (d[0] / L, d[1] / L))

    def center(self, x, y, r, ext=2.0):
        s = self.s
        a = self.S(x, y)
        s.line((a[0] - r - ext, a[1]), (a[0] + r + ext, a[1]), LW_THIN, [6, 1, 1, 1])
        s.line((a[0], a[1] - r - ext), (a[0], a[1] + r + ext), LW_THIN, [6, 1, 1, 1])

    def axis_v(self, x, y0, y1):
        self.s.line(self.S(x, y0), self.S(x, y1), LW_THIN, [8, 1.5, 1, 1.5])

    def axis_h(self, y, x0, x1):
        self.s.line(self.S(x0, y), self.S(x1, y), LW_THIN, [8, 1.5, 1, 1.5])

    def phantom_rect(self, x0, x1, y0, y1):
        a, b = self.S(x0, y1), self.S(x1, y0)
        self.s.lw(LW_THIN, [5, 1, 1, 1, 1, 1]); self.s.c.rectangle(a[0], a[1], b[0] - a[0], b[1] - a[1]); self.s.c.stroke()

    def balloon(self, x, y, dx, dy, n):
        s = self.s
        a = self.S(x, y); b = (a[0] + dx, a[1] - dy)
        s.c.arc(a[0], a[1], 0.5, 0, 2 * math.pi); s.c.fill()
        d = (b[0] - a[0], b[1] - a[1]); L = math.hypot(*d)
        e = (b[0] - d[0] / L * 3.5, b[1] - d[1] / L * 3.5)
        s.line(a, e)
        s.lw(0.25); s.c.arc(b[0], b[1], 3.5, 0, 2 * math.pi); s.c.stroke()
        s.text(b[0], b[1] + 1.4, str(n), 4)


# =============================================================================
# производные размеры (те же формулы, что в макросе)
# =============================================================================
g = P
W, WALL, FT, LT = g['W'], g['WALL'], g['FRONT_T'], g['LID_T']
IW, ID, IH = g['IN_W'], g['IN_D'], g['IN_H']
OW, OD, OH = P['_outer']
CAMX, CAMZ = g['CAM_X'], g['CAM_Z']
MICX, MICZ = g['X_X'] + g['MIC_DX'], g['X_Z0'] + g['MIC_DZ']
(BXL, BXR), BZ0, BZ1 = g['BOSS_XS'], g['BOSS_ZS'][0], g['BOSS_ZS'][1]
XL, XR = g['XL_OUT'], g['XR_OUT']            # наружные плоскости: камера на x = 0, отсек антенны справа
BX0, BX1 = g['BAY_X0'], g['BAY_X1']
XB = P['_XB']                                # плоскость разреза Б-Б
LXL, LXR = g['IN_XL'] + g['LID_GAP'], BX1 - g['LID_GAP']   # крышка
IXL = g['IN_XL']                             # левая внутренняя стенка (ниша усилителя)
GR = P['_grille']
gxmax = max(abs(p[0]) for p in GR); gzmin = min(p[1] for p in GR); gzmax = max(p[1] for p in GR)
GD = g['GRILLE_D']
SZC, SZ0, SZ1 = g['S_ZC'], g['S_Z0'], g['S_Z1']
RZ0, RZ1, RPAD, RY0 = g['R_Z0'], g['R_Z1'], g['R_PAD'], g['R_Y0']
XZ0, XZ1 = g['X_Z0'], g['X_Z1']
USBY = g['USB_Y']
LG = g['LID_GAP']
FIT, FL = g['FIT'], g['FIT_LOOSE']
AX0, AX1, AY0, AY1 = g['A_X0'], g['A_X1'], g['A_Y0'], g['A_Y1']   # плата усилителя (плоскость YZ)
AZ0, AZ1, A_HZ = g['A_Z0'], g['A_Z0'] + g['A_L'], g['A_HZ']
AT0, AT1 = AX1 - g['A_H'], AX1 + g['A_BOT']                       # вся толщина с разъемами
SCX, SCZ = g['S_CL_X'], (g['S_Z0'] + g['S_CL_DZ'], g['S_Z1'] - g['S_CL_DZ'])
KZ = g['KEY_Z']
VENTB = None
VENT = [XZ0 + 4 + i * (g['X_L'] - 8) / max(g['VENT_N'] - 1, 1) for i in range(int(g['VENT_N']))]
VENTB = [v + g['VENT_DZ'] for v in VENT]
FPC = (g['ANT_FPC_Y0'], g['ANT_FPC_Y0'] + g['ANT_FPC_W'], g['ANT_FPC_Z0'], g['ANT_FPC_Z0'] + g['ANT_FPC_L'])
NSH = 3


def cut_line(sh, m, x, letter):
    """Линия разреза на виде m в плоскости x (взгляд в сторону -X: стрелки влево)."""
    for y0, y1 in ((IH + WALL + 2.5, IH + WALL + 8), (-WALL - 2.5, -WALL - 6.5)):
        sh.line(m.S(x, y0), m.S(x, y1), 0.8)
        xx = m.S(x, 0)[0]
        yy = m.S(0, max(y0, y1) if y0 > 0 else min(y0, y1))[1]
        sh.line((xx, yy), (xx - 6, yy), 0.3); sh.arrow((xx - 6, yy), (-1, 0))
        sh.text(xx - 9, yy + 1.3, letter, 4)


def sheet1(sh):
    sh.frame('Корпус', 'DCE-001', 1, NSH)
    OY = 205
    # --- главный вид (спереди)
    m = View(sh, 'front', 88, OY)
    m.draw()
    m.axis_v(0, -6, IH + WALL + 4)
    m.center(CAMX, CAMZ, g['LENS_CONE'] / 2)
    m.axis_h(SZC, -gxmax - 4, gxmax + 4)
    m.phantom_rect(-g['R_W'] / 2 - 2, g['R_W'] / 2 + 2, RZ0 - 2, RZ1 + 2)
    m.phantom_rect(BX0, BX1, 0, IH)
    m.leader(BX1 - 2, 96, 8, 6, 'отсек антенны\n(внутри), лист 2', dot=True)
    L = XL
    m.vdim(-WALL, CAMZ, L, CAMX - 3, L - 7, text=fmt(CAMZ + WALL), star=True)
    m.vdim(gzmin - GD / 2, gzmax + GD / 2, -gxmax, -gxmax, L - 7)
    m.vdim(-WALL, MICZ, L, MICX, L - 14, text=fmt(MICZ + WALL), star=True)
    m.vdim(-WALL, SZC, L, -gxmax - 4, L - 21, text=fmt(SZC + WALL))
    m.vdim(-WALL, IH + WALL, L, L, L - 28)
    m.hdim(XL, XR, -WALL, -WALL, -WALL - 19)
    m.hdim(XL, 0, -WALL, CAMZ, -WALL - 12)
    m.hdim(0, MICX, CAMZ, MICZ, -WALL - 12, star=True)
    m.hdim(-gxmax - GD / 2, gxmax + GD / 2, gzmax, gzmax, gzmax + 7)
    a = math.radians(45)
    m.leader(CAMX + g['LENS_CONE'] / 2 * math.cos(a), CAMZ + g['LENS_CONE'] / 2 * math.sin(a), 16, 8,
             'Ø%s / Ø%s внутри' % (fmt(g['LENS_CONE']), fmt(g['LENS_HOLE'])))
    m.leader(MICX, MICZ - g['MIC_P'], 12, -9, '3 отв. Ø%s, шаг %s' % (fmt(g['MIC_HOLE']), fmt(g['MIC_P'])))
    hx, hz = max(GR, key=lambda p: p[0] + p[1])
    m.leader(hx, hz, 12, 10, '%d отв. Ø%s\nшаг %s, шестигр.' % (len(GR), fmt(GD), fmt(g['GRILLE_P'])))
    m.leader(g['R_W'] / 2 + 2, RZ1 + 2, 10, 5, 'окно радара\nстенка %s' % fmt(FT + RPAD), dot=True)
    m.leader(XR - 1.8, IH + WALL - 1.8, 6, 5, 'R%s' % fmt(g['R_OUT']), dot=True)
    cut_line(sh, m, 0, 'А')
    cut_line(sh, m, XB, 'Б')
    cut_line(sh, m, P['_XV'], 'В')

    # --- вид снизу (над главным, в проекционной связи)
    b = View(sh, 'bottom', 88, 26.6)
    b.draw()
    b.axis_v(0, -OD + FT - 3, FT + 3)
    b.vdim(FT, -(ID + LT), XL, XL, XL - 8)
    hy = -USBY - g['USB_HOLE_H'] / 2
    b.hdim(-g['USB_HOLE_W'] / 2, g['USB_HOLE_W'] / 2, hy, hy, -29, star=True)
    b.vdim(hy, -USBY + g['USB_HOLE_H'] / 2, g['USB_HOLE_W'] / 2, g['USB_HOLE_W'] / 2, XR + 7, star=True)
    b.vdim(FT, -USBY, XR, 0, XR + 14, text=fmt(USBY + FT), star=True)
    b.leader(-g['USB_HOLE_W'] / 2 + 0.6, -USBY + g['USB_HOLE_H'] / 2 - 0.6, -9, 3, 'R2')
    sh.text(b.ox + XR + 24, 32, 'Вид снизу', 3.5, anchor='l')
    sh.text(b.ox + XR + 24, 37, '(окно USB-C)', 3, anchor='l')

    # --- вид сзади (без крышки); x вида = -x модели
    k = View(sh, 'back', 212, OY)
    k.draw()
    k.axis_v(0, -6, IH + WALL + 4)
    for bz in (BZ0, BZ1):
        for bx in (BXL, BXR):
            k.center(-bx, bz, g['BOSS_R'], 1)
    k.hdim(-IW / 2, -IXL, IH, IH, IH + WALL + 7)
    k.hdim(-BX1, -BX0, IH, IH, IH + WALL + 7)
    k.hdim(-BXR, -BXL, BZ1, BZ1, IH + WALL + 14)
    k.vdim(0, IH, -BX1, -BX1, -XR - 7)
    k.vdim(BZ0, BZ1, -BXR, -BXR, -XR - 14)
    sh.text(k.S(-(BX0 + BX1) / 2, 0)[0] + 1, k.S(0, IH / 2)[1], 'отсек антенны', 3, angle=-math.pi / 2)
    sh.text(k.S(-(IXL + AX1) / 2, 0)[0] + 3, k.S(0, 95)[1], 'ниша усилителя', 3, angle=-math.pi / 2)
    hw = g['X_W'] / 2
    k.hdim(-hw - FIT, hw + FIT, XZ0 + 4, XZ0 + 4, -WALL - 7)
    k.hdim(-g['R_W'] / 2 - FIT, g['R_W'] / 2 + FIT, RZ0 + 3, RZ0 + 3, -WALL - 14)
    R = -XL
    for z0, z1 in ((0, XZ1 + FIT), (RZ0, RZ1), (SZ0 - FL, SZ1 + FL)):
        k.vdim(z0, z1, 6 if z0 else hw, 6, R + 7)
    k.vdim(0, RZ0, 11, 11, R + 14)
    k.vdim(0, SZ0 - FL, 6, 6, R + 21)
    k.hdim(-g['S_W'] / 2 - FL, g['S_W'] / 2 + FL, SZ1 - 12, SZ1 - 12, SZ1 - 4)
    ga, gb = g['S_CONE_A'] + 1.6, g['S_CONE_B'] + 1.6
    sh.text(k.S(0, 0)[0], k.S(0, IH + WALL)[1] - 22, 'Вид сзади (без крышки)', 3.5)

    # --- разрез А-А
    a_ = View(sh, 'secA', 312, OY)
    a_.draw()
    a_.hdim(-FT, ID + LT, IH + WALL, IH + WALL, IH + WALL + 15)
    a_.hdim(-FT, 0, IH, IH, IH + WALL + 7)
    a_.hdim(0, ID, IH, IH, IH + WALL + 7)
    a_.hdim(ID, ID + LT, IH, IH, IH + WALL + 7)
    a_.hdim(0, RPAD, RZ0 - 2, RZ0 - 2, RZ0 - 6)
    a_.hdim(RPAD, RY0, RZ1 + 2, RZ1, RZ1 + 11, text=fmt(g['R_AIR']))
    a_.hdim(0, g['S_GAP'], SZ1 - 20, SZ1 - 20, SZ1 - 14)
    a_.hdim(g['PCB_Y0'] - 1.0, g['SHIELD_Y'], XZ1 + 2.8, XZ1 + 2.8, XZ1 + 8)
    a_.hdim(ID - 12, ID, BZ0, BZ0, -WALL - 7)
    a_.vdim(-WALL, 0, ID + LT, ID + LT, ID + LT + 7)
    a_.vdim(0, CAMZ, -FT, -FT, -FT - 7, star=True)
    a_.leader(RY0 + 0.6, RZ0 + 8, 40, 6, 'плата радара', dot=True)
    a_.leader(g['S_GAP'], SZC, 40, 6, 'фланец динамика', dot=True)
    sh.text(a_.S(ID / 2, 0)[0], a_.S(0, IH + WALL)[1] - 23, 'А–А', 5)

    # --- технические требования
    x, y = 26, 233
    sh.text(x, y, 'Технические требования', 3.5, anchor='l')
    y += 5.5
    reqs = [
        '1. Печать: Bambu Lab A1, Alma PLA Pro+ (пресет PLA Tough+), сопло 0,4, слой 0,2, 3 стенки, '
        'нижних слоев 20 (сплошные 4 мм у стола), заполнение 20 %. Лицевой стороной на стол, без поддержек; '
        'наибольший мост 13 мм (окно USB-C). Компенсация «слоновьей ноги» 0,15.',
        '2. Зазоры на сторону: платы %s, крышка и динамик %s. STL увеличены на %s %% по X и Z '
        '(усадка); на чертеже размеры номинальные.' % (fmt(FIT), fmt(FL), fmt(g['SHRINK_XY'])),
        '3. Окно радара: стенка %s мм ≈ λ/2 в PLA (εr≈2,7), антенна в %s мм от стенки (λ/2 в воздухе, 24 ГГц). '
        'Без металлизированных пластиков и красок.' % (fmt(FT + RPAD), fmt(g['R_AIR'])),
        '4. Стойки крышки: 4 шт. Ø%s в наружных углах, отверстия Ø%s глубиной 12 под саморез M3. '
        'Стойки динамика: 2 шт. Ø%s, отверстия Ø%s под винт M3×6. Стенки и перегородка %s.' % (
            fmt(2 * g['BOSS_R']), fmt(g['PILOT_D']), fmt(2 * g['S_CL_R']), fmt(g['PILOT_D']), fmt(WALL)),
        '5. Уплотнитель динамика: овал %s×%s, стенка 1,6, высота %s. Решетка: %d отв. Ø%s, шаг %s.' % (
            fmt(2 * ga), fmt(2 * gb), fmt(g['S_GAP']), len(GR), fmt(GD), fmt(g['GRILLE_P'])),
        '6. Неуказанные радиусы: наружные R%s, внутренние R%s, лицевая кромка R%s.' % (
            fmt(g['R_OUT']), fmt(g['R_OUT'] - WALL), fmt(g['R_FRONT'])),
        '7. * Размеры уточнить по фактическим компонентам (камера, микрофон, штекер USB-C): '
        'параметры с пометкой (!) в DoorCamEnclosure.FCMacro.',
        '8. Габарит %s × %s × %s мм, объем %s см³. Боковые виды, крепление усилителя и динамика - лист 2.' % (
            fmt(OW), fmt(OD), fmt(OH), fmt(P['_vol'][0] / 1000)),
    ]
    for r in reqs:
        y = sh.wrap(x, y, r, 198, 2.7) + 0.6


def sheet_bay(sh):
    sh.frame('Корпус. Разрезы', 'DCE-001', 2, NSH)
    OY = 205
    vtxt = '%d паза %s, шаг %s' % (len(VENT), fmt(g['VENT_W']), fmt(VENT[1] - VENT[0]))
    # --- вид справа: наружная стенка отсека антенны (антенна изнутри - штрихпунктир)
    r = View(sh, 'right', 44, OY)
    r.draw()
    r.phantom_rect(FPC[0], FPC[1], FPC[2], FPC[3])
    r.hdim(-FT, ID + LT, -WALL, -WALL, -WALL - 22)
    r.hdim(-FT, g['SHIELD_Y'], VENTB[0], VENTB[0], -WALL - 8)
    r.hdim(g['SHIELD_Y'], ID - 3, VENTB[0], VENTB[0], -WALL - 8)
    r.hdim(-FT, FPC[0], FPC[2], FPC[2], -WALL - 15)
    r.hdim(FPC[0], FPC[1], FPC[3], FPC[3], FPC[3] + 7)
    r.vdim(-WALL, VENTB[0], -FT, -FT, -FT - 7, text=fmt(VENTB[0] + WALL))
    r.vdim(-WALL, FPC[2], -FT, FPC[0], -FT - 14, text=fmt(FPC[2] + WALL))
    r.vdim(FPC[2], FPC[3], FPC[0], FPC[0], FPC[0] - 5)
    r.leader(ID - 3, VENTB[1], 8, -5, vtxt.replace(', ', ',\n') + '\n(и слева)')
    r.balloon(FPC[1] - 3, FPC[3] - 8, 20, 14, 11)
    r.leader(FPC[1], (FPC[2] + FPC[3]) / 2, 13, -4, 'антенна\nизнутри')
    sh.text(r.S(OD / 2 - FT, 0)[0], r.S(0, IH + WALL)[1] - 8, 'Вид справа', 3.5)

    # --- разрез Б-Б: перегородка со стороны отсека антенны
    b = View(sh, 'secB', 134, OY)
    b.draw()
    cy0, cy1 = g['CBL_Y'] - g['CBL_W'] / 2, g['CBL_Y'] + g['CBL_W'] / 2
    cz0, cz1 = g['CBL_Z'], g['CBL_Z'] + g['CBL_H']
    b.hdim(-FT, ID + LT, IH + WALL, IH + WALL, IH + WALL + 7)
    b.hdim(0, ID, IH, IH, IH - 8)
    b.hdim(-FT, cy0, cz1, cz1, cz1 + 9, text=fmt(cy0 + FT))
    b.hdim(cy0, cy1, cz1, cz1, cz1 + 9)
    b.vdim(-WALL, cz0, -FT, cy0, -FT - 7, text=fmt(cz0 + WALL))
    b.vdim(-WALL, VENT[0], -FT, g['SHIELD_Y'], -FT - 14, text=fmt(VENT[0] + WALL))
    b.leader(g['CBL_Y'], cz1 - 1, 1, 30, 'окно кабеля\nU.FL %s×%s' % (fmt(g['CBL_W']), fmt(g['CBL_H'])))
    b.leader(ID - 6, VENT[0], 4, -20, vtxt + '\nв перегородке')
    sh.text(b.S(ID / 2, 0)[0], b.S(0, IH + WALL)[1] - 15, 'Б–Б', 5)

    # --- разрез В-В: левая стенка, паз усилителя (плата и разъемы - штрихпунктир)
    v = View(sh, 'secV', 218, OY)
    v.draw()
    yc = g['A_YC']
    v.phantom_rect(AY0, AY1, AZ0, AZ1)
    v.phantom_rect(yc - g['A_BOT_W'] / 2, yc + g['A_BOT_W'] / 2, AZ0 - g['A_BOT_OUT'], AZ0 + g['A_BOT_IN'])
    for sy in (-1, 1):
        v.center(yc + sy * g['A_HOLE_X'], A_HZ, 2.4, 1)
    v.hdim(yc - g['A_HOLE_X'], yc + g['A_HOLE_X'], A_HZ, A_HZ, AZ1 + 7)
    v.hdim(-FT, AY0, AZ1, AZ1, AZ1 + 14, text=fmt(AY0 + FT))
    v.hdim(AY0, AY1, AZ1, AZ1, AZ1 + 14)
    v.vdim(-WALL, AZ0, -FT, AY0, -FT - 7, text=fmt(AZ0 + WALL))
    v.vdim(-WALL, A_HZ, -FT, 0, -FT - 14, text=fmt(A_HZ + WALL))
    v.vdim(AZ0, AZ1, AY1, AY1, ID + LT + 7)
    v.hdim(-FT, ID + LT, IH + WALL, IH + WALL, IH + WALL + 7)
    v.balloon(yc + 4, AZ1 - 8, 26, 16, 6)
    v.leader(yc + g['A_BOT_W'] / 2, AZ0 - 3, 14, -14, 'белый\nразъем*')
    sh.text(v.S(ID / 2, 0)[0], v.S(0, IH + WALL)[1] - 15, 'В–В', 5)

    # --- сечения сверху: Г-Г (паз усилителя), Д-Д (крепление динамика)
    c1 = View(sh, 'cutG', 346, 118)
    c1.draw(hatch_keys=('hatch', 'hatch2'))
    c1.phantom_rect(AT0, AX0, AY0 + 3.5, AY1 - 3.5)
    c1.phantom_rect(AX1, AT1, yc - g['A_BOT_W'] / 2, yc + g['A_BOT_W'] / 2)
    c1.hdim(AT0, AT1, yc, yc, ID + LT + 7, star=True)
    c1.hdim(IXL, IW / 2, ID, ID, ID + LT + 14)
    c1.hdim(BX0, BX1, ID, ID, ID + LT + 14)
    c1.hdim(IXL, AX0, AY0, AY0, -FT - 6)
    c1.hdim(XL, XR, 0, 0, -FT - 13)
    c1.leader(AX0 + 1.0, yc + g['A_HOLE_X'], 17, -9, 'защелка\nв отв. Ø4,8')
    sh.text(c1.S(0, 0)[0], c1.S(0, ID + LT)[1] - 19, 'Г–Г (на высоте %s)' % fmt(P['_ZG'] + WALL), 4)
    c2 = View(sh, 'cutD', 346, 205)
    c2.draw(hatch_keys=('hatch', 'hatch2'))
    c2.hdim(-g['S_W'] / 2 - FL, g['S_W'] / 2 + FL, 7, 7, ID + LT + 7)
    c2.hdim(SCX, 0, 7, 7, -FT - 6)
    c2.axis_v(SCX, -1, 13)
    c2.leader(SCX, 6, 9, 22, 'M3×6 + шайба\n(поз. 13)')
    c2.leader(g['S_W'] / 2 - 0.3, 8.2, 5, 14, 'зацеп')
    sh.text(c2.S(0, 0)[0], c2.S(0, ID + LT)[1] - 12, 'Д–Д (на высоте %s)' % fmt(P['_ZD'] + WALL), 4)

    # --- примечания
    x, y = 26, 237
    flat = BZ1 - BZ0 - 2 * g['BOSS_R']
    notes = [
        '1. Усилитель 6 - в пазу на левой стенке, компонентами к стенке, разъемом I2S вниз. Вставлять сзади до щелчка: '
        'выступ язычка входит в отверстие Ø4,8. Снимать, потянув на себя. * Толщина %s с белым разъемом снизу платы.' % fmt(g['A_H'] + g['A_BOT']),
        '2. Динамик 5: правый край фланца под зацепы, левый прижать двумя винтами M3×6 с шайбой Ø7–9 (поз. 13).',
        '3. XIAO и радар держат боковые защелки за край платы.',
        '4. Антенна 11 (FPC %s×%s) - на внутренней стороне правой стенки, вертикально. Плоская зона %s×%s: '
        'подойдет плоская антенна до ~%s×%s (поз. 12). В отсеке - только антенна и кабель.' % (
            fmt(g['ANT_FPC_L']), fmt(g['ANT_FPC_W']), fmt(ID), fmt(flat), fmt((flat - 5) // 5 * 5), fmt((ID - 4) // 5 * 5)),
        '5. Кабель U.FL: вырез в верхнем упоре XIAO, над упором вправо, окно в перегородке.',
    ]
    for t in notes:
        y = sh.wrap(x, y, t, 198, 2.7) + 0.5


def sheet2(sh):
    sh.frame('Крышка и сборка', 'DCE-002', 3, NSH)
    lw_ = P['_lid'][0]
    OY = 180
    # --- крышка, внутренняя сторона
    li = View(sh, 'lid_in', 78, OY)
    li.draw()
    li.axis_v(0, LG - 4, IH - LG + 4)
    for bz in (BZ0, BZ1):
        for bx in (BXL, BXR):
            li.center(bx, bz, g['CSK_D'] / 2, 1)
    L = LXL
    li.hdim(LXL, LXR, LG, LG, LG - 15)
    li.hdim(BXL, BXR, BZ1, BZ1, IH - LG + 7)
    li.vdim(LG, IH - LG, L, L, L - 7)
    li.vdim(BZ0, BZ1, BXL, BXL, L - 14)
    li.leader(BXR + g['SCREW_D'] / 2 * 0.7, BZ1 + g['SCREW_D'] / 2 * 0.7, 8, 6,
              '4 отв. Ø%s\nзенк. Ø%s×90°' % (fmt(g['SCREW_D']), fmt(g['CSK_D'])))
    li.leader(6, KZ[0] + 6, LXR + 3 - 6, 3, '2 кармана 12×19\nпод головки винтов')
    sh.text(li.S(0, 0)[0], li.S(0, IH)[1] - 20, 'Внутренняя сторона', 3.5)

    # --- крышка, вид сбоку
    ls = View(sh, 'lid_side', 196, OY)
    ls.draw()
    yb = -(ID + LT)
    ls.hdim(yb, -ID, IH - LG, IH - LG, IH - LG + 6)
    ls.hdim(-ID, -(ID - 4.3), KZ[1] - 6, KZ[1] - 6, KZ[1] - 12)
    ls.hdim(yb, -(ID - 4.3), LG, LG, LG - 8)
    sh.text(ls.S(-(ID + LT) + 4, 0)[0], ls.S(0, IH)[1] - 20, 'Вид слева', 3.5)

    # --- крышка, сторона к стене
    lo = View(sh, 'lid_out', 224, OY)
    lo.draw()
    lo.axis_v(0, LG - 4, IH - LG + 4)
    for kz in KZ:
        lo.center(0, kz, g['KEY_HEAD'] / 2)
    lo.vdim(KZ[0], KZ[1], 0, 0, -LXL + 7)
    lo.vdim(LG, KZ[0], -LXL, 0, -LXL + 14)
    lo.vdim(KZ[1], KZ[1] + 9, -g['KEY_SLOT'] / 2, -g['KEY_SLOT'] / 2, -LXR - 7)
    lo.hdim(-LXR, 0, KZ[0], KZ[0], LG - 8)
    lo.leader(g['KEY_SLOT'] / 2, KZ[1] + 9, -LXL + 1, 12,
              '2 паза: Ø%s + %s×9\nвинт: головка ≤8,\nшейка ≤4' % (fmt(g['KEY_HEAD']), fmt(g['KEY_SLOT'])))
    sh.text(lo.S(0, 0)[0], lo.S(0, IH)[1] - 20, 'Сторона к стене', 3.5)

    # --- сборка, разрез по X=0
    s = View(sh, 'asm', 322, 185)
    s.draw(smooth=False, hatch_keys=('hatch', 'hatch2'), hatch_angles=(45, -45))
    cc = VW['asm']['comp_centers']
    bal = [(1, (-FT / 2, IH - 40), (-10, 0)),
           (2, (ID + LT / 2, IH - 30), (14, 4)),
           (3, (cc['XIAO_ESP32S3_Sense'][0] + 6, cc['XIAO_ESP32S3_Sense'][1]), (26, -2)),
           (4, (RY0 + 0.6, (RZ0 + RZ1) / 2), (36, 2)),
           (5, (g['S_GAP'] + 9, SZC + 20), (30, 4)),
           (6, (AY1 - 2, AZ0 + 14), (22, -2)),
           (9, (USBY, -20), (-12, -2))]
    for n, (x, y), (dx, dy) in bal:
        s.balloon(x, y, dx, dy, n)
    s.hdim(0, RY0, RZ0 + 4, RZ0 + 4, RZ0 - 4, text=fmt(RY0))
    s.hdim(0, g['S_GAP'], SZ0 + 3, SZ0 + 3, SZ0 - 4)
    s.hdim(-FT, ID + LT, IH + WALL, IH + WALL, IH + WALL + 7)
    sh.text(s.S(ID / 2, 0)[0], s.S(0, IH + WALL)[1] - 15, 'Сборка, разрез по оси камеры', 3.5)

    # --- спецификация
    x0, y0 = 26, 203
    cw = [10, 62, 10, 38]
    rows = [('Поз.', 'Наименование', 'Кол.', 'Примечание'),
            ('1', 'Корпус DCE-001', '1', 'stl/Shell.stl'),
            ('2', 'Крышка DCE-002', '1', 'stl/Lid.stl'),
            ('3', 'XIAO ESP32S3 Sense + радиатор', '1', 'USB-C вниз'),
            ('4', 'Радар HLK-LD2410C', '1', 'антенной вперед'),
            ('5', 'Динамик 3070, 8 Ом 3 Вт', '1', 'разъемом вниз'),
            ('6', 'ЦАП-усилитель I2S NS4168', '1', 'паз на левой стенке, лист 2'),
            ('7', 'Винт M3×8 потай, саморез', '4', ''),
            ('8', 'Винт в стену: гол. ≤8, шейка ≤4', '2', 'шаг %s' % fmt(KZ[1] - KZ[0])),
            ('9', 'Кабель USB-C', '1', 'штекер ≤%s×%s' % (fmt(g['USB_HOLE_W']), fmt(g['USB_HOLE_H']))),
            ('10', 'Поролон 8×8×12 мм на радиатор', '1', 'поджимает XIAO'),
            ('11', 'Антенна Wi-Fi FPC %s×%s, U.FL' % (fmt(g['ANT_FPC_L']), fmt(g['ANT_FPC_W'])), '1',
             'комплект XIAO, лист 2'),
            ('12', 'Антенна 2,4 ГГц плоская, U.FL', '1', 'опция, вместо 11'),
            ('13', 'Винт M3×6 полукруглый + шайба Ø7–9', '2', 'прижим динамика')]
    rh = 6.0
    sh.lw(0.5)
    sh.c.rectangle(x0, y0, sum(cw), rh * len(rows)); sh.c.stroke()
    for i in range(1, len(rows)):
        sh.line((x0, y0 + i * rh), (x0 + sum(cw), y0 + i * rh), 0.5 if i == 1 else 0.2)
    xx = x0
    for w_ in cw[:-1]:
        xx += w_; sh.line((xx, y0), (xx, y0 + rh * len(rows)), 0.5)
    for i, r in enumerate(rows):
        xx = x0
        for j, (w_, t) in enumerate(zip(cw, r)):
            size = 2.6
            while sh.text_w(t, size) > w_ - 1.5 and size > 1.8:
                size -= 0.1
            sh.text(xx + (w_ / 2 if j in (0, 2) else 1), y0 + i * rh + 4.1, t, size,
                    anchor='c' if j in (0, 2) else 'l')
            xx += w_
    x, y = 152, 207
    sh.text(x, y, 'Порядок сборки', 3.5, anchor='l'); y += 5.5
    for t in ['1. Динамик 5 разъемом вниз: правый край под зацепы, левый - 2 винта с шайбами 13.',
              '2. Радар 4 антенной вперед, штырями вверх, защелкнуть.',
              '3. Кабель антенны на U.FL XIAO 3. XIAO объективом в отверстие, USB-C вниз, до щелчка; '
              'кабель - через вырез в упоре.',
              '4. Кабель через окно в перегородке; антенну 11 (12) наклеить в отсеке на правую стенку '
              '(лист 2), вертикально.',
              '5. Подключить провода к усилителю 6 и вставить его в паз на левой стенке до щелчка.',
              '6. Поролон 10 на радиатор, крышка 2 на 4 винта 7. На крышке ничего не закреплено.',
              '7. Два винта 8 в стену с шагом %s, модуль пазами на головки и вниз.' % fmt(KZ[1] - KZ[0]),
              '8. На месте проверить RSSI в панели (/status): хуже −70 дБм - проверить кабель U.FL '
              'и положение антенны.']:
        y = sh.wrap(x, y, t, 74, 2.5) + 0.3


def render(fn_pdf):
    pdf = cairo.PDFSurface(fn_pdf, SW * MM, SH * MM)
    pdf.set_metadata(cairo.PDF_METADATA_TITLE, 'DoorCamEnclosure — чертеж')
    c = cairo.Context(pdf); c.scale(MM, MM)
    for i, f in enumerate((sheet1, sheet_bay, sheet2)):
        c.set_source_rgb(0, 0, 0)
        f(Sheet(c))
        c.show_page()
        svg = cairo.SVGSurface(os.path.join(OUT, 'DoorCamEnclosure_sheet%d.svg' % (i + 1)), SW * MM, SH * MM)
        cs = cairo.Context(svg); cs.scale(MM, MM); cs.set_source_rgb(0, 0, 0); f(Sheet(cs)); svg.finish()
        k = 6
        img = cairo.ImageSurface(cairo.FORMAT_RGB24, SW * k, SH * k)
        ci = cairo.Context(img); ci.set_source_rgb(1, 1, 1); ci.paint(); ci.scale(k, k); ci.set_source_rgb(0, 0, 0)
        f(Sheet(ci)); img.write_to_png(os.path.join(OUT, 'DoorCamEnclosure_sheet%d.png' % (i + 1)))
    pdf.finish()


render(os.path.join(OUT, 'DoorCamEnclosure_drawing.pdf'))
print('drawing ->', OUT)
