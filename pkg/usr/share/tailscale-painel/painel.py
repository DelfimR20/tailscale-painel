#!/usr/bin/env python3
"""Tailscale Painel v2 - controle grafico do Tailscale (Zorin/Ubuntu)."""
import json
import os
import re
import shutil
import subprocess
import threading
import tkinter as tk
import webbrowser
from tkinter import ttk

try:
    import qrcode
    from PIL import ImageTk
    TEM_QR = True
except ImportError:
    TEM_QR = False

USUARIO = os.environ.get("USER") or os.getlogin()
URL_RE = re.compile(r"https://login\.tailscale\.com/\S+")

# ---------- paleta ----------
BG = "#0f1419"
CARD = "#1a2129"
CARD2 = "#222b35"
BORDA = "#2c3640"
TXT = "#e6edf3"
SUB = "#8b98a5"
AZUL = "#4c8dff"
VERDE = "#3fb950"
AMARELO = "#d29922"
VERMELHO = "#f85149"
FONTE = "Ubuntu" if "Ubuntu" in os.popen("fc-list : family 2>/dev/null").read() else "Sans"


def achar_tailscale():
    """Acha o binario mesmo fora do PATH (snap, pkexec usa PATH minimo)."""
    for c in ["/usr/bin/tailscale", "/usr/sbin/tailscale", shutil.which("tailscale"),
              "/snap/bin/tailscale", "/usr/local/bin/tailscale"]:
        if c and os.path.exists(c):
            return c
    return None


TS = achar_tailscale()


def tem_tailscale():
    global TS
    TS = TS or achar_tailscale()
    return TS is not None


def rodar(args, root=False, timeout=60):
    cmd = (["pkexec"] if root else []) + [TS or "tailscale"] + args
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
    except subprocess.TimeoutExpired:
        return 1, "", "Tempo esgotado"
    return p.returncode, p.stdout, p.stderr


def rodar_acao(args):
    """Tenta como usuario; se negar permissao, repete com pkexec."""
    rc, out, err = rodar(args)
    if rc != 0 and re.search(r"access denied|permission|operator|root", err, re.I):
        rc, out, err = rodar(args, root=True)
    return rc, (out + err).strip()


def status_json():
    """Le o status SO do stdout (avisos vao para stderr e quebravam o JSON)."""
    rc, out, _ = rodar(["status", "--json"], timeout=15)
    try:
        return json.loads(out[out.index("{"):])
    except Exception:
        return None


# ---------- Chrome: origens HTTP tratadas como seguras ----------
FLAG = "unsafely-treat-insecure-origin-as-secure"
HOME = os.path.expanduser("~")
NAVEGADORES = {
    "Google Chrome": f"{HOME}/.config/google-chrome/Local State",
    "Chromium": f"{HOME}/.config/chromium/Local State",
    "Chromium (snap)": f"{HOME}/snap/chromium/common/chromium/Local State",
    "Brave": f"{HOME}/.config/BraveSoftware/Brave-Browser/Local State",
    "Edge": f"{HOME}/.config/microsoft-edge/Local State",
}


def navegadores_instalados():
    return {n: c for n, c in NAVEGADORES.items() if os.path.exists(c)}


def chrome_rodando():
    r = subprocess.run(["pgrep", "-x", "chrome|chromium|chromium-browse|brave|msedge"],
                       capture_output=True)
    return r.returncode == 0


def ler_origens(caminho):
    try:
        d = json.load(open(caminho))
        txt = d.get("browser", {}).get("enabled_labs_experiments_origin_lists", {}).get(FLAG, "")
        return [o.strip() for o in txt.split(",") if o.strip()]
    except Exception:
        return []


def gravar_origens(caminho, origens):
    d = json.load(open(caminho))
    b = d.setdefault("browser", {})
    exps = [e for e in b.get("enabled_labs_experiments", []) if not e.startswith(FLAG)]
    listas = b.setdefault("enabled_labs_experiments_origin_lists", {})
    if origens:
        exps.append(FLAG)
        listas[FLAG] = ",".join(origens)
    else:
        listas.pop(FLAG, None)
    b["enabled_labs_experiments"] = exps
    shutil.copy2(caminho, caminho + ".bak-painel")
    tmp = caminho + ".tmp"
    json.dump(d, open(tmp, "w"))
    os.replace(tmp, caminho)


def normalizar(o):
    o = o.strip().rstrip("/")
    if not o:
        return ""
    if not o.startswith(("http://", "https://")):
        o = "http://" + o
    return o


# ---------- widgets ----------
class Botao(tk.Label):
    def __init__(self, master, texto, cmd, cor=CARD2, fg=TXT, hover=None, **kw):
        super().__init__(master, text=texto, bg=cor, fg=fg, cursor="hand2",
                         font=(FONTE, 10, "bold"), padx=14, pady=8, **kw)
        self.cor, self.hover = cor, hover or self._clarear(cor)
        self.bind("<Button-1>", lambda e: cmd())
        self.bind("<Enter>", lambda e: self.config(bg=self.hover))
        self.bind("<Leave>", lambda e: self.config(bg=self.cor))

    @staticmethod
    def _clarear(c):
        r, g, b = (int(c[i:i + 2], 16) for i in (1, 3, 5))
        return "#%02x%02x%02x" % tuple(min(255, int(x * 1.25 + 12)) for x in (r, g, b))


def card(master, **kw):
    return tk.Frame(master, bg=CARD, highlightbackground=BORDA, highlightthickness=1, **kw)


class Painel(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Tailscale Painel")
        self.geometry("900x640")
        self.minsize(780, 560)
        self.configure(bg=BG)
        self.meu_ip = ""
        self.qr_img = None
        self.login_proc = None
        self._estilo()
        self._montar()

        if not tem_tailscale():
            self.set_status("Tailscale não instalado", VERMELHO)
            self.toast("Clique em Instalar Tailscale", AMARELO)
            self.btn_instalar.pack(side="right", padx=(8, 0))
        self.atualizar()
        self.verificar_versao()
        self.after(5000, self.auto_atualizar)

    # ---------- layout ----------
    def _estilo(self):
        s = ttk.Style(self)
        s.theme_use("clam")
        s.configure("T.Treeview", background=CARD, fieldbackground=CARD, foreground=TXT,
                    rowheight=30, borderwidth=0, font=(FONTE, 10))
        s.configure("T.Treeview.Heading", background=CARD2, foreground=SUB, relief="flat",
                    font=(FONTE, 9, "bold"), padding=6)
        s.map("T.Treeview", background=[("selected", "#24406e")])
        s.map("T.Treeview.Heading", background=[("active", CARD2)])
        s.configure("T.TCombobox", fieldbackground=CARD2, background=CARD2, foreground=TXT,
                    arrowcolor=TXT, bordercolor=BORDA, lightcolor=CARD2, darkcolor=CARD2)
        s.map("T.TCombobox", fieldbackground=[("readonly", CARD2)], foreground=[("readonly", TXT)])
        self.option_add("*TCombobox*Listbox.background", CARD2)
        self.option_add("*TCombobox*Listbox.foreground", TXT)
        self.option_add("*TCombobox*Listbox.selectBackground", AZUL)
        s.configure("Vertical.TScrollbar", background=CARD2, troughcolor=CARD, bordercolor=CARD,
                    arrowcolor=SUB)

    def _montar(self):
        # cabecalho
        topo = tk.Frame(self, bg=BG)
        topo.pack(fill="x", padx=20, pady=(18, 10))
        logo = tk.Canvas(topo, width=34, height=34, bg=BG, highlightthickness=0)
        for i in range(3):
            for j in range(3):
                cor = TXT if (i == 1 or (j == 1 and i == 2)) else "#3a444e"
                logo.create_oval(3 + j * 11, 3 + i * 11, 11 + j * 11, 11 + i * 11, fill=cor, outline="")
        logo.pack(side="left")
        tit = tk.Frame(topo, bg=BG)
        tit.pack(side="left", padx=10)
        tk.Label(tit, text="Tailscale Painel", bg=BG, fg=TXT, font=(FONTE, 17, "bold")).pack(anchor="w")
        self.lbl_sub = tk.Label(tit, text="Rede privada", bg=BG, fg=SUB, font=(FONTE, 9))
        self.lbl_sub.pack(anchor="w")

        self.pill = tk.Label(topo, text="  ●  Verificando...  ", bg=CARD2, fg=SUB,
                             font=(FONTE, 10, "bold"), pady=6)
        self.pill.pack(side="right")
        self.btn_instalar = Botao(topo, "Instalar Tailscale", self.instalar, cor=AZUL)
        self.btn_update = Botao(topo, "⬆ Atualizar Tailscale", self.instalar, cor="#8a5a00")
        self.lbl_ver = tk.Label(topo, text="", bg=BG, fg=SUB, font=(FONTE, 9))
        self.lbl_ver.pack(side="right", padx=12)

        # cards de informacao
        info = tk.Frame(self, bg=BG)
        info.pack(fill="x", padx=20)
        self.inf = {}
        for i, (k, t) in enumerate([("host", "ESTA MÁQUINA"), ("ip", "IP TAILSCALE"),
                                    ("conta", "CONTA"), ("rede", "DISPOSITIVOS")]):
            c = card(info)
            c.grid(row=0, column=i, sticky="nsew", padx=(0 if i == 0 else 10, 0))
            info.columnconfigure(i, weight=1)
            tk.Label(c, text=t, bg=CARD, fg=SUB, font=(FONTE, 8, "bold")).pack(anchor="w", padx=14, pady=(12, 2))
            lb = tk.Label(c, text="—", bg=CARD, fg=TXT, font=(FONTE, 12, "bold"), anchor="w")
            lb.pack(anchor="w", fill="x", padx=14, pady=(0, 12))
            self.inf[k] = lb
        self.inf["ip"].config(cursor="hand2", fg=AZUL)
        self.inf["ip"].bind("<Button-1>", lambda e: self.copiar(self.meu_ip))

        # barra de acoes
        barra = tk.Frame(self, bg=BG)
        barra.pack(fill="x", padx=20, pady=14)
        self.btn_login = Botao(barra, "Entrar com QR", self.login, cor=AZUL)
        self.btn_login.pack(side="left")
        self.btn_conn = Botao(barra, "Conectar", self.alternar)
        self.btn_conn.pack(side="left", padx=8)
        Botao(barra, "Painel Web", lambda: webbrowser.open(
            "https://login.tailscale.com/admin/machines")).pack(side="left")
        Botao(barra, "🔓 Liberar HTTP no Chrome", self.janela_chrome).pack(side="left", padx=8)
        Botao(barra, "Sair da conta", self.logout, fg=VERMELHO).pack(side="right")
        Botao(barra, "⟳", self.atualizar).pack(side="right", padx=8)

        # opcoes
        op = card(self)
        op.pack(fill="x", padx=20)
        self.var_ssh = tk.BooleanVar()
        self.var_dns = tk.BooleanVar(value=True)
        self.var_rotas = tk.BooleanVar()
        for txt, var, flag in [("Tailscale SSH", self.var_ssh, "--ssh"),
                               ("Aceitar DNS", self.var_dns, "--accept-dns"),
                               ("Aceitar rotas", self.var_rotas, "--accept-routes")]:
            tk.Checkbutton(op, text=txt, variable=var, bg=CARD, fg=TXT, selectcolor=CARD2,
                           activebackground=CARD, activeforeground=TXT, font=(FONTE, 10),
                           highlightthickness=0, bd=0,
                           command=lambda f=flag, v=var: self.set_opcao(f, v)
                           ).pack(side="left", padx=12, pady=10)
        self.cb_exit = ttk.Combobox(op, width=26, state="readonly", style="T.TCombobox")
        self.cb_exit.pack(side="right", padx=12)
        self.cb_exit.bind("<<ComboboxSelected>>", self.set_exit)
        tk.Label(op, text="Exit node", bg=CARD, fg=SUB, font=(FONTE, 10)).pack(side="right")

        # lista de maquinas
        lista = card(self)
        lista.pack(fill="both", expand=True, padx=20, pady=14)
        cab = tk.Frame(lista, bg=CARD)
        cab.pack(fill="x", padx=14, pady=(10, 6))
        tk.Label(cab, text="Máquinas na rede", bg=CARD, fg=TXT, font=(FONTE, 11, "bold")).pack(side="left")
        tk.Label(cab, text="duplo clique copia o IP", bg=CARD, fg=SUB, font=(FONTE, 9)).pack(side="right")
        cols = ("st", "nome", "ip", "so", "visto")
        self.tree = ttk.Treeview(lista, columns=cols, show="headings", style="T.Treeview")
        for c, t, w, a in [("st", "", 34, "center"), ("nome", "DISPOSITIVO", 220, "w"),
                           ("ip", "IP", 130, "w"), ("so", "SISTEMA", 90, "w"),
                           ("visto", "STATUS", 150, "w")]:
            self.tree.heading(c, text=t, anchor=a)
            self.tree.column(c, width=w, anchor=a, stretch=c == "nome")
        self.tree.tag_configure("on", foreground=TXT)
        self.tree.tag_configure("off", foreground="#5d6873")
        self.tree.tag_configure("eu", foreground=AZUL)
        sb = ttk.Scrollbar(lista, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", pady=(0, 10), padx=(0, 6))
        self.tree.pack(fill="both", expand=True, padx=(14, 0), pady=(0, 14))
        self.tree.bind("<Double-1>", self.copiar_ip_peer)

        # rodape / toast
        self.lbl_toast = tk.Label(self, text="", bg=BG, fg=SUB, font=(FONTE, 9), anchor="w")
        self.lbl_toast.pack(fill="x", padx=20, pady=(0, 10))

        # overlay de login (QR)
        self.ov = tk.Frame(self, bg=BG)
        box = card(self.ov)
        box.place(relx=.5, rely=.5, anchor="center")
        tk.Label(box, text="Entrar no Tailscale", bg=CARD, fg=TXT,
                 font=(FONTE, 15, "bold")).pack(padx=40, pady=(24, 4))
        tk.Label(box, text="Escaneie com o celular ou abra o link no navegador",
                 bg=CARD, fg=SUB, font=(FONTE, 10)).pack()
        qrbox = tk.Frame(box, bg="white", padx=10, pady=10)
        qrbox.pack(pady=18)
        self.lbl_qr = tk.Label(qrbox, bg="white", text="Gerando...", fg="#333",
                               width=30, height=14)
        self.lbl_qr.pack()
        self.lbl_url = tk.Label(box, text="", bg=CARD, fg=AZUL, cursor="hand2",
                                font=(FONTE, 9), wraplength=320)
        self.lbl_url.pack(padx=20)
        self.lbl_url.bind("<Button-1>", lambda e: webbrowser.open(self.lbl_url.cget("text")))
        bb = tk.Frame(box, bg=CARD)
        bb.pack(pady=(14, 22))
        Botao(bb, "Abrir no navegador", lambda: webbrowser.open(self.lbl_url.cget("text")),
              cor=AZUL).pack(side="left", padx=4)
        Botao(bb, "Cancelar", self.cancelar_login).pack(side="left", padx=4)

    # ---------- util ----------
    def em_thread(self, fn):
        threading.Thread(target=fn, daemon=True).start()

    def toast(self, txt, cor=SUB):
        self.lbl_toast.config(text=txt, fg=cor)

    def set_status(self, txt, cor):
        self.pill.config(text=f"  ●  {txt}  ", fg=cor)

    def acao(self, args, msg=None):
        def run():
            self.after(0, self.toast, msg or "Executando...", SUB)
            rc, out = rodar_acao(args)
            self.after(0, self.toast, ("✓ " + (msg or "Feito")) if rc == 0
                       else "✗ " + (out.splitlines() or ["erro"])[-1], VERDE if rc == 0 else VERMELHO)
            self.after(400, self.atualizar)
        self.em_thread(run)

    def copiar(self, txt):
        if txt:
            self.clipboard_clear()
            self.clipboard_append(txt)
            self.toast(f"✓ Copiado: {txt}", VERDE)

    # ---------- status ----------
    def auto_atualizar(self):
        self.atualizar()
        self.after(3000 if self.login_proc else 8000, self.auto_atualizar)

    def atualizar(self):
        if not tem_tailscale():
            return
        self.em_thread(lambda: (lambda d: self.after(0, self.mostrar, d))(status_json()))

    def mostrar(self, d):
        if tem_tailscale():
            self.btn_instalar.pack_forget()
        if not d:
            self.set_status("Serviço parado", VERMELHO)
            return
        estado = d.get("BackendState", "?")
        mapa = {"Running": ("Conectado", VERDE), "Stopped": ("Desconectado", AMARELO),
                "NeedsLogin": ("Precisa login", VERMELHO), "Starting": ("Iniciando", AMARELO),
                "NeedsMachineAuth": ("Aguardando aprovação", AMARELO)}
        self.set_status(*mapa.get(estado, (estado, SUB)))
        self.estado = estado
        self.btn_conn.config(text="Desconectar" if estado == "Running" else "Conectar")
        self.btn_login.cor = AZUL if estado in ("NeedsLogin", "NoState") else CARD2
        self.btn_login.config(bg=self.btn_login.cor)

        # login concluido -> volta para tela principal
        if estado == "Running" and self.ov.winfo_ismapped():
            self.fechar_overlay()
            self.toast("✓ Login concluído, conectado à rede", VERDE)

        eu = d.get("Self") or {}
        ips = eu.get("TailscaleIPs") or []
        self.meu_ip = next((i for i in ips if "." in i), ips[0] if ips else "")
        usuarios = d.get("User") or {}
        conta = (usuarios.get(str(eu.get("UserID"))) or {}).get("LoginName", "—")
        peers = list((d.get("Peer") or {}).values())
        online = sum(1 for p in peers if p.get("Online"))
        self.inf["host"].config(text=eu.get("HostName", "—"))
        self.inf["ip"].config(text=self.meu_ip or "—")
        self.inf["conta"].config(text=conta)
        self.inf["rede"].config(text=f"{online} online / {len(peers)}")
        self.lbl_sub.config(text=(d.get("CurrentTailnet") or {}).get("Name") or "Rede privada")

        sel = self.tree.selection()
        sel_ip = self.tree.item(sel[0])["values"][2] if sel else None
        self.tree.delete(*self.tree.get_children())
        if eu:
            self.tree.insert("", "end", values=("●", (eu.get("HostName") or "") + "  (esta)",
                                                self.meu_ip, eu.get("OS", ""), "esta máquina"), tags=("eu",))
        self.dns_nomes = []
        for x in [eu] + peers:
            dn = (x.get("DNSName") or "").rstrip(".")
            if dn:
                self.dns_nomes.append(dn)
        exits, atual = ["(nenhum)"], "(nenhum)"
        for p in sorted(peers, key=lambda p: (not p.get("Online"), (p.get("HostName") or "").lower())):
            pip = next((i for i in p.get("TailscaleIPs") or [] if "." in i), "")
            nome = p.get("HostName") or (p.get("DNSName") or "?").split(".")[0]
            on = p.get("Online")
            visto = "online" if on else "offline"
            if not on and p.get("LastSeen", "").startswith("20"):
                visto = "visto " + p["LastSeen"][:10]
            iid = self.tree.insert("", "end", values=("●" if on else "○", nome, pip, p.get("OS", ""), visto),
                                   tags=("on" if on else "off",))
            if pip == sel_ip:
                self.tree.selection_set(iid)
            if p.get("ExitNodeOption"):
                exits.append(f"{nome} ({pip})")
            if p.get("ExitNode"):
                atual = f"{nome} ({pip})"
        self.cb_exit["values"] = exits
        self.cb_exit.set(atual)

    # ---------- login ----------
    def login(self):
        if self.login_proc:
            return
        self.lbl_qr.config(image="", text="Gerando...")
        self.lbl_url.config(text="")
        self.ov.place(x=0, y=0, relwidth=1, relheight=1)
        self.ov.lift()

        def tentar(cmd):
            self.saida_login = ""
            self.login_proc = subprocess.Popen(cmd, stdout=subprocess.PIPE,
                                               stderr=subprocess.STDOUT, text=True)
            for linha in self.login_proc.stdout:
                self.saida_login += linha
                m = URL_RE.search(linha)
                if m:
                    self.after(0, self.mostrar_qr, m.group(0))
            rc = self.login_proc.wait()
            self.login_proc = None
            return rc

        def run():
            # 1) sem senha (funciona quando o usuario ja e operator)
            rc = tentar([TS, "login", "--timeout=600s"])
            negado = re.search(r"access denied|permission|operator|root", self.saida_login, re.I)
            # 2) com janela de senha (pkexec)
            if rc != 0 and negado:
                tentar(["pkexec", TS, "set", f"--operator={USUARIO}"])
                rc = tentar([TS, "login", "--timeout=600s"])
                if rc != 0:
                    rc = tentar(["pkexec", TS, "login", "--timeout=600s"])
                # 3) janela cancelada/ausente -> terminal com sudo
                if rc != 0 and re.search(r"dismissed|not authorized|authentication agent",
                                         self.saida_login, re.I):
                    if self.terminal_sudo(f"{TS} set --operator={USUARIO}; {TS} login --qr"):
                        self.after(0, self.lbl_qr.config, {"image": "", "text":
                                   "Digite a senha no terminal\nque abriu e escaneie o QR de lá.\n\nEsta tela fecha sozinha\nquando conectar."})
                        self.login_proc = True  # mantém atualização rápida
                        for _ in range(200):
                            threading.Event().wait(3)
                            d = status_json()
                            if d and d.get("BackendState") == "Running":
                                break
                        self.login_proc = None
                        self.after(0, self.fim_login, 0)
                        return
            self.after(0, self.fim_login, rc)
        self.em_thread(run)

    def mostrar_qr(self, url):
        self.lbl_url.config(text=url)
        if TEM_QR:
            qr = qrcode.QRCode(border=1, box_size=8)
            qr.add_data(url)
            img = qr.make_image(fill_color="#0f1419", back_color="white").resize((260, 260))
            self.qr_img = ImageTk.PhotoImage(img)
            self.lbl_qr.config(image=self.qr_img, text="", width=260, height=260)
        else:
            self.lbl_qr.config(text="python3-qrcode ausente\nuse o link abaixo")

    def fim_login(self, rc):
        self.fechar_overlay()
        if rc == 0:
            self.toast("✓ Login concluído, conectado à rede", VERDE)
        elif rc not in (-15, 126, 127):
            ult = [l for l in getattr(self, "saida_login", "").splitlines() if l.strip()]
            self.toast("✗ " + (ult[-1] if ult else "Login não concluído"), VERMELHO)
        self.atualizar()

    def cancelar_login(self):
        if self.login_proc:
            try:
                subprocess.run(["pkill", "-f", "tailscale (up|login) "])
                if hasattr(self.login_proc, "terminate"):
                    self.login_proc.terminate()
            except Exception:
                pass
        self.fechar_overlay()

    def fechar_overlay(self):
        self.ov.place_forget()

    # ---------- acoes ----------
    def alternar(self):
        if getattr(self, "estado", "") == "Running":
            self.acao(["down"], "Desconectado")
        elif getattr(self, "estado", "") in ("NeedsLogin", "NoState"):
            self.login()
        else:
            self.acao(["up"], "Conectado")

    def logout(self):
        win = tk.Toplevel(self, bg=CARD, padx=24, pady=20)
        win.title("Sair")
        win.transient(self)
        win.grab_set()
        tk.Label(win, text="Sair da conta Tailscale nesta máquina?", bg=CARD, fg=TXT,
                 font=(FONTE, 11)).pack(pady=(0, 16))
        f = tk.Frame(win, bg=CARD)
        f.pack()
        Botao(f, "Sair", lambda: (win.destroy(), self.acao(["logout"], "Saiu da conta")),
              cor="#8b2a26").pack(side="left", padx=4)
        Botao(f, "Cancelar", win.destroy).pack(side="left", padx=4)

    def set_opcao(self, flag, var):
        self.acao(["set", f"{flag}={'true' if var.get() else 'false'}"], "Opção aplicada")

    def set_exit(self, _=None):
        v = self.cb_exit.get()
        ip = "" if v == "(nenhum)" else v.split("(")[-1].rstrip(")")
        args = ["set", f"--exit-node={ip}"] + (["--exit-node-allow-lan-access=true"] if ip else [])
        self.acao(args, "Exit node alterado")

    def janela_chrome(self):
        navs = navegadores_instalados()
        if not navs:
            self.toast("✗ Nenhum Chrome/Chromium/Brave/Edge encontrado", VERMELHO)
            return
        win = tk.Toplevel(self, bg=CARD, padx=22, pady=18)
        win.title("Liberar HTTP no Chrome")
        win.transient(self)
        win.geometry("560x520")
        tk.Label(win, text="Endereços HTTP tratados como seguros", bg=CARD, fg=TXT,
                 font=(FONTE, 13, "bold")).pack(anchor="w")
        tk.Label(win, text="Libera câmera, GPS, microfone etc. em apps http:// da rede Tailscale\n"
                           "(o mesmo que chrome://flags → Insecure origins treated as secure)",
                 bg=CARD, fg=SUB, font=(FONTE, 9), justify="left").pack(anchor="w", pady=(2, 12))

        # navegador
        lin = tk.Frame(win, bg=CARD); lin.pack(fill="x")
        tk.Label(lin, text="Navegador", bg=CARD, fg=SUB, font=(FONTE, 10)).pack(side="left")
        cb = ttk.Combobox(lin, values=list(navs), state="readonly", style="T.TCombobox", width=24)
        cb.set(list(navs)[0]); cb.pack(side="left", padx=8)

        # adicionar
        sel = self.tree.selection()
        ip_sel = self.tree.item(sel[0])["values"][2] if sel else ""
        tk.Label(win, text="Protocolo · IP ou nome .ts.net · porta (vazia = padrão)",
                 bg=CARD, fg=SUB, font=(FONTE, 9)).pack(anchor="w", pady=(12, 0))
        add = tk.Frame(win, bg=CARD); add.pack(fill="x", pady=(4, 12))
        prot = ttk.Combobox(add, values=["http://", "https://"], width=8, state="readonly",
                            style="T.TCombobox")
        prot.set("http://"); prot.pack(side="left")
        maquinas = [f"{v[1]} ({v[2]})" for v in (self.tree.item(i)["values"]
                    for i in self.tree.get_children()) if v[2]]
        maquinas += getattr(self, "dns_nomes", [])
        e_ip = ttk.Combobox(add, values=maquinas, width=30, style="T.TCombobox")
        e_ip.set(ip_sel); e_ip.pack(side="left", padx=6)
        tk.Label(add, text=":", bg=CARD, fg=SUB).pack(side="left")
        e_porta = tk.Entry(add, width=6, bg=CARD2, fg=TXT, insertbackground=TXT,
                           relief="flat", font=(FONTE, 10))
        e_porta.insert(0, "8097"); e_porta.pack(side="left", padx=6, ipady=4)

        lista = tk.Listbox(win, bg=CARD2, fg=TXT, selectbackground=AZUL, relief="flat",
                           font=("Monospace", 10), height=10, highlightthickness=0)
        lista.pack(fill="both", expand=True)

        def carregar(_=None):
            lista.delete(0, "end")
            for o in ler_origens(navs[cb.get()]):
                lista.insert("end", o)
        cb.bind("<<ComboboxSelected>>", carregar)
        carregar()

        def escolher(_=None):
            v = e_ip.get()
            if v.endswith(".ts.net"):
                prot.set("https://"); e_porta.delete(0, "end")
        e_ip.bind("<<ComboboxSelected>>", escolher)

        def adicionar():
            host = e_ip.get().strip()
            host = host.split("(")[-1].rstrip(")") if "(" in host else host
            p_ = prot.get()
            if host.startswith(("http://", "https://")):
                p_, host = host.split("//")[0] + "//", host.split("//", 1)[1]
            host = host.rstrip("/")
            porta = e_porta.get().strip()
            if not host:
                return
            o = p_ + host + (f":{porta}" if porta and ":" not in host else "")
            if o and o not in lista.get(0, "end"):
                lista.insert("end", o)
        Botao(add, "+ Adicionar", adicionar, cor=AZUL).pack(side="left", padx=6)

        def aplicar():
            if chrome_rodando():
                win2 = tk.Toplevel(win, bg=CARD, padx=20, pady=16); win2.transient(win); win2.grab_set()
                tk.Label(win2, text="O navegador precisa estar fechado.\nFechar agora? (as abas voltam ao reabrir)",
                         bg=CARD, fg=TXT, font=(FONTE, 10)).pack(pady=(0, 12))
                f = tk.Frame(win2, bg=CARD); f.pack()

                def fechar_e_aplicar():
                    win2.destroy()
                    subprocess.run(["pkill", "-TERM", "-x", "chrome|chromium|chromium-browse|brave|msedge"])
                    self.after(2500, aplicar)
                Botao(f, "Fechar e aplicar", fechar_e_aplicar, cor=AZUL).pack(side="left", padx=4)
                Botao(f, "Cancelar", win2.destroy).pack(side="left", padx=4)
                return
            try:
                gravar_origens(navs[cb.get()], list(lista.get(0, "end")))
                self.toast(f"✓ {cb.get()}: {lista.size()} endereço(s) liberado(s). Abra o navegador.", VERDE)
                win.destroy()
            except Exception as ex:
                self.toast(f"✗ Erro ao gravar: {ex}", VERMELHO)

        rod = tk.Frame(win, bg=CARD); rod.pack(fill="x", pady=(12, 0))
        Botao(rod, "Remover selecionado", lambda: [lista.delete(i) for i in reversed(lista.curselection())]
              ).pack(side="left")
        Botao(rod, "Salvar", aplicar, cor=VERDE).pack(side="right")
        Botao(rod, "Abrir endereço", lambda: lista.curselection() and webbrowser.open(
            lista.get(lista.curselection()[0]))).pack(side="right", padx=8)

    def copiar_ip_peer(self, _):
        sel = self.tree.selection()
        if sel:
            self.copiar(self.tree.item(sel[0])["values"][2])

    @staticmethod
    def _v(txt):
        m = re.search(r"(\d+)\.(\d+)\.(\d+)", txt or "")
        return tuple(map(int, m.groups())) if m else None

    def verificar_versao(self):
        """Compara a versao local com a mais recente publicada."""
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
            self.lbl_ver.config(text=f"v{fmt(local)} → v{fmt(up)} disponível", fg=AMARELO)
            self.btn_update.pack(side="right", padx=(8, 0))
            self.toast(f"⚠ Atualização de segurança disponível: {fmt(up)}", AMARELO)
        else:
            self.lbl_ver.config(text=f"v{fmt(local)} · atualizado" if local else "", fg=SUB)
            self.btn_update.pack_forget()

    def terminal_sudo(self, comando):
        """Fallback: abre um terminal com sudo quando o pkexec falha."""
        for t in (["gnome-terminal", "--"], ["x-terminal-emulator", "-e"], ["xterm", "-e"]):
            if shutil.which(t[0]):
                sh = f"sudo {comando}; echo; read -p 'Pressione Enter para fechar...' x"
                subprocess.Popen(t + ["bash", "-c", sh])
                return True
        return False

    def instalar(self):
        def run():
            self.after(0, self.toast, "Instalando/atualizando Tailscale... (pede senha)", AMARELO)
            p = subprocess.run(["pkexec", "/usr/share/tailscale-painel/instalar-tailscale.sh"],
                               capture_output=True, text=True)
            ok = p.returncode == 0
            if not ok and re.search(r"dismissed|not authorized|No authentication agent",
                                    p.stdout + p.stderr, re.I):
                if self.terminal_sudo("/usr/share/tailscale-painel/instalar-tailscale.sh"):
                    self.after(0, self.toast, "Senha não confirmada na janela — continue no terminal que abriu", AMARELO)
                    for _ in range(60):
                        threading.Event().wait(5)
                        self.after(0, self.verificar_versao)
                    return
            self.after(0, self.toast, "✓ Tailscale na versão mais recente" if ok else "✗ Falha: " + ((p.stdout + p.stderr).strip().splitlines() or ["?"])[-1],
                       VERDE if ok else VERMELHO)
            if ok:
                global TS
                TS = achar_tailscale()
                self.after(0, self.btn_instalar.pack_forget)
                self.after(500, self.verificar_versao)
            self.after(1000, self.atualizar)
        self.em_thread(run)


if __name__ == "__main__":
    Painel().mainloop()
