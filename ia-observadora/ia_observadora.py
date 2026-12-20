"""IA Observadora: um programa separado que aprende a mexer em QUALQUER janela.

Ela não conhece o jogo nem nenhum programa: só recebe a imagem da janela escolhida
(como uma câmera) e só consegue apertar teclas e clicar dentro dela.
Aprende por tentativa e erro (Ator-Crítico): ações que dão recompensa ficam mais prováveis.

Recompensa:
  - Janela do jogo Canhões ao Vento: o jogo publica o placar num arquivo (dano causado,
    vida perdida, inimigos abatidos). Só números, igual a um placar na tela.
  - Qualquer outra janela (Bloco de Notas, Paint...): curiosidade, ou seja, ganha ponto
    quando a ação muda a imagem da janela (escrever, desenhar).

Segurança: só age quando a janela escolhida está NA FRENTE; nunca usa Ctrl/Alt/Win;
não clica na faixa de cima da janela (menus); F12 para tudo na hora.
"""
import ctypes
import ctypes.wintypes as wt
import json
import os
import queue
import tempfile
import threading
import time
import tkinter as tk
from tkinter import ttk

import numpy as np
from PIL import Image, ImageGrab, ImageTk

PASTA = os.path.dirname(os.path.abspath(__file__))
PASTA_CEREBROS = os.path.join(PASTA, "cerebros")
os.makedirs(PASTA_CEREBROS, exist_ok=True)
PLACAR = os.path.join(tempfile.gettempdir(), "canhoes_placar.json")

try:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
except Exception:
    ctypes.windll.user32.SetProcessDPIAware()
user32 = ctypes.windll.user32

# ---------------- janelas do Windows ----------------
def listar_janelas():
    janelas = []
    proprio = os.getpid()

    @ctypes.WINFUNCTYPE(ctypes.c_bool, wt.HWND, wt.LPARAM)
    def cb(hwnd, _):
        if not user32.IsWindowVisible(hwnd) or user32.IsIconic(hwnd):
            return True
        n = user32.GetWindowTextLengthW(hwnd)
        if n == 0:
            return True
        buf = ctypes.create_unicode_buffer(n + 1)
        user32.GetWindowTextW(hwnd, buf, n + 1)
        pid = wt.DWORD()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        r = retangulo(hwnd)
        if pid.value != proprio and r and (r[2] - r[0]) > 200 and (r[3] - r[1]) > 150:
            janelas.append((buf.value, hwnd))
        return True

    user32.EnumWindows(cb, 0)
    return janelas


def retangulo(hwnd):
    """Área útil da janela (sem a barra de título), em coordenadas da tela."""
    r = wt.RECT()
    if not user32.GetClientRect(hwnd, ctypes.byref(r)):
        return None
    p = wt.POINT(0, 0)
    user32.ClientToScreen(hwnd, ctypes.byref(p))
    return (p.x, p.y, p.x + r.right, p.y + r.bottom)


def janela_na_frente(hwnd):
    return user32.GetForegroundWindow() == hwnd


# ---------------- teclado e mouse (SendInput) ----------------
class KEYBDINPUT(ctypes.Structure):
    _fields_ = [("wVk", wt.WORD), ("wScan", wt.WORD), ("dwFlags", wt.DWORD), ("time", wt.DWORD),
                ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [("dx", wt.LONG), ("dy", wt.LONG), ("mouseData", wt.DWORD), ("dwFlags", wt.DWORD),
                ("time", wt.DWORD), ("dwExtraInfo", ctypes.POINTER(ctypes.c_ulong))]


class _U(ctypes.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(ctypes.Structure):
    _fields_ = [("type", wt.DWORD), ("u", _U)]


def _enviar(inp):
    user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))


def tecla(vk, soltar=False):
    i = INPUT(type=1)
    i.u.ki = KEYBDINPUT(vk, 0, 2 if soltar else 0, 0, None)
    _enviar(i)


def apertar(vk, segurar=0.05):
    tecla(vk)
    time.sleep(segurar)
    tecla(vk, True)


def mouse(x, y, botao=None):
    user32.SetCursorPos(int(x), int(y))
    if botao:
        i = INPUT(type=0)
        i.u.mi = MOUSEINPUT(0, 0, 0, 0x0002 if botao == "desce" else 0x0004, 0, None)
        _enviar(i)


VK = {"A": 0x41, "D": 0x44, "W": 0x57, "S": 0x53, "E": 0x45, "O": 0x4F, "L": 0x4C, "espaço": 0x20,
      "↑": 0x26, "↓": 0x28, "←": 0x25, "→": 0x27, "1": 0x31, "2": 0x32, "3": 0x33, "5": 0x35}

# As ações que a IA tem. Ela não sabe o que cada uma faz: descobre testando.
ACOES = ([(f"tecla {k}", "tecla", k) for k in ["A", "D", "W", "S", "E", "O", "L", "↑", "↓", "←", "→", "1", "3", "5"]]
         + [(f"espaço {int(t * 1000)} ms", "segurar", t) for t in (0.25, 0.45, 0.65, 0.85, 1.05, 1.3)]
         + [(f"clique {c}", "clique", c) for c in range(9)]
         + [(f"arrastar {d}", "arrastar", d) for d in range(4)])

# ---------------- cérebro (rede neural Ator-Crítico) ----------------
VIS_W, VIS_H = 120, 65
ENTRADA = VIS_W * VIS_H * 2
OCULTOS = 96


class Cerebro:
    def __init__(self, nome):
        self.arquivo = os.path.join(PASTA_CEREBROS, "".join(c for c in nome if c.isalnum() or c in " -_")[:60] + ".npz")
        rnd = np.random.default_rng()
        self.w1 = rnd.normal(0, 1 / np.sqrt(ENTRADA), (ENTRADA, OCULTOS))
        self.b1 = np.zeros(OCULTOS)
        self.wp = rnd.normal(0, 0.05, (OCULTOS, len(ACOES)))
        self.bp = np.zeros(len(ACOES))
        self.wv = np.zeros(OCULTOS)
        self.bv = 0.0
        self.passos = 0
        if os.path.exists(self.arquivo):
            d = np.load(self.arquivo)
            if d["wp"].shape == self.wp.shape:
                self.w1, self.b1, self.wp, self.bp, self.wv = d["w1"], d["b1"], d["wp"], d["bp"], d["wv"]
                self.bv, self.passos = float(d["bv"]), int(d["passos"])

    def salvar(self):
        np.savez(self.arquivo, w1=self.w1, b1=self.b1, wp=self.wp, bp=self.bp, wv=self.wv, bv=self.bv, passos=self.passos)

    def pensar(self, x):
        h = np.tanh(x @ self.w1 + self.b1)
        z = h @ self.wp + self.bp
        p = np.exp(z - z.max()); p /= p.sum()
        v = float(h @ self.wv + self.bv)
        return h, p, v

    def aprender(self, x, h, p, a, vantagem, lr=0.004, lr_v=0.01, entropia=0.01):
        """Gradiente do Ator-Crítico: reforça a ação 'a' se deu mais recompensa que o esperado."""
        g_z = -p.copy(); g_z[a] += 1.0
        g_z *= vantagem
        g_z += entropia * (-p * (np.log(p + 1e-9) + 1) + p * np.sum(p * (np.log(p + 1e-9) + 1)))
        g_h = g_z @ self.wp.T + lr_v / lr * vantagem * self.wv
        g_pre = g_h * (1 - h ** 2)
        self.wp += lr * np.outer(h, g_z); self.bp += lr * g_z
        self.wv += lr_v * vantagem * h; self.bv += lr_v * vantagem
        self.w1 += lr * 0.3 * np.outer(x, g_pre); self.b1 += lr * 0.3 * g_pre
        self.passos += 1


# ---------------- o agente ----------------
class Agente(threading.Thread):
    def __init__(self, titulo, hwnd, saida):
        super().__init__(daemon=True)
        self.titulo, self.hwnd, self.saida = titulo, hwnd, saida
        self.cerebro = Cerebro(titulo)
        self.rodando = True
        self.pausado = False
        self.usa_placar = "Canhões ao Vento" in titulo or "Canhoes ao Vento" in titulo
        self.placar_antes = None
        self.recompensas = []

    def ver(self):
        r = retangulo(self.hwnd)
        img = ImageGrab.grab(bbox=r, all_screens=True)
        peq = np.asarray(img.convert("L").resize((VIS_W, VIS_H), Image.BILINEAR), dtype=np.float32) / 255.0
        return img, peq, r

    def ler_placar(self):
        try:
            with open(PLACAR, encoding="utf-8") as f:
                d = json.load(f)
            if time.time() - d.get("hora", 0) > 3:
                return None
            return d
        except Exception:
            return None

    def recompensa(self, antes, depois):
        if self.usa_placar:
            p = self.ler_placar()
            if p is not None:
                r = 0.0
                if self.placar_antes is not None and p.get("partida") == self.placar_antes.get("partida"):
                    r += (p["dano_causado"] - self.placar_antes["dano_causado"]) / 100.0
                    r -= (self.placar_antes["minha_vida"] - p["minha_vida"]) / 150.0
                    r += 2.0 * (p["abatidos"] - self.placar_antes["abatidos"])
                self.placar_antes = p
                return r, "placar do jogo"
        mudanca = float(np.abs(depois - antes).mean())
        return min(mudanca * 40, 1.0) - 0.02, "curiosidade (mudou a tela?)"

    def agir(self, a, r):
        nome, tipo, arg = ACOES[a]
        x0, y0, x1, y1 = r
        w, h = x1 - x0, y1 - y0
        topo = y0 + int(h * 0.18)                     # não clica nos menus de cima
        if tipo == "tecla":
            apertar(VK[arg])
        elif tipo == "segurar":
            apertar(VK["espaço"], arg)
        elif tipo == "clique":
            cx = x0 + w * (0.2 + 0.3 * (arg % 3)); cy = topo + (y1 - topo) * (0.2 + 0.3 * (arg // 3))
            mouse(cx, cy); mouse(cx, cy, "desce"); time.sleep(0.03); mouse(cx, cy, "sobe")
        elif tipo == "arrastar":
            rnd = np.random.default_rng()
            ax, ay = x0 + w * rnd.uniform(0.2, 0.8), topo + (y1 - topo) * rnd.uniform(0.2, 0.8)
            bx, by = x0 + w * rnd.uniform(0.2, 0.8), topo + (y1 - topo) * rnd.uniform(0.2, 0.8)
            mouse(ax, ay); mouse(ax, ay, "desce")
            for t in np.linspace(0, 1, 12):
                mouse(ax + (bx - ax) * t, ay + (by - ay) * t); time.sleep(0.01)
            mouse(bx, by, "sobe")

    def run(self):
        antes_img, antes, r = self.ver()
        dif = np.zeros(VIS_W * VIS_H)
        ultimo_salvo = time.time()
        while self.rodando:
            if user32.GetAsyncKeyState(0x7B) & 0x8000:      # F12: pânico
                self.pausado = True
                self.saida.put(("aviso", "F12: IA pausada"))
            if self.pausado or not user32.IsWindow(self.hwnd):
                time.sleep(0.2); continue
            if not janela_na_frente(self.hwnd):
                self.saida.put(("aviso", "Esperando: clique na janela escolhida para ela ficar na frente"))
                time.sleep(0.3)
                antes_img, antes, r = self.ver()
                continue
            x = np.concatenate([antes.ravel() - 0.5, dif])
            h, p, v = self.cerebro.pensar(x)
            a = int(np.random.choice(len(ACOES), p=p))
            self.agir(a, r)
            time.sleep(0.25)
            depois_img, depois, r = self.ver()
            rec, fonte = self.recompensa(antes, depois)
            dif2 = (depois - antes).ravel()
            x2 = np.concatenate([depois.ravel() - 0.5, dif2])
            _, _, v2 = self.cerebro.pensar(x2)
            vantagem = rec + 0.9 * v2 - v
            self.cerebro.aprender(x, h, p, a, float(np.clip(vantagem, -3, 3)))
            self.recompensas.append(rec)
            self.saida.put(("passo", dict(img=depois_img, peq=depois, h=h, p=p, a=a, rec=rec, fonte=fonte,
                                          dif=dif2, wp=self.cerebro.wp,
                                          v=v, passos=self.cerebro.passos, recs=self.recompensas[-300:])))
            antes, antes_img, dif = depois, depois_img, dif2
            if time.time() - ultimo_salvo > 20:
                self.cerebro.salvar(); ultimo_salvo = time.time()
        self.cerebro.salvar()


# ---------------- tela da IA ----------------
FUNDO, PAINEL, TEXTO = "#12131c", "#1c1e2b", "#e8e8f0"


class App:
    def __init__(self):
        import subprocess, sys as _sys
        self._sub, self._sys = subprocess, _sys
        self.root = tk.Tk()
        self.root.title("IA Observadora — a IA que aprende olhando a tela")
        self.root.configure(bg=FUNDO)
        self.root.geometry("1490x800")
        self.fila = queue.Queue()
        self.agente = None
        self.aula = None
        f, fb = ("Segoe UI", 10), ("Segoe UI", 12, "bold")
        est = {"bg": FUNDO, "fg": TEXTO}

        esq = tk.Frame(self.root, bg=FUNDO); esq.pack(side="left", fill="y", padx=12, pady=12)
        tk.Label(esq, text="IA Observadora", font=("Segoe UI", 18, "bold"), fg="#80e0a0", bg=FUNDO).pack(anchor="w")
        tk.Label(esq, text="Eu só vejo a imagem da janela. Não sei o que\né jogo, letra ou desenho: descubro testando.",
                 justify="left", font=f, fg="#bbb", bg=FUNDO).pack(anchor="w", pady=(0, 8))
        tk.Label(esq, text="1. Em qual janela eu entro?", font=fb, **est).pack(anchor="w")
        self.lista = tk.Listbox(esq, width=40, height=11, bg=PAINEL, fg=TEXTO, font=f, selectbackground="#4a6cff",
                                highlightthickness=0, borderwidth=0)
        self.lista.pack(pady=4)
        tk.Button(esq, text="Atualizar lista", command=self.atualizar).pack(fill="x")
        tk.Label(esq, text="2. Comece e clique na janela escolhida", font=fb, **est).pack(anchor="w", pady=(10, 2))
        tk.Button(esq, text="▶  Começar a aprender", bg="#3a8f4a", fg="white", font=fb, command=self.comecar).pack(fill="x", pady=2)
        tk.Button(esq, text="⏸  Pausar / continuar", command=self.pausar).pack(fill="x", pady=2)
        tk.Button(esq, text="⏹  Parar e salvar o cérebro", command=self.parar).pack(fill="x", pady=2)
        tk.Button(esq, text="🎓  Ter aula com a Professora (jogo)", bg="#7a5cc0", fg="white", font=fb,
                  command=self.aula_professora).pack(fill="x", pady=(10, 2))
        tk.Label(esq, text="A Professora joga escondida e eu copio o que ela faz,\nolhando só a imagem. Leva uns 3 minutos.",
                 justify="left", font=("Segoe UI", 9), fg="#bbb", bg=FUNDO).pack(anchor="w")
        tk.Label(esq, text="F12 me para na hora.", fg="#ffb070", bg=FUNDO, font=f).pack(anchor="w", pady=6)
        tk.Label(esq, text="O que estou pensando:", font=fb, **est).pack(anchor="w", pady=(6, 2))
        self.fala = tk.Label(esq, text="Escolha uma janela e clique em Começar.", wraplength=320, justify="left",
                             font=("Segoe UI", 11), fg="#9fe0ff", bg=PAINEL, padx=10, pady=10)
        self.fala.pack(fill="x")
        self.info = tk.Label(esq, text="", wraplength=320, justify="left", font=("Consolas", 9), **est)
        self.info.pack(anchor="w", pady=6)

        meio = tk.Frame(self.root, bg=FUNDO); meio.pack(side="left", fill="both", expand=True, pady=12)
        tk.Label(meio, text="3. Como eu vejo o mundo", font=fb, **est).pack(anchor="w")
        linha = tk.Frame(meio, bg=FUNDO); linha.pack(anchor="w", pady=4)
        caixas = [("A janela de verdade", 300, 162), ("O que entra em mim\n(120×65, cinza)", 240, 130),
                  ("O que mudou desde\na última ação", 240, 130)]
        self.vistas = []
        for k, (txt, w, h) in enumerate(caixas):
            col = tk.Frame(linha, bg=FUNDO); col.pack(side="left", padx=(0, 6))
            vazio = ImageTk.PhotoImage(Image.new("RGB", (w, h), (0, 0, 0)))
            lb = tk.Label(col, bg="#000", image=vazio); lb.image = vazio; lb.pack()
            tk.Label(col, text=txt, font=("Segoe UI", 9), fg="#bbb", bg=FUNDO, justify="center").pack()
            self.vistas.append(lb)
            if k < 2:
                tk.Label(linha, text="→", font=("Segoe UI", 20, "bold"), fg="#80e0a0", bg=FUNDO).pack(side="left")
        tk.Label(meio, text="4. Minhas ligações: 15.600 pixels → 96 neurônios → 33 ações", font=fb, **est).pack(anchor="w", pady=(8, 0))
        tk.Label(meio, text="Cada pixel liga em todos os neurônios. Aqui aparecem os 12 neurônios mais acesos agora e a ação "
                            "para a qual cada um mais 'vota'. Laranja = empurra a favor, azul = contra.",
                 font=("Segoe UI", 9), fg="#aaa", bg=FUNDO, wraplength=820, justify="left").pack(anchor="w")
        self.cv = tk.Canvas(meio, width=820, height=300, bg="#0c0d14", highlightthickness=0); self.cv.pack(anchor="w", pady=4)
        tk.Label(meio, text="5. Recompensa ao longo do tempo (subindo = aprendendo)", font=fb, **est).pack(anchor="w")
        self.cv_rec = tk.Canvas(meio, width=820, height=90, bg="#0c0d14", highlightthickness=0); self.cv_rec.pack(anchor="w")

        dir_ = tk.Frame(self.root, bg=FUNDO); dir_.pack(side="left", fill="y", padx=10, pady=12)
        tk.Label(dir_, text="6. Chance de cada ação", font=fb, **est).pack(anchor="w")
        self.cv_acoes = tk.Canvas(dir_, width=250, height=600, bg="#0c0d14", highlightthickness=0); self.cv_acoes.pack()

        self.atualizar()
        self.root.after(100, self.tick)
        self.root.protocol("WM_DELETE_WINDOW", self.fechar)

    # ---------- ações ----------
    def atualizar(self):
        self.janelas = listar_janelas()
        self.lista.delete(0, "end")
        for t, _ in self.janelas:
            self.lista.insert("end", t)

    def comecar(self):
        sel = self.lista.curselection()
        if not sel:
            self.fala.config(text="Escolha uma janela na lista primeiro."); return
        self.parar()
        titulo, hwnd = self.janelas[sel[0]]
        self.agente = Agente(titulo, hwnd, self.fila)
        self.agente.start()
        ja = self.agente.cerebro.passos
        teve_aula = os.path.exists(self.agente.cerebro.arquivo)
        self.fala.config(text=f"Entrei em: {titulo}\n" + (
            "Já tenho um cérebro para esta janela (de aulas ou de treinos anteriores). Vou continuar dele."
            if teve_aula else "Cérebro novo: começo do zero, apertando coisas ao acaso para descobrir o que acontece."))

    def pausar(self):
        if self.agente:
            self.agente.pausado = not self.agente.pausado

    def parar(self):
        if self.agente:
            self.agente.rodando = False
            self.agente.join(timeout=3)
            self.agente = None

    def aula_professora(self):
        if self.aula and self.aula.poll() is None:
            return
        self.parar()
        self.fala.config(text="Tendo aula: a Professora está jogando escondida e eu estou copiando, olhando só a imagem...")
        self.aula = self._sub.Popen([self._sys.executable, "-u", os.path.join(PASTA, "imitacao.py")],
                                    stdout=self._sub.PIPE, stderr=self._sub.STDOUT, text=True, encoding="utf-8",
                                    creationflags=0x08000000)

        def ler():
            for linha in self.aula.stdout:
                if "pygame" not in linha:
                    self.fila.put(("aviso", linha.strip()))
            self.fila.put(("aviso", "Aula terminada! Escolha a janela do jogo e clique em Começar: eu já começo sabendo o básico."))
        threading.Thread(target=ler, daemon=True).start()

    def fechar(self):
        self.parar(); self.root.destroy()

    def tick(self):
        ultimo = None
        try:
            while True:
                tipo, d = self.fila.get_nowait()
                if tipo == "aviso":
                    self.fala.config(text=d)
                else:
                    ultimo = d
        except queue.Empty:
            pass
        if ultimo:
            self.desenhar(ultimo)
        self.root.after(100, self.tick)

    # ---------- desenho ----------
    def desenhar(self, d):
        img = d["img"].copy(); img.thumbnail((300, 162))
        self._v0 = ImageTk.PhotoImage(img); self.vistas[0].config(image=self._v0, width=300, height=162)
        peq = Image.fromarray((d["peq"] * 255).astype(np.uint8)).resize((240, 130), Image.NEAREST)
        self._v1 = ImageTk.PhotoImage(peq); self.vistas[1].config(image=self._v1, width=240, height=130)
        dif = np.clip(np.abs(d["dif"]).reshape(VIS_H, VIS_W) * 4, 0, 1)
        dimg = Image.fromarray((dif * 255).astype(np.uint8)).resize((240, 130), Image.NEAREST)
        self._v2 = ImageTk.PhotoImage(dimg); self.vistas[2].config(image=self._v2, width=240, height=130)

        c = self.cv; c.delete("all")
        h, wp = d["h"], d["wp"]
        c.create_rectangle(10, 110, 130, 190, fill="#2a2d40", outline="#80e0a0", width=2)
        c.create_text(70, 140, text="15.600\npixels", fill="white", font=("Segoe UI", 11, "bold"), justify="center")
        c.create_text(70, 205, text="(imagem + o que mudou)", fill="#aaa", font=("Segoe UI", 8))
        top = np.argsort(-np.abs(h))[:12]
        pos_n = {}
        for k in range(96):
            x, y = 230 + (k % 8) * 22, 20 + (k // 8) * 22
            v = h[k]
            cor = f"#{int(abs(v) * 255):02x}{int(abs(v) * 120):02x}20" if v > 0 else f"#20{int(abs(v) * 120):02x}{int(abs(v) * 255):02x}"
            c.create_oval(x - 8, y - 8, x + 8, y + 8, fill=cor, outline="#ffffff" if k in top else "#444")
            pos_n[k] = (x, y)
        for k in top:
            c.create_line(130, 150, pos_n[k][0] - 8, pos_n[k][1], fill="#3a4a3a")
        acoes_mostradas = {}
        for k in top:
            contrib = h[k] * wp[k]
            a = int(np.argmax(np.abs(contrib)))
            acoes_mostradas.setdefault(a, []).append((k, contrib[a]))
        lista = sorted(acoes_mostradas, key=lambda a: -d["p"][a])[:8]
        for i, a in enumerate(lista):
            y = 25 + i * 34
            c.create_rectangle(560, y - 12, 800, y + 12, fill="#ffcc40" if a == d["a"] else "#2a2d40", outline="#555")
            c.create_text(570, y, text=f"{ACOES[a][0]}  ({d['p'][a] * 100:.0f}%)", anchor="w",
                          fill="#111" if a == d["a"] else "white", font=("Segoe UI", 9, "bold"))
            for k, val in acoes_mostradas[a]:
                c.create_line(pos_n[k][0] + 8, pos_n[k][1], 560, y, fill="#ff9a40" if val > 0 else "#4a8cff",
                              width=max(1, min(5, abs(val) * 8)))

        c = self.cv_acoes; c.delete("all")
        for i, (nome, _, _) in enumerate(ACOES):
            y = i * 18 + 4
            w = d["p"][i] * 400
            c.create_rectangle(110, y, 110 + min(w, 110), y + 13, fill="#ffcc40" if i == d["a"] else "#4a6cff", width=0)
            c.create_text(4, y + 7, text=nome, anchor="w", fill="#ddd", font=("Segoe UI", 8))
            c.create_text(246, y + 7, text=f"{d['p'][i] * 100:.0f}%", anchor="e", fill="#aaa", font=("Segoe UI", 8))

        c = self.cv_rec; c.delete("all")
        r = np.array(d["recs"])
        if len(r) > 5:
            k = min(20, len(r))
            m = np.convolve(r, np.ones(k) / k, mode="valid")
            lo, hi = min(m.min(), 0), max(m.max(), 0.05)
            pts = []
            for i, v in enumerate(m):
                pts += [i * 820 / max(len(m) - 1, 1), 82 - (v - lo) / (hi - lo + 1e-9) * 74]
            zero = 82 - (0 - lo) / (hi - lo + 1e-9) * 74
            c.create_line(0, zero, 820, zero, fill="#444")
            c.create_line(*pts, fill="#60e080", width=2)

        acao = ACOES[d["a"]][0]
        motivo = ("o jogo me deu pontos pelo placar" if "placar" in d["fonte"] else "a tela mudou")
        self.fala.config(text=f"Escolhi «{acao}» (eu dava {d['p'][d['a']] * 100:.0f}% de chance para ela).\n"
                              f"Recompensa: {d['rec']:+.2f} ({motivo if d['rec'] > 0 else 'nada de bom aconteceu'}).\n"
                              f"{'Vou fazer mais isso numa tela parecida.' if d['rec'] > 0 else 'Vou fazer um pouco menos isso.'}")
        self.info.config(text=f"passos de aprendizado: {d['passos']}\nrecompensa vem de: {d['fonte']}\n"
                              f"quanto espero ganhar: {d['v']:+.2f}")


if __name__ == "__main__":
    App().root.mainloop()
