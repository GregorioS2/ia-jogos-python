"""IA Professora: a IA antiga, agora como programa separado, com tela própria.

Ela NÃO vê imagens. Ela só recebe 3 números que o jogo Canhões ao Vento publica:
distância até o alvo, diferença de altura e vento. Com eles, a rede neural (3 → 32 → 2)
decide o ângulo e a força. Depois ela mesma aperta as teclas na janela escolhida.

Em qualquer outra janela (Bloco de Notas, Paint) ela fica "cega": não recebe números.
Modo Explorar: ela muda um pouco o tiro de propósito, vê o resultado e, se foi melhor, aprende.
"""
import json
import os
import queue
import sys
import tempfile
import threading
import time
import tkinter as tk
from tkinter import ttk

import numpy as np

PASTA = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.join(os.path.dirname(PASTA), "ia-observadora"))
import ia_observadora as ctl          # só as funções de janela, teclado e mouse do Windows

ARQ_CEREBRO = os.path.join(PASTA, "cerebro_professora.npz")
ESTADO = os.path.join(tempfile.gettempdir(), "canhoes_estado.json")
PLACAR = os.path.join(tempfile.gettempdir(), "canhoes_placar.json")
MAPA_W, MAPA_H = 1200, 650             # escala usada no treino
ENTRADAS, OCULTOS = 3, 32
NOMES_ENTRADA = ["Distância até o alvo", "Diferença de altura", "Vento (a favor +)"]
VK_ESQ, VK_DIR, VK_CIMA, VK_BAIXO, VK_ESP = 0x25, 0x27, 0x26, 0x28, 0x20


class Rede:
    def __init__(self):
        if os.path.exists(ARQ_CEREBRO):
            p = np.load(ARQ_CEREBRO)["p"]
        else:   # copia o cérebro treinado do jogo na primeira vez
            origem = os.path.join(os.path.dirname(PASTA), "canhoes-ao-vento", "cerebro.npz")
            p = np.load(origem)["p"]
            np.savez(ARQ_CEREBRO, p=p)
        self.p = p.astype(float)

    def pesos(self):
        i = 0
        w1 = self.p[i:i + 96].reshape(3, 32); i += 96
        b1 = self.p[i:i + 32]; i += 32
        w2 = self.p[i:i + 64].reshape(32, 2); i += 64
        b2 = self.p[i:i + 2]
        return w1, b1, w2, b2

    def decidir(self, x):
        w1, b1, w2, b2 = self.pesos()
        h = np.tanh(x @ w1 + b1)
        o = 1 / (1 + np.exp(-(h @ w2 + b2)))
        return h, o, o[0] * 90.0, 15 + o[1] * 85.0

    def aprender_com(self, x, ang, forca, lr=0.6, repeticoes=8):
        """Puxa a rede na direção do tiro que deu certo (descida do gradiente)."""
        for _ in range(repeticoes):
            self._passo(x, ang, forca, lr)
        np.savez(ARQ_CEREBRO, p=self.p)

    def _passo(self, x, ang, forca, lr):
        w1, b1, w2, b2 = self.pesos()
        h, o, _, _ = self.decidir(x)
        alvo = np.array([ang / 90.0, (forca - 15) / 85.0])
        g_o = (o - alvo) * o * (1 - o)
        g_w2 = np.outer(h, g_o); g_b2 = g_o
        g_h = (w2 @ g_o) * (1 - h ** 2)
        g_w1 = np.outer(x, g_h); g_b1 = g_h
        self.p -= lr * np.concatenate([g_w1.ravel(), g_b1, g_w2.ravel(), g_b2])


def ler_json(arq, idade=2.5):
    try:
        with open(arq, encoding="utf-8") as f:
            d = json.load(f)
        return d if time.time() - d.get("hora", 0) < idade else None
    except Exception:
        return None


def entradas_de(estado):
    eu = estado["eu"]
    alvos = estado["alvos"]
    if not alvos:
        return None
    alvo = min(alvos, key=lambda a: abs(a["x"] - eu["x"]))
    lado = 1 if alvo["x"] > eu["x"] else -1
    bruto = [abs(alvo["x"] - eu["x"]), alvo["y"] - eu["y"], estado["vento"] * lado]
    x = np.array([(alvo["x"] - eu["x"]) * lado / MAPA_W, (alvo["y"] - eu["y"]) / MAPA_H, estado["vento"] * lado / 10.0])
    return x, bruto, lado, alvo


class Professora(threading.Thread):
    def __init__(self, titulo, hwnd, saida):
        super().__init__(daemon=True)
        self.titulo, self.hwnd, self.saida = titulo, hwnd, saida
        self.rede = Rede()
        self.rodando, self.pausado, self.explorar = True, False, False
        self.tiros = 0
        self.historico_dano = []

    def dizer(self, texto):
        self.saida.put(("fala", texto))

    def run(self):
        while self.rodando:
            if ctl.user32.GetAsyncKeyState(0x7B) & 0x8000:
                self.pausado = True
                self.dizer("F12 apertado: parei.")
            est = ler_json(ESTADO)
            if est is None:
                self.saida.put(("cega", None))
                time.sleep(0.4); continue
            info = entradas_de(est)
            if info is None:
                time.sleep(0.3); continue
            x, bruto, lado, alvo = info
            h, o, ang, forca = self.rede.decidir(x)
            # "por que": quanto a decisão mudaria se o alvo estivesse 100 px mais longe
            x2 = x.copy(); x2[0] += 100 / MAPA_W
            _, _, ang2, forca2 = self.rede.decidir(x2)
            self.saida.put(("ver", dict(x=x, bruto=bruto, h=h, ang=ang, forca=forca, alvo=alvo, est=est,
                                        w=self.rede.pesos(), sens=(ang2 - ang, forca2 - forca))))
            if self.pausado:
                time.sleep(0.3); continue
            if not est["minha_vez"]:
                time.sleep(0.2); continue
            if not ctl.janela_na_frente(self.hwnd):
                self.dizer("É a minha vez, mas a janela do jogo não está na frente. Clique nela.")
                time.sleep(0.4); continue
            self.jogar(x, lado, ang, forca)

    def jogar(self, x, lado, ang, forca):
        usado_ang, usado_forca = ang, forca
        if self.explorar:
            usado_ang = float(np.clip(ang + np.random.normal(0, 4), 0, 90))
            usado_forca = float(np.clip(forca + np.random.normal(0, 5), 0, 100))
            self.dizer(f"Explorando: minha rede diz {ang:.0f}° e força {forca:.0f}, "
                       f"mas vou testar {usado_ang:.0f}° e {usado_forca:.0f} para ver o que acontece.")
        else:
            self.dizer(f"Minha rede decidiu: ângulo {ang:.0f}° e força {forca:.0f}. Apertando as teclas...")
        placar_antes = ler_json(PLACAR, 10)
        est = ler_json(ESTADO)
        if est["eu"]["lado"] != lado:                     # virar para o alvo
            ctl.apertar(VK_DIR if lado > 0 else VK_ESQ, 0.04)
            time.sleep(0.15)
        for _ in range(12):                               # mirar com as setas, conferindo o ângulo
            est = ler_json(ESTADO)
            if est is None or not est["minha_vez"]:
                return
            dif = usado_ang - est["eu"]["angulo"]
            if abs(dif) < 0.7:
                break
            ctl.apertar(VK_CIMA if dif > 0 else VK_BAIXO, min(abs(dif) / 0.6 / 60, 2.0))
            time.sleep(0.12)
        ctl.apertar(VK_ESP, usado_forca / 1.1 / 60)      # segurar espaço = carregar a força
        self.tiros += 1
        # esperar o resultado do tiro
        t0 = time.time()
        while time.time() - t0 < 12 and self.rodando:
            time.sleep(0.3)
            e = ler_json(ESTADO)
            if e is None or not e["minha_vez"]:
                break
        while time.time() - t0 < 25 and self.rodando:
            time.sleep(0.3)
            e = ler_json(ESTADO)
            if e is None or e["minha_vez"]:
                break
        placar = ler_json(PLACAR, 10)
        dano = 0
        if placar and placar_antes and placar.get("partida") == placar_antes.get("partida"):
            dano = placar["dano_causado"] - placar_antes["dano_causado"]
        media = np.mean(self.historico_dano[-10:]) if self.historico_dano else 0
        self.historico_dano.append(dano)
        aprendeu = False
        if self.explorar and dano > media and dano > 0:
            self.rede.aprender_com(x, usado_ang, usado_forca)
            aprendeu = True
        self.saida.put(("tiro", dict(n=self.tiros, dist=x[0] * MAPA_W, alt=x[1] * MAPA_H, vento=x[2] * 10,
                                      sug=(ang, forca), usado=(usado_ang, usado_forca), dano=dano, aprendeu=aprendeu)))
        if aprendeu:
            self.dizer(f"Esse teste causou {dano} de dano, mais que minha média ({media:.0f}). Guardei isso no cérebro!")
        elif self.explorar:
            self.dizer(f"Esse teste causou {dano} de dano. Não foi melhor que minha média, então não mudei nada.")
        else:
            self.dizer(f"Tiro feito: {dano} de dano.")


# ---------------- tela ----------------
COR_FUNDO, COR_PAINEL, COR_TEXTO = "#12131c", "#1c1e2b", "#e8e8f0"


class App:
    def __init__(self):
        self.root = tk.Tk()
        self.root.title("IA Professora — a IA que pensa com números")
        self.root.configure(bg=COR_FUNDO)
        self.root.geometry("1440x770")
        self.fila = queue.Queue()
        self.ag = None
        f = ("Segoe UI", 10)
        fb = ("Segoe UI", 12, "bold")

        esq = tk.Frame(self.root, bg=COR_FUNDO); esq.pack(side="left", fill="y", padx=12, pady=12)
        tk.Label(esq, text="IA Professora", font=("Segoe UI", 18, "bold"), fg="#ffcc60", bg=COR_FUNDO).pack(anchor="w")
        tk.Label(esq, text="Eu não vejo a tela. Penso só com 3 números\nque o jogo me conta, e aperto as teclas.",
                 justify="left", font=f, fg="#bbb", bg=COR_FUNDO).pack(anchor="w", pady=(0, 10))
        tk.Label(esq, text="1. Em qual janela eu entro?", font=fb, fg=COR_TEXTO, bg=COR_FUNDO).pack(anchor="w")
        self.lista = tk.Listbox(esq, width=40, height=12, bg=COR_PAINEL, fg=COR_TEXTO, font=f, selectbackground="#4a6cff",
                                highlightthickness=0, borderwidth=0)
        self.lista.pack(pady=4)
        tk.Button(esq, text="Atualizar lista", command=self.atualizar).pack(fill="x")
        tk.Button(esq, text="▶  Entrar na janela", bg="#3a8f4a", fg="white", font=fb, command=self.comecar).pack(fill="x", pady=(10, 2))
        tk.Button(esq, text="⏸  Pausar / continuar", command=self.pausar).pack(fill="x", pady=2)
        self.var_exp = tk.BooleanVar()
        tk.Checkbutton(esq, text="Modo Explorar (testar tiros diferentes e aprender)", variable=self.var_exp,
                       command=self.mudar_explorar, fg=COR_TEXTO, bg=COR_FUNDO, selectcolor=COR_PAINEL,
                       activebackground=COR_FUNDO, font=f, wraplength=300, justify="left").pack(anchor="w", pady=6)
        tk.Label(esq, text="F12 me para na hora.", fg="#ffb070", bg=COR_FUNDO, font=f).pack(anchor="w")
        tk.Label(esq, text="O que estou pensando:", font=fb, fg=COR_TEXTO, bg=COR_FUNDO).pack(anchor="w", pady=(14, 2))
        self.fala = tk.Label(esq, text="Escolha uma janela e clique em Entrar.", wraplength=310, justify="left",
                             font=("Segoe UI", 11), fg="#9fe0ff", bg=COR_PAINEL, padx=10, pady=10)
        self.fala.pack(fill="x")

        meio = tk.Frame(self.root, bg=COR_FUNDO); meio.pack(side="left", fill="both", expand=True, pady=12)
        tk.Label(meio, text="2. Como eu vejo o mundo (só isto entra em mim)", font=fb, fg=COR_TEXTO, bg=COR_FUNDO).pack(anchor="w")
        self.tab = ttk.Treeview(meio, columns=("valor", "entra"), height=3)
        estilo = ttk.Style(); estilo.theme_use("clam")
        estilo.configure("Treeview", background=COR_PAINEL, foreground=COR_TEXTO, fieldbackground=COR_PAINEL, rowheight=24)
        estilo.configure("Treeview.Heading", background="#2a2d40", foreground=COR_TEXTO)
        self.tab.heading("#0", text="Número"); self.tab.heading("valor", text="Valor no jogo"); self.tab.heading("entra", text="Valor que entra na rede")
        self.tab.column("#0", width=200); self.tab.column("valor", width=150); self.tab.column("entra", width=170)
        for n in NOMES_ENTRADA:
            self.tab.insert("", "end", iid=n, text=n, values=("-", "-"))
        self.tab.pack(anchor="w", pady=4)
        tk.Label(meio, text="3. Minhas ligações de neurônios: 3 entradas → 32 neurônios → 2 decisões",
                 font=fb, fg=COR_TEXTO, bg=COR_FUNDO).pack(anchor="w", pady=(8, 0))
        tk.Label(meio, text="Linha laranja = ligação que soma; azul = que subtrai; mais grossa = mais forte. "
                            "Bolinha acesa = neurônio ativo agora.", font=("Segoe UI", 9), fg="#aaa", bg=COR_FUNDO).pack(anchor="w")
        self.cv = tk.Canvas(meio, width=560, height=420, bg="#0c0d14", highlightthickness=0)
        self.cv.pack(anchor="w", pady=4)
        self.porque = tk.Label(meio, text="", font=("Segoe UI", 10), fg="#ffe9a0", bg=COR_FUNDO, wraplength=560, justify="left")
        self.porque.pack(anchor="w")

        dir_ = tk.Frame(self.root, bg=COR_FUNDO); dir_.pack(side="left", fill="both", padx=12, pady=12)
        tk.Label(dir_, text="4. Diário de tiros", font=fb, fg=COR_TEXTO, bg=COR_FUNDO).pack(anchor="w")
        cols = ("n", "dist", "vento", "sug", "usado", "dano", "apr")
        self.diario = ttk.Treeview(dir_, columns=cols, show="headings", height=26)
        for c, t, w in zip(cols, ("#", "Distância", "Vento", "Rede sugeriu", "Usei", "Dano", "Aprendi?"),
                           (30, 70, 50, 90, 90, 50, 65)):
            self.diario.heading(c, text=t); self.diario.column(c, width=w, anchor="center")
        self.diario.pack(fill="y")

        self.atualizar()
        self.root.after(120, self.tick)
        self.root.protocol("WM_DELETE_WINDOW", self.fechar)

    def atualizar(self):
        self.janelas = ctl.listar_janelas()
        self.lista.delete(0, "end")
        for t, _ in self.janelas:
            self.lista.insert("end", t)

    def comecar(self):
        sel = self.lista.curselection()
        if not sel:
            self.fala.config(text="Escolha uma janela na lista primeiro."); return
        if self.ag:
            self.ag.rodando = False
        titulo, hwnd = self.janelas[sel[0]]
        self.ag = Professora(titulo, hwnd, self.fila)
        self.ag.explorar = self.var_exp.get()
        self.ag.start()
        self.fala.config(text=f"Entrei em: {titulo}\nEsperando os números do jogo...")

    def pausar(self):
        if self.ag:
            self.ag.pausado = not self.ag.pausado
            self.fala.config(text="Pausada." if self.ag.pausado else "Continuando.")

    def mudar_explorar(self):
        if self.ag:
            self.ag.explorar = self.var_exp.get()

    def fechar(self):
        if self.ag:
            self.ag.rodando = False
        self.root.destroy()

    def tick(self):
        ultimo = None
        try:
            while True:
                tipo, d = self.fila.get_nowait()
                if tipo == "fala":
                    self.fala.config(text=d)
                elif tipo == "cega":
                    self.fala.config(text="Estou cega nesta janela: ela não me manda números. Eu só entendo o jogo "
                                          "Canhões ao Vento, que publica distância, altura e vento. Não sei ler imagens; "
                                          "quem aprende olhando a tela é a IA Observadora.")
                elif tipo == "ver":
                    ultimo = d
                elif tipo == "tiro":
                    self.diario.insert("", 0, values=(d["n"], f"{d['dist']:.0f} px", f"{d['vento']:+.0f}",
                                                      f"{d['sug'][0]:.0f}° / {d['sug'][1]:.0f}",
                                                      f"{d['usado'][0]:.0f}° / {d['usado'][1]:.0f}", d["dano"],
                                                      "sim" if d["aprendeu"] else "-"))
        except queue.Empty:
            pass
        if ultimo:
            self.desenhar(ultimo)
        self.root.after(120, self.tick)

    def desenhar(self, d):
        b, x = d["bruto"], d["x"]
        self.tab.item(NOMES_ENTRADA[0], values=(f"{b[0]:.0f} px", f"{x[0]:+.3f}"))
        self.tab.item(NOMES_ENTRADA[1], values=(f"{b[1]:+.0f} px ({'abaixo' if b[1] > 0 else 'acima'})", f"{x[1]:+.3f}"))
        self.tab.item(NOMES_ENTRADA[2], values=(f"{b[2]:+.0f}", f"{x[2]:+.3f}"))
        w1, b1, w2, b2 = d["w"]
        h = d["h"]
        c = self.cv; c.delete("all")
        ent = [(60, 90 + i * 120) for i in range(3)]
        ocu = [(230 + (i % 2) * 70, 14 + (i // 2) * 25) for i in range(32)]
        sai = [(500, 150), (500, 270)]
        m1, m2 = np.abs(w1).max() + 1e-9, np.abs(w2).max() + 1e-9
        for i, (ax, ay) in enumerate(ent):
            for j, (bx, by) in enumerate(ocu):
                w = w1[i, j]
                if abs(w) > 0.25 * m1:
                    c.create_line(ax, ay, bx, by, fill="#ff9a40" if w > 0 else "#4a8cff", width=max(1, abs(w) / m1 * 4))
        for j, (ax, ay) in enumerate(ocu):
            for k, (bx, by) in enumerate(sai):
                w = w2[j, k]
                if abs(w) > 0.25 * m2:
                    c.create_line(ax, ay, bx, by, fill="#ff9a40" if w > 0 else "#4a8cff", width=max(1, abs(w) / m2 * 4))
        for i, (ax, ay) in enumerate(ent):
            c.create_oval(ax - 22, ay - 22, ax + 22, ay + 22, fill="#2a2d40", outline="#9fe0ff", width=2)
            c.create_text(ax, ay, text=f"{x[i]:+.2f}", fill="white", font=("Segoe UI", 9, "bold"))
            c.create_text(ax, ay + 34, text=["distância", "altura", "vento"][i], fill="#ccc", font=("Segoe UI", 9))
        for j, (ax, ay) in enumerate(ocu):
            v = h[j]
            cor = f"#{int(abs(v) * 255):02x}{int(abs(v) * 120):02x}20" if v > 0 else f"#20{int(abs(v) * 120):02x}{int(abs(v) * 255):02x}"
            c.create_oval(ax - 9, ay - 9, ax + 9, ay + 9, fill=cor, outline="#555")
        for k, (ax, ay) in enumerate(sai):
            c.create_oval(ax - 30, ay - 30, ax + 30, ay + 30, fill="#2a2d40", outline="#ffcc60", width=2)
            txt = f"{d['ang']:.0f}°" if k == 0 else f"{d['forca']:.0f}"
            c.create_text(ax, ay, text=txt, fill="white", font=("Segoe UI", 13, "bold"))
            c.create_text(ax, ay + 44, text="ÂNGULO" if k == 0 else "FORÇA", fill="#ffcc60", font=("Segoe UI", 10, "bold"))
        da, df = d["sens"]
        self.porque.config(text=f"Por que essa decisão? Se o alvo estivesse 100 px mais longe, eu mudaria o ângulo em "
                                f"{da:+.1f}° e a força em {df:+.1f}. Ou seja: aprendi que alvo mais longe pede "
                                f"{'mais' if df > 0 else 'menos'} força.  Alvo agora: {d['alvo']['tipo']} "
                                f"com {d['alvo']['hp']} de vida.")


if __name__ == "__main__":
    App().root.mainloop()
