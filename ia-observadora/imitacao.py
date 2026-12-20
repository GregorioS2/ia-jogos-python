"""A Professora ensina a Observadora por imitação (destilação).

1. O jogo roda escondido (sem janela), bem mais rápido que o normal.
2. A Professora olha os NÚMEROS e decide o que fazer (virar, mirar com as setas, segurar espaço).
3. A Observadora recebe só a IMAGEM daquele momento (48x27, igual à tela de verdade)
   e aprende: "quando a tela está assim, a professora apertou esta tecla".
No fim, o cérebro fica salvo para a janela "Canhões ao Vento". Ao abrir o jogo de verdade,
a Observadora já começa sabendo o básico e continua aprendendo sozinha.
Rode: py imitacao.py [turnos]
"""
import os
import sys
import time

os.environ["SDL_VIDEODRIVER"] = "dummy"
AQUI = os.path.dirname(os.path.abspath(__file__))
RAIZ = os.path.dirname(AQUI)
sys.path.insert(0, AQUI)
sys.path.insert(0, os.path.join(RAIZ, "canhoes-ao-vento"))
sys.path.insert(0, os.path.join(RAIZ, "ia-professora"))
sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)

import numpy as np
import pygame as pg
from PIL import Image

import ia_observadora as obs
import ia_professora as prof
import motor
import jogo

NOMES = [a[0] for a in obs.ACOES]
IDX = {n: i for i, n in enumerate(NOMES)}
SEGURAR = [(i, a[2]) for i, a in enumerate(obs.ACOES) if a[1] == "segurar"]


def foto(t, p):
    t.desenhar_cenario(p)
    t.desenhar_caixas(p.caixas)
    for j in p.jogadores:
        if j.vivo:
            t.desenhar_tanque(j, j is p.atual and p.estado == "mirando")
    if p.estado == "mirando":
        t.desenhar_mira(p)
    t.desenhar_balas(p)
    t.desenhar_hud(p, 0, False)
    t.desenhar_transferidor(p.atual, 0)
    img = Image.frombytes("RGB", t.tela.get_size(), pg.image.tobytes(t.tela, "RGB"))
    return np.asarray(img.convert("L").resize((obs.VIS_W, obs.VIS_H), Image.BILINEAR), dtype=np.float32) / 255.0


def gerar_exemplos(turnos, dizer):
    t = jogo.Tela()
    rede = prof.Rede()
    X, Y = [], []
    p = motor.Partida(("Você", "Faísca"), (False, True))
    cpu = t.cerebro
    feitos = 0
    anterior = None
    while feitos < turnos:
        if p.estado == "fim":
            p = motor.Partida(("Você", "Faísca"), (False, True))
        if p.estado == "voando":
            p.passo(); continue
        if p.vez == 1:                       # vez da CPU do jogo: joga sozinha, sem gravar
            ang, forca = cpu.jogada(p, erro_humano=0.6)
            p.atual.angulo = ang
            p.atirar(forca)
            continue
        # vez da Professora: vira, mira e atira, gravando cada passo com a imagem
        eu, alvo = p.jogadores
        est = {"eu": {"x": eu.centro()[0], "y": eu.centro()[1], "angulo": eu.angulo, "lado": eu.lado},
               "alvos": [{"x": alvo.centro()[0], "y": alvo.centro()[1], "hp": alvo.hp, "raio": 16, "tipo": "tanque"}],
               "vento": p.vento}
        x, _, lado, _ = prof.entradas_de(est)
        _, _, ang_alvo, forca_alvo = rede.decidir(x)
        for _ in range(60):
            img = foto(t, p)
            dif = np.zeros_like(img) if anterior is None else img - anterior
            anterior = img
            if eu.lado != lado:
                acao = "tecla →" if lado > 0 else "tecla ←"
                eu.lado = lado
            elif abs(ang_alvo - eu.angulo) > 1.0:
                subir = ang_alvo > eu.angulo
                acao = "tecla ↑" if subir else "tecla ↓"
                p.mirar(1.8 if subir else -1.8)
            else:
                i, seg = min(SEGURAR, key=lambda s: abs(s[1] * 60 * 1.1 - forca_alvo))
                acao = NOMES[i]
                X.append(np.concatenate([img.ravel() - 0.5, dif.ravel()])); Y.append(IDX[acao])
                p.atirar(seg * 60 * 1.1)
                break
            X.append(np.concatenate([img.ravel() - 0.5, dif.ravel()])); Y.append(IDX[acao])
        feitos += 1
        if feitos % 25 == 0:
            dizer(f"gravando aulas: {feitos}/{turnos} turnos da professora, {len(X)} exemplos")
    return np.array(X, dtype=np.float32), np.array(Y)


def treinar(turnos=600, epocas=30, dizer=print):
    t0 = time.time()
    dizer("Rodando o jogo escondido para a Professora jogar...")
    X, Y = gerar_exemplos(turnos, dizer)
    c = obs.Cerebro("Canhões ao Vento")
    n = len(X); idx = np.random.permutation(n)
    teste, treino = idx[: n // 6], idx[n // 6:]
    contagem = {NOMES[k]: int((Y == k).sum()) for k in np.unique(Y)}
    dizer(f"{n} exemplos. Ações da professora: {contagem}")
    lr = 0.05
    melhor, melhor_pesos = -1, None
    for ep in range(1, epocas + 1):
        np.random.shuffle(treino)
        for k in range(0, len(treino), 32):
            lote = treino[k:k + 32]
            xb, yb = X[lote], Y[lote]
            h = np.tanh(xb @ c.w1 + c.b1)
            z = h @ c.wp + c.bp
            pr = np.exp(z - z.max(1, keepdims=True)); pr /= pr.sum(1, keepdims=True)
            g = pr.copy(); g[np.arange(len(yb)), yb] -= 1; g /= len(yb)
            gh = (g @ c.wp.T) * (1 - h ** 2)
            c.wp -= lr * h.T @ g; c.bp -= lr * g.sum(0)
            c.w1 -= lr * 0.1 * xb.T @ gh; c.b1 -= lr * 0.1 * gh.sum(0)
        h = np.tanh(X[teste] @ c.w1 + c.b1)
        acerto = np.mean(np.argmax(h @ c.wp + c.bp, 1) == Y[teste]) * 100
        if acerto > melhor:
            melhor, melhor_pesos = acerto, (c.w1.copy(), c.b1.copy(), c.wp.copy(), c.bp.copy())
        if ep % 5 == 0 or ep == 1:
            dizer(f"época {ep:2d}: a Observadora concorda com a Professora em {acerto:.0f}% das situações que nunca viu")
    c.w1, c.b1, c.wp, c.bp = melhor_pesos
    acerto = melhor
    c.salvar()
    dizer(f"Melhor resultado: concorda com a Professora em {melhor:.0f}% das situações novas.")
    dizer(f"Pronto em {time.time() - t0:.0f} s. Cérebro salvo: {os.path.basename(c.arquivo)}")
    return acerto


if __name__ == "__main__":
    treinar(int(sys.argv[1]) if len(sys.argv) > 1 else 600)
