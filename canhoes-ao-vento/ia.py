"""Cérebro da IA: uma rede neural pequena que olha a distância até o inimigo,
a diferença de altura e o vento, e decide o ângulo e a força do tiro.
Treina por Estratégia Evolutiva: testa milhares de variações da rede,
fica com o que acertou mais perto e repete."""
import os
import numpy as np
import motor

ARQUIVO = os.path.join(os.path.dirname(os.path.abspath(__file__)), "cerebro.npz")
ENTRADAS, OCULTOS, SAIDAS = 3, 32, 2


def n_parametros():
    return ENTRADAS * OCULTOS + OCULTOS + OCULTOS * SAIDAS + SAIDAS


def desempacotar(p):
    i = 0
    w1 = p[i:i + ENTRADAS * OCULTOS].reshape(ENTRADAS, OCULTOS); i += ENTRADAS * OCULTOS
    b1 = p[i:i + OCULTOS]; i += OCULTOS
    w2 = p[i:i + OCULTOS * SAIDAS].reshape(OCULTOS, SAIDAS); i += OCULTOS * SAIDAS
    b2 = p[i:i + SAIDAS]
    return w1, b1, w2, b2


def entradas(sx, sy, tx, ty, lado, vento):
    return np.stack([(tx - sx) * lado / motor.W, (ty - sy) / motor.H, vento * lado / 10.0], axis=-1)


def decidir(p, x):
    w1, b1, w2, b2 = desempacotar(p)
    h = np.tanh(x @ w1 + b1)
    o = 1 / (1 + np.exp(-(h @ w2 + b2)))
    return o[..., 0] * 90.0, 15 + o[..., 1] * 85.0     # ângulo, força


class Cerebro:
    def __init__(self):
        self.p = None
        if os.path.exists(ARQUIVO):
            self.p = np.load(ARQUIVO)["p"]

    @property
    def treinado(self):
        return self.p is not None

    def jogada(self, partida, erro_humano=0.0):
        """Escolhe ângulo e força para o jogador da vez."""
        j, alvo = partida.atual, partida.oponente
        j.lado = 1 if alvo.x > j.x else -1
        sx, sy = j.centro()
        tx, ty = alvo.centro()
        if self.p is None:
            ang, forca = np.random.uniform(30, 70), np.random.uniform(40, 90)
        else:
            x = entradas(np.array(sx), np.array(sy), np.array(tx), np.array(ty), j.lado, partida.vento)
            ang, forca = decidir(self.p, x)
        ang += np.random.normal(0, 3 * erro_humano)
        forca += np.random.normal(0, 4 * erro_humano)
        return float(np.clip(ang, 0, 90)), float(np.clip(forca, 0, 100))

    def itens(self, partida):
        """Regras simples de quando usar itens."""
        j, alvo = partida.atual, partida.oponente
        usar = []
        if j.hp < 400:
            usar.append("5")             # cura
        if alvo.hp < 300:
            usar.append("2")             # triplo para garantir
        else:
            usar.append("3")             # força
        usar.append("1")                 # duplo, se sobrar energia
        return usar


def cenarios(rnd, n):
    terreno = motor.gerar_terreno(int(rnd.integers(1 << 30)))
    lado = rnd.choice([-1, 1], n)
    sx = rnd.uniform(60, motor.W - 60, n)
    dist = rnd.uniform(150, 1050, n)
    tx = np.clip(sx + lado * dist, 30, motor.W - 30)
    sy = terreno[sx.astype(int)] - motor.RAIO_TANQUE
    ty = terreno[tx.astype(int)] - motor.RAIO_TANQUE
    vento = rnd.integers(-10, 11, n)
    return terreno, sx, sy, tx, ty, lado, vento


def avaliar(pop, rnd, n=64, mapas=4):
    """Testa todos os cérebros da população nos mesmos cenários (vários mapas), de uma vez."""
    k = len(pop)
    erros = []
    for _ in range(mapas):
        terreno, sx, sy, tx, ty, lado, vento = cenarios(rnd, n)
        x = entradas(sx, sy, tx, ty, lado, vento)
        ang = np.empty((k, n)); forca = np.empty((k, n))
        for i, p in enumerate(pop):
            ang[i], forca[i] = decidir(p, x)
        rep = lambda a: np.tile(a, k)
        fx, fy = motor.simular_lote(terreno, rep(sx), rep(sy), ang.ravel(), forca.ravel(), rep(lado), rep(vento))
        erros.append(np.hypot(fx - rep(tx), fy - rep(ty)).reshape(k, n))
    return np.concatenate(erros, axis=1)


def treinar(geracoes=600, pop=48, sigma=0.06, lr=0.02, seed=0, mostrar=print):
    rnd = np.random.default_rng(seed)
    p = Cerebro().p if os.path.exists(ARQUIVO) else rnd.normal(0, 0.4, n_parametros())
    m = np.zeros_like(p); v = np.zeros_like(p)
    validacao = lambda q: avaliar(q[None], np.random.default_rng(12345), 200, 6)[0]
    melhor_p, melhor = p.copy(), np.mean(np.minimum(validacao(p), 700))
    for g in range(1, geracoes + 1):
        frac = g / geracoes
        lr_g = lr * (0.5 + 0.5 * np.cos(np.pi * frac)) + lr * 0.05
        sig_g = sigma * (1 - 0.6 * frac)
        eps = rnd.normal(0, 1, (pop // 2, len(p)))
        eps = np.concatenate([eps, -eps])
        erro = avaliar(p + sig_g * eps, rnd)
        nota = -np.minimum(erro, 700).mean(axis=1)
        ranking = np.argsort(np.argsort(nota)) / (len(nota) - 1) - 0.5
        grad = (ranking @ eps) / (len(eps) * sig_g)
        m = 0.9 * m + 0.1 * grad
        v = 0.999 * v + 0.001 * grad ** 2
        p = p + lr_g * (m / (1 - 0.9 ** g)) / (np.sqrt(v / (1 - 0.999 ** g)) + 1e-8)
        if g % 20 == 0 or g == 1:
            e = validacao(p)
            nota_v = np.mean(np.minimum(e, 700))
            if nota_v < melhor:
                melhor, melhor_p = nota_v, p.copy()
                np.savez(ARQUIVO, p=melhor_p)
            mostrar(f"geração {g:4d} | erro típico {np.median(e):6.1f} px | acertos {np.mean(e < 30) * 100:5.1f}%")
    np.savez(ARQUIVO, p=melhor_p)
    e = validacao(melhor_p)
    mostrar(f"melhor cérebro: erro típico {np.median(e):.1f} px | acertos {np.mean(e < 30) * 100:.1f}%")
    return melhor_p
