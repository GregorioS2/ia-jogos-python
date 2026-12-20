"""Editor de mapas da masmorra.
Desenhe terra (quebra), pedra (inquebrável), apague buracos e marque onde cada um nasce.
Os mapas salvos entram na rotação de salas da masmorra e servem de treino para as IAs."""
import os
import pygame as pg
import mapa as mp
from mapa import H

TELA_W = 1200
FERRAMENTAS = [
    ("1", "Terra (quebra)", (150, 105, 65)),
    ("2", "Pedra (inquebrável)", (130, 133, 145)),
    ("3", "Apagar / cavar buraco", (200, 80, 80)),
    ("4", "Nascimento do herói", (70, 150, 255)),
    ("5", "Monstro de chão (frente)", (255, 70, 70)),
    ("6", "Monstro de chão (atrás)", (255, 150, 60)),
    ("7", "Monstro voador", (255, 220, 60)),
]


def editar(t):
    tela, relogio = t.tela, t.relogio
    f = pg.font.SysFont("segoeui", 15, bold=True)
    fp = pg.font.SysFont("segoeui", 13)
    modelos = [fab for fab in mp.SALAS]
    salvos = mp.mapas_do_editor()
    m = mp.Mapa("Meu mapa")
    m.retangulo(0, 470, m.largura, H)
    m.chao_dir = [m.largura - 150]
    nome = "meu_mapa"
    ferr, pincel, cam = 0, 30, 0.0
    aviso, aviso_t = "Desenhe com o botão esquerdo. Botão direito apaga.", 400
    idx_modelo = -1
    digitando = False

    def avisar(s):
        nonlocal aviso, aviso_t
        aviso, aviso_t = s, 300

    while True:
        mx, my = pg.mouse.get_pos()
        wx, wy = mx + cam, my
        for e in pg.event.get():
            if e.type == pg.QUIT:
                return
            if e.type == pg.KEYDOWN and digitando:
                if e.key == pg.K_RETURN:
                    digitando = False
                elif e.key == pg.K_BACKSPACE:
                    nome = nome[:-1]
                elif e.unicode and (e.unicode.isalnum() or e.unicode in "_- ") and len(nome) < 30:
                    nome += e.unicode
                continue
            if e.type == pg.KEYDOWN:
                k = e.unicode
                if e.key == pg.K_ESCAPE:
                    return
                if k and k in "1234567":
                    ferr = int(k) - 1
                elif k in ("+", "="):
                    pincel = min(150, pincel + 5)
                elif k == "-":
                    pincel = max(5, pincel - 5)
                elif k in ("n", "N"):
                    digitando = True
                elif k in ("s", "S"):
                    m.nome = nome
                    m.salvar(os.path.join(mp.PASTA_MAPAS, nome.strip().replace(" ", "_") or "mapa"))
                    salvos = mp.mapas_do_editor()
                    avisar(f"Salvo! Agora '{nome}' faz parte das salas da masmorra.")
                elif k in ("m", "M"):
                    idx_modelo = (idx_modelo + 1) % len(modelos)
                    m = modelos[idx_modelo]()
                    avisar(f"Modelo carregado: {m.nome} (altere e salve com outro nome)")
                elif k in ("l", "L") and salvos:
                    base = salvos[0]; salvos = salvos[1:] + salvos[:1]
                    m = mp.Mapa.carregar(base); nome = os.path.basename(base)
                    avisar(f"Abri '{nome}'")
                elif k in ("c", "C"):
                    m.chao_dir, m.chao_esq, m.ar = [], [], []
                    avisar("Pontos de monstros apagados")
                elif k in ("t", "T", "y", "Y"):
                    if not m.chao_dir and not m.ar:
                        avisar("Marque pelo menos um ponto de monstro (5 ou 7) antes de testar")
                        continue
                    import masmorra
                    copia = m.copia()
                    masmorra.jogar(t, heroi_ia=k in ("y", "Y"), mapas=[copia.copia])
                    pg.display.set_caption("Canhões ao Vento — editor de mapas")
            if e.type == pg.MOUSEWHEEL:
                if pg.key.get_mods() & pg.KMOD_SHIFT:
                    pincel = max(5, min(150, pincel + e.y * 5))
                else:
                    cam -= e.y * 120
            if e.type == pg.MOUSEBUTTONDOWN and e.button == 1 and ferr >= 3 and my < H - 60:
                x = int(wx)
                if ferr == 3:
                    m.heroi = x
                elif ferr == 4:
                    m.chao_dir.append(x)
                elif ferr == 5:
                    m.chao_esq.append(x)
                elif ferr == 6:
                    m.ar.append((x, int(wy)))
            if e.type == pg.MOUSEBUTTONDOWN and e.button == 3 and ferr >= 4:
                # botão direito com ferramenta de ponto: remove o ponto mais próximo
                todos = [("d", x, m.topo(x)) for x in m.chao_dir] + [("e", x, m.topo(x)) for x in m.chao_esq] + \
                        [("a", x, y) for x, y in m.ar]
                if todos:
                    t_, x, y = min(todos, key=lambda p: (p[1] - wx) ** 2 + (p[2] - wy) ** 2)
                    if t_ == "d": m.chao_dir.remove(x)
                    elif t_ == "e": m.chao_esq.remove(x)
                    else: m.ar.remove((x, y))
        teclas = pg.key.get_pressed()
        if teclas[pg.K_LEFT] or teclas[pg.K_a]:
            cam -= 15
        if teclas[pg.K_RIGHT] or teclas[pg.K_d]:
            cam += 15
        cam = max(0.0, min(m.largura - TELA_W, cam))
        botoes = pg.mouse.get_pressed()
        if my < H - 60 and (botoes[0] or botoes[2]) and (ferr <= 2 or botoes[2] and ferr == 3):
            apagar = botoes[2] or ferr == 2
            m.circulo(wx, wy, pincel, pedra=(ferr == 1 and not apagar), apagar=apagar)
            m._sup = None; m._mini = None

        # ---- desenho ----
        tela.blit(t.ceu, (0, 0))
        tela.blit(m.superficie(), (0, 0), area=pg.Rect(int(cam), 0, TELA_W, H))
        for x in range(0, m.largura, 200):                       # régua
            sx = x - cam
            if 0 <= sx < TELA_W:
                pg.draw.line(tela, (255, 255, 255), (sx, 0), (sx, 8))
                tela.blit(fp.render(str(x), True, (255, 255, 255)), (sx + 2, 8))

        def marca(x, y, cor, txt):
            sx = int(x - cam)
            if -30 < sx < TELA_W + 30:
                pg.draw.circle(tela, cor, (sx, int(y)), 13)
                pg.draw.circle(tela, (0, 0, 0), (sx, int(y)), 13, 2)
                tela.blit(fp.render(txt, True, (0, 0, 0)), (sx - 4, int(y) - 9))
        marca(m.heroi, m.topo(m.heroi) - 16, FERRAMENTAS[3][2], "H")
        for x in m.chao_dir:
            marca(x, m.topo(x) - 16, FERRAMENTAS[4][2], "M")
        for x in m.chao_esq:
            marca(x, m.topo(x) - 16, FERRAMENTAS[5][2], "A")
        for x, y in m.ar:
            marca(x, y, FERRAMENTAS[6][2], "V")
        if my < H - 60:
            if ferr <= 2:
                pg.draw.circle(tela, FERRAMENTAS[ferr][2], (mx, my), pincel, 2)
            else:
                pg.draw.circle(tela, FERRAMENTAS[ferr][2], (mx, my), 8, 2)
        # minimapa
        mm_w, mm_h = 330, 70
        mm = pg.Surface((mm_w, mm_h), pg.SRCALPHA); mm.fill((0, 0, 0, 140))
        mm.blit(m.miniatura(mm_w, mm_h), (0, 0))
        esc = mm_w / m.largura
        pg.draw.rect(mm, (255, 255, 255), (int(cam * esc), 0, int(TELA_W * esc), mm_h), 1)
        tela.blit(mm, (TELA_W - mm_w - 10, 10))
        # painel
        pg.draw.rect(tela, (20, 22, 32), (0, H - 60, TELA_W, 60))
        x = 10
        for i, (k, s, cor) in enumerate(FERRAMENTAS):
            r = pg.Rect(x, H - 54, 160, 24)
            pg.draw.rect(tela, cor if i == ferr else (50, 52, 65), r, border_radius=5)
            tela.blit(fp.render(f"{k} {s}", True, (0, 0, 0) if i == ferr else (230, 230, 230)), (x + 6, H - 51))
            x += 166
        nome_txt = f"Nome: {nome}{'_' if digitando else ''}"
        ajuda = (f"{nome_txt}   |  N renomear  S salvar  L abrir salvo  M modelos  C limpar monstros  "
                 f"T testar jogando  Y testar com a IA  |  pincel {pincel} (+/- ou Shift+roda)  ←/→ ou roda: rolar")
        tela.blit(fp.render(ajuda, True, (220, 220, 220)), (10, H - 24))
        if aviso_t > 0:
            aviso_t -= 1
            s = f.render(aviso, True, (255, 240, 150))
            tela.blit(s, (TELA_W / 2 - s.get_width() / 2, 40))
        tela.blit(f.render("EDITOR DE MAPAS", True, (255, 255, 255)), (12, 12))
        pg.display.flip()
        relogio.tick(60)
