"""Iniciador gráfico da Mesa. As rodadas continuam no processo do servidor."""

import argparse
from collections import deque
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
import sqlite3
import tkinter as tk
from tkinter import ttk
import webbrowser

from registro_iniciador import Registro
from servicos_iniciador import MODOS, abrir_servico, verificar


FUNDO, CARTAO, CONSOLE, BORDA = "#081420", "#102334", "#0b1926", "#284255"
TEXTO, SUAVE, TURQUESA = "#f0f6f8", "#a8bfd0", "#6ce5ca"
AMBAR, CORAL = "#f5c77d", "#ff9e9b"
TODAS = "Todas as origens"
NIVEIS = {"Todos os níveis": None, "Informação": "info", "Aviso": "aviso", "Erro": "erro"}
CORES = {"info": "#93bfd8", "aviso": AMBAR, "erro": CORAL}
ROTULOS = {"info": "INFO", "aviso": "AVISO", "erro": "ERRO"}


def rotulo(pai, texto, cor=SUAVE, tamanho=10, negrito=False, **opcoes):
    return tk.Label(pai, text=texto, fg=cor, bg=pai.cget("background"), anchor="w",
                    font=("Segoe UI", tamanho, "bold" if negrito else "normal"), **opcoes)


def botao(pai, texto, acao, principal=False):
    return tk.Button(pai, text=texto, command=acao, relief="flat", borderwidth=0,
                     bg=TURQUESA if principal else "#21394b", fg=FUNDO if principal else TEXTO,
                     activebackground="#a2efe0" if principal else "#345269",
                     activeforeground=FUNDO if principal else TEXTO, disabledforeground="#7c909c",
                     highlightthickness=1, highlightbackground=BORDA, highlightcolor=TURQUESA,
                     cursor="hand2", padx=14, pady=6, font=("Segoe UI", 10, "bold"))


def ler_painel(modo, iniciar, anteriores, ultima_sessao):
    # Disco e HTTP ficam fora da thread gráfica. Falha no log não oculta um servidor saudável.
    estado = (abrir_servico if iniciar else verificar)(modo)
    sessao = estado.get("sessao") or ultima_sessao
    if not estado["online"] and not sessao and not anteriores:
        return estado, [], ""
    try:
        linhas = Registro(modo, sessao=sessao).ler(anteriores=anteriores)
        erro_log = ""
    except (OSError, ValueError, sqlite3.Error) as erro:
        linhas, erro_log = [], f"Falha ao ler o registro local · {erro}"
    return estado, linhas, erro_log


class Painel:
    def __init__(self, janela, modo):
        self.janela = janela
        self.executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="mesa-iniciador")
        self.tarefa = self.proxima = self.timer = None
        self.versao = 0
        self.modo = modo
        self.sessoes = {}
        self.estado = {}
        self.registros = []
        self.locais = {nome: deque(maxlen=30) for nome in MODOS}
        self.exibidos = None
        self.erro_log = ""
        self.anterior = tk.BooleanVar(janela, False)
        self.origem = tk.StringVar(janela, TODAS)
        self.nivel = tk.StringVar(janela, next(iter(NIVEIS)))
        self.modo_nome = tk.StringVar(janela, MODOS[modo])

        janela.title("Mesa intradiária · Iniciador local")
        janela.configure(bg=FUNDO)
        self.icone = tk.PhotoImage(master=janela, width=32, height=32)
        for y in range(5, 27):
            deslocamento = (26 - y) // 2
            for x in (1, 9, 17):
                self.icone.put(TURQUESA, to=(x+deslocamento, y, x+deslocamento+4, y+1))
        self.icone_pequeno = self.icone.subsample(2)
        janela.iconphoto(True, self.icone, self.icone_pequeno)
        estilo = ttk.Style(janela)
        estilo.theme_use("clam")
        estilo.configure("TCombobox", padding=5, fieldbackground=CARTAO, background=CARTAO,
                         foreground=TEXTO, arrowcolor=TURQUESA, bordercolor=BORDA,
                         lightcolor=CARTAO, darkcolor=CARTAO)
        estilo.map("TCombobox", fieldbackground=[("readonly", CARTAO)],
                   foreground=[("readonly", TEXTO)], selectbackground=[("readonly", CARTAO)],
                   selectforeground=[("readonly", TEXTO)], bordercolor=[("focus", TURQUESA)])
        janela.option_add("*TCombobox*Listbox.background", CARTAO)
        janela.option_add("*TCombobox*Listbox.foreground", TEXTO)
        janela.option_add("*TCombobox*Listbox.selectBackground", "#305675")
        estilo.configure("Vertical.TScrollbar", background="#345269", troughcolor=CONSOLE,
                         bordercolor=CONSOLE, arrowcolor=TEXTO, lightcolor="#345269", darkcolor="#345269")
        janela.geometry("910x605")
        janela.minsize(720, 460)
        janela.protocol("WM_DELETE_WINDOW", self.fechar)
        janela.columnconfigure(0, weight=1)
        janela.rowconfigure(5, weight=1)
        self._cabecalho()
        self._cartoes()
        self._controles()
        self._console()
        self._registrar("Verificando o servidor local.")
        self._solicitar(iniciar=True)

    def _cabecalho(self):
        cab = tk.Frame(self.janela, bg=FUNDO)
        cab.grid(row=0, column=0, sticky="ew", padx=22, pady=(16, 12))
        cab.columnconfigure(0, weight=1)
        marca = tk.Frame(cab, bg=FUNDO)
        marca.grid(row=0, column=0, sticky="w")
        logo = tk.Canvas(marca, width=28, height=16, bg=FUNDO, highlightthickness=0)
        logo.pack(side="left", padx=(0, 7))
        for x in (0, 7, 14):
            logo.create_polygon(x, 16, x + 4, 16, x + 13, 0, x + 9, 0, fill=TURQUESA)
        rotulo(marca, "MESA INTRADIÁRIA · V8.1", TURQUESA, 9, True).pack(side="left")
        rotulo(cab, "Painel de inicialização", TEXTO, 22, True).grid(row=1, column=0, sticky="w")
        rotulo(cab, "Modo da Mesa").grid(row=0, column=1, sticky="w")
        self.seletor = ttk.Combobox(cab, state="readonly", values=tuple(MODOS.values()),
                                    textvariable=self.modo_nome, width=22, font=("Segoe UI", 10))
        self.seletor.grid(row=1, column=1, sticky="e")
        self.seletor.bind("<<ComboboxSelected>>", self._trocar)

    def _cartoes(self):
        faixa = tk.Frame(self.janela, bg=FUNDO)
        faixa.grid(row=1, column=0, sticky="ew", padx=22)
        for i, titulo in enumerate(("Servidor local", "Atividade da mesa")):
            faixa.columnconfigure(i, weight=1, uniform="cartao")
            caixa = tk.Frame(faixa, bg=CARTAO, highlightbackground=BORDA, highlightthickness=1,
                             padx=13, pady=8)
            caixa.grid(row=0, column=i, sticky="nsew", padx=(0, 5) if i == 0 else (5, 0))
            rotulo(caixa, titulo).pack(anchor="w")
            valor = rotulo(caixa, "Conectando…" if i == 0 else "Consultando…", TEXTO, 13, True)
            valor.pack(anchor="w", fill="x")
            detalhe = rotulo(caixa, " ", SUAVE, 9, justify="left", wraplength=320)
            detalhe.pack(anchor="w", fill="x")
            caixa.bind("<Configure>", lambda evento, d=detalhe: d.configure(wraplength=max(100, evento.width-32)))
            if i == 0:
                self.conexao, self.endereco = valor, detalhe
            else:
                self.atividade, self.fase = valor, detalhe

    def _controles(self):
        acoes = tk.Frame(self.janela, bg=FUNDO)
        acoes.grid(row=2, column=0, sticky="ew", padx=22, pady=(12, 13))
        self.abrir = botao(acoes, "Abrir painel", self._abrir, True)
        self.abrir.pack(side="left", padx=(0, 7))
        self.checar = botao(acoes, "Verificar conexão", self._verificar)
        self.checar.pack(side="left")
        self.contagem = rotulo(acoes, "", SUAVE, 9)
        self.contagem.pack(side="right")

    def _console(self):
        barra = tk.Frame(self.janela, bg=FUNDO)
        barra.grid(row=3, column=0, sticky="ew", padx=22, pady=(0, 6))
        rotulo(barra, "Registro de atividade", TEXTO, 14, True).pack(side="left")
        tk.Checkbutton(barra, text="Incluir sessões anteriores do servidor", command=self._historico,
                       variable=self.anterior, bg=FUNDO, fg=SUAVE, activebackground=FUNDO,
                       activeforeground=TEXTO, selectcolor=CARTAO, font=("Segoe UI", 10),
                       highlightcolor=TURQUESA).pack(side="right")
        filtros = tk.Frame(self.janela, bg=FUNDO)
        filtros.grid(row=4, column=0, sticky="ew", padx=22, pady=(0, 8))
        self.filtro_origem = ttk.Combobox(filtros, state="readonly", textvariable=self.origem,
                                          values=(TODAS,), width=19)
        nivel = ttk.Combobox(filtros, state="readonly", textvariable=self.nivel, values=tuple(NIVEIS), width=17)
        for combo in (self.filtro_origem, nivel):
            combo.pack(side="left", padx=(0, 8))
            combo.bind("<<ComboboxSelected>>", lambda _e: self._renderizar())

        quadro = tk.Frame(self.janela, bg=BORDA, padx=1, pady=1)
        quadro.grid(row=5, column=0, sticky="nsew", padx=22, pady=(0, 16))
        self.log = tk.Text(quadro, state="disabled", bg=CONSOLE, fg=TEXTO, relief="flat", wrap="word",
                           padx=11, pady=7, spacing1=3, font=("Consolas", 10), highlightthickness=0,
                           selectbackground="#305675", inactiveselectbackground="#305675")
        scroll = ttk.Scrollbar(quadro, command=self.log.yview)
        scroll.pack(side="right", fill="y")
        self.log.configure(yscrollcommand=scroll.set)
        self.log.pack(fill="both", expand=True)
        self.log.tag_configure("hora", foreground=SUAVE)
        self.log.tag_configure("origem", foreground=TURQUESA)
        self.log.tag_configure("vazio", foreground=SUAVE)
        for nome, cor in CORES.items():
            self.log.tag_configure(nome, foreground=cor)

    def _registrar(self, texto, nivel="info"):
        self.locais[self.modo].append(dict(hora=datetime.now().astimezone().isoformat(),
                                           origem="Iniciador", nivel=nivel, mensagem=texto))
        self._renderizar()

    def _renderizar(self):
        dados = sorted([*self.registros, *self.locais[self.modo]], key=lambda r: r["hora"])
        origens = {r["origem"] for r in dados}
        if self.origem.get() != TODAS:
            origens.add(self.origem.get())
        origens = sorted(origens, key=str.casefold)
        self.filtro_origem.configure(values=(TODAS, *origens))
        nivel = NIVEIS.get(self.nivel.get())
        exibidos = [r for r in dados if self.origem.get() in (TODAS, r["origem"])
                    and (not nivel or r["nivel"] == nivel)]
        vazio = "Nenhum evento corresponde aos filtros." if dados else "Aguardando eventos da Mesa."
        vazio = self.erro_log or vazio
        assinatura = (exibidos, self.anterior.get(), vazio if not exibidos else "")
        if assinatura == self.exibidos:
            return
        antes = self.exibidos
        self.exibidos = assinatura
        self.contagem.configure(text=f"{len(exibidos)} evento" + ("s" if len(exibidos) != 1 else ""))
        topo, fim = self.log.yview()
        self.log.configure(state="normal")
        # Ao acompanhar a cauda, apenas acrescente eventos. Uma pessoa lendo acima conserva a posição.
        anexar = bool(antes and antes[0] and antes[1] == assinatura[1] and
                      exibidos[:len(antes[0])] == antes[0])
        if not anexar:
            self.log.delete("1.0", "end")
        if not exibidos:
            self.log.insert("end", vazio, "vazio")
        primeiro = len(antes[0]) if anexar else 0
        for r in exibidos[primeiro:]:
            momento = datetime.fromisoformat(r["hora"]).astimezone()
            hora = momento.strftime("%d/%m %H:%M:%S" if self.anterior.get() else "%H:%M:%S")
            gravidade = r["nivel"]
            self.log.insert("end", f"{hora}  ", "hora")
            self.log.insert("end", f"{ROTULOS.get(gravidade, gravidade.upper()):<5}  ", gravidade)
            self.log.insert("end", f"{r['origem']:<10}  ", "origem")
            self.log.insert("end", r["mensagem"] + "\n")
        self.log.configure(state="disabled")
        if fim >= 0.99:
            self.log.see("end")
        elif not anexar:
            self.log.yview_moveto(topo)

    def _trocar(self, _evento=None):
        novo = next(chave for chave, rotulo_ in MODOS.items() if rotulo_ == self.modo_nome.get())
        if novo == self.modo:
            return
        self.modo, self.estado = novo, {}
        self.versao += 1
        self.proxima = None
        self.registros, self.erro_log = [], ""
        self.origem.set(TODAS)
        self.conexao.configure(text="Consultando…", fg=TEXTO)
        self.endereco.configure(text=" ")
        self.atividade.configure(text="Consultando…")
        self.fase.configure(text=" ")
        self._registrar("Consultando este modo.")
        self._solicitar()

    def _historico(self):
        self._solicitar()

    def _verificar(self):
        self._registrar("Verificação de conexão solicitada.")
        self._solicitar()

    def _abrir(self):
        self._solicitar(iniciar=True, abrir=True)

    def _solicitar(self, iniciar=False, abrir=False):
        pedido = (self.versao, self.modo, self.anterior.get(), iniciar, abrir)
        if self.tarefa is not None:
            if self.proxima and self.proxima[0] == self.versao:
                pedido = (*pedido[:3], iniciar or self.proxima[3], abrir or self.proxima[4])
            self.proxima = pedido
        else:
            self._executar(pedido)
        self._agendar(100)

    def _executar(self, pedido):
        versao, modo, anteriores, iniciar, abrir = pedido
        futuro = self.executor.submit(ler_painel, modo, iniciar, anteriores, self.sessoes.get(modo))
        self.tarefa = (versao, anteriores, iniciar, abrir, futuro)
        if iniciar or not self.estado:
            self.abrir.configure(state="disabled")

    def _agendar(self, espera):
        if self.timer is not None:
            self.janela.after_cancel(self.timer)
        self.timer = self.janela.after(espera, self._pulso)

    def _pulso(self):
        self.timer = None
        if self.tarefa is None:
            self._solicitar()
            return
        versao, anteriores, iniciar, abrir, futuro = self.tarefa
        if not futuro.done():
            self._agendar(120)
            return
        self.tarefa = None
        if versao == self.versao:
            try:
                estado, linhas, erro = futuro.result()
            except Exception as exc:
                estado, linhas, erro = dict(online=False, url="", detalhe=str(exc)), [], ""
            self._mostrar_estado(estado)
            if anteriores == self.anterior.get():
                if not erro:
                    self.registros = linhas
                if erro and erro != self.erro_log:
                    self._registrar(erro, "aviso")
                self.erro_log = erro
            if iniciar and not estado["online"]:
                self._registrar(estado.get("detalhe") or "O servidor não iniciou.", "erro")
            if abrir and estado["online"]:
                try:
                    if not webbrowser.open(estado["url"], new=2):
                        self._registrar("O navegador não abriu. Use o endereço do servidor local.", "aviso")
                except (OSError, webbrowser.Error):
                    self._registrar("O navegador não abriu. Use o endereço do servidor local.", "aviso")
            self._renderizar()
        if self.proxima:
            pedido, self.proxima = self.proxima, None
            self._executar(pedido)
        self._agendar(120 if self.tarefa else 2500)

    def _mostrar_estado(self, estado):
        online_antes = self.estado.get("online")
        self.estado = estado
        online = estado["online"]
        if online_antes is not None and online_antes != online:
            if online:
                self._registrar("Conexão com o servidor restabelecida.")
            else:
                self._registrar("Conexão com o servidor interrompida.", "aviso")
        if estado.get("sessao"):
            self.sessoes[self.modo] = estado["sessao"]
        self.conexao.configure(text="Disponível" if online else "Indisponível", fg=TURQUESA if online else AMBAR)
        self.endereco.configure(text=estado["url"] if online else estado.get("detalhe", ""))
        self.abrir.configure(text="Abrir painel" if online else "Iniciar e abrir painel", state="normal")
        detalhe = " "
        if not online:
            atividade = "Sem conexão"
        elif estado.get("ocupado") is True:
            atividade = "Em andamento"
            progresso = estado.get("progresso")
            fase = estado.get("fase") or "Processando"
            detalhe = f"{fase} · {progresso}%" if progresso is not None else fase
        elif estado.get("ocupado") is False:
            atividade = "Aguardando rodada"
            detalhe = estado.get("fase") or "Servidor pronto"
        else:
            atividade = "Sem informação de atividade"
        self.atividade.configure(text=atividade)
        self.fase.configure(text=detalhe)

    def fechar(self):
        if self.timer is not None:
            self.janela.after_cancel(self.timer)
        self.executor.shutdown(wait=False, cancel_futures=True)
        self.janela.destroy()


def main():
    op = argparse.ArgumentParser(description="Painel de inicialização da Mesa intradiária")
    op.add_argument("--modo", choices=tuple(MODOS), default="publico")
    args = op.parse_args()
    janela = tk.Tk()
    Painel(janela, args.modo)
    janela.mainloop()


if __name__ == "__main__":
    main()
