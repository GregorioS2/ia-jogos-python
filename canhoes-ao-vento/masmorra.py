"""Modo Masmorra: ondas de inimigos que nascem sempre dos mesmos lados.
O mapa é maior que a tela: a câmera segue quem está agindo e o minimapa mostra tudo.
A IA do herói calcula o tiro exato (simula centenas de tiros antes de atirar)."""
import math
import random
import sys
import numpy as np
import pygame as pg
import motor
import mapa as mp
from motor import H, ITENS, RAIO_TANQUE, GRAVIDADE, VEL_MAX, VENTO_ACEL, CANO

LARG = 3200                    # largura do mapa (a tela mostra 1200)
TELA_W = motor.W
FPS = 60

TIPOS = {
    #            vida, raio, cor,            voa,   anda, dano
    "rastejante": (320, 15, (120, 200, 90), False, 150, 110),
    "atirador":   (260, 16, (200, 90, 200), False, 120, 120),
    "voador":     (160, 13, (240, 200, 60), True, 230, 90),
    "chefe":      (1600, 30, (180, 40, 40), False, 80, 220),
    "bombardeiro": (200, 14, (255, 140, 40), True, 260, 130),   # voa por cima e solta bomba
    "curandeiro": (220, 15, (90, 220, 210), False, 90, 0),      # fica atrás e cura os aliados
}


class Inimigo:
    def __init__(self, tipo, x, y):
        self.tipo = tipo
        self.hpmax, self.raio, self.cor, self.voa, self.anda, self.dano = TIPOS[tipo]
        self.hp = self.hpmax
        self.x, self.y = float(x), float(y)   # y = base no chão (ou centro, se voa)
        self.lado = -1

    @property
    def vivo(self):
        return self.hp > 0

    def centro(self):
        return (self.x, self.y) if self.voa else (self.x, self.y - self.raio)


# ---------- mira perfeita ----------
def simular_alvo(solido, sx, sy, ang, forca, lado, vento, tx, ty, raio, max_passos=1800):
    """Simula muitos tiros e devolve a menor distância de cada um até o alvo."""
    a = np.radians(ang)
    v = VEL_MAX * forca / 100.0
    vx, vy = lado * np.cos(a) * v, -np.sin(a) * v
    x, y = sx + lado * np.cos(a) * CANO, sy - np.sin(a) * CANO
    ativo = np.ones_like(x, dtype=bool)
    melhor = np.full_like(x, 1e9)
    n = solido.shape[1]
    for _ in range(max_passos):
        vx = vx + vento * VENTO_ACEL / 2
        vy = vy + GRAVIDADE / 2
        x = np.where(ativo, x + vx / 2, x)
        y = np.where(ativo, y + vy / 2, y)
        d = np.hypot(x - tx, y - ty)
        melhor = np.where(ativo, np.minimum(melhor, d), melhor)
        xi = np.clip(x.astype(int), 0, n - 1)
        yi = np.clip(y.astype(int), 0, H - 1)
        chao = (x >= 0) & (x < n) & (y >= 0) & (y < H) & solido[yi, xi]
        fora = (x < -100) | (x > n + 100) | (y > H + 50)
        ativo &= ~(chao | fora | (d <= raio))
        if not ativo.any():
            break
    return melhor


def mira_perfeita(solido, sx, sy, lado, vento, tx, ty, raio):
    """Busca em grade grossa e depois fina. Devolve (ângulo, força, erro)."""
    A, F = np.meshgrid(np.arange(0, 90.1, 1.5), np.arange(10, 100.1, 1.0))
    A, F = A.ravel(), F.ravel()
    d = simular_alvo(solido, sx, sy, A, F, lado, vento, tx, ty, raio * 0.4)
    i = int(np.argmin(d))
    a0, f0 = A[i], F[i]
    A, F = np.meshgrid(np.arange(a0 - 1.5, a0 + 1.6, 0.25), np.arange(f0 - 1.2, f0 + 1.21, 0.1))
    A, F = np.clip(A.ravel(), 0, 90), np.clip(F.ravel(), 0, 100)
    d = simular_alvo(solido, sx, sy, A, F, lado, vento, tx, ty, raio * 0.4)
    i = int(np.argmin(d))
    return float(A[i]), float(F[i]), float(d[i])


class Masmorra:
    def __init__(self, heroi_ia=False, seed=None, mapas=None):
        self.rnd = random.Random(seed)
        # lista de salas: as originais + as feitas no editor (ou só um mapa, para testar no editor)
        self.fabricas = mapas or (mp.SALAS + [lambda b=b: mp.Mapa.carregar(b) for b in mp.mapas_do_editor()])
        self.heroi = motor.Jogador("Herói (IA)" if heroi_ia else "Você", 300, 1, (70, 150, 255), heroi_ia)
        self.sala = 0
        self.caixas = []
        self.textos = []
        self.carregar_sala()
        self.inimigos = []
        self.onda = 0
        self.abatidos = 0
        self.dano_causado = 0
        self.balas = []
        self.fila_tiros = []
        self.explosoes = []
        self.itens_usados = set()
        self.vento = 0
        self.tempo = motor.TEMPO_TURNO
        self.estado = "mirando"
        self.acao = None           # ação do inimigo em andamento
        self.fila_inimigos = []
        self.foco = None           # para onde a câmera deve olhar
        self.nova_onda()
        self.novo_turno_heroi()

    @property
    def largura(self):
        return self.mapa.largura

    def altura(self, x, y=None):
        """Sem y: primeiro chão vindo do céu. Com y: chão embaixo de quem está ali."""
        if y is None:
            return float(self.mapa.topo(x))
        c = self.mapa.chao(x, y)
        return float(H if c is None else c)

    # ---------- ondas ----------
    def carregar_sala(self):
        fab = self.fabricas[self.sala % len(self.fabricas)]
        self.sala += 1
        self.mapa = fab()
        self.original = self.mapa.copia()
        self.caixas = []
        self.heroi.x = float(self.mapa.heroi)
        self.heroi.y = self.altura(self.heroi.x)
        self.textos.append([self.heroi.x + 300, 160, f"SALA {self.sala}: {self.mapa.nome}", (150, 230, 255), 170])

    def nova_sala(self):
        self.carregar_sala()

    def nova_onda(self):
        if self.onda > 0 and self.onda % 5 == 0:
            self.nova_sala()
        for cx in self.mapa.chao_dir + self.mapa.chao_esq:     # o portal reconstrói o chão em volta dele
            a, b = max(0, int(cx) - 120), min(self.largura, int(cx) + 120)
            self.mapa.solido[:, a:b] |= self.original.solido[:, a:b]
            self.mapa._sup = None; self.mapa._mini = None
        self.onda += 1
        n = self.onda
        grupos = [("rastejante", 1 + n // 2, "direita"), ("atirador", (n + 1) // 2, "direita"),
                  ("voador", n // 3, "ceu"), ("rastejante", n // 3 if n >= 3 else 0, "esquerda")]
        if n >= 2:
            grupos.append(("bombardeiro", n // 4 + (1 if n % 4 == 2 else 0), "ceu"))
        if n >= 4:
            grupos.append(("curandeiro", 1 + n // 8, "direita"))
        if n % 5 == 0:
            grupos.append(("chefe", 1, "direita"))
        mp_ = self.mapa
        for tipo, qtd, lado in grupos:
            pontos = {"direita": mp_.chao_dir, "esquerda": mp_.chao_esq, "ceu": mp_.ar}[lado]
            if not pontos:
                if lado == "esquerda":
                    continue
                pontos = mp_.chao_dir if lado == "ceu" and not mp_.ar else (mp_.ar or [(mp_.largura - 300, 150)])
            for k in range(qtd):
                pt = pontos[k % len(pontos)]
                if isinstance(pt, (list, tuple)):          # ponto no ar
                    x, y = pt[0] + (k // len(pontos)) * 40, pt[1] + (k % 2) * 30
                    if not TIPOS[tipo][3]:
                        y = self.altura(x)
                else:
                    x = pt - (k // len(pontos)) * 35
                    y = self.altura(x) if not TIPOS[tipo][3] else 150
                self.inimigos.append(Inimigo(tipo, x, y))
        self.textos.append([self.heroi.x, 200, f"ONDA {n}", (255, 230, 120), 120])

    # ---------- turno do herói ----------
    def novo_turno_heroi(self):
        h = self.heroi
        h.energia = motor.ENERGIA_TURNO
        h.movimento = motor.PASSOS_MOVIMENTO
        h.escudo = False
        h.bonus_forca = False
        self.itens_usados = set()
        self.fila_tiros = []
        h.energia += getattr(h, "energia_extra", 0); h.energia_extra = 0
        self.vento = self.rnd.randint(-10, 10)
        self.tempo = motor.TEMPO_TURNO
        self.estado = "mirando"
        self.foco = h
        if len(self.caixas) < 4 and self.rnd.random() < 0.4:
            cx = self.rnd.uniform(max(100, h.x - 600), min(self.largura - 100, h.x + 900))
            self.caixas.append(motor.Caixa(cx, self.altura(cx), self.rnd.choice(list(motor.CAIXAS))))

    def andar(self, sentido):
        h = self.heroi
        if self.estado != "mirando" or h.movimento <= 0:
            return
        novo = h.x + sentido * 1.5
        h.lado = 1 if sentido > 0 else -1
        if not (RAIO_TANQUE <= novo <= self.largura - RAIO_TANQUE):
            return
        pe = self.mapa.chao(novo, h.y, subir=5)
        if pe is None or self.mapa.solido_em(novo, h.y - 2 * RAIO_TANQUE):    # parede ou teto baixo
            return
        h.x, h.y = novo, float(pe)
        h.movimento -= 1.5
        if pe >= H:                                    # andou para dentro de um buraco sem fundo
            self.quedas()
        for c in list(self.caixas):
            if abs(c.x - h.x) < 20:
                c.aplicar(h, self.textos); self.caixas.remove(c)

    def passar(self):
        if self.estado == "mirando":
            self.inicio_inimigos()

    def mirar(self, delta):
        self.heroi.angulo = max(0.0, min(90.0, self.heroi.angulo + delta))

    def usar_item(self, tecla):
        h = self.heroi
        if self.estado != "mirando" or tecla not in ITENS or tecla in self.itens_usados:
            return False
        custo = ITENS[tecla][1]
        if h.energia < custo or (tecla in "12" and {"1", "2"} & self.itens_usados):
            return False
        h.energia -= custo
        self.itens_usados.add(tecla)
        if tecla == "3":
            h.bonus_forca = True
        elif tecla == "5":
            h.hp = min(motor.HP_MAX, h.hp + 250)
            self.textos.append([h.x, h.y - 50, "+250", (90, 230, 120), 60])
        elif tecla == "6":
            h.escudo = True
        return True

    def atirar(self, forca, usar_super=False):
        if self.estado != "mirando":
            return
        h = self.heroi
        h.forca = max(0.0, min(100.0, forca))
        sup = usar_super and h.super >= 100
        dano, raio = (motor.DANO_SUPER, motor.RAIO_SUPER) if sup else (motor.DANO_BASE, motor.RAIO_BASE)
        if sup:
            h.super = 0
        if h.bonus_forca:
            dano *= 1.5
        angs = [h.angulo]
        if "2" in self.itens_usados:
            angs, dano = [h.angulo - 4, h.angulo, h.angulo + 4], dano * 0.7
        for a in angs:
            self.lancar(h, a, h.forca, dano, raio, "4" in self.itens_usados)
        if "1" in self.itens_usados:
            self.fila_tiros.append((h.angulo, h.forca, dano, raio))
        self.estado = "voando"

    def lancar(self, dono, ang, forca, dano, raio, tele=False):
        dx, dy = motor.direcao(ang, dono.lado)
        cx, cy = dono.centro()
        v = VEL_MAX * forca / 100
        b = motor.Bala(cx + dx * CANO, cy + dy * CANO, dx * v, dy * v, dono, dano, raio, tele)
        self.balas.append(b)
        self.foco = b

    # ---------- simulação ----------
    def passo(self, dt=1 / FPS):
        for t in self.textos:
            t[1] -= 0.6; t[4] -= 1
        self.textos = [t for t in self.textos if t[4] > 0]
        self.explosoes = [(x, y, r, n - 1) for (x, y, r, n) in self.explosoes if n > 1]
        if self.balas:
            self.mover_balas()
            return
        if self.estado == "mirando":
            self.tempo -= dt
            if self.tempo <= 0:
                self.inicio_inimigos()
        elif self.estado == "voando":
            if self.fila_tiros and self.heroi.vivo:
                a, f, dano, raio = self.fila_tiros.pop(0)
                self.lancar(self.heroi, a, f, dano, raio, "4" in self.itens_usados)
            else:
                self.inicio_inimigos()
        elif self.estado == "inimigos":
            self.passo_inimigos()

    def mover_balas(self):
        for b in self.balas:
            for _ in range(2):
                b.vx += self.vento * VENTO_ACEL / 2
                b.vy += GRAVIDADE / 2
                b.x += b.vx / 2; b.y += b.vy / 2
                b.idade += 1
                if self.colidiu(b):
                    break
            b.rastro.append((b.x, b.y))
            if len(b.rastro) > 40:
                b.rastro.pop(0)
        self.balas = [b for b in self.balas if b.ativa]
        if self.balas:
            self.foco = self.balas[0]

    def colidiu(self, b):
        if b.x < -200 or b.x > self.largura + 200 or b.y > H + 50:
            b.ativa = False
            return True
        bateu = self.mapa.solido_em(b.x, b.y)
        if not bateu:
            alvos = self.inimigos if b.dono is self.heroi else [self.heroi]
            for a in alvos:
                if a.vivo and not (a is b.dono and b.idade < 12):
                    cx, cy = a.centro()
                    r = getattr(a, "raio", RAIO_TANQUE)
                    if (b.x - cx) ** 2 + (b.y - cy) ** 2 <= r * r:
                        bateu = True
                        break
        if bateu:
            b.ativa = False
            if b.tele:
                self.heroi.x = min(max(b.x, 20), self.largura - 20)
                self.heroi.y = self.altura(self.heroi.x, b.y - 20)
                self.explosoes.append((b.x, b.y, 20, 15))
            else:
                self.explodir(b.x, b.y, b.raio, b.dano, b.dono)
        return bateu

    def explodir(self, x, y, raio, dano, dono):
        self.explosoes.append((x, y, raio, 20))
        self.mapa.cratera(x, y, raio)          # a pedra não quebra
        do_heroi = dono is self.heroi
        if do_heroi:
            for c in list(self.caixas):
                if math.hypot(c.x - x, c.y - y) < raio + 10:
                    c.aplicar(self.heroi, self.textos); self.caixas.remove(c)
        for c in self.caixas:
            c.y = self.altura(c.x, c.y - 2)
        alvos = [self.heroi] + (self.inimigos if do_heroi else [])
        for a in alvos:
            if not a.vivo:
                continue
            cx, cy = a.centro()
            r = getattr(a, "raio", RAIO_TANQUE)
            d = math.hypot(cx - x, cy - y) - r
            if d < raio:
                perda = dano * (1 - max(d, 0) / raio)
                if a is self.heroi and a.escudo:
                    perda *= 0.5
                if a is self.heroi and do_heroi:
                    perda *= 0.5          # dano em si mesmo é menor
                perda = int(perda)
                a.hp = max(0, a.hp - perda)
                self.textos.append([cx, cy - 30, f"-{perda}", (255, 230, 90), 70])
                if do_heroi and a is not self.heroi:
                    self.dano_causado += perda
                    self.heroi.super = min(100, self.heroi.super + perda / 8)
                    if not a.vivo:
                        self.abatidos += 1
                elif a is self.heroi:
                    a.super = min(100, a.super + perda / 12)
        self.quedas()

    def quedas(self):
        for a in [self.heroi] + self.inimigos:
            if not a.vivo or getattr(a, "voa", False):
                continue
            chao = self.altura(a.x, a.y - 1)
            if chao >= H - 1:
                a.hp = 0
                if a is not self.heroi:
                    self.abatidos += 1
                self.textos.append([a.x, H - 60, "CAIU!", (255, 80, 80), 90])
                continue
            a.y = chao

    # ---------- turno dos inimigos ----------
    def inicio_inimigos(self):
        self.balas = []
        self.inimigos = [i for i in self.inimigos if i.vivo]
        if not self.heroi.vivo:
            self.estado = "fim"
            return
        if not self.inimigos:
            self.nova_onda()
            self.novo_turno_heroi()
            return
        self.heroi.bonus_forca = False
        self.estado = "inimigos"
        self.fila_inimigos = list(self.inimigos)
        self.acao = None

    def passo_inimigos(self):
        if not self.heroi.vivo:
            self.estado = "fim"
            return
        if self.acao is None:
            while self.fila_inimigos and not self.fila_inimigos[0].vivo:
                self.fila_inimigos.pop(0)
            if not self.fila_inimigos:
                self.inimigos = [i for i in self.inimigos if i.vivo]
                if not self.inimigos:
                    self.nova_onda()
                self.novo_turno_heroi()
                return
            self.acao = self.planejar(self.fila_inimigos.pop(0))
        self.executar(self.acao)

    def planejar(self, e):
        h = self.heroi
        e.lado = 1 if h.x > e.x else -1
        dist = abs(h.x - e.x)
        plano = {"e": e, "espera": 25}
        if e.tipo in ("atirador", "chefe") and dist < 1150:
            hx, hy = h.centro()
            ex, ey = e.centro()
            ang, forca, _ = mira_perfeita(self.mapa.solido, ex, ey, e.lado, self.vento, hx, hy, RAIO_TANQUE)
            erro = 3.0 if e.tipo == "atirador" else 1.5          # inimigos erram um pouco
            plano.update(tipo="tiro", ang=ang + self.rnd.gauss(0, erro), forca=forca + self.rnd.gauss(0, erro))
        elif e.tipo == "curandeiro":
            plano.update(tipo="curar")
        elif e.tipo == "bombardeiro":
            alvo_x, alvo_y = h.x, max(120, h.y - 260)
            d = math.hypot(alvo_x - e.x, alvo_y - e.y)
            passo = min(e.anda, d)
            plano.update(tipo="bombardear", tx=e.x + (alvo_x - e.x) * passo / max(d, 1),
                         ty=e.y + (alvo_y - e.y) * passo / max(d, 1))
        elif e.voa:
            alvo_x, alvo_y = h.x - e.lado * 30, h.y - 70
            d = math.hypot(alvo_x - e.x, alvo_y - e.y)
            passo = min(e.anda, d)
            plano.update(tipo="voar", tx=e.x + (alvo_x - e.x) * passo / max(d, 1),
                         ty=e.y + (alvo_y - e.y) * passo / max(d, 1))
        else:
            parar = 34 if e.tipo != "chefe" else 50
            destino = h.x - e.lado * parar
            if abs(destino - e.x) > e.anda:
                destino = e.x + e.lado * e.anda
            plano.update(tipo="andar", tx=destino)
        self.foco = e
        return plano

    def executar(self, p):
        e, h = p["e"], self.heroi
        if p["espera"] > 0:
            p["espera"] -= 1
            return
        if p["tipo"] == "andar":
            if abs(p["tx"] - e.x) > 2:
                novo = e.x + 2 * (1 if p["tx"] > e.x else -1)
                pe = self.mapa.chao(novo, e.y, subir=9)
                if pe is None or pe >= H - 5 or pe - e.y > 120 or self.mapa.solido_em(novo, e.y - 2 * e.raio):
                    p["tx"] = e.x                      # parede, teto, buraco ou precipício: para
                else:
                    e.x, e.y = novo, float(pe)
                return
            self.golpe(e, 45 + e.raio)
        elif p["tipo"] == "voar":
            dx, dy = p["tx"] - e.x, p["ty"] - e.y
            d = math.hypot(dx, dy)
            if d > 3:
                e.x += 3 * dx / d; e.y += 3 * dy / d
                return
            self.golpe(e, 95)
        elif p["tipo"] == "curar":
            for a in self.inimigos:
                if a.vivo and a is not e and abs(a.x - e.x) < 300 and a.hp < a.hpmax:
                    ganho = min(80, a.hpmax - a.hp); a.hp += ganho
                    self.textos.append([a.x, a.centro()[1] - 30, f"+{ganho}", (90, 230, 200), 60])
            self.explosoes.append((e.x, e.centro()[1], 30, 10))
        elif p["tipo"] == "bombardear":
            dx, dy = p["tx"] - e.x, p["ty"] - e.y
            d = math.hypot(dx, dy)
            if d > 3:
                e.x += 3.5 * dx / d; e.y += 3.5 * dy / d
                return
            if abs(e.x - h.x) < 70 and "soltou" not in p:
                p["soltou"] = True
                self.balas.append(motor.Bala(e.x, e.y + 16, 0, 1, e, e.dano, 40))
                self.foco = self.balas[-1]
                return
        elif p["tipo"] == "tiro":
            if "atirou" not in p:
                p["atirou"] = True
                dano = e.dano
                self.lancar(e, max(0, min(90, p["ang"])), max(0, min(100, p["forca"])), dano,
                            55 if e.tipo == "chefe" else 35)
                return
        self.acao = None

    def golpe(self, e, alcance):
        h = self.heroi
        hx, hy = h.centro()
        ex, ey = e.centro()
        if math.hypot(hx - ex, hy - ey) <= alcance:
            perda = int(e.dano * (0.5 if h.escudo else 1))
            h.hp = max(0, h.hp - perda)
            h.super = min(100, h.super + perda / 12)
            self.explosoes.append((hx, hy, 18, 12))
            self.textos.append([hx, hy - 30, f"-{perda}", (255, 120, 90), 70])


# ---------- IA do herói (mira perfeita) ----------
class HeroiIA:
    def __init__(self, m):
        self.m = m
        self.plano = None

    def pensar(self):
        m, h = self.m, self.m.heroi
        vivos = [e for e in m.inimigos if e.vivo]
        if not vivos:
            return None
        # prioridade: quem está perto (ameaça) e quem morre com um tiro
        def ameaca(e):
            d = abs(e.x - h.x) + (0 if not e.voa else -200)
            return d - (300 if e.hp <= motor.DANO_BASE * 1.5 else 0)
        alvos = sorted(vivos, key=ameaca)
        perto = sum(1 for e in vivos if abs(e.x - h.x) < 220)
        # itens: sobreviver primeiro
        if h.hp < 450:
            m.usar_item("5")
        if perto >= 2:
            m.usar_item("6")
        hx, hy = h.centro()
        for alvo in alvos[:4]:
            tx, ty = alvo.centro()
            lado = 1 if tx > hx else -1
            ang, forca, erro = mira_perfeita(m.mapa.solido, hx, hy, lado, m.vento, tx, ty, alvo.raio)
            if erro <= alvo.raio * 0.4:
                grupo = sum(1 for e in vivos if math.hypot(e.x - alvo.x, e.y - alvo.y) < 90)
                if grupo >= 2:
                    m.usar_item("2")
                m.usar_item("3")
                m.usar_item("1")
                sup = h.super >= 100 and (alvo.tipo == "chefe" or grupo >= 2)
                return {"lado": lado, "ang": ang, "forca": forca, "super": sup, "espera": 30, "f": 0.0}
        # ninguém com tiro limpo: anda um pouco em direção ao alvo e pensa de novo
        if h.movimento > 1:
            return {"andar": 1 if alvos[0].x > h.x else -1, "passos": 27, "espera": 5}
        return self.pensar_sem_andar()

    def passo(self):
        m, h = self.m, self.m.heroi
        if m.estado != "mirando":
            self.plano = None
            return None
        if self.plano is None:
            self.plano = self.pensar()
            if self.plano is None:
                return None
        p = self.plano
        if p["espera"] > 0:
            p["espera"] -= 1
            return None
        if "passar" in p:
            self.plano = None
            m.passar()
            return None
        if "andar" in p:
            antes = h.x
            m.andar(p["andar"])
            p["passos"] -= 1
            if p["passos"] <= 0 or h.x == antes:      # andou o bastante ou travou
                self.plano = self.pensar() if h.movimento > 1 and h.x != antes else self.pensar_sem_andar()
            return None
        h.lado = p["lado"]
        if abs(h.angulo - p["ang"]) > 0.6:
            m.mirar(0.6 if p["ang"] > h.angulo else -0.6)
            return None
        h.angulo = p["ang"]
        if p["f"] < p["forca"]:
            p["f"] = min(p["forca"], p["f"] + 1.1)
            return p["f"]
        m.atirar(p["forca"], p["super"])
        self.plano = None
        return None

    def pensar_sem_andar(self):
        """Já andou tudo: atira no melhor que tiver, mesmo sem tiro limpo."""
        m, h = self.m, self.m.heroi
        alvo = min((e for e in m.inimigos if e.vivo), key=lambda e: abs(e.x - h.x))
        hx, hy = h.centro(); tx, ty = alvo.centro()
        lado = 1 if tx > hx else -1
        ang, forca, erro = mira_perfeita(m.mapa.solido, hx, hy, lado, m.vento, tx, ty, alvo.raio)
        if erro > alvo.raio + motor.RAIO_BASE * 0.6:     # nem a explosão pegaria: passa a vez
            return {"passar": True, "espera": 20}
        m.usar_item("3")
        return {"lado": lado, "ang": ang, "forca": forca, "super": False, "espera": 10, "f": 0.0}


# ---------- tela com câmera ----------
def jogar(t, heroi_ia=False, mapas=None):
    m = Masmorra(heroi_ia, mapas=mapas)
    ia_heroi = HeroiIA(m) if heroi_ia else None
    tela = t.tela
    cam = max(0.0, m.heroi.x - TELA_W / 2)
    manual = 0                       # quadros de câmera controlada pelo jogador
    carregando, forca, pedir_super = False, 0.0, False
    fpeq = pg.font.SysFont("segoeui", 13, bold=True)
    montanhas = [(random.uniform(0, LARG), random.uniform(60, 160)) for _ in range(30)]

    def para_tela(x, y):
        return int(x - cam), int(y)

    while True:
        for e in pg.event.get():
            if e.type == pg.QUIT:
                pg.quit(); sys.exit()
            if e.type == pg.KEYDOWN and e.key == pg.K_ESCAPE:
                return
            if m.estado == "fim" and e.type == pg.KEYDOWN and e.key == pg.K_RETURN:
                return jogar(t, heroi_ia, mapas)
            if e.type == pg.MOUSEWHEEL:
                cam -= e.y * 80 + e.x * 80; manual = 180
            humano = m.estado == "mirando" and not heroi_ia
            if humano and e.type == pg.KEYDOWN:
                if e.key == pg.K_SPACE:
                    carregando, forca = True, 0.0
                elif e.unicode in ITENS:
                    m.usar_item(e.unicode)
                elif e.key == pg.K_p:
                    m.passar()
                elif e.key == pg.K_u and m.heroi.super >= 100:
                    pedir_super = not pedir_super
            if humano and e.type == pg.KEYUP and e.key == pg.K_SPACE and carregando:
                carregando = False
                m.atirar(forca, pedir_super)
                pedir_super = False; manual = 0

        k = pg.key.get_pressed()
        if k[pg.K_q]:
            cam -= 14; manual = 180
        if k[pg.K_e]:
            cam += 14; manual = 180
        if k[pg.K_c]:
            manual = 0
        mx, my = pg.mouse.get_pos()
        if pg.mouse.get_focused() and 120 < my < H - 80:
            if mx < 12:
                cam -= 12; manual = 180
            elif mx > TELA_W - 12:
                cam += 12; manual = 180

        if m.estado == "mirando":
            if heroi_ia:
                f = ia_heroi.passo()
                if f is not None:
                    forca = f
            else:
                if k[pg.K_a] or k[pg.K_LEFT]:
                    m.andar(-1); manual = 0
                if k[pg.K_d] or k[pg.K_RIGHT]:
                    m.andar(1); manual = 0
                if k[pg.K_UP] or k[pg.K_w]:
                    m.mirar(0.6)
                if k[pg.K_DOWN] or k[pg.K_s]:
                    m.mirar(-0.6)
                if carregando:
                    forca = min(100.0, forca + 1.1)
        estado_antes = m.estado
        m.passo()
        if pg.time.get_ticks() // 160 != getattr(m, "_tp", -1):
            m._tp = pg.time.get_ticks() // 160
            motor.publicar_placar(id(m), m.heroi.hp, m.dano_causado, m.abatidos, m.estado == "fim")
            motor.publicar_estado("masmorra", m.estado == "mirando" and not heroi_ia, m.heroi, m.inimigos, m.vento)
        if m.estado == "mirando" and estado_antes != "mirando":
            forca, carregando, pedir_super = 0.0, False, False

        # câmera: segue o foco (herói, bala ou inimigo agindo), a menos que o jogador esteja olhando o mapa
        if manual > 0 and m.estado == "mirando":
            manual -= 1
        else:
            manual = 0
            alvo = m.foco if m.foco is not None else m.heroi
            ax = alvo.x if not isinstance(alvo, motor.Bala) else alvo.x + alvo.vx * 15
            cam += ((ax - TELA_W / 2) - cam) * 0.08
        cam = max(0.0, min(m.largura - TELA_W, cam))

        # ---- desenho ----
        tela.blit(t.ceu, (0, 0))
        for (mxx, mh) in montanhas:                      # fundo com paralaxe
            sx = (mxx - cam * 0.3) % (LARG * 0.6) - 200
            pg.draw.polygon(tela, (95, 120, 160), [(sx - 160, 470), (sx, 470 - mh * 1.6), (sx + 160, 470)])
        tela.blit(m.mapa.superficie(), (0, 0), area=pg.Rect(int(cam), 0, TELA_W, H))
        # portais de onde os inimigos nascem
        portais = [(x, m.altura(x) - 40) for x in m.mapa.chao_dir[:1] + m.mapa.chao_esq[:1]] + list(m.mapa.ar[:2])
        for px, py in portais:
            sx, sy = para_tela(px, py)
            if -60 < sx < TELA_W + 60:
                pg.draw.ellipse(tela, (90, 30, 140), (sx - 26, sy - 40, 52, 80))
                pg.draw.ellipse(tela, (170, 90, 230), (sx - 18, sy - 32, 36, 64), 3)
        t.desenhar_caixas([c for c in m.caixas if -40 < c.x - cam < TELA_W + 40], cam)
        # inimigos
        for e in m.inimigos:
            if not e.vivo:
                continue
            cx, cy = e.centro()
            sx, sy = para_tela(cx, cy)
            if not (-60 < sx < TELA_W + 60):
                continue
            if e.voa:
                bate = math.sin(pg.time.get_ticks() / 80) * 8
                pg.draw.polygon(tela, (250, 240, 200), [(sx, sy), (sx - 22, sy - 10 + bate), (sx - 8, sy + 4)])
                pg.draw.polygon(tela, (250, 240, 200), [(sx, sy), (sx + 22, sy - 10 + bate), (sx + 8, sy + 4)])
            pg.draw.circle(tela, e.cor, (sx, sy), e.raio)
            pg.draw.circle(tela, (30, 30, 30), (sx, sy), e.raio, 2)
            for ox in (-e.raio // 3, e.raio // 3):
                pg.draw.line(tela, (0, 0, 0), (sx + ox - 4, sy - e.raio // 3 - 3), (sx + ox + 3, sy - e.raio // 3), 2)
                pg.draw.circle(tela, (255, 40, 40), (sx + ox, sy - e.raio // 4), 3)
            w = e.raio * 2 + 10
            pg.draw.rect(tela, (40, 0, 0), (sx - w / 2, sy - e.raio - 12, w, 5))
            pg.draw.rect(tela, (230, 70, 70), (sx - w / 2, sy - e.raio - 12, w * e.hp / e.hpmax, 5))
        # herói
        h = m.heroi
        if h.vivo:
            cx, cy = h.centro()
            sx, sy = para_tela(cx, cy)
            if h.escudo:
                pg.draw.circle(tela, (120, 200, 255), (sx, sy), RAIO_TANQUE + 9, 3)
            dx, dy = motor.direcao(h.angulo, h.lado)
            pg.draw.line(tela, (40, 40, 40), (sx, sy), (sx + dx * CANO, sy + dy * CANO), 7)
            pg.draw.circle(tela, h.cor, (sx, sy), RAIO_TANQUE)
            pg.draw.circle(tela, (30, 30, 30), (sx, sy), RAIO_TANQUE, 2)
            for ox in (-5, 5):
                pg.draw.circle(tela, (255, 255, 255), (sx + ox + h.lado * 3, sy - 3), 4)
                pg.draw.circle(tela, (0, 0, 0), (sx + ox + h.lado * 4, sy - 3), 2)
            if m.estado == "mirando":
                for kk in range(3, 8):
                    pg.draw.circle(tela, (255, 255, 255), (int(sx + dx * kk * 12), int(sy + dy * kk * 12)), 2)
        # balas, explosões, textos
        for b in m.balas:
            for kk, (x, y) in enumerate(b.rastro):
                pg.draw.circle(tela, (255, 255, 255), para_tela(x, y), max(1, kk // 10))
            pg.draw.circle(tela, (30, 30, 30) if b.dono is h else (160, 20, 20), para_tela(b.x, b.y), 5)
        for (x, y, r, n) in m.explosoes:
            tt = n / 20
            pg.draw.circle(tela, (255, int(150 + 100 * tt), 50), para_tela(x, y), int(r * (1.2 - 0.5 * tt)))
        for (x, y, s, cor, n) in m.textos:
            t.texto(s, para_tela(x, y), t.fb, cor, centro=True)
        # setas de inimigos fora da tela
        for e in m.inimigos:
            if e.vivo:
                sx, sy = para_tela(*e.centro())
                if sx < 0:
                    pg.draw.polygon(tela, (255, 80, 80), [(6, sy), (20, sy - 9), (20, sy + 9)])
                elif sx > TELA_W:
                    pg.draw.polygon(tela, (255, 80, 80), [(TELA_W - 6, sy), (TELA_W - 20, sy - 9), (TELA_W - 20, sy + 9)])

        # ---- HUD ----
        fundo = pg.Surface((330, 78), pg.SRCALPHA); fundo.fill((0, 0, 0, 120)); tela.blit(fundo, (12, 8))
        t.texto(h.nome, (22, 10), t.fb, h.cor)
        t.texto(f"{h.hp}", (280, 10))
        pg.draw.rect(tela, (60, 0, 0), (22, 42, 300, 12), border_radius=4)
        pg.draw.rect(tela, (80, 220, 90), (22, 42, 300 * h.hp / motor.HP_MAX, 12), border_radius=4)
        pg.draw.rect(tela, (40, 20, 60), (22, 62, 300, 8), border_radius=4)
        pg.draw.rect(tela, (200, 90, 255) if h.super < 100 else (255, 220, 60), (22, 62, 300 * h.super / 100, 8), border_radius=4)
        vivos = sum(1 for e in m.inimigos if e.vivo)
        t.texto(f"SALA {m.sala}   ONDA {m.onda}   inimigos {vivos}   abatidos {m.abatidos}", (TELA_W / 2, 14), t.fb, (255, 230, 120), centro=True)
        v = m.vento
        pg.draw.rect(tela, (30, 30, 50), (TELA_W / 2 - 80, 34, 160, 14), border_radius=6)
        if v:
            pg.draw.rect(tela, (120, 200, 255), (TELA_W / 2 if v > 0 else TELA_W / 2 + v * 8, 36, abs(v) * 8, 10), border_radius=4)
        t.texto(f"vento {abs(v)} {'→' if v > 0 else '←' if v < 0 else ''}", (TELA_W / 2, 62), t.f, centro=True)
        if m.estado == "mirando":
            t.texto(f"Sua vez | {max(0, int(m.tempo))} s", (TELA_W / 2, 86), t.f, (255, 240, 150), centro=True)
        elif m.estado == "inimigos":
            t.texto("Vez dos inimigos...", (TELA_W / 2, 86), t.f, (255, 140, 140), centro=True)
        # minimapa (mostra o mapa inteiro e o pedaço que a tela vê)
        mm_w, mm_h, mm_x, mm_y = 330, 70, TELA_W - 342, 10
        esc = mm_w / m.largura
        mm = pg.Surface((mm_w, mm_h), pg.SRCALPHA); mm.fill((0, 0, 0, 140))
        mm.blit(m.mapa.miniatura(mm_w, mm_h), (0, 0))
        for e in m.inimigos:
            if e.vivo:
                pg.draw.circle(mm, (255, 70, 70), (int(e.x * esc), int(e.centro()[1] / H * mm_h)), 3)
        pg.draw.circle(mm, (90, 170, 255), (int(h.x * esc), int(h.centro()[1] / H * mm_h)), 4)
        pg.draw.rect(mm, (255, 255, 255), (int(cam * esc), 0, int(TELA_W * esc), mm_h), 1)
        tela.blit(mm, (mm_x, mm_y))
        # painel inferior
        base = H - 70
        pg.draw.rect(tela, (20, 20, 30), (0, base, TELA_W, 70))
        t.texto(f"Ângulo {int(h.angulo)}°", (15, base + 8), t.fb)
        t.texto(f"Andar {int(h.movimento)}", (15, base + 38), t.f, (200, 200, 200))
        t.texto("FORÇA", (170, base + 8))
        pg.draw.rect(tela, (50, 50, 60), (240, base + 12, 300, 18), border_radius=6)
        pg.draw.rect(tela, (255, 140, 60), (240, base + 12, 3 * forca, 18), border_radius=6)
        if h.forca:
            pg.draw.line(tela, (255, 255, 255), (240 + 3 * h.forca, base + 8), (240 + 3 * h.forca, base + 34), 2)
        t.texto(f"Energia {h.energia}", (170, base + 38), t.f, (120, 220, 255))
        x = 570
        for tecla, (nome, custo, _) in ITENS.items():
            usado = tecla in m.itens_usados
            cor = (90, 200, 120) if usado else ((220, 220, 220) if h.energia >= custo else (100, 100, 100))
            pg.draw.rect(tela, (45, 45, 60), (x, base + 8, 98, 54), border_radius=6)
            if usado:
                pg.draw.rect(tela, (90, 200, 120), (x, base + 8, 98, 54), 2, border_radius=6)
            tela.blit(fpeq.render(f"[{tecla}] {nome}", True, cor), (x + 5, base + 12))
            tela.blit(fpeq.render(f"{custo} energia", True, cor), (x + 5, base + 36))
            x += 103
        t.desenhar_transferidor(h, forca)
        if h.super >= 100:
            t.texto("[U] SUPER PRONTO!" + ("  ✔" if pedir_super else ""), (TELA_W / 2, 110), t.fb, (255, 220, 60), centro=True)
        t.texto("Q/E ou rodinha: olhar o mapa   C: voltar a câmera   P: passar a vez", (TELA_W / 2, base - 18), t.f, (230, 230, 230), centro=True)
        if m.estado == "fim":
            t.texto("VOCÊ CAIU NA MASMORRA", (TELA_W / 2, H / 2 - 50), t.fg, (255, 120, 100), centro=True)
            t.texto(f"Chegou à onda {m.onda} e derrotou {m.abatidos} inimigos", (TELA_W / 2, H / 2 + 5), t.fb, centro=True)
            t.texto("ENTER tentar de novo   ESC menu", (TELA_W / 2, H / 2 + 40), t.fb, centro=True)
        pg.display.flip()
        t.relogio.tick(FPS)


motor_cor_terra = (120, 85, 55)
