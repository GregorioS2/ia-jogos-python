"""Mapas 2D de verdade: cada pixel é ar, terra (quebra) ou pedra (inquebrável).
Permite plataformas no ar, túneis, tetos, penhascos e buracos sem fundo.
Também carrega e salva mapas feitos no editor (PNG + JSON com os pontos de nascimento)."""
import json
import math
import os
import numpy as np
import pygame as pg

H = 650
LARG = 3200
PASTA_MAPAS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "mapas")
os.makedirs(PASTA_MAPAS, exist_ok=True)

COR_TERRA = (120, 85, 55)
COR_GRAMA = (80, 170, 70)
COR_PEDRA = (115, 118, 130)
COR_PEDRA_BORDA = (75, 78, 90)


class Mapa:
    def __init__(self, nome, largura=LARG):
        self.nome = nome
        self.largura = largura
        self.solido = np.zeros((H, largura), dtype=bool)
        self.rocha = np.zeros((H, largura), dtype=bool)
        # pontos de nascimento
        self.heroi = 300
        self.chao_dir = []       # x de onde nascem monstros de chão (lado direito)
        self.chao_esq = []       # x de onde nascem monstros de chão (atrás do herói)
        self.ar = []             # (x, y) de onde nascem monstros voadores
        self._sup = None
        self._mini = None

    # ---------- construção ----------
    def preencher_coluna(self, x0, x1, topo, fundo=H, pedra=False):
        x0, x1 = max(0, int(x0)), min(self.largura, int(x1))
        for x in range(x0, x1):
            t = int(topo(x) if callable(topo) else topo)
            f = int(fundo(x) if callable(fundo) else fundo)
            if t < f:
                self.solido[max(0, t):min(H, f), x] = True
                if pedra:
                    self.rocha[max(0, t):min(H, f), x] = True

    def retangulo(self, x0, y0, x1, y1, pedra=False, apagar=False):
        x0, x1 = max(0, int(x0)), min(self.largura, int(x1))
        y0, y1 = max(0, int(y0)), min(H, int(y1))
        if apagar:
            self.solido[y0:y1, x0:x1] = False; self.rocha[y0:y1, x0:x1] = False
        else:
            self.solido[y0:y1, x0:x1] = True
            if pedra:
                self.rocha[y0:y1, x0:x1] = True

    def circulo(self, cx, cy, r, pedra=False, apagar=False):
        y, x = np.ogrid[:H, :self.largura]
        m = (x - cx) ** 2 + (y - cy) ** 2 <= r * r
        if apagar:
            self.solido[m] = False; self.rocha[m] = False
        else:
            self.solido[m] = True
            if pedra:
                self.rocha[m] = True

    # ---------- consultas ----------
    def solido_em(self, x, y):
        xi, yi = int(x), int(y)
        return 0 <= xi < self.largura and 0 <= yi < H and self.solido[yi, xi]

    def topo(self, x):
        """Primeiro chão vindo do céu (onde uma caixa cairia)."""
        xi = int(min(max(x, 0), self.largura - 1))
        col = self.solido[:, xi]
        return int(np.argmax(col)) if col.any() else H

    def chao(self, x, y, subir=0):
        """Onde fica o pé de quem está em (x, y): procura o primeiro chão de cima para baixo,
        começando 'subir' pixels acima. Devolve None se ali for parede (bloqueado)."""
        xi = int(min(max(x, 0), self.largura - 1))
        ini = max(0, int(y) - subir)
        col = self.solido[ini:, xi]
        if subir and col[:1].any():
            return None                       # parede alta demais
        if not col.any():
            return H                          # buraco sem fundo
        return ini + int(np.argmax(col))

    def cratera(self, cx, cy, r):
        x0, x1 = max(0, int(cx - r)), min(self.largura, int(cx + r) + 1)
        y0, y1 = max(0, int(cy - r)), min(H, int(cy + r) + 1)
        if x0 >= x1 or y0 >= y1:
            return
        y, x = np.ogrid[y0:y1, x0:x1]
        m = ((x - cx) ** 2 + (y - cy) ** 2 <= r * r) & ~self.rocha[y0:y1, x0:x1]
        self.solido[y0:y1, x0:x1][m] = False
        self._sup = None; self._mini = None

    def copia(self):
        m = Mapa(self.nome, self.largura)
        m.solido, m.rocha = self.solido.copy(), self.rocha.copy()
        m.heroi, m.chao_dir, m.chao_esq, m.ar = self.heroi, list(self.chao_dir), list(self.chao_esq), list(self.ar)
        return m

    # ---------- desenho ----------
    def superficie(self):
        if self._sup is None:
            rgb = np.zeros((H, self.largura, 3), dtype=np.uint8)
            terra = self.solido & ~self.rocha
            rgb[terra] = COR_TERRA
            borda = self.solido.copy(); borda[1:] &= ~self.solido[:-1]
            for k in range(1, 6):
                b = np.zeros_like(borda); b[k:] = borda[:-k]
                rgb[b & terra] = COR_GRAMA
            rgb[borda & terra] = COR_GRAMA
            rgb[self.rocha] = COR_PEDRA
            br = self.rocha.copy(); br[1:-1, 1:-1] &= ~(self.rocha[:-2, 1:-1] & self.rocha[2:, 1:-1] & self.rocha[1:-1, :-2] & self.rocha[1:-1, 2:])
            rgb[br] = COR_PEDRA_BORDA
            sup = pg.Surface((self.largura, H), pg.SRCALPHA)
            pg.surfarray.pixels3d(sup)[:] = rgb.transpose(1, 0, 2)
            pg.surfarray.pixels_alpha(sup)[:] = (self.solido.T * 255).astype(np.uint8)
            self._sup = sup
        return self._sup

    def miniatura(self, w, h):
        if self._mini is None or self._mini.get_size() != (w, h):
            ys = np.linspace(0, H - 1, h).astype(int); xs = np.linspace(0, self.largura - 1, w).astype(int)
            s = self.solido[np.ix_(ys, xs)]
            r = self.rocha[np.ix_(ys, xs)]
            rgb = np.zeros((h, w, 3), dtype=np.uint8)
            rgb[s] = (130, 100, 70); rgb[r] = (150, 150, 160)
            sup = pg.Surface((w, h), pg.SRCALPHA)
            pg.surfarray.pixels3d(sup)[:] = rgb.transpose(1, 0, 2)
            pg.surfarray.pixels_alpha(sup)[:] = np.where(s.T, 230, 0).astype(np.uint8)
            self._mini = sup
        return self._mini

    # ---------- arquivo (editor) ----------
    def salvar(self, arquivo_base):
        rgb = np.zeros((H, self.largura, 3), dtype=np.uint8) + 255
        rgb[self.solido] = COR_TERRA
        rgb[self.rocha] = COR_PEDRA
        sup = pg.Surface((self.largura, H))
        pg.surfarray.pixels3d(sup)[:] = rgb.transpose(1, 0, 2)
        pg.image.save(sup, arquivo_base + ".png")
        with open(arquivo_base + ".json", "w", encoding="utf-8") as f:
            json.dump({"nome": self.nome, "heroi": self.heroi, "chao_dir": self.chao_dir,
                       "chao_esq": self.chao_esq, "ar": self.ar}, f, ensure_ascii=False, indent=1)

    @staticmethod
    def carregar(arquivo_base):
        img = pg.image.load(arquivo_base + ".png")
        rgb = pg.surfarray.array3d(img).transpose(1, 0, 2).astype(int)
        m = Mapa(os.path.basename(arquivo_base), rgb.shape[1])
        branco = (rgb.sum(axis=2) > 700)
        cinza = (np.abs(rgb[..., 0] - rgb[..., 2]) < 25) & ~branco
        m.solido = ~branco
        m.rocha = cinza & m.solido
        try:
            with open(arquivo_base + ".json", encoding="utf-8") as f:
                d = json.load(f)
            m.nome = d.get("nome", m.nome)
            m.heroi, m.chao_dir, m.chao_esq = d["heroi"], d["chao_dir"], d["chao_esq"]
            m.ar = [tuple(p) for p in d["ar"]]
        except (OSError, KeyError, ValueError):
            m.chao_dir = [m.largura - 150]
        return m


def mapas_do_editor():
    nomes = sorted(f[:-5] for f in os.listdir(PASTA_MAPAS) if f.endswith(".json"))
    return [os.path.join(PASTA_MAPAS, n) for n in nomes if os.path.exists(os.path.join(PASTA_MAPAS, n + ".png"))]


# ---------- salas originais ----------
def _onda(x, base, amp, freq, fase=0.0):
    return base + amp * math.sin(x * freq + fase)


def _monte_pedra(m, cx, larg, alto, chao):
    """Morrinho de pedra com rampa suave: dá para passar por cima, mas a explosão não o destrói."""
    for x in range(int(cx - larg), int(cx + larg)):
        h = alto * (1 - abs(x - cx) / larg)
        topo = chao(x) - h
        m.solido[int(topo):int(chao(x)) + 6, x] = True
        m.rocha[int(topo):int(chao(x)) + 6, x] = True


def sala_fosso():
    """Planície com um fosso sem fundo no meio. Só se atravessa pela ponte de terra (que quebra!)."""
    m = Mapa("Fosso da Ponte")
    chao_e = lambda x: 420 + 15 * math.sin(x * 0.008) - max(0, (x - 1100) * 0.08)
    chao_d = lambda x: 410 + 20 * math.sin(x * 0.006 + 1.0) - max(0, (1900 - x) * 0.07)
    m.preencher_coluna(0, 1340, chao_e)
    m.preencher_coluna(1660, LARG, chao_d)
    m.retangulo(1320, 400, 1360, H, pedra=True)          # paredes de pedra do fosso
    m.retangulo(1640, 400, 1680, H, pedra=True)
    m.retangulo(1320, 400, 1680, 414)                    # ponte de terra no mesmo nível
    m.retangulo(1485, 414, 1515, 470, pedra=True)        # pilar de pedra embaixo da ponte
    _monte_pedra(m, 760, 90, 45, chao_e)                 # morrinho inquebrável para se proteger
    _monte_pedra(m, 2400, 110, 60, chao_d)
    m.heroi, m.chao_dir, m.chao_esq, m.ar = 300, [3050, 2950, 2850], [60], [(2700, 150), (2200, 120)]
    return m


def sala_plataformas():
    """Chão contínuo embaixo e plataformas flutuantes por cima (com miolo de pedra), que bloqueiam tiros."""
    m = Mapa("Plataformas Suspensas")
    chao = lambda x: 520 + 25 * math.sin(x * 0.004)
    m.preencher_coluna(0, LARG, chao)
    for (x, y, w) in [(700, 380, 260), (1100, 300, 220), (1450, 400, 300), (1850, 290, 240), (2250, 380, 220), (2650, 300, 200)]:
        m.retangulo(x, y, x + w, y + 34)
        m.retangulo(x + w // 2 - 25, y + 10, x + w // 2 + 25, y + 34, pedra=True)
    m.retangulo(1300, 140, 1750, 165, pedra=True)        # teto de pedra que bloqueia tiros altos
    m.circulo(1250, 560, 60, apagar=True)                # buraco raso no chão
    m.heroi, m.chao_dir, m.chao_esq, m.ar = 250, [3050, 2900, 2750], [], [(2900, 160), (2300, 200), (1600, 90)]
    return m


def sala_caverna():
    """Caverna: teto de pedra baixo em boa parte do mapa obriga a atirar reto. Colunas de terra pendem do teto."""
    m = Mapa("Caverna Baixa")
    chao = lambda x: 470 + 30 * math.sin(x * 0.005 + 2.0)
    teto = lambda x: 210 + 35 * math.sin(x * 0.007)
    m.preencher_coluna(0, LARG, chao)
    m.preencher_coluna(500, 2700, 0, teto, pedra=True)
    for x in (1100, 1900):                               # colunas de terra com passagem embaixo
        m.preencher_coluna(x, x + 70, lambda xx: teto(xx) - 5, lambda xx: chao(xx) - 55)
    m.circulo(1500, 520, 60, apagar=True)                # buraco no chão (não vai até o fundo)
    m.heroi, m.chao_dir, m.chao_esq, m.ar = 250, [3050, 2950], [80], [(2900, 120)]
    return m


def sala_escadaria():
    """Degraus subindo para a direita: os monstros nascem no alto e você atira de baixo."""
    m = Mapa("Escadaria")
    m.retangulo(0, 540, 600, H)
    for i in range(26):
        x0 = 600 + i * 90
        topo = 540 - (i + 1) * 8
        m.retangulo(x0, topo, x0 + 90, H)
        if i % 4 == 3:
            m.retangulo(x0, topo, x0 + 12, topo + 40, pedra=True)    # quinas de pedra
    m.retangulo(600 + 26 * 90, 540 - 26 * 8, LARG, H)
    m.circulo(1650, 500, 45, apagar=True)
    _monte_pedra(m, 2200, 70, 35, lambda x: 540 - ((x - 600) // 90 + 1) * 8)
    m.heroi, m.chao_dir, m.chao_esq, m.ar = 250, [3080, 2980, 2920], [40], [(2600, 100), (2000, 120)]
    return m


def sala_ilhas():
    """Ilhas separadas sobre o vazio: cair entre elas é morte certa. Mapa mais curto para dar alcance."""
    m = Mapa("Ilhas no Vazio", 2400)
    ilhas = [(0, 560, 470), (760, 1080, 430), (1280, 1640, 460), (1840, 2400, 420)]
    for x0, x1, base in ilhas:
        meio, larg = (x0 + x1) / 2, (x1 - x0) / 2
        m.preencher_coluna(x0, x1, lambda x, b=base: b + 10 * math.sin(x * 0.02),
                           lambda x, b=base, mm=meio, ll=larg: b + 60 + 120 * max(0.0, 1 - ((x - mm) / ll) ** 2))
        m.retangulo(meio - 30, base + 40, meio + 30, base + 120, pedra=True)    # núcleo de pedra
    m.heroi, m.chao_dir, m.chao_esq, m.ar = 280, [1550, 1450, 2250], [], [(1900, 150), (1300, 120), (2200, 200)]
    return m


SALAS = [sala_fosso, sala_plataformas, sala_caverna, sala_escadaria, sala_ilhas]
