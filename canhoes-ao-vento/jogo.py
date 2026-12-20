"""Canhões ao Vento: jogo de artilharia por turnos com IA treinada.
Rode: py jogo.py"""
import math
import random
import sys
import pygame as pg
import numpy as np
import motor
from motor import W, H, ITENS, RAIO_TANQUE
import ia

FPS = 60
CEU_TOPO, CEU_BAIXO = (40, 60, 120), (150, 190, 230)
TERRA, GRAMA = (120, 85, 55), (80, 170, 70)


class Tela:
    def __init__(self):
        pg.init()
        pg.display.set_caption("Canhões ao Vento")
        self.tela = pg.display.set_mode((W, H))
        self.relogio = pg.time.Clock()
        self.f = pg.font.SysFont("segoeui", 18)
        self.fb = pg.font.SysFont("segoeui", 22, bold=True)
        self.fg = pg.font.SysFont("segoeui", 54, bold=True)
        self.ceu = pg.Surface((W, H))
        for y in range(H):
            t = y / H
            pg.draw.line(self.ceu, [int(a + (b - a) * t) for a, b in zip(CEU_TOPO, CEU_BAIXO)], (0, y), (W, y))
        self.nuvens = [[random.uniform(0, W), random.uniform(30, 200), random.uniform(0.6, 1.4)] for _ in range(6)]
        self.cerebro = ia.Cerebro()

    # ---------------- desenho ----------------
    def texto(self, s, pos, fonte=None, cor=(255, 255, 255), centro=False, sombra=True):
        fonte = fonte or self.f
        img = fonte.render(s, True, cor)
        r = img.get_rect(center=pos) if centro else img.get_rect(topleft=pos)
        if sombra:
            self.tela.blit(fonte.render(s, True, (0, 0, 0)), r.move(2, 2))
        self.tela.blit(img, r)

    def desenhar_cenario(self, p):
        self.tela.blit(self.ceu, (0, 0))
        for n in self.nuvens:
            n[0] = (n[0] + 0.15 * n[2] + p.vento * 0.03) % (W + 200)
            x, y, s = n[0] - 100, n[1], n[2]
            for dx, dy, r in ((0, 0, 28), (30, -12, 34), (62, 0, 26)):
                pg.draw.circle(self.tela, (245, 248, 255), (int(x + dx * s), int(y + dy * s)), int(r * s))
        pontos = [(0, H)] + [(x, int(p.terreno[x])) for x in range(0, W, 3)] + [(W - 1, int(p.terreno[-1])), (W, H)]
        pg.draw.polygon(self.tela, TERRA, pontos)
        pg.draw.lines(self.tela, GRAMA, False, pontos[1:-1], 6)

    def desenhar_caixas(self, caixas, cam=0):
        for c in caixas:
            cor = motor.CAIXAS[c.tipo][0]
            x, y = int(c.x - cam), int(c.y)
            pg.draw.rect(self.tela, (90, 60, 30), (x - 11, y - 20, 22, 20), border_radius=3)
            pg.draw.rect(self.tela, cor, (x - 8, y - 17, 16, 14), border_radius=2)
            pg.draw.line(self.tela, (255, 255, 255), (x, y - 17), (x, y - 3), 2)

    def desenhar_transferidor(self, j, forca=0):
        """Medidor grande de ângulo e força no canto, fácil de ler (inclusive para a IA que olha a tela)."""
        cx, cy, r = 80, H - 72, 62
        pg.draw.circle(self.tela, (20, 20, 30), (cx, cy), r + 6, draw_top_left=True, draw_top_right=True)
        pg.draw.circle(self.tela, (70, 70, 90), (cx, cy), r + 6, 3, draw_top_left=True, draw_top_right=True)
        for a in range(0, 91, 15):
            dx, dy = motor.direcao(a, j.lado)
            pg.draw.line(self.tela, (150, 150, 170), (cx + dx * (r - 10), cy + dy * (r - 10)), (cx + dx * r, cy + dy * r), 2)
        dx, dy = motor.direcao(j.angulo, j.lado)
        pg.draw.line(self.tela, (255, 255, 255), (cx, cy), (cx + dx * r, cy + dy * r), 8)
        pg.draw.circle(self.tela, (255, 200, 60), (cx, cy), 9)
        if forca:
            pg.draw.arc(self.tela, (255, 140, 60), (cx - r - 3, cy - r - 3, 2 * r + 6, 2 * r + 6), 0, math.pi * forca / 100, 6)

    def desenhar_tanque(self, j, ativo):
        cx, cy = j.centro()
        if j.escudo:
            pg.draw.circle(self.tela, (120, 200, 255), (int(cx), int(cy)), RAIO_TANQUE + 9, 3)
        dx, dy = motor.direcao(j.angulo, j.lado)
        pg.draw.line(self.tela, (40, 40, 40), (cx, cy), (cx + dx * motor.CANO, cy + dy * motor.CANO), 7)
        pg.draw.circle(self.tela, j.cor, (int(cx), int(cy)), RAIO_TANQUE)
        pg.draw.circle(self.tela, (30, 30, 30), (int(cx), int(cy)), RAIO_TANQUE, 2)
        # olhinhos
        for ox in (-5, 5):
            ex = cx + ox + j.lado * 3
            pg.draw.circle(self.tela, (255, 255, 255), (int(ex), int(cy - 3)), 4)
            pg.draw.circle(self.tela, (0, 0, 0), (int(ex + j.lado), int(cy - 3)), 2)
        # barra de vida em cima
        w = 50
        pg.draw.rect(self.tela, (40, 0, 0), (cx - w / 2, cy - 36, w, 6))
        pg.draw.rect(self.tela, (80, 220, 90), (cx - w / 2, cy - 36, w * j.hp / motor.HP_MAX, 6))
        if ativo:
            pg.draw.polygon(self.tela, (255, 230, 80), [(cx - 7, cy - 52), (cx + 7, cy - 52), (cx, cy - 42)])

    def desenhar_mira(self, p):
        """Linha pontilhada curta mostrando a direção (sem prever o tiro todo)."""
        j = p.atual
        dx, dy = motor.direcao(j.angulo, j.lado)
        cx, cy = j.centro()
        for k in range(3, 8):
            pg.draw.circle(self.tela, (255, 255, 255), (int(cx + dx * k * 12), int(cy + dy * k * 12)), 2)

    def desenhar_hud(self, p, forca_atual, pedir_super):
        # painéis dos dois jogadores
        for i, j in enumerate(p.jogadores):
            x = 15 if i == 0 else W - 315
            fundo = pg.Surface((300, 74), pg.SRCALPHA); fundo.fill((0, 0, 0, 110)); self.tela.blit(fundo, (x, 8))
            self.texto(f"{j.nome}{' (IA)' if j.ia else ''}", (x + 10, 12), self.fb, j.cor)
            pg.draw.rect(self.tela, (60, 0, 0), (x + 10, 42, 280, 12), border_radius=4)
            pg.draw.rect(self.tela, (80, 220, 90), (x + 10, 42, 280 * j.hp / motor.HP_MAX, 12), border_radius=4)
            self.texto(f"{j.hp}", (x + 250, 12), self.f)
            pg.draw.rect(self.tela, (40, 20, 60), (x + 10, 60, 280, 8), border_radius=4)
            pg.draw.rect(self.tela, (200, 90, 255) if j.super < 100 else (255, 220, 60), (x + 10, 60, 280 * j.super / 100, 8), border_radius=4)
        # vento
        v = p.vento
        self.texto("VENTO", (W / 2, 18), self.f, centro=True)
        pg.draw.rect(self.tela, (30, 30, 50), (W / 2 - 80, 34, 160, 16), border_radius=6)
        if v:
            pg.draw.rect(self.tela, (120, 200, 255), (W / 2 if v > 0 else W / 2 + v * 8, 36, abs(v) * 8, 12), border_radius=4)
        self.texto(f"{abs(v)} {'→' if v > 0 else '←' if v < 0 else ''}", (W / 2, 62), self.fb, centro=True)
        # turno
        j = p.atual
        if p.estado == "mirando":
            self.texto(f"Vez de {j.nome}  |  {max(0, int(p.tempo))} s", (W / 2, 88), self.f, (255, 240, 150), centro=True)
        # painel inferior: força, ângulo, energia, itens
        base = H - 70
        pg.draw.rect(self.tela, (20, 20, 30), (0, base, W, 70))
        self.texto(f"Ângulo {int(j.angulo)}°", (15, base + 8), self.fb)
        self.texto(f"Andar {int(j.movimento)}", (15, base + 38), self.f, (200, 200, 200))
        self.texto("FORÇA", (170, base + 8), self.f)
        pg.draw.rect(self.tela, (50, 50, 60), (240, base + 12, 300, 18), border_radius=6)
        pg.draw.rect(self.tela, (255, 140, 60), (240, base + 12, 3 * forca_atual, 18), border_radius=6)
        if j.forca:
            mx = 240 + 3 * j.forca
            pg.draw.line(self.tela, (255, 255, 255), (mx, base + 8), (mx, base + 34), 2)
        self.texto(f"Energia {j.energia}", (170, base + 38), self.f, (120, 220, 255))
        x = 570
        for tecla, (nome, custo, _) in ITENS.items():
            usado = tecla in p.itens_usados
            pode = j.energia >= custo and not usado
            cor = (90, 200, 120) if usado else ((220, 220, 220) if pode else (100, 100, 100))
            pg.draw.rect(self.tela, (45, 45, 60), (x, base + 8, 98, 54), border_radius=6)
            if usado:
                pg.draw.rect(self.tela, (90, 200, 120), (x, base + 8, 98, 54), 2, border_radius=6)
            self.texto(f"[{tecla}] {nome}", (x + 5, base + 12), pg.font.SysFont("segoeui", 13, bold=True), cor, sombra=False)
            self.texto(f"{custo} energia", (x + 5, base + 36), pg.font.SysFont("segoeui", 13), cor, sombra=False)
            x += 103
        if j.super >= 100:
            self.texto("[U] SUPER PRONTO!" + ("  ✔" if pedir_super else ""), (W / 2, 112), self.fb, (255, 220, 60), centro=True)

    def desenhar_balas(self, p):
        for b in p.balas:
            for k, (x, y) in enumerate(b.rastro):
                pg.draw.circle(self.tela, (255, 255, 255), (int(x), int(y)), max(1, k // 10))
            pg.draw.circle(self.tela, (30, 30, 30), (int(b.x), int(b.y)), 6 if b.raio > motor.RAIO_BASE else 4)
        for (x, y, r, n) in p.explosoes:
            t = n / 20
            pg.draw.circle(self.tela, (255, int(150 + 100 * t), 50), (int(x), int(y)), int(r * (1.2 - 0.5 * t)))
            pg.draw.circle(self.tela, (255, 255, 200), (int(x), int(y)), int(r * 0.5 * t))
        for (x, y, s, cor, n) in p.textos:
            self.texto(s, (x, y), self.fb, cor, centro=True)

    # ---------------- telas ----------------
    def menu(self):
        opcoes = [("1", "Jogar contra a IA"), ("2", "2 jogadores no mesmo PC"), ("3", "Assistir IA contra IA"),
                  ("4", "Treinar a IA (mais 300 gerações)"), ("5", "Masmorra: você joga"),
                  ("6", "Masmorra: assistir a IA de mira perfeita"), ("7", "Editor de mapas da masmorra")]
        p = motor.Partida()
        while True:
            for e in pg.event.get():
                if e.type == pg.QUIT or (e.type == pg.KEYDOWN and e.key == pg.K_ESCAPE):
                    return None
                if e.type == pg.KEYDOWN and e.unicode and e.unicode in "1234567":
                    return e.unicode
            self.desenhar_cenario(p)
            self.texto("CANHÕES AO VENTO", (W / 2, 140), self.fg, (255, 230, 120), centro=True)
            status = "IA treinada" if self.cerebro.treinado else "IA ainda não treinada (escolha 4)"
            self.texto(status, (W / 2, 195), self.f, (230, 230, 230), centro=True)
            for i, (k, s) in enumerate(opcoes):
                self.texto(f"[{k}]  {s}", (W / 2 - 200, 225 + i * 38), self.fb)
            ajuda = ("←/→ andar   ↑/↓ ângulo   segure ESPAÇO para carregar a força e solte para atirar   "
                     "1-6 itens   U super   ESC menu")
            self.texto(ajuda, (W / 2, H - 40), self.f, (220, 220, 220), centro=True)
            pg.display.flip()
            self.relogio.tick(FPS)

    def treinar(self):
        linhas = []

        def mostrar(s):
            linhas.append(s)
            self.tela.fill((15, 15, 25))
            self.texto("Treinando a IA... (pode demorar alguns minutos)", (40, 30), self.fb, (255, 230, 120))
            for i, l in enumerate(linhas[-22:]):
                self.texto(l, (40, 80 + i * 24), self.f, sombra=False)
            pg.display.flip()
            pg.event.pump()

        ia.treinar(300, mostrar=mostrar)
        self.cerebro = ia.Cerebro()
        mostrar("Pronto! Aperte qualquer tecla.")
        while True:
            e = pg.event.wait()
            if e.type in (pg.KEYDOWN, pg.QUIT):
                return

    def partida(self, modo):
        nomes = {"1": ("Você", "Faísca"), "2": ("Jogador 1", "Jogador 2"), "3": ("Trovão", "Faísca")}[modo]
        ia_flags = {"1": (False, True), "2": (False, False), "3": (True, True)}[modo]
        p = motor.Partida(nomes, ia_flags)
        carregando, forca, pedir_super = False, 0.0, False
        plano_ia = None
        espera_fim = 0
        while True:
            for e in pg.event.get():
                if e.type == pg.QUIT:
                    pg.quit(); sys.exit()
                if e.type == pg.KEYDOWN and e.key == pg.K_ESCAPE:
                    return
                humano = p.estado == "mirando" and not p.atual.ia
                if humano and e.type == pg.KEYDOWN:
                    if e.key == pg.K_SPACE:
                        carregando, forca = True, 0.0
                    elif e.unicode in ITENS:
                        p.usar_item(e.unicode)
                    elif e.key == pg.K_u and p.pode_super():
                        pedir_super = not pedir_super
                if humano and e.type == pg.KEYUP and e.key == pg.K_SPACE and carregando:
                    carregando = False
                    p.atirar(forca, pedir_super)
                    pedir_super = False

            if p.estado == "mirando" and not p.atual.ia:
                k = pg.key.get_pressed()
                if k[pg.K_a] or k[pg.K_LEFT]:
                    p.andar(-1)
                if k[pg.K_d] or k[pg.K_RIGHT]:
                    p.andar(1)
                if k[pg.K_UP] or k[pg.K_w]:
                    p.mirar(0.6)
                if k[pg.K_DOWN] or k[pg.K_s]:
                    p.mirar(-0.6)
                if carregando:
                    forca = min(100.0, forca + 1.1)
            elif p.estado == "mirando" and p.atual.ia:
                plano_ia = self.turno_ia(p, plano_ia)
                if plano_ia and plano_ia.get("forca_atual") is not None:
                    forca = plano_ia["forca_atual"]
            else:
                plano_ia = None

            vez_antes = p.vez
            p.passo(1 / FPS)
            quadro_placar = getattr(self, "_qp", 0) + 1; self._qp = quadro_placar
            if quadro_placar % 10 == 0:
                eu, ele = p.jogadores
                motor.publicar_placar(id(p), eu.hp, motor.HP_MAX - ele.hp, int(not ele.vivo), p.estado == "fim")
            if quadro_placar % 4 == 0:
                eu, ele = p.jogadores
                motor.publicar_estado("duelo", p.estado == "mirando" and p.vez == 0, eu, [ele], p.vento)
            if p.vez != vez_antes:
                forca, carregando, pedir_super = 0.0, False, False

            self.desenhar_cenario(p)
            self.desenhar_caixas(p.caixas)
            for j in p.jogadores:
                if j.vivo:
                    self.desenhar_tanque(j, j is p.atual and p.estado == "mirando")
            if p.estado == "mirando":
                self.desenhar_mira(p)
            self.desenhar_balas(p)
            self.desenhar_hud(p, forca, pedir_super)
            self.desenhar_transferidor(p.atual, forca)
            if p.estado == "fim":
                espera_fim += 1
                msg = f"{p.vencedor.nome} venceu!" if p.vencedor else "Empate!"
                self.texto(msg, (W / 2, H / 2 - 40), self.fg, (255, 230, 120), centro=True)
                self.texto("ENTER jogar de novo   ESC menu", (W / 2, H / 2 + 20), self.fb, centro=True)
                if pg.key.get_pressed()[pg.K_RETURN] and espera_fim > 30:
                    return self.partida(modo)
            pg.display.flip()
            self.relogio.tick(FPS)

    def turno_ia(self, p, plano):
        """A IA 'pensa' um pouco, usa itens, mira devagar e carrega a força, como uma pessoa."""
        if plano is None:
            ang, forca = self.cerebro.jogada(p, erro_humano=0.6)
            for t in self.cerebro.itens(p):
                p.usar_item(t)
            plano = {"ang": ang, "forca": forca, "espera": 50, "forca_atual": None,
                     "super": p.pode_super() and p.oponente.hp > 150}
            return plano
        if plano["espera"] > 0:
            plano["espera"] -= 1
            return plano
        j = p.atual
        if abs(j.angulo - plano["ang"]) > 0.6:
            p.mirar(0.6 if plano["ang"] > j.angulo else -0.6)
            return plano
        f = plano["forca_atual"] or 0.0
        if f < plano["forca"]:
            plano["forca_atual"] = min(plano["forca"], f + 1.1)
            return plano
        p.atirar(plano["forca"], plano["super"])
        return None


def main():
    t = Tela()
    while True:
        escolha = t.menu()
        if escolha is None:
            break
        if escolha == "4":
            t.treinar()
        elif escolha == "7":
            import editor
            editor.editar(t)
        elif escolha in "56":
            import masmorra
            masmorra.jogar(t, heroi_ia=escolha == "6")
        else:
            t.partida(escolha)
    pg.quit()


if __name__ == "__main__":
    main()
