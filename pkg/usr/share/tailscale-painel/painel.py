#!/usr/bin/env python3
"""Tailscale Painel v3 - controle grafico do Tailscale (Zorin/Ubuntu).
Autor: Delfim Rodrigues"""
import json
import os
import re
import shutil
import subprocess
import threading
import time
import tkinter as tk
import tkinter.font as tkfont
import webbrowser
from tkinter import ttk

try:
    import qrcode
    from PIL import ImageTk
    TEM_QR = True
except ImportError:
    TEM_QR = False

VERSAO_PAINEL = "3.1.2"
import getpass
USUARIO = os.environ.get("USER") or getpass.getuser()
URL_RE = re.compile(r"https://login\.tailscale\.com/\S+")
DEMO = os.environ.get("TSP_DEMO")

# ================= paleta =================
BG = "#0b0f14"          # fundo geral
SIDE = "#0f141a"        # sidebar
CARD = "#151b23"        # cartoes
CARD2 = "#1c242e"       # campos / hover
LINHA = "#232c37"       # bordas
TXT = "#e6edf3"
SUB = "#8b98a5"
FRACO = "#5b6672"
AZUL = "#3b82f6"
AZUL2 = "#2563eb"
VERDE = "#22c55e"
AMARELO = "#eab308"
VERMELHO = "#ef4444"


def _fonte():
    try:
        fams = subprocess.run(["fc-list", ":", "family"], capture_output=True, text=True).stdout
    except Exception:
        fams = ""
    for f in ("Inter", "Ubuntu", "Cantarell", "Noto Sans", "DejaVu Sans"):
        if f in fams:
            return f
    return "Sans"


FONTE = _fonte()


# ================= tailscale =================
LOG = os.path.expanduser("~/.cache/tailscale-painel.log")


def log(msg):
    try:
        os.makedirs(os.path.dirname(LOG), exist_ok=True)
        with open(LOG, "a") as f:
            f.write(time.strftime("%H:%M:%S ") + msg.rstrip() + "\n")
    except Exception:
        pass



def achar_tailscale():
    for c in ["/usr/bin/tailscale", "/usr/sbin/tailscale", shutil.which("tailscale"),
              "/snap/bin/tailscale", "/usr/local/bin/tailscale"]:
        if c and os.path.exists(c):
            return c
    return None


TS = achar_tailscale()


def tem_tailscale():
    global TS
    if DEMO:
        return True
    TS = TS or achar_tailscale()
    return TS is not None


def rodar(args, root=False, timeout=60):
    if DEMO:
        return demo_rodar(args)
    cmd = (["pkexec"] if root else []) + [TS or "tailscale"] + args
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 1, "", "Tempo esgotado"
    except FileNotFoundError:
        return 1, "", "tailscale não encontrado"
    return p.returncode, p.stdout, p.stderr


HELPER = "/usr/share/tailscale-painel/helper"
NEGADO = re.compile(r"access denied|permission denied|requires root|operator", re.I)


def helper(cmd, timeout=900):
    """Executa o auxiliar privilegiado via pkexec (sem senha para administradores,
    liberado pela regra polkit do pacote). Nunca abre terminal."""
    if DEMO:
        return 0, "ok"
    try:
        p = subprocess.run(["pkexec", HELPER, cmd], capture_output=True, text=True, timeout=timeout)
    except Exception as ex:
        return 1, str(ex)
    saida = (p.stdout + p.stderr).strip()
    log(f"helper {cmd}: rc={p.returncode} {saida[-300:]}")
    return p.returncode, saida


def operador_ok():
    rc, out, _ = rodar(["debug", "prefs"], timeout=10)
    try:
        return json.loads(out).get("OperatorUser") == USUARIO
    except Exception:
        return None


def garantir_operador():
    if DEMO or operador_ok():
        return True
    rc, _ = helper("set-operator", timeout=60)
    return rc == 0


def rodar_acao(args):
    rc, out, err = rodar(args)
    log(f"acao {' '.join(args)}: rc={rc} {(out + err).strip()[-200:]}")
    if rc != 0 and NEGADO.search(out + err):
        if garantir_operador():
            rc, out, err = rodar(args)
        # ainda negado: comandos simples vao direto pelo auxiliar (sem senha)
        if rc != 0 and args and args[0] in ("logout", "down", "up") and len(args) == 1:
            rc, saida = helper(args[0], timeout=60)
            return rc, saida
    return rc, (out + err).strip()


def status_json():
    if DEMO:
        return demo_status()
    rc, out, _ = rodar(["status", "--json"], timeout=15)
    try:
        return json.loads(out[out.index("{"):])
    except Exception:
        return None


def ipv4(lista):
    lista = lista or []
    return next((i for i in lista if "." in i), lista[0] if lista else "")


# ================= Chrome: origens HTTP seguras =================
FLAG = "unsafely-treat-insecure-origin-as-secure"
HOME = os.path.expanduser("~")
NAVEGADORES = {
    "Google Chrome": f"{HOME}/.config/google-chrome/Local State",
    "Chromium": f"{HOME}/.config/chromium/Local State",
    "Chromium (snap)": f"{HOME}/snap/chromium/common/chromium/Local State",
    "Brave": f"{HOME}/.config/BraveSoftware/Brave-Browser/Local State",
    "Edge": f"{HOME}/.config/microsoft-edge/Local State",
}
PROC_NAV = "chrome|chromium|chromium-browse|brave|msedge"


def navegadores_instalados():
    if DEMO:
        return {"Google Chrome": "/tmp/demo-local-state"}
    return {n: c for n, c in NAVEGADORES.items() if os.path.exists(c)}


def chrome_rodando():
    if DEMO:
        return False
    return subprocess.run(["pgrep", "-x", PROC_NAV], capture_output=True).returncode == 0


def ler_origens(caminho):
    try:
        d = json.load(open(caminho))
        txt = d.get("browser", {}).get("enabled_labs_experiments_origin_lists", {}).get(FLAG, "")
        return [o.strip() for o in txt.split(",") if o.strip()]
    except Exception:
        return []


def gravar_origens(caminho, origens):
    d = json.load(open(caminho)) if os.path.exists(caminho) else {}
    b = d.setdefault("browser", {})
    exps = [e for e in b.get("enabled_labs_experiments", []) if not e.startswith(FLAG)]
    listas = b.setdefault("enabled_labs_experiments_origin_lists", {})
    if origens:
        exps.append(FLAG)
        listas[FLAG] = ",".join(origens)
    else:
        listas.pop(FLAG, None)
    b["enabled_labs_experiments"] = exps
    if os.path.exists(caminho):
        shutil.copy2(caminho, caminho + ".bak-painel")
    tmp = caminho + ".tmp"
    json.dump(d, open(tmp, "w"))
    os.replace(tmp, caminho)


# ================= componentes =================
def rrect(cv, x1, y1, x2, y2, r, **kw):
    pts = [x1 + r, y1, x2 - r, y1, x2, y1, x2, y1 + r, x2, y2 - r, x2, y2,
           x2 - r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y1 + r, x1, y1]
    return cv.create_polygon(pts, smooth=True, **kw)


class Botao(tk.Canvas):
    """Botao arredondado com hover. tipo: primario | secundario | perigo | fantasma"""
    CORES = {
        "primario": (AZUL, AZUL2, "white"),
        "secundario": (CARD2, "#26303c", TXT),
        "perigo": ("#2a1416", "#3a1a1d", "#f87171"),
        "fantasma": (None, CARD2, SUB),
        "sucesso": ("#14532d", "#166534", "#bbf7d0"),
    }

    def __init__(self, master, texto, cmd, tipo="secundario", bg=None, pad=16, altura=34, icone=""):
        self.fundo = bg or master.cget("bg")
        self.f = tkfont.Font(family=FONTE, size=10, weight="bold")
        self.texto = (icone + "  " if icone else "") + texto
        w = self.f.measure(self.texto) + pad * 2
        super().__init__(master, width=w, height=altura, bg=self.fundo,
                         highlightthickness=0, bd=0, cursor="hand2")
        self.w, self.h, self.cmd, self.tipo = w, altura, cmd, tipo
        self.desenhar(False)
        self.bind("<Enter>", lambda e: self.desenhar(True))
        self.bind("<Leave>", lambda e: self.desenhar(False))
        self.bind("<Button-1>", lambda e: self.cmd())

    def desenhar(self, hover):
        self.delete("all")
        cor, cor_h, fg = self.CORES[self.tipo]
        c = cor_h if hover else cor
        if c:
            rrect(self, 1, 1, self.w - 1, self.h - 1, 9, fill=c, outline="")
        if self.tipo == "fantasma" and hover:
            fg = TXT
        self.create_text(self.w / 2, self.h / 2, text=self.texto, fill=fg, font=self.f)

    def set_texto(self, t):
        self.texto = t
        self.w = self.f.measure(t) + 32
        self.config(width=self.w)
        self.desenhar(False)

    def set_tipo(self, tipo):
        self.tipo = tipo
        self.desenhar(False)


class Switch(tk.Canvas):
    def __init__(self, master, var, cmd=None, bg=CARD):
        super().__init__(master, width=46, height=26, bg=bg, highlightthickness=0, cursor="hand2")
        self.var, self.cmd = var, cmd
        self.bind("<Button-1>", self.clicar)
        var.trace_add("write", lambda *a: self.desenhar())
        self.desenhar()

    def clicar(self, _):
        self.var.set(not self.var.get())
        if self.cmd:
            self.cmd()

    def desenhar(self):
        self.delete("all")
        on = self.var.get()
        rrect(self, 1, 1, 45, 25, 12, fill=AZUL if on else "#2b3540", outline="")
        x = 32 if on else 14
        self.create_oval(x - 9, 4, x + 9, 22, fill="white", outline="")


class Cartao(tk.Canvas):
    """Container com cantos arredondados; use .corpo para colocar widgets."""

    def __init__(self, master, bg_pai=BG, cor=CARD, raio=14, pad=18):
        super().__init__(master, bg=bg_pai, highlightthickness=0, bd=0)
        self.cor, self.raio, self.pad = cor, raio, pad
        self.corpo = tk.Frame(self, bg=cor)
        self.win = self.create_window(pad, pad, window=self.corpo, anchor="nw")
        self.bind("<Configure>", self._redesenhar)
        self.corpo.bind("<Configure>", self._ajustar_altura)

    def _redesenhar(self, e=None):
        self.delete("fundo")
        w, h = self.winfo_width(), self.winfo_height()
        rrect(self, 1, 1, w - 1, h - 1, self.raio, fill=self.cor, outline=LINHA, tags="fundo")
        self.tag_lower("fundo")
        self.itemconfig(self.win, width=max(10, w - 2 * self.pad))

    def _ajustar_altura(self, e):
        alvo = e.height + 2 * self.pad
        if int(self.cget("height")) != alvo:
            self.config(height=alvo)


def rotulo(master, texto, tam=10, cor=TXT, peso="normal", **kw):
    return tk.Label(master, text=texto, bg=master.cget("bg"), fg=cor,
                    font=(FONTE, tam, peso), **kw)


# ================= app =================
class Painel(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Tailscale Painel")
        self.geometry("1180x740")
        self.minsize(980, 620)
        self.configure(bg=BG)
        try:
            self.iconphoto(True, self._icone(64))
        except Exception:
            pass
        self.dados = None
        self.estado = ""
        self.meu_ip = ""
        self.peers = []
        self.qr_img = None
        self.login_proc = None
        self.login_ativo = False
        self.toast_id = None
        self.pagina = None
        self._estilo()
        self._montar()
        self.ir("geral")

        if not tem_tailscale():
            self.set_status("Não instalado", VERMELHO)
            self.toast("Tailscale não está instalado — use Configurações › Instalar", AMARELO)
        self.atualizar()
        self.verificar_versao()
        self.em_thread(garantir_operador)
        self.after(5000, self.auto_atualizar)

    # ---------- base visual ----------
    def _icone(self, n):
        img = tk.PhotoImage(width=n, height=n)
        img.put(BG, to=(0, 0, n, n))
        s = n // 3
        for i in range(3):
            for j in range(3):
                cor = TXT if (i == 1 or (j == 1 and i == 2)) else "#3a444e"
                img.put(cor, to=(j * s + s // 5, i * s + s // 5, j * s + s - s // 5, i * s + s - s // 5))
        return img

    def _estilo(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("T.Treeview", background=CARD, fieldbackground=CARD, foreground=TXT,
                    rowheight=44, borderwidth=0, relief="flat", font=(FONTE, 10))
        s.layout("T.Treeview", [("Treeview.treearea", {"sticky": "nswe"})])
        s.configure("T.Treeview.Heading", background=CARD, foreground=FRACO, relief="flat",
                    borderwidth=0, font=(FONTE, 8, "bold"), padding=(10, 8))
        s.map("T.Treeview", background=[("selected", "#1d2a3d")], foreground=[("selected", TXT)])
        s.map("T.Treeview.Heading", background=[("active", CARD)])
        s.configure("T.TCombobox", fieldbackground=CARD2, background=CARD2, foreground=TXT,
                    arrowcolor=SUB, bordercolor=LINHA, lightcolor=CARD2, darkcolor=CARD2,
                    padding=6, relief="flat")
        s.map("T.TCombobox", fieldbackground=[("readonly", CARD2)], foreground=[("readonly", TXT)],
              selectbackground=[("readonly", CARD2)], selectforeground=[("readonly", TXT)])
        self.option_add("*TCombobox*Listbox.background", CARD2)
        self.option_add("*TCombobox*Listbox.foreground", TXT)
        self.option_add("*TCombobox*Listbox.selectBackground", AZUL)
        self.option_add("*TCombobox*Listbox.font", (FONTE, 10))
        s.configure("T.Vertical.TScrollbar", background=CARD2, troughcolor=CARD, bordercolor=CARD,
                    arrowcolor=CARD, lightcolor=CARD2, darkcolor=CARD2, gripcount=0, arrowsize=0)
        s.map("T.Vertical.TScrollbar", background=[("active", "#2b3540")])

    def entrada(self, master, largura=20, placeholder=""):
        fr = tk.Frame(master, bg=CARD2, highlightthickness=1, highlightbackground=LINHA,
                      highlightcolor=AZUL)
        e = tk.Entry(fr, width=largura, bg=CARD2, fg=TXT, insertbackground=TXT, relief="flat",
                     font=(FONTE, 10), bd=0, highlightthickness=0)
        e.pack(padx=10, pady=7, fill="x")
        if placeholder:
            e.insert(0, placeholder)
            e.config(fg=FRACO)

            def foco(_):
                if e.get() == placeholder:
                    e.delete(0, "end")
                    e.config(fg=TXT)

            def sai(_):
                if not e.get():
                    e.insert(0, placeholder)
                    e.config(fg=FRACO)
            e.bind("<FocusIn>", foco)
            e.bind("<FocusOut>", sai)
        e.placeholder = placeholder
        fr.entry = e
        return fr

    # ---------- layout ----------
    def _montar(self):
        # sidebar
        self.side = tk.Frame(self, bg=SIDE, width=232)
        self.side.pack(side="left", fill="y")
        self.side.pack_propagate(False)
        tk.Frame(self, bg=LINHA, width=1).pack(side="left", fill="y")

        marca = tk.Frame(self.side, bg=SIDE)
        marca.pack(fill="x", padx=20, pady=(22, 26))
        logo = tk.Canvas(marca, width=30, height=30, bg=SIDE, highlightthickness=0)
        for i in range(3):
            for j in range(3):
                cor = TXT if (i == 1 or (j == 1 and i == 2)) else "#344050"
                logo.create_oval(2 + j * 10, 2 + i * 10, 9 + j * 10, 9 + i * 10, fill=cor, outline="")
        logo.pack(side="left")
        t = tk.Frame(marca, bg=SIDE)
        t.pack(side="left", padx=10)
        rotulo(t, "Tailscale", 13, peso="bold").pack(anchor="w")
        rotulo(t, "Painel de controle", 8, SUB).pack(anchor="w")

        rotulo(self.side, "MENU", 8, FRACO, "bold").pack(anchor="w", padx=22, pady=(0, 6))
        self.nav = {}
        for chave, icone, nome in [("geral", "◉", "Visão geral"), ("maquinas", "▦", "Máquinas"),
                                   ("apps", "⇄", "Apps HTTP"), ("config", "⚙", "Configurações")]:
            self.nav[chave] = self._item_nav(chave, icone, nome)

        # rodape da sidebar
        rod = tk.Frame(self.side, bg=SIDE)
        rod.pack(side="bottom", fill="x", padx=16, pady=16)
        self.side_status = tk.Canvas(rod, height=64, bg=SIDE, highlightthickness=0)
        self.side_status.pack(fill="x")
        self.side_status.bind("<Configure>", lambda e: self._desenhar_side_status())
        self.side_txt = ("Verificando...", SUB, "")
        self.lbl_versao = rotulo(rod, f"Painel v{VERSAO_PAINEL}", 8, FRACO)
        self.lbl_versao.pack(anchor="w", pady=(10, 0), padx=4)

        # area principal
        self.main = tk.Frame(self, bg=BG)
        self.main.pack(side="left", fill="both", expand=True)

        self.topo = tk.Frame(self.main, bg=BG)
        self.topo.pack(fill="x", padx=32, pady=(26, 18))
        tt = tk.Frame(self.topo, bg=BG)
        tt.pack(side="left")
        self.lbl_titulo = rotulo(tt, "", 20, peso="bold")
        self.lbl_titulo.pack(anchor="w")
        self.lbl_subtitulo = rotulo(tt, "", 10, SUB)
        self.lbl_subtitulo.pack(anchor="w", pady=(2, 0))
        acoes = tk.Frame(self.topo, bg=BG)
        acoes.pack(side="right")
        Botao(acoes, "Atualizar", self.atualizar, "fantasma", icone="⟳").pack(side="right")
        self.btn_update = Botao(acoes, "Atualização disponível", self.instalar, "sucesso", icone="⬆")

        self.conteudo = tk.Frame(self.main, bg=BG)
        self.conteudo.pack(fill="both", expand=True, padx=32, pady=(0, 24))

        self.paginas = {
            "geral": self._pg_geral(),
            "maquinas": self._pg_maquinas(),
            "apps": self._pg_apps(),
            "config": self._pg_config(),
        }
        self._overlay_login()

        # toast flutuante
        self.toast_cv = tk.Canvas(self, bg=BG, highlightthickness=0, height=46)

    def _item_nav(self, chave, icone, nome):
        f = tk.Frame(self.side, bg=SIDE, cursor="hand2")
        f.pack(fill="x", padx=12, pady=1)
        barra = tk.Frame(f, bg=SIDE, width=3)
        barra.pack(side="left", fill="y")
        ic = tk.Label(f, text=icone, bg=SIDE, fg=SUB, font=(FONTE, 12), width=2)
        ic.pack(side="left", padx=(10, 6), pady=9)
        lb = tk.Label(f, text=nome, bg=SIDE, fg=SUB, font=(FONTE, 10, "bold"), anchor="w")
        lb.pack(side="left", fill="x", expand=True)
        badge = tk.Label(f, text="", bg=SIDE, fg=SUB, font=(FONTE, 8, "bold"))
        badge.pack(side="right", padx=10)
        partes = (f, barra, ic, lb, badge)
        for w in (f, ic, lb, badge):
            w.bind("<Button-1>", lambda e, c=chave: self.ir(c))
            w.bind("<Enter>", lambda e, c=chave: self._nav_cor(c, hover=True))
            w.bind("<Leave>", lambda e, c=chave: self._nav_cor(c))
        return partes

    def _nav_cor(self, chave, hover=False):
        f, barra, ic, lb, badge = self.nav[chave]
        ativo = chave == self.pagina
        bg = "#16202b" if ativo else ("#131a22" if hover else SIDE)
        for w in (f, ic, lb, badge):
            w.config(bg=bg)
        barra.config(bg=AZUL if ativo else bg)
        ic.config(fg=AZUL if ativo else (TXT if hover else SUB))
        lb.config(fg=TXT if ativo or hover else SUB)

    def ir(self, chave):
        titulos = {
            "geral": ("Visão geral", "Status desta máquina e da sua rede privada"),
            "maquinas": ("Máquinas", "Todos os dispositivos conectados à sua tailnet"),
            "apps": ("Apps HTTP", "Libere apps http:// da rede no Chrome (câmera, GPS, microfone)"),
            "config": ("Configurações", "Opções do Tailscale, conta e atualização"),
        }
        self.pagina = chave
        for c in self.nav:
            self._nav_cor(c)
        for p in self.paginas.values():
            p.pack_forget()
        self.paginas[chave].pack(fill="both", expand=True)
        t, s = titulos[chave]
        self.lbl_titulo.config(text=t)
        self.lbl_subtitulo.config(text=s)
        if chave == "apps":
            self._apps_carregar()

    def _desenhar_side_status(self):
        cv = self.side_status
        cv.delete("all")
        w = cv.winfo_width()
        txt, cor, sub = self.side_txt
        rrect(cv, 1, 1, w - 1, 63, 12, fill=CARD, outline=LINHA)
        cv.create_oval(16, 18, 26, 28, fill=cor, outline="")
        cv.create_text(36, 23, text=txt, fill=TXT, anchor="w", font=(FONTE, 10, "bold"))
        cv.create_text(16, 45, text=sub, fill=SUB, anchor="w", font=(FONTE, 8))

    # ---------- pagina: visao geral ----------
    def _pg_geral(self):
        pg = tk.Frame(self.conteudo, bg=BG)

        # cartao principal
        hero = Cartao(pg, pad=24)
        hero.pack(fill="x")
        c = hero.corpo
        esq = tk.Frame(c, bg=CARD)
        esq.pack(side="left", fill="x", expand=True)
        linha = tk.Frame(esq, bg=CARD)
        linha.pack(anchor="w")
        self.hero_dot = tk.Canvas(linha, width=14, height=14, bg=CARD, highlightthickness=0)
        self.hero_dot.pack(side="left", pady=(4, 0))
        self.hero_estado = rotulo(linha, "Verificando...", 11, SUB, "bold")
        self.hero_estado.pack(side="left", padx=8)
        self.hero_nome = rotulo(esq, "—", 24, peso="bold")
        self.hero_nome.pack(anchor="w", pady=(8, 2))
        self.hero_dns = rotulo(esq, "", 10, SUB)
        self.hero_dns.pack(anchor="w")

        ipf = tk.Frame(esq, bg=CARD)
        ipf.pack(anchor="w", pady=(16, 0))
        self.hero_ip = tk.Label(ipf, text="—", bg=CARD2, fg=TXT, font=("Monospace", 12, "bold"),
                                padx=12, pady=6, cursor="hand2")
        self.hero_ip.pack(side="left")
        self.hero_ip.bind("<Button-1>", lambda e: self.copiar(self.meu_ip))
        rotulo(ipf, "  clique para copiar", 9, FRACO).pack(side="left")

        dir_ = tk.Frame(c, bg=CARD)
        dir_.pack(side="right", anchor="n")
        self.var_conectado = tk.BooleanVar()
        sw = tk.Frame(dir_, bg=CARD)
        sw.pack(anchor="e")
        rotulo(sw, "Conexão", 10, SUB).pack(side="left", padx=(0, 10))
        Switch(sw, self.var_conectado, self.alternar).pack(side="left")
        self.btn_login = Botao(dir_, "Entrar com QR code", self.login, "primario", icone="▣")
        self.btn_login.pack(anchor="e", pady=(18, 0))

        # estatisticas
        stats = tk.Frame(pg, bg=BG)
        stats.pack(fill="x", pady=16)
        self.st = {}
        for i, (k, t) in enumerate([("online", "ONLINE"), ("total", "DISPOSITIVOS"),
                                    ("exit", "EXIT NODE"), ("conta", "CONTA")]):
            cc = Cartao(stats, pad=18)
            cc.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 12, 0))
            stats.columnconfigure(i, weight=1, uniform="st")
            rotulo(cc.corpo, t, 8, FRACO, "bold").pack(anchor="w")
            v = rotulo(cc.corpo, "—", 16, peso="bold", anchor="w")
            v.pack(anchor="w", fill="x", pady=(6, 0))
            self.st[k] = v

        # maquinas recentes
        rec = Cartao(pg, pad=20)
        rec.pack(fill="both", expand=True)
        cab = tk.Frame(rec.corpo, bg=CARD)
        cab.pack(fill="x", pady=(0, 10))
        rotulo(cab, "Dispositivos online", 12, peso="bold").pack(side="left")
        Botao(cab, "Ver todas  →", lambda: self.ir("maquinas"), "fantasma", bg=CARD,
              altura=28).pack(side="right")
        self.lista_rec = tk.Frame(rec.corpo, bg=CARD)
        self.lista_rec.pack(fill="x")
        return pg

    # ---------- pagina: maquinas ----------
    def _pg_maquinas(self):
        pg = tk.Frame(self.conteudo, bg=BG)
        barra = tk.Frame(pg, bg=BG)
        barra.pack(fill="x", pady=(0, 14))
        self.busca = self.entrada(barra, 34, "Buscar por nome, IP ou sistema...")
        self.busca.pack(side="left")
        self.busca.entry.bind("<KeyRelease>", lambda e: self.preencher_tabela())
        self.filtro = tk.StringVar(value="todas")
        self.btn_filtros = {}
        for chave, txt in [("todas", "Todas"), ("online", "Online"), ("offline", "Offline")]:
            b = Botao(barra, txt, lambda c=chave: self.set_filtro(c), "fantasma", altura=34)
            b.pack(side="left", padx=(8 if chave == "todas" else 4, 0))
            self.btn_filtros[chave] = b
        self.set_filtro("todas", redesenhar=False)

        corpo = tk.Frame(pg, bg=BG)
        corpo.pack(fill="both", expand=True)

        tab = Cartao(corpo, pad=6)
        tab.pack(side="left", fill="both", expand=True)
        tab.unbind("<Configure>")
        tab.corpo.unbind("<Configure>")

        def ajustar(e):
            tab._redesenhar()
            tab.itemconfig(tab.win, width=e.width - 12, height=e.height - 12)
        tab.bind("<Configure>", ajustar)

        cols = ("st", "nome", "ip", "so", "visto")
        self.tree = ttk.Treeview(tab.corpo, columns=cols, show="headings", style="T.Treeview",
                                 selectmode="browse")
        for c, t, w, a, st in [("st", "", 34, "center", False), ("nome", "DISPOSITIVO", 170, "w", True),
                               ("ip", "ENDEREÇO", 125, "w", False), ("so", "SISTEMA", 80, "w", False),
                               ("visto", "ÚLTIMA VEZ", 100, "w", False)]:
            self.tree.heading(c, text=t, anchor=a)
            self.tree.column(c, width=w, anchor=a, stretch=st)
        self.tree.tag_configure("on", foreground=TXT)
        self.tree.tag_configure("off", foreground=FRACO)
        self.tree.tag_configure("eu", foreground="#93c5fd")
        self.tree.tag_configure("par", background="#131920")
        sb = ttk.Scrollbar(tab.corpo, orient="vertical", command=self.tree.yview,
                           style="T.Vertical.TScrollbar")
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", padx=(0, 4), pady=8)
        self.tree.pack(fill="both", expand=True, padx=(6, 0), pady=6)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.mostrar_detalhe())
        self.tree.bind("<Double-1>", lambda e: self.copiar(self._sel("ip")))
        self.tree.bind("<Button-3>", self.menu_contexto)

        # painel de detalhes
        det = Cartao(corpo, pad=20)
        det.pack(side="right", fill="y", padx=(14, 0))
        det.config(width=270)
        d = det.corpo
        self.det_vazio = rotulo(d, "Selecione uma máquina\npara ver os detalhes", 10, FRACO,
                                justify="center")
        self.det_vazio.pack(pady=60)
        self.det = tk.Frame(d, bg=CARD)
        self.det_nome = rotulo(self.det, "", 15, peso="bold", wraplength=230, justify="left")
        self.det_nome.pack(anchor="w")
        self.det_st = rotulo(self.det, "", 9, SUB)
        self.det_st.pack(anchor="w", pady=(2, 14))
        self.det_campos = {}
        for k, t in [("ip", "IPv4"), ("ip6", "IPv6"), ("dns", "NOME DNS"), ("so", "SISTEMA"),
                     ("conta", "CONTA"), ("ping", "LATÊNCIA")]:
            rotulo(self.det, t, 8, FRACO, "bold").pack(anchor="w", pady=(6, 0))
            v = tk.Label(self.det, text="—", bg=CARD, fg=TXT, font=(FONTE, 10), anchor="w",
                         wraplength=230, justify="left", cursor="hand2")
            v.pack(anchor="w", fill="x")
            v.bind("<Button-1>", lambda e, w=v: self.copiar(w.cget("text")))
            self.det_campos[k] = v
        bts = tk.Frame(self.det, bg=CARD)
        bts.pack(fill="x", pady=(18, 0))
        Botao(bts, "Ping", self.ping_sel, "secundario", bg=CARD, icone="↯").pack(side="left")
        Botao(bts, "Abrir web", self.abrir_web_sel, "secundario", bg=CARD, icone="↗").pack(side="left", padx=6)
        Botao(self.det, "SSH nesta máquina", self.ssh_sel, "fantasma", bg=CARD, icone=">_").pack(anchor="w", pady=(8, 0))

        self.menu = tk.Menu(self, tearoff=0, bg=CARD2, fg=TXT, activebackground=AZUL,
                            activeforeground="white", bd=0, font=(FONTE, 10))
        self.menu.add_command(label="Copiar IP", command=lambda: self.copiar(self._sel("ip")))
        self.menu.add_command(label="Copiar nome DNS", command=lambda: self.copiar(self._peer_sel().get("_dns", "")))
        self.menu.add_separator()
        self.menu.add_command(label="Ping", command=self.ping_sel)
        self.menu.add_command(label="Abrir no navegador...", command=self.abrir_web_sel)
        self.menu.add_command(label="SSH", command=self.ssh_sel)
        self.menu.add_separator()
        self.menu.add_command(label="Usar como exit node", command=self.exit_sel)
        self.menu.add_command(label="Liberar no Chrome", command=self.liberar_sel)
        return pg

    # ---------- pagina: apps http ----------
    def _pg_apps(self):
        pg = tk.Frame(self.conteudo, bg=BG)
        card = Cartao(pg, pad=24)
        card.pack(fill="x")
        c = card.corpo
        rotulo(c, "Adicionar endereço", 12, peso="bold").pack(anchor="w")
        rotulo(c, "Endereços http:// são tratados como seguros pelo navegador — o mesmo que "
                  "chrome://flags › Insecure origins treated as secure.", 9, SUB,
               wraplength=760, justify="left").pack(anchor="w", pady=(4, 16))

        lin = tk.Frame(c, bg=CARD)
        lin.pack(fill="x")
        self.app_nav = ttk.Combobox(lin, state="readonly", style="T.TCombobox", width=15,
                                    font=(FONTE, 10))
        self.app_nav.pack(side="left")
        self.app_nav.bind("<<ComboboxSelected>>", lambda e: self._apps_carregar())
        self.app_prot = ttk.Combobox(lin, values=["http://", "https://"], state="readonly",
                                     style="T.TCombobox", width=8, font=(FONTE, 10))
        self.app_prot.set("http://")
        self.app_prot.pack(side="left", padx=(10, 0))
        self.app_host = ttk.Combobox(lin, style="T.TCombobox", width=26, font=(FONTE, 10))
        self.app_host.pack(side="left", padx=6)
        self.app_host.bind("<<ComboboxSelected>>", self._apps_host_escolhido)
        rotulo(lin, ":", 12, SUB).pack(side="left")
        self.app_porta = self.entrada(lin, 6)
        self.app_porta.entry.insert(0, "8097")
        self.app_porta.pack(side="left", padx=6)
        Botao(lin, "Adicionar", self._apps_add, "primario", bg=CARD, icone="+").pack(side="left", padx=(6, 0))

        lista = Cartao(pg, pad=20)
        lista.pack(fill="both", expand=True, pady=(16, 0))
        cab = tk.Frame(lista.corpo, bg=CARD)
        cab.pack(fill="x")
        self.app_titulo = rotulo(cab, "Endereços liberados", 12, peso="bold")
        self.app_titulo.pack(side="left")
        Botao(cab, "Salvar no navegador", self._apps_salvar, "sucesso", bg=CARD, icone="✓").pack(side="right")
        self.app_lista = tk.Frame(lista.corpo, bg=CARD)
        self.app_lista.pack(fill="x", pady=(12, 0))
        self.app_origens = []
        return pg

    # ---------- pagina: configuracoes ----------
    def _pg_config(self):
        pg = tk.Frame(self.conteudo, bg=BG)
        cv = tk.Frame(pg, bg=BG)
        cv.pack(fill="both", expand=True)
        cv.columnconfigure(0, weight=3, uniform="c")
        cv.columnconfigure(1, weight=2, uniform="c")

        op = Cartao(cv, pad=24)
        op.grid(row=0, column=0, sticky="new", padx=(0, 14))
        rotulo(op.corpo, "Rede", 12, peso="bold").pack(anchor="w", pady=(0, 8))
        self.var_ssh = tk.BooleanVar()
        self.var_dns = tk.BooleanVar(value=True)
        self.var_rotas = tk.BooleanVar()
        for txt, desc, var, flag in [
            ("Tailscale SSH", "Permite acessar esta máquina por SSH pela tailnet", self.var_ssh, "--ssh"),
            ("Aceitar DNS", "Usa o MagicDNS (nomes .ts.net) da sua rede", self.var_dns, "--accept-dns"),
            ("Aceitar rotas", "Usa sub-redes anunciadas por outras máquinas", self.var_rotas, "--accept-routes"),
        ]:
            self._linha_opcao(op.corpo, txt, desc, var, lambda f=flag, v=var: self.set_opcao(f, v))
        # exit node
        ln = tk.Frame(op.corpo, bg=CARD)
        ln.pack(fill="x", pady=(10, 0))
        tx = tk.Frame(ln, bg=CARD)
        tx.pack(side="left", fill="x", expand=True)
        rotulo(tx, "Exit node", 10, peso="bold").pack(anchor="w")
        rotulo(tx, "Envia todo o tráfego de internet por outra máquina", 9, SUB).pack(anchor="w")
        self.cb_exit = ttk.Combobox(ln, width=26, state="readonly", style="T.TCombobox",
                                    font=(FONTE, 10))
        self.cb_exit.pack(side="right")
        self.cb_exit.bind("<<ComboboxSelected>>", self.set_exit)

        lado = tk.Frame(cv, bg=BG)
        lado.grid(row=0, column=1, sticky="new")
        conta = Cartao(lado, pad=24)
        conta.pack(fill="x")
        rotulo(conta.corpo, "Conta", 12, peso="bold").pack(anchor="w")
        self.cfg_conta = rotulo(conta.corpo, "—", 10, SUB)
        self.cfg_conta.pack(anchor="w", pady=(4, 14))
        bl = tk.Frame(conta.corpo, bg=CARD)
        bl.pack(fill="x")
        Botao(bl, "Painel web", lambda: webbrowser.open("https://login.tailscale.com/admin/machines"),
              "secundario", bg=CARD, icone="↗").pack(side="left")
        Botao(bl, "Sair da conta", self.logout, "perigo", bg=CARD).pack(side="left", padx=8)

        sw = Cartao(lado, pad=24)
        sw.pack(fill="x", pady=(14, 0))
        rotulo(sw.corpo, "Software", 12, peso="bold").pack(anchor="w")
        self.cfg_versao = rotulo(sw.corpo, "Tailscale —", 10, SUB)
        self.cfg_versao.pack(anchor="w", pady=(4, 14))
        self.btn_instalar = Botao(sw.corpo, "Instalar / atualizar Tailscale", self.instalar,
                                  "primario", bg=CARD, icone="⬆")
        self.btn_instalar.pack(anchor="w")
        rotulo(sw.corpo, f"Tailscale Painel v{VERSAO_PAINEL} · Delfim Rodrigues", 8, FRACO).pack(anchor="w", pady=(14, 0))
        return pg

    def _linha_opcao(self, master, titulo, desc, var, cmd):
        ln = tk.Frame(master, bg=CARD)
        ln.pack(fill="x", pady=8)
        tx = tk.Frame(ln, bg=CARD)
        tx.pack(side="left", fill="x", expand=True)
        rotulo(tx, titulo, 10, peso="bold").pack(anchor="w")
        rotulo(tx, desc, 9, SUB).pack(anchor="w")
        Switch(ln, var, cmd).pack(side="right")
        tk.Frame(master, bg=LINHA, height=1).pack(fill="x")

    # ---------- overlay login ----------
    def _overlay_login(self):
        self.ov = tk.Frame(self, bg="#070a0e")
        box = Cartao(self.ov, bg_pai="#070a0e", pad=34, raio=18)
        box.place(relx=.5, rely=.5, anchor="center", width=420)
        c = box.corpo
        rotulo(c, "Entrar no Tailscale", 17, peso="bold").pack()
        rotulo(c, "Escaneie com o celular já logado ou abra o link", 10, SUB).pack(pady=(4, 20))
        qrbox = tk.Frame(c, bg="white", padx=14, pady=14)
        qrbox.pack()
        self.lbl_qr = tk.Label(qrbox, bg="white", fg="#334155", font=(FONTE, 10),
                               text="Gerando...", width=28, height=13, justify="center")
        self.lbl_qr.pack()
        self.lbl_url = tk.Label(c, text="", bg=CARD, fg="#93c5fd", cursor="hand2",
                                font=(FONTE, 9), wraplength=340)
        self.lbl_url.pack(pady=(16, 0))
        self.lbl_url.bind("<Button-1>", lambda e: self.lbl_url.cget("text") and webbrowser.open(self.lbl_url.cget("text")))
        bb = tk.Frame(c, bg=CARD)
        bb.pack(pady=(18, 0))
        Botao(bb, "Abrir no navegador", lambda: self.lbl_url.cget("text") and webbrowser.open(
            self.lbl_url.cget("text")), "primario", bg=CARD).pack(side="left", padx=4)
        Botao(bb, "Cancelar", self.cancelar_login, "secundario", bg=CARD).pack(side="left", padx=4)

    # ---------- util ----------
    def em_thread(self, fn):
        threading.Thread(target=fn, daemon=True).start()

    def toast(self, txt, cor=SUB, tempo=4500):
        cv = self.toast_cv
        cv.delete("all")
        f = tkfont.Font(family=FONTE, size=10, weight="bold")
        w = min(f.measure(txt) + 56, 700)
        cv.config(width=w)
        rrect(cv, 1, 1, w - 1, 45, 12, fill=CARD2, outline=LINHA)
        cv.create_oval(16, 18, 26, 28, fill=cor, outline="")
        cv.create_text(36, 23, text=txt, fill=TXT, anchor="w", font=f, width=w - 50)
        cv.place(relx=1.0, rely=1.0, x=-24, y=-20, anchor="se")
        cv.lift()
        if self.toast_id:
            self.after_cancel(self.toast_id)
        self.toast_id = self.after(tempo, cv.place_forget)

    def set_status(self, txt, cor, sub=""):
        self.side_txt = (txt, cor, sub)
        self._desenhar_side_status()

    def acao(self, args, msg=None):
        def run():
            rc, out = rodar_acao(args)
            erro = (out.splitlines() or ["erro"])[-1]
            self.after(0, self.toast, ("✓  " + (msg or "Feito")) if rc == 0 else erro,
                       VERDE if rc == 0 else VERMELHO)
            self.after(400, self.atualizar)
        self.em_thread(run)

    def copiar(self, txt):
        if txt and txt != "—":
            self.clipboard_clear()
            self.clipboard_append(txt)
            self.toast(f"Copiado: {txt}", VERDE, 2500)

    def terminal(self, sh):
        for t in (["gnome-terminal", "--"], ["x-terminal-emulator", "-e"], ["xterm", "-e"]):
            if shutil.which(t[0]):
                subprocess.Popen(t + ["bash", "-c", sh])
                return True
        self.toast("Nenhum terminal encontrado", VERMELHO)
        return False

    # ---------- status ----------
    def auto_atualizar(self):
        self.atualizar()
        self.after(3000 if self.login_ativo else 8000, self.auto_atualizar)

    def atualizar(self):
        if not tem_tailscale():
            return
        self.em_thread(lambda: (lambda d: self.after(0, self.mostrar, d))(status_json()))

    def mostrar(self, d):
        self.dados = d
        if not d:
            self.set_status("Serviço parado", VERMELHO, "tailscaled não responde")
            self.hero_estado.config(text="Serviço parado", fg=VERMELHO)
            self._dot(VERMELHO)
            return
        estado = d.get("BackendState", "?")
        self.estado = estado
        mapa = {"Running": ("Conectado", VERDE), "Stopped": ("Desconectado", AMARELO),
                "NeedsLogin": ("Precisa entrar", VERMELHO), "Starting": ("Conectando...", AMARELO),
                "NeedsMachineAuth": ("Aguardando aprovação", AMARELO), "NoState": ("Precisa entrar", VERMELHO)}
        txt, cor = mapa.get(estado, (estado, SUB))
        eu = d.get("Self") or {}
        self.meu_ip = ipv4(eu.get("TailscaleIPs"))
        tailnet = (d.get("CurrentTailnet") or {}).get("Name") or ""
        self.set_status(txt, cor, tailnet or "Rede privada")
        self.hero_estado.config(text=txt, fg=cor)
        self._dot(cor)
        self.var_conectado.set(estado == "Running")
        logado = estado not in ("NeedsLogin", "NoState")
        self.btn_login.set_texto("▣  Entrar com QR code" if not logado else "▣  Trocar de conta")
        self.btn_login.set_tipo("primario" if not logado else "fantasma")

        if estado == "Running" and self.login_ativo and getattr(self, "estado_antes_login", "") != "Running":
            self.fechar_overlay()
            self.toast("✓  Login concluído — conectado à rede", VERDE)

        usuarios = d.get("User") or {}
        conta = (usuarios.get(str(eu.get("UserID"))) or {}).get("LoginName", "—")
        self.conta = conta
        self.hero_nome.config(text=eu.get("HostName") or "—")
        self.hero_dns.config(text=(eu.get("DNSName") or "").rstrip(".") or tailnet)
        self.hero_ip.config(text=self.meu_ip or "—")

        peers = list((d.get("Peer") or {}).values())
        for p in peers:
            p["_ip"] = ipv4(p.get("TailscaleIPs"))
            p["_dns"] = (p.get("DNSName") or "").rstrip(".")
            p["_nome"] = p.get("HostName") or p["_dns"].split(".")[0] or "?"
            p["_conta"] = (usuarios.get(str(p.get("UserID"))) or {}).get("LoginName", "")
        eu["_ip"], eu["_dns"], eu["_nome"], eu["_eu"] = self.meu_ip, (eu.get("DNSName") or "").rstrip("."), eu.get("HostName", ""), True
        eu["_conta"] = conta
        self.peers = [eu] + sorted(peers, key=lambda p: (not p.get("Online"), p["_nome"].lower()))
        online = sum(1 for p in peers if p.get("Online"))

        exits, atual = ["Nenhum"], "Nenhum"
        for p in peers:
            if p.get("ExitNodeOption"):
                exits.append(f"{p['_nome']} ({p['_ip']})")
            if p.get("ExitNode"):
                atual = f"{p['_nome']} ({p['_ip']})"
        self.cb_exit["values"] = exits
        self.cb_exit.set(atual)

        self.st["online"].config(text=f"{online}", fg=VERDE if online else TXT)
        self.st["total"].config(text=f"{len(peers) + 1}")
        self.st["exit"].config(text=atual.split(" (")[0])
        self.st["conta"].config(text=conta.split("@")[0] if conta != "—" else "—")
        self.cfg_conta.config(text=conta)
        self.nav["maquinas"][4].config(text=f"{online}/{len(peers)}")

        self.preencher_recentes()
        self.preencher_tabela()
        self.app_host["values"] = [f"{p['_nome']} ({p['_ip']})" for p in self.peers if p["_ip"]] + \
                                  [p["_dns"] for p in self.peers if p["_dns"]]

    def _dot(self, cor):
        self.hero_dot.delete("all")
        self.hero_dot.create_oval(2, 2, 12, 12, fill=cor, outline="")

    def preencher_recentes(self):
        for w in self.lista_rec.winfo_children():
            w.destroy()
        on = [p for p in self.peers if p.get("Online") and not p.get("_eu")][:5]
        if not on:
            rotulo(self.lista_rec, "Nenhum outro dispositivo online agora", 10, FRACO).pack(anchor="w", pady=8)
            return
        for i, p in enumerate(on):
            if i:
                tk.Frame(self.lista_rec, bg=LINHA, height=1).pack(fill="x")
            ln = tk.Frame(self.lista_rec, bg=CARD, cursor="hand2")
            ln.pack(fill="x")
            av = tk.Canvas(ln, width=34, height=34, bg=CARD, highlightthickness=0)
            av.pack(side="left", pady=8)
            rrect(av, 0, 0, 34, 34, 9, fill=CARD2, outline="")
            av.create_text(17, 17, text=self._icone_so(p.get("OS", "")), fill=SUB, font=(FONTE, 12))
            tx = tk.Frame(ln, bg=CARD)
            tx.pack(side="left", padx=12)
            rotulo(tx, p["_nome"], 10, peso="bold").pack(anchor="w")
            rotulo(tx, f"{p.get('OS', '')} · {p['_conta']}", 9, SUB).pack(anchor="w")
            ip = tk.Label(ln, text=p["_ip"], bg=CARD, fg=SUB, font=("Monospace", 10), cursor="hand2")
            ip.pack(side="right")
            ip.bind("<Button-1>", lambda e, x=p["_ip"]: self.copiar(x))
            tk.Label(ln, text="●", bg=CARD, fg=VERDE, font=(FONTE, 8)).pack(side="right", padx=12)

    @staticmethod
    def _icone_so(so):
        so = (so or "").lower()
        return {"android": "▯", "ios": "▯", "linux": "◆", "windows": "▣", "macos": "◈"}.get(so, "◇")

    def set_filtro(self, chave, redesenhar=True):
        self.filtro.set(chave)
        for c, b in self.btn_filtros.items():
            b.set_tipo("secundario" if c == chave else "fantasma")
        if redesenhar:
            self.preencher_tabela()

    def preencher_tabela(self):
        termo = self.busca.entry.get()
        termo = "" if termo == self.busca.entry.placeholder else termo.lower().strip()
        filtro = self.filtro.get()
        sel = self._sel("ip")
        self.tree.delete(*self.tree.get_children())
        n = 0
        for p in self.peers:
            on = p.get("Online") or p.get("_eu")
            if filtro == "online" and not on or filtro == "offline" and on:
                continue
            alvo = f"{p['_nome']} {p['_ip']} {p.get('OS', '')} {p['_dns']}".lower()
            if termo and termo not in alvo:
                continue
            if p.get("_eu"):
                visto, tag = "esta máquina", "eu"
            elif p.get("Online"):
                visto, tag = "agora", "on"
            else:
                visto, tag = self._quando(p.get("LastSeen", "")), "off"
            nome = p["_nome"] + ("   · você" if p.get("_eu") else "") + ("   · exit node" if p.get("ExitNode") else "")
            tags = (tag, "par") if n % 2 else (tag,)
            iid = self.tree.insert("", "end", values=("●" if on else "○", nome, p["_ip"],
                                                      p.get("OS", ""), visto), tags=tags)
            if p["_ip"] == sel:
                self.tree.selection_set(iid)
            n += 1

    @staticmethod
    def _quando(ts):
        if not ts or not ts.startswith("20"):
            return "offline"
        try:
            t = time.mktime(time.strptime(ts[:19], "%Y-%m-%dT%H:%M:%S")) - time.timezone
            dif = time.time() - t
            if dif < 3600:
                return f"há {int(dif // 60)} min"
            if dif < 86400:
                return f"há {int(dif // 3600)} h"
            return f"há {int(dif // 86400)} dias"
        except Exception:
            return ts[:10]

    def _sel(self, campo):
        s = self.tree.selection()
        if not s:
            return ""
        v = self.tree.item(s[0])["values"]
        return str(v[{"nome": 1, "ip": 2}[campo]])

    def _peer_sel(self):
        ip = self._sel("ip")
        return next((p for p in self.peers if p["_ip"] == ip), {})

    def mostrar_detalhe(self):
        p = self._peer_sel()
        if not p:
            self.det.pack_forget()
            self.det_vazio.pack(pady=60)
            return
        self.det_vazio.pack_forget()
        self.det.pack(fill="x")
        on = p.get("Online") or p.get("_eu")
        self.det_nome.config(text=p["_nome"])
        self.det_st.config(text="● online" if on else "○ " + self._quando(p.get("LastSeen", "")),
                           fg=VERDE if on else FRACO)
        ips = p.get("TailscaleIPs") or []
        v6 = next((i for i in ips if ":" in i), "—")
        for k, v in [("ip", p["_ip"] or "—"), ("ip6", v6), ("dns", p["_dns"] or "—"),
                     ("so", p.get("OS") or "—"), ("conta", p["_conta"] or "—"), ("ping", "—")]:
            self.det_campos[k].config(text=v, fg=TXT)

    def menu_contexto(self, e):
        iid = self.tree.identify_row(e.y)
        if iid:
            self.tree.selection_set(iid)
            self.menu.tk_popup(e.x_root, e.y_root)

    # ---------- acoes de maquina ----------
    def ping_sel(self):
        p = self._peer_sel()
        if not p or p.get("_eu"):
            return
        self.det_campos["ping"].config(text="medindo...", fg=SUB)

        def run():
            rc, out, err = rodar(["ping", "--c", "3", "--timeout", "4s", p["_ip"]], timeout=20)
            ms = re.findall(r"in (\d+(?:\.\d+)?)ms", out)
            via = re.findall(r"via (\S+)", out)
            if ms:
                txt = f"{ms[-1]} ms · {'direto' if via and 'DERP' not in via[-1] else 'via relay'}"
                cor = VERDE
            else:
                txt, cor = "sem resposta", VERMELHO
            self.after(0, lambda: self.det_campos["ping"].config(text=txt, fg=cor))
        self.em_thread(run)

    def abrir_web_sel(self):
        p = self._peer_sel()
        if not p:
            return
        self._dialogo_porta("Abrir no navegador", p, lambda url: webbrowser.open(url))

    def liberar_sel(self):
        p = self._peer_sel()
        if p:
            self.ir("apps")
            self.app_host.set(f"{p['_nome']} ({p['_ip']})")

    def exit_sel(self):
        p = self._peer_sel()
        if p and not p.get("_eu"):
            if not p.get("ExitNodeOption"):
                self.toast(f"{p['_nome']} não está anunciando exit node", AMARELO)
                return
            self.acao(["set", f"--exit-node={p['_ip']}", "--exit-node-allow-lan-access=true"],
                      f"Exit node: {p['_nome']}")

    def ssh_sel(self):
        p = self._peer_sel()
        if not p or p.get("_eu"):
            return
        win = self._dialogo("SSH em " + p["_nome"])
        rotulo(win.corpo, "Usuário remoto", 9, SUB).pack(anchor="w")
        e = self.entrada(win.corpo, 28)
        e.entry.insert(0, USUARIO)
        e.pack(fill="x", pady=(4, 16))

        def ir():
            alvo = f"{e.entry.get().strip()}@{p['_dns'] or p['_ip']}"
            self.terminal(f"{TS or 'tailscale'} ssh {alvo} || ssh {alvo}; echo; read -p 'Enter para fechar...' x")
            win.fechar()
        b = tk.Frame(win.corpo, bg=CARD)
        b.pack(anchor="e")
        Botao(b, "Cancelar", win.fechar, "secundario", bg=CARD).pack(side="left", padx=6)
        Botao(b, "Conectar", ir, "primario", bg=CARD).pack(side="left")

    def _dialogo(self, titulo):
        fundo = tk.Frame(self, bg="#070a0e")
        fundo.place(x=0, y=0, relwidth=1, relheight=1)
        box = Cartao(fundo, bg_pai="#070a0e", pad=26, raio=16)
        box.place(relx=.5, rely=.45, anchor="center", width=400)
        rotulo(box.corpo, titulo, 14, peso="bold").pack(anchor="w", pady=(0, 14))
        box.fechar = fundo.destroy
        fundo.bind("<Button-1>", lambda e: e.widget is fundo and fundo.destroy())
        return box

    def _dialogo_porta(self, titulo, p, ao_ok):
        win = self._dialogo(titulo)
        rotulo(win.corpo, p["_nome"], 10, SUB).pack(anchor="w", pady=(0, 10))
        lin = tk.Frame(win.corpo, bg=CARD)
        lin.pack(fill="x", pady=(0, 16))
        prot = ttk.Combobox(lin, values=["http://", "https://"], width=7, state="readonly",
                            style="T.TCombobox", font=(FONTE, 10))
        prot.set("http://")
        prot.pack(side="left")
        host = ttk.Combobox(lin, values=[p["_ip"], p["_dns"]], width=22, style="T.TCombobox",
                            font=(FONTE, 10))
        host.set(p["_ip"])
        host.pack(side="left", padx=6)
        porta = self.entrada(lin, 6)
        porta.entry.insert(0, "8097")
        porta.pack(side="left")

        def ok():
            pt = porta.entry.get().strip()
            ao_ok(prot.get() + host.get().strip() + (f":{pt}" if pt else ""))
            win.fechar()
        b = tk.Frame(win.corpo, bg=CARD)
        b.pack(anchor="e")
        Botao(b, "Cancelar", win.fechar, "secundario", bg=CARD).pack(side="left", padx=6)
        Botao(b, "Abrir", ok, "primario", bg=CARD).pack(side="left")

    # ---------- apps http ----------
    def _apps_carregar(self):
        navs = navegadores_instalados()
        self.app_navs = navs
        self.app_nav["values"] = list(navs) or ["Nenhum navegador"]
        if self.app_nav.get() not in navs:
            self.app_nav.set(next(iter(navs), "Nenhum navegador"))
        self.app_origens = ler_origens(navs[self.app_nav.get()]) if navs else []
        self._apps_desenhar()

    def _apps_desenhar(self):
        for w in self.app_lista.winfo_children():
            w.destroy()
        self.app_titulo.config(text=f"Endereços liberados ({len(self.app_origens)})")
        if not self.app_origens:
            rotulo(self.app_lista, "Nenhum endereço ainda. Adicione acima e clique em Salvar.",
                   10, FRACO).pack(anchor="w", pady=10)
            return
        for i, o in enumerate(self.app_origens):
            if i:
                tk.Frame(self.app_lista, bg=LINHA, height=1).pack(fill="x")
            ln = tk.Frame(self.app_lista, bg=CARD)
            ln.pack(fill="x", pady=6)
            seguro = o.startswith("https://")
            tk.Label(ln, text="🔒" if seguro else "🔓", bg=CARD, fg=VERDE if seguro else AMARELO,
                     font=(FONTE, 11)).pack(side="left")
            tk.Label(ln, text=o, bg=CARD, fg=TXT, font=("Monospace", 10)).pack(side="left", padx=10)
            Botao(ln, "Remover", lambda x=o: self._apps_rem(x), "fantasma", bg=CARD, altura=28).pack(side="right")
            Botao(ln, "Abrir", lambda x=o: webbrowser.open(x), "fantasma", bg=CARD, altura=28).pack(side="right", padx=4)

    def _apps_host_escolhido(self, _=None):
        if self.app_host.get().endswith(".ts.net"):
            self.app_prot.set("https://")
            self.app_porta.entry.delete(0, "end")

    def _apps_add(self):
        host = self.app_host.get().strip()
        host = host.split("(")[-1].rstrip(")") if "(" in host else host
        prot = self.app_prot.get()
        if host.startswith(("http://", "https://")):
            prot, host = host.split("//")[0] + "//", host.split("//", 1)[1]
        host = host.rstrip("/")
        if not host:
            self.toast("Escolha ou digite um endereço", AMARELO)
            return
        pt = self.app_porta.entry.get().strip()
        o = prot + host + (f":{pt}" if pt and ":" not in host else "")
        if o not in self.app_origens:
            self.app_origens.append(o)
            self._apps_desenhar()
            self.toast("Adicionado — clique em Salvar no navegador", AZUL)

    def _apps_rem(self, o):
        self.app_origens.remove(o)
        self._apps_desenhar()

    def _apps_salvar(self):
        navs = getattr(self, "app_navs", {})
        nome = self.app_nav.get()
        if nome not in navs:
            self.toast("Nenhum Chrome/Chromium/Brave/Edge encontrado", VERMELHO)
            return
        if chrome_rodando():
            win = self._dialogo("Fechar o navegador?")
            rotulo(win.corpo, "O navegador precisa estar fechado para gravar.\n"
                              "As abas voltam quando você abrir de novo.", 10, SUB,
                   justify="left").pack(anchor="w", pady=(0, 18))

            def fechar():
                win.fechar()
                subprocess.run(["pkill", "-TERM", "-x", PROC_NAV])
                self.after(2500, self._apps_salvar)
            b = tk.Frame(win.corpo, bg=CARD)
            b.pack(anchor="e")
            Botao(b, "Cancelar", win.fechar, "secundario", bg=CARD).pack(side="left", padx=6)
            Botao(b, "Fechar e salvar", fechar, "primario", bg=CARD).pack(side="left")
            return
        try:
            gravar_origens(navs[nome], self.app_origens)
            self.toast(f"✓  {nome}: {len(self.app_origens)} endereço(s) salvos. Pode abrir o navegador.", VERDE)
        except Exception as ex:
            self.toast(f"Erro ao gravar: {ex}", VERMELHO)

    # ---------- versao ----------
    @staticmethod
    def _v(txt):
        m = re.search(r"(\d+)\.(\d+)\.(\d+)", txt or "")
        return tuple(map(int, m.groups())) if m else None

    def verificar_versao(self):
        if not tem_tailscale():
            return

        def run():
            _, out, _ = rodar(["version", "--upstream"], timeout=20)
            local = up = None
            for l in out.splitlines():
                if l.strip().startswith("upstream:"):
                    up = self._v(l)
                elif local is None:
                    local = self._v(l)
            self.after(0, self.mostrar_versao, local, up)
        self.em_thread(run)

    def mostrar_versao(self, local, up):
        fmt = lambda v: ".".join(map(str, v)) if v else "?"
        if local and up and up > local:
            self.cfg_versao.config(text=f"Tailscale v{fmt(local)} → v{fmt(up)} disponível", fg=AMARELO)
            self.btn_update.set_texto(f"⬆  Atualizar para v{fmt(up)}")
            self.btn_update.pack(side="right", padx=(0, 8))
        else:
            self.cfg_versao.config(text=f"Tailscale v{fmt(local)} · atualizado" if local else "Tailscale —", fg=SUB)
            self.btn_update.pack_forget()
        if local:
            self.lbl_versao.config(text=f"Painel v{VERSAO_PAINEL} · Tailscale v{fmt(local)}")

    # ---------- login ----------
    def login(self):
        if self.login_ativo:
            return
        self.login_ativo = True
        self.lbl_qr.config(image="", text="Gerando...", width=28, height=13, fg="#334155")
        self.estado_antes_login = self.estado
        log(f"---- login (estado={self.estado}, ts={TS}, user={USUARIO}) ----")
        self.lbl_url.config(text="")
        self.ov.place(x=0, y=0, relwidth=1, relheight=1)
        self.ov.lift()

        def tentar(cmd):
            log("$ " + " ".join(cmd))
            self.saida_login = ""
            try:
                self.login_proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                                   stderr=subprocess.STDOUT, text=True)
            except FileNotFoundError as ex:
                self.saida_login = str(ex)
                return 1
            for linha in self.login_proc.stdout:
                self.saida_login += linha
                m = URL_RE.search(linha)
                if m:
                    self.after(0, self.mostrar_qr, m.group(0))
            rc = self.login_proc.wait()
            self.login_proc = None
            log(f"rc={rc} saida={self.saida_login.strip()[-400:]}")
            return rc

        def run_seguro():
            try:
                run()
            except Exception as ex:
                log(f"ERRO: {ex!r}")
                self.saida_login = f"Erro interno: {ex}"
                self.after(0, self.fim_login, 1)

        def run():
            if DEMO:
                self.after(0, self.mostrar_qr, "https://login.tailscale.com/a/demo123456")
                return
            cmd = [TS, "login", f"--operator={USUARIO}", "--timeout=600s"]
            rc = tentar(cmd)
            if rc != 0 and self.login_ativo and NEGADO.search(self.saida_login):
                # nesta versao o operator nao pode fazer login: o auxiliar roda como root
                # (sem senha pela regra polkit) e o painel le a URL da saida
                self.via_helper = True
                self.after(0, lambda: self.lbl_qr.config(text="Gerando QR..."))
                rc = tentar(["pkexec", HELPER, "login"])
                self.via_helper = False
                if rc == 127 or "Not authorized" in self.saida_login or "dismissed" in self.saida_login:
                    self.saida_login = ("Sem permissão para o auxiliar.\n"
                                        "Confira se seu usuário está no grupo sudo (comando: groups)\n"
                                        "e reinstale o pacote.")
            self.after(0, self.fim_login, rc)
        self.em_thread(run_seguro)

    def mostrar_qr(self, url):
        self.lbl_url.config(text=url)
        if TEM_QR:
            qr = qrcode.QRCode(border=0, box_size=8)
            qr.add_data(url)
            img = qr.make_image(fill_color="#0b0f14", back_color="white").resize((250, 250))
            self.qr_img = ImageTk.PhotoImage(img)
            self.lbl_qr.config(image=self.qr_img, text="", width=250, height=250)
        else:
            self.lbl_qr.config(text="python3-qrcode ausente\nuse o link abaixo")

    def fim_login(self, rc):
        if not self.login_ativo:
            return
        if rc == 0:
            self.fechar_overlay()
            self.toast("✓  Login concluído — conectado à rede", VERDE)
            self.atualizar()
            return
        ult = [l.strip() for l in getattr(self, "saida_login", "").splitlines() if l.strip()]
        msg = "\n".join(ult[-4:]) or "Login não concluído"
        self.lbl_qr.config(image="", width=34, height=13, fg=VERMELHO,
                           text="Não foi possível gerar o QR:\n\n" + msg[:300] +
                                f"\n\nDetalhes em ~/.cache/tailscale-painel.log", wraplength=260)
        self.login_ativo = False
        self.atualizar()

    def cancelar_login(self):
        self.login_ativo = False
        if getattr(self, "via_helper", False):
            self.em_thread(lambda: helper("cancel-login", timeout=20))
        if self.login_proc:
            try:
                self.login_proc.terminate()
            except Exception:
                pass
        self.fechar_overlay()

    def fechar_overlay(self):
        self.login_ativo = False
        self.ov.place_forget()

    # ---------- acoes gerais ----------
    def alternar(self):
        if self.estado in ("NeedsLogin", "NoState"):
            self.var_conectado.set(False)
            self.login()
        elif self.var_conectado.get():
            self.acao(["up"], "Conectado")
        else:
            self.acao(["down"], "Desconectado")

    def logout(self):
        win = self._dialogo("Sair da conta?")
        rotulo(win.corpo, "Esta máquina será desconectada da sua tailnet\n"
                          "e precisará entrar de novo.", 10, SUB, justify="left").pack(anchor="w", pady=(0, 18))
        b = tk.Frame(win.corpo, bg=CARD)
        b.pack(anchor="e")
        Botao(b, "Cancelar", win.fechar, "secundario", bg=CARD).pack(side="left", padx=6)
        Botao(b, "Sair da conta", lambda: (win.fechar(), self.sair()), "perigo", bg=CARD).pack(side="left")

    def sair(self):
        self.toast("Saindo da conta...", AMARELO)

        def run():
            rc, out = rodar_acao(["logout"])
            # confere o estado real depois do logout
            time.sleep(1.5)
            d = status_json()
            estado = (d or {}).get("BackendState", "")
            ok = rc == 0 or estado in ("NeedsLogin", "NoState")
            self.after(0, self.toast, "✓  Você saiu da conta" if ok else
                       "Não saiu: " + ((out.splitlines() or ["erro"])[-1]), VERDE if ok else VERMELHO)
            self.after(0, self.mostrar, d)
            if ok:
                self.after(0, self.ir, "geral")
        self.em_thread(run)

    def set_opcao(self, flag, var):
        self.acao(["set", f"{flag}={'true' if var.get() else 'false'}"], "Opção aplicada")

    def set_exit(self, _=None):
        v = self.cb_exit.get()
        ip = "" if v == "Nenhum" else v.split("(")[-1].rstrip(")")
        args = ["set", f"--exit-node={ip}"] + (["--exit-node-allow-lan-access=true"] if ip else [])
        self.acao(args, "Exit node alterado")

    def instalar(self):
        def run():
            self.after(0, self.toast, "Instalando/atualizando o Tailscale...", AMARELO, 60000)
            rc, saida = helper("install")
            global TS
            TS = achar_tailscale()
            ok = rc == 0
            self.after(0, self.toast, "✓  Tailscale na versão mais recente" if ok
                       else "Falha: " + (saida.splitlines() or ["?"])[-1], VERDE if ok else VERMELHO)
            self.after(500, self.verificar_versao)
            self.after(1000, self.atualizar)
        self.em_thread(run)


# ================= modo demonstracao (TSP_DEMO=1) =================
def demo_status():
    return {
        "BackendState": "Running",
        "CurrentTailnet": {"Name": "infodelfis2@gmail.com"},
        "Self": {"HostName": "ryzen-7", "DNSName": "ryzen-7.taildd496b.ts.net.", "OS": "linux",
                 "TailscaleIPs": ["100.102.182.82", "fd7a:115c:a1e0::1"], "UserID": 1, "Online": True},
        "User": {"1": {"LoginName": "infodelfis2@gmail.com"}},
        "Peer": {
            "a": {"HostName": "servrod", "DNSName": "servrod.taildd496b.ts.net.", "OS": "linux",
                  "TailscaleIPs": ["100.113.168.31", "fd7a:115c:a1e0::2"], "Online": True, "UserID": 1,
                  "ExitNodeOption": True},
            "b": {"HostName": "poco-f8-ultra", "DNSName": "poco-f8-ultra.taildd496b.ts.net.", "OS": "android",
                  "TailscaleIPs": ["100.122.56.49"], "Online": False, "UserID": 1,
                  "LastSeen": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 7300))},
            "c": {"HostName": "raspberry-pi", "DNSName": "raspberry-pi.taildd496b.ts.net.", "OS": "linux",
                  "TailscaleIPs": ["100.88.12.7"], "Online": True, "UserID": 1},
            "d": {"HostName": "notebook-loja", "DNSName": "notebook-loja.taildd496b.ts.net.", "OS": "windows",
                  "TailscaleIPs": ["100.95.40.18"], "Online": False, "UserID": 1,
                  "LastSeen": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(time.time() - 260000))},
        },
    }


def demo_rodar(args):
    if args[:1] == ["version"]:
        return 0, "1.106.4\n  upstream: 1.106.4\n", ""
    if args[:1] == ["ping"]:
        return 0, "pong from servrod (100.113.168.31) via 192.168.0.10:41641 in 12ms\n", ""
    return 0, "", ""


if __name__ == "__main__":
    app = Painel()
    if os.environ.get("TSP_SHOT"):  # gera prints das telas (desenvolvimento)
        def shot(pag, nome, extra=None):
            app.ir(pag)
            if extra:
                extra()
            app.update()
            subprocess.run(["import", "-window", "root", f"/tmp/shot_{nome}.png"])
        def seq():
            shot("geral", "geral")
            def sel():
                app.tree.selection_set(app.tree.get_children()[1]); app.update(); app.ping_sel()
                app.update(); time.sleep(0.3); app.update()
            shot("maquinas", "maquinas", sel)
            def apps():
                app.app_origens = ["http://100.113.168.31:8097", "https://servrod.taildd496b.ts.net"]
                app._apps_desenhar()
            shot("apps", "apps", apps)
            shot("config", "config")
            shot("geral", "login", lambda: (app.login(), app.update(), time.sleep(0.3), app.update()))
            app.destroy()
        app.after(2500, seq)
    app.mainloop()
