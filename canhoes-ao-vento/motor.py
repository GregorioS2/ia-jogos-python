"""Motor do jogo (sem gráficos): física, terreno, itens e turnos.
Separado da tela para a IA poder treinar rápido, sem abrir janela."""
import math
import random
import numpy as np
import json, os, tempfile, time

ARQ_PLACAR = os.path.join(tempfile.gettempdir(), "canhoes_placar.json")


ARQ_ESTADO = os.path.join(tempfile.gettempdir(), "canhoes_estado.json")


def publicar_estado(modo, minha_vez, eu, alvos, vento):
    """Publica os NÚMEROS da situação (posições, vento, ângulo) para a IA Professora, que não vê a tela."""
    try:
        cx, cy = eu.centro()
        d = {"modo": modo, "minha_vez": minha_vez, "vento": vento, "hora": time.time(),
             "eu": {"x": cx, "y": cy, "angulo": eu.angulo, "lado": eu.lado, "hp": eu.hp, "energia": eu.energia},
             "alvos": [{"x": a.centro()[0], "y": a.centro()[1], "hp": a.hp,
                        "raio": getattr(a, "raio", RAIO_TANQUE), "tipo": getattr(a, "tipo", "tanque")} for a in alvos if a.hp > 0]}
        with open(ARQ_ESTADO + ".tmp", "w", encoding="utf-8") as f:
            json.dump(d, f)
        os.replace(ARQ_ESTADO + ".tmp", ARQ_ESTADO)
    except OSError:
        pass


CAIXAS = {"vida": ((230, 70, 90), "+150 vida"), "energia": ((80, 170, 255), "+40 energia"), "super": ((200, 90, 255), "+35 super")}


class Caixa:
    """Caixa que cai do céu no mapa. Pega quem passar por cima ou explodir perto."""
    def __init__(self, x, y, tipo):
        self.x, self.y, self.tipo = x, y, tipo

    def aplicar(self, j, textos):
        if self.tipo == "vida":
            j.hp = min(HP_MAX, j.hp + 150)
        elif self.tipo == "energia":
            j.energia_extra = getattr(j, "energia_extra", 0) + 40
        else:
            j.super = min(100, j.super + 35)
        textos.append([self.x, self.y - 40, CAIXAS[self.tipo][1], CAIXAS[self.tipo][0], 80])


def publicar_placar(partida, minha_vida, dano_causado, abatidos, fim):
    """Publica o placar (só números) para programas de fora, como a IA Observadora, lerem."""
    try:
        with open(ARQ_PLACAR + ".tmp", "w", encoding="utf-8") as f:
            json.dump({"partida": partida, "minha_vida": minha_vida, "dano_causado": dano_causado,
                       "abatidos": abatidos, "fim": fim, "hora": time.time()}, f)
        os.replace(ARQ_PLACAR + ".tmp", ARQ_PLACAR)
    except OSError:
        pass

W, H = 1200, 650
GRAVIDADE = 0.18          # px/quadro²
VEL_MAX = 16.0            # velocidade do tiro com força 100
VENTO_ACEL = 0.0025       # aceleração por ponto de vento
RAIO_TANQUE = 16
CANO = 26
HP_MAX = 1000
ENERGIA_TURNO = 100
PASSOS_MOVIMENTO = 120    # px que dá para andar por turno
TEMPO_TURNO = 20.0        # segundos

ITENS = {
    # tecla: (nome, custo de energia, descrição)
    "1": ("Tiro duplo", 70, "Dispara duas vezes seguidas"),
    "2": ("Tiro triplo", 50, "Três balas em leque (70% de dano cada)"),
    "3": ("Força +50%", 40, "O próximo tiro causa 50% a mais de dano"),
    "4": ("Teleporte", 70, "Você vai para onde a bala cair (sem dano)"),
    "5": ("Cura", 60, "Recupera 250 de vida"),
    "6": ("Escudo", 50, "Reduz pela metade o dano recebido até seu próximo turno"),
}
DANO_BASE, RAIO_BASE = 170, 40
DANO_SUPER, RAIO_SUPER = 400, 70


def gerar_terreno(seed=None, largura=W):
    rnd = random.Random(seed)
    x = np.arange(largura)
    h = np.full(largura, 450.0)
    for _ in range(4):
        amp = rnd.uniform(20, 70)
        freq = rnd.uniform(0.003, 0.014)
        fase = rnd.uniform(0, math.tau)
        h += amp * np.sin(x * freq + fase)
    return np.clip(h, 230, H - 60)


def direcao(angulo_graus, lado):
    a = math.radians(angulo_graus)
    return lado * math.cos(a), -math.sin(a)


class Jogador:
    def __init__(self, nome, x, lado, cor, ia=False):
        self.nome, self.x, self.lado, self.cor, self.ia = nome, float(x), lado, cor, ia
        self.y = 0.0
        self.hp = HP_MAX
        self.angulo = 45.0
        self.forca = 0.0
        self.energia = ENERGIA_TURNO
        self.movimento = PASSOS_MOVIMENTO
        self.super = 0.0          # carga do poder especial (0 a 100)
        self.escudo = False
        self.bonus_forca = False

    @property
    def vivo(self):
        return self.hp > 0

    def centro(self):
        return self.x, self.y - RAIO_TANQUE

    def boca_do_cano(self):
        dx, dy = direcao(self.angulo, self.lado)
        cx, cy = self.centro()
        return cx + dx * CANO, cy + dy * CANO


class Bala:
    def __init__(self, x, y, vx, vy, dono, dano, raio, tele=False):
        self.x, self.y, self.vx, self.vy = x, y, vx, vy
        self.dono, self.dano, self.raio, self.tele = dono, dano, raio, tele
        self.rastro = []
        self.ativa = True
        self.idade = 0


class Partida:
    def __init__(self, nomes=("Bombinha", "Faísca"), ia=(False, True), seed=None):
        self.rnd = random.Random(seed)
        self.terreno = gerar_terreno(self.rnd.random())
        cores = [(70, 150, 255), (255, 110, 80)]
        x1 = self.rnd.uniform(120, 360)
        x2 = self.rnd.uniform(W - 360, W - 120)
        self.jogadores = [Jogador(nomes[0], x1, 1, cores[0], ia[0]),
                          Jogador(nomes[1], x2, -1, cores[1], ia[1])]
        for j in self.jogadores:
            j.y = self.altura(j.x)
        self.vez = self.rnd.randrange(2)
        self.balas = []
        self.fila_tiros = []      # tiros extras (tiro duplo)
        self.explosoes = []       # (x, y, raio, quadros restantes) para a tela
        self.textos = []          # números de dano flutuando
        self.estado = "mirando"   # mirando | voando | fim
        self.vento = 0
        self.itens_usados = set()
        self.tempo = TEMPO_TURNO
        self.vencedor = None
        self.caixas = []
        self.novo_vento()

    # ---------- utilidades ----------
    def altura(self, x):
        xi = int(min(max(x, 0), W - 1))
        return float(self.terreno[xi])

    @property
    def atual(self):
        return self.jogadores[self.vez]

    @property
    def oponente(self):
        return self.jogadores[1 - self.vez]

    def novo_vento(self):
        self.vento = self.rnd.randint(-10, 10)

    # ---------- ações do jogador ----------
    def andar(self, sentido):
        j = self.atual
        if self.estado != "mirando" or j.movimento <= 0:
            return
        novo = j.x + sentido * 1.5
        if not (RAIO_TANQUE <= novo <= W - RAIO_TANQUE):
            return
        subida = self.altura(j.x) - self.altura(novo)
        if subida > 4:            # parede íngreme demais
            return
        j.x = novo
        j.y = self.altura(novo)
        j.lado = 1 if sentido > 0 else -1
        j.movimento -= 1.5
        for c in list(self.caixas):
            if abs(c.x - j.x) < 20:
                c.aplicar(j, self.textos); self.caixas.remove(c)

    def mirar(self, delta):
        j = self.atual
        j.angulo = max(0.0, min(90.0, j.angulo + delta))

    def usar_item(self, tecla):
        j = self.atual
        if self.estado != "mirando" or tecla not in ITENS or tecla in self.itens_usados:
            return False
        nome, custo, _ = ITENS[tecla]
        if j.energia < custo:
            return False
        if tecla in ("1", "2") and ({"1", "2"} & self.itens_usados):
            return False          # não dá para combinar duplo e triplo
        j.energia -= custo
        self.itens_usados.add(tecla)
        if tecla == "3":
            j.bonus_forca = True
        elif tecla == "5":
            j.hp = min(HP_MAX, j.hp + 250)
            self.textos.append([j.x, j.y - 50, "+250", (90, 230, 120), 60])
        elif tecla == "6":
            j.escudo = True
        return True

    def pode_super(self):
        return self.atual.super >= 100

    def atirar(self, forca, usar_super=False):
        if self.estado != "mirando":
            return
        j = self.atual
        j.forca = max(0.0, min(100.0, forca))
        dano, raio = (DANO_SUPER, RAIO_SUPER) if (usar_super and j.super >= 100) else (DANO_BASE, RAIO_BASE)
        if usar_super and j.super >= 100:
            j.super = 0
        if j.bonus_forca:
            dano *= 1.5
        tele = "4" in self.itens_usados
        angulos = [j.angulo]
        if "2" in self.itens_usados:
            angulos = [j.angulo - 5, j.angulo, j.angulo + 5]
            dano *= 0.7
        for a in angulos:
            self._lancar(j, a, j.forca, dano, raio, tele)
        if "1" in self.itens_usados:
            self.fila_tiros.append((j.angulo, j.forca, dano, raio))
        self.estado = "voando"

    def _lancar(self, j, angulo, forca, dano, raio, tele):
        dx, dy = direcao(angulo, j.lado)
        cx, cy = j.centro()
        v = VEL_MAX * forca / 100.0
        self.balas.append(Bala(cx + dx * CANO, cy + dy * CANO, dx * v, dy * v, j, dano, raio, tele))

    # ---------- simulação ----------
    def passo(self, dt=1 / 60):
        for t in self.textos:
            t[1] -= 0.6
            t[4] -= 1
        self.textos = [t for t in self.textos if t[4] > 0]
        self.explosoes = [(x, y, r, n - 1) for (x, y, r, n) in self.explosoes if n > 1]

        if self.estado == "mirando":
            self.tempo -= dt
            if self.tempo <= 0:      # acabou o tempo: perde a vez
                self.fim_do_turno()
            return
        if self.estado != "voando":
            return

        for b in self.balas:
            if not b.ativa:
                continue
            for _ in range(2):        # 2 subpassos por quadro deixam a colisão precisa
                b.vx += self.vento * VENTO_ACEL / 2
                b.vy += GRAVIDADE / 2
                b.x += b.vx / 2
                b.y += b.vy / 2
                b.idade += 1
                if self._colidiu(b):
                    break
            b.rastro.append((b.x, b.y))
            if len(b.rastro) > 40:
                b.rastro.pop(0)

        self.balas = [b for b in self.balas if b.ativa]
        if not self.balas:
            if self.fila_tiros and self.atual.vivo:
                a, f, dano, raio = self.fila_tiros.pop(0)
                self._lancar(self.atual, a, f, dano, raio, "4" in self.itens_usados)
            else:
                self.fim_do_turno()

    def _colidiu(self, b):
        if b.x < -200 or b.x > W + 200 or b.y > H + 50:
            b.ativa = False      # caiu fora do mapa
            return True
        if 0 <= b.x < W and b.y >= self.altura(b.x):
            self._impacto(b)
            return True
        for j in self.jogadores:
            if not j.vivo or (j is b.dono and b.idade < 12):
                continue
            cx, cy = j.centro()
            if (b.x - cx) ** 2 + (b.y - cy) ** 2 <= RAIO_TANQUE ** 2:
                self._impacto(b)
                return True
        return False

    def _impacto(self, b):
        b.ativa = False
        if b.tele:
            d = b.dono
            d.x = min(max(b.x, RAIO_TANQUE), W - RAIO_TANQUE)
            d.y = self.altura(d.x)
            self.explosoes.append((b.x, b.y, 20, 15))
            return
        self.explodir(b.x, b.y, b.raio, b.dano, b.dono)

    def explodir(self, x, y, raio, dano, dono):
        self.explosoes.append((x, y, raio, 20))
        x0, x1 = max(0, int(x - raio)), min(W, int(x + raio) + 1)
        xs = np.arange(x0, x1)
        dy = np.sqrt(np.maximum(raio ** 2 - (xs - x) ** 2, 0))
        fundo = y + dy
        topo = y - dy
        seg = self.terreno[x0:x1]
        corta = topo <= np.maximum(seg, fundo)
        self.terreno[x0:x1] = np.where(corta & (fundo > seg), np.minimum(fundo, H), seg)
        for j in self.jogadores:
            if not j.vivo:
                continue
            cx, cy = j.centro()
            d = math.hypot(cx - x, cy - y) - RAIO_TANQUE
            if d < raio:
                perda = dano * (1 - max(d, 0) / raio)
                if j.escudo:
                    perda *= 0.5
                perda = int(perda)
                j.hp = max(0, j.hp - perda)
                self.textos.append([cx, cy - 30, f"-{perda}", (255, 230, 90), 70])
                if j is not dono:
                    dono.super = min(100, dono.super + perda / 6)
                j.super = min(100, j.super + perda / 12)
        for c in list(self.caixas):
            if math.hypot(c.x - x, c.y - y) < raio + 10:
                c.aplicar(dono, self.textos); self.caixas.remove(c)
        for c in self.caixas:
            c.y = self.altura(c.x)
        self._quedas()

    def _quedas(self):
        for j in self.jogadores:
            if not j.vivo:
                continue
            chao = self.altura(j.x)
            if chao >= H - 1:
                j.hp = 0                 # caiu no buraco sem fundo
                self.textos.append([j.x, H - 60, "CAIU!", (255, 80, 80), 90])
                continue
            queda = chao - j.y
            if queda > 70:
                perda = int((queda - 70) * 1.5)
                j.hp = max(0, j.hp - perda)
                self.textos.append([j.x, chao - 50, f"-{perda}", (255, 160, 90), 60])
            j.y = chao

    def fim_do_turno(self):
        vivos = [j for j in self.jogadores if j.vivo]
        if len(vivos) < 2:
            self.estado = "fim"
            self.vencedor = vivos[0] if vivos else None
            return
        j = self.atual
        j.bonus_forca = False
        self.vez = 1 - self.vez
        n = self.atual
        n.escudo = False
        n.energia = ENERGIA_TURNO + getattr(n, "energia_extra", 0)
        n.energia_extra = 0
        n.movimento = PASSOS_MOVIMENTO
        if len(self.caixas) < 3 and self.rnd.random() < 0.35:
            cx = self.rnd.uniform(80, W - 80)
            self.caixas.append(Caixa(cx, self.altura(cx), self.rnd.choice(list(CAIXAS))))
        n.forca = 0
        self.itens_usados = set()
        self.fila_tiros = []
        self.balas = []
        self.tempo = TEMPO_TURNO
        self.novo_vento()
        self.estado = "mirando"


# ---------- simulação em lote, para a IA treinar rápido ----------
def simular_lote(terreno, sx, sy, angulo, forca, lado, vento, max_passos=900):
    largura = len(terreno)
    """Simula vários tiros de uma vez. Devolve o x e o y onde cada um caiu."""
    a = np.radians(angulo)
    v = VEL_MAX * forca / 100.0
    vx = lado * np.cos(a) * v
    vy = -np.sin(a) * v
    x = sx + lado * np.cos(a) * CANO
    y = sy - np.sin(a) * CANO
    ativo = np.ones_like(x, dtype=bool)
    fx, fy = x.copy(), y.copy()
    for _ in range(max_passos):
        vx = np.where(ativo, vx + vento * VENTO_ACEL / 2, vx)
        vy = np.where(ativo, vy + GRAVIDADE / 2, vy)
        x = np.where(ativo, x + vx / 2, x)
        y = np.where(ativo, y + vy / 2, y)
        xi = np.clip(x.astype(int), 0, largura - 1)
        dentro = (x >= 0) & (x < largura)
        bateu = ativo & ((dentro & (y >= terreno[xi])) | (x < -200) | (x > largura + 200) | (y > H + 50))
        fx = np.where(bateu, x, fx)
        fy = np.where(bateu, y, fy)
        ativo &= ~bateu
        if not ativo.any():
            break
    fx = np.where(ativo, x, fx)
    fy = np.where(ativo, y, fy)
    return fx, fy
