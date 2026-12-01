"""
VESTE+ | Loja de roupas (Flet + SQLite)

PRINCIPAIS FUNCIONALIDADES
--------------------------
1. Banco de dados SQLite: produtos, pedidos, itens do pedido e usuários.
2. Autenticação: login/cadastro de clientes, login de administrador e
   modo visitante (com senhas protegidas por hash PBKDF2 + salt).
3. Catálogo: busca por texto e filtro por categoria.
4. Carrinho: controle de quantidade respeitando o estoque.
5. Checkout: validação dos dados de entrega, escolha de pagamento,
   baixa automática de estoque e registro do pedido.
6. Pedidos: histórico do cliente e acompanhamento por linha do tempo.
   Administrador vê todos os pedidos, avança o status e AGORA PODE APAGAR pedidos.
7. Administração de produtos: cadastrar, editar e remover (CRUD).
8. Administração de usuários: cadastrar, editar e AGORA PODE EXCLUIR contas.
"""

import os
import re
import sqlite3
import hashlib
import secrets
from datetime import datetime
from pathlib import Path

import flet as ft


# ============================================================
# CONFIGURACOES
# ============================================================

APP_NAME = "VESTE+"
DB_PATH = Path(__file__).with_name("loja_roupas.db")

# Paleta de cores usada em todo o app
BG = "#F7F5F2"
SURFACE = "#FFFFFF"
DARK = "#20201F"
MUTED = "#77736E"
ACCENT = "#B66E4E"
ACCENT_DARK = "#8F4F35"
BORDER = "#E8E2DC"


# ============================================================
# BANCO DE DADOS SQLITE
# ============================================================

def conectar():
    """Abre uma conexão com o banco, com acesso por nome de coluna e chaves estrangeiras ativas
    (necessário para o ON DELETE CASCADE dos itens do pedido funcionar)."""
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def inicializar_banco():
    """Cria as tabelas, migra bancos antigos, cria o admin inicial e popula produtos de exemplo."""
    with conectar() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS produtos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                categoria TEXT NOT NULL,
                descricao TEXT DEFAULT '',
                preco REAL NOT NULL,
                estoque INTEGER NOT NULL DEFAULT 0,
                tamanhos TEXT DEFAULT 'P,M,G',
                cores TEXT DEFAULT 'Preto',
                imagem TEXT DEFAULT '',
                ativo INTEGER NOT NULL DEFAULT 1
            );

            CREATE TABLE IF NOT EXISTS pedidos (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                cliente TEXT NOT NULL,
                email TEXT NOT NULL,
                telefone TEXT NOT NULL,
                endereco TEXT NOT NULL,
                total REAL NOT NULL,
                status TEXT NOT NULL DEFAULT 'Recebido',
                data TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS itens_pedido (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                pedido_id INTEGER NOT NULL,
                produto_id INTEGER,
                nome_produto TEXT NOT NULL,
                tamanho TEXT NOT NULL,
                cor TEXT NOT NULL,
                quantidade INTEGER NOT NULL,
                preco_unitario REAL NOT NULL,
                FOREIGN KEY (pedido_id) REFERENCES pedidos(id) ON DELETE CASCADE,
                FOREIGN KEY (produto_id) REFERENCES produtos(id) ON DELETE SET NULL
            );

            CREATE TABLE IF NOT EXISTS usuarios (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                nome TEXT NOT NULL,
                usuario TEXT NOT NULL UNIQUE COLLATE NOCASE,
                senha_hash TEXT NOT NULL,
                tipo_acesso TEXT NOT NULL DEFAULT 'cliente'
                    CHECK (tipo_acesso IN ('cliente', 'admin')),
                ativo INTEGER NOT NULL DEFAULT 1,
                criado_em TEXT NOT NULL
            );
            """
        )

        # Migração: adiciona colunas novas em bancos já existentes.
        colunas = [c["name"] for c in conn.execute("PRAGMA table_info(pedidos)")]
        if "pagamento" not in colunas:
            conn.execute("ALTER TABLE pedidos ADD COLUMN pagamento TEXT NOT NULL DEFAULT 'Não informado'")
        if "usuario_id" not in colunas:
            conn.execute("ALTER TABLE pedidos ADD COLUMN usuario_id INTEGER")

        # Cria uma conta administrativa inicial somente se ainda não existir admin.
        total_admin = conn.execute(
            "SELECT COUNT(*) FROM usuarios WHERE tipo_acesso = 'admin'"
        ).fetchone()[0]
        if total_admin == 0:
            conn.execute(
                "INSERT INTO usuarios (nome, usuario, senha_hash, tipo_acesso, ativo, criado_em) VALUES (?, ?, ?, 'admin', 1, ?)",
                ("Administrador", "admin", gerar_hash_senha("admin123"), datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
            )

        # Popula o catálogo com produtos de exemplo na primeira execução.
        total = conn.execute("SELECT COUNT(*) FROM produtos").fetchone()[0]
        if total == 0:
            exemplos = [
                (
                    "Camiseta Essential", "Camisetas",
                    "Camiseta básica em algodão, confortável para o dia a dia.",
                    59.90, 25, "P,M,G,GG", "Branco,Preto,Bege",
                    "https://images.unsplash.com/photo-1521572163474-6864f9cf17ab?w=700"
                ),
                (
                    "Camisa Urban", "Camisas",
                    "Camisa casual de caimento moderno.",
                    99.90, 14, "P,M,G,GG", "Branco,Azul,Preto",
                    "https://images.unsplash.com/photo-1596755094514-f87e34085b2c?w=700"
                ),
                (
                    "Calça Jeans Reta", "Calças",
                    "Jeans de modelagem reta e lavagem clássica.",
                    149.90, 18, "36,38,40,42,44", "Azul,Preto",
                    "https://images.unsplash.com/photo-1542272604-787c3835535d?w=700"
                ),
                (
                    "Vestido Midi", "Vestidos",
                    "Vestido midi versátil para diferentes ocasiões.",
                    169.90, 10, "P,M,G", "Preto,Verde,Bege",
                    "https://images.unsplash.com/photo-1595777457583-95e059d581b8?w=700"
                ),
                (
                    "Jaqueta Minimal", "Casacos",
                    "Jaqueta leve com visual minimalista.",
                    219.90, 8, "P,M,G,GG", "Preto,Marrom",
                    "https://images.unsplash.com/photo-1551028719-00167b16eac5?w=700"
                ),
                (
                    "Moletom Comfort", "Casacos",
                    "Moletom macio para compor looks confortáveis.",
                    139.90, 20, "P,M,G,GG", "Cinza,Preto,Off-white",
                    "https://images.unsplash.com/photo-1556821840-3a63f95609a7?w=700"
                ),
                (
                    "Short Linho", "Calças",
                    "Short de tecido leve, ideal para dias quentes.",
                    89.90, 12, "P,M,G", "Bege,Branco,Preto",
                    "https://images.unsplash.com/photo-1591195853828-11db59a44f6b?w=700"
                ),
                (
                    "Tênis Casual", "Acessórios",
                    "Tênis casual para completar seu estilo.",
                    189.90, 9, "37,38,39,40,41,42", "Branco,Preto",
                    "https://images.unsplash.com/photo-1542291026-7eec264c27ff?w=700"
                ),
            ]
            conn.executemany(
                """
                INSERT INTO produtos
                (nome, categoria, descricao, preco, estoque, tamanhos, cores, imagem)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """,
                exemplos,
            )


# ============================================================
# FUNCOES AUXILIARES
# ============================================================

def gerar_hash_senha(senha):
    """Gera 'salt$hash' com PBKDF2-SHA256. A senha nunca é guardada em texto puro."""
    salt = secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), salt.encode("utf-8"), 240000)
    return f"{salt}${digest.hex()}"


def verificar_senha(senha, senha_hash):
    """Confere a senha digitada com o hash salvo (comparação em tempo constante)."""
    try:
        salt, digest_salvo = senha_hash.split("$", 1)
        digest = hashlib.pbkdf2_hmac("sha256", senha.encode("utf-8"), salt.encode("utf-8"), 240000)
        return secrets.compare_digest(digest.hex(), digest_salvo)
    except (ValueError, AttributeError):
        return False


def dinheiro(valor):
    """Formata número como moeda brasileira: 1234.5 -> R$ 1.234,50"""
    return f"R$ {valor:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")


def ler_produtos(busca="", categoria="Todas"):
    """Lista produtos ativos, aplicando busca textual e filtro de categoria."""
    with conectar() as conn:
        sql = "SELECT * FROM produtos WHERE ativo = 1"
        params = []
        if busca.strip():
            sql += " AND (nome LIKE ? OR descricao LIKE ? OR categoria LIKE ?)"
            termo = f"%{busca.strip()}%"
            params.extend([termo, termo, termo])
        if categoria != "Todas":
            sql += " AND categoria = ?"
            params.append(categoria)
        sql += " ORDER BY id DESC"
        return conn.execute(sql, params).fetchall()


# ---------- Validações do formulário de entrega ----------

def validar_email(valor):
    return bool(re.fullmatch(r"[^@\s]+@[^@\s]+\.[^@\s]{2,}", (valor or "").strip()))


def validar_telefone(valor):
    digitos = re.sub(r"\D", "", valor or "")
    if len(digitos) in (12, 13) and digitos.startswith("55"):
        digitos = digitos[2:]
    return len(digitos) in (10, 11)


def validar_dados_entrega(nome, email, telefone, endereco):
    """Retorna (titulo, mensagem) se algo estiver errado; None se estiver tudo certo."""
    nome = (nome or "").strip()
    email = (email or "").strip()
    telefone = (telefone or "").strip()
    endereco = (endereco or "").strip()

    faltando = [
        rotulo for rotulo, valor in (
            ("nome", nome), ("e-mail", email), ("telefone", telefone), ("endereço", endereco)
        ) if not valor
    ]
    if faltando:
        return ("Campos obrigatórios", "Preencha todos os campos para continuar. Faltando: " + ", ".join(faltando) + ".")
    if len(nome.split()) < 2:
        return ("Nome incompleto", "Digite seu nome completo, com nome e sobrenome.")
    if not validar_email(email):
        return ("E-mail inválido", "Digite um e-mail no formato nome@exemplo.com.")
    if not validar_telefone(telefone):
        return ("Telefone inválido", "Digite o telefone com DDD, usando 10 ou 11 números. Exemplo: (96) 99999-9999.")
    if len(endereco) < 10 or not (re.search(r"\d", endereco) or re.search(r"\bs/?n\b", endereco, re.I)):
        return ("Endereço incompleto", "Informe rua, número, bairro e cidade. Se não houver número, escreva S/N.")
    return None


# ---------- Mensagens para o usuário ----------

def mostrar_alerta(page, mensagem, titulo="Não foi possível continuar"):
    """Mostra um AlertDialog explicando por que a ação não pode prosseguir."""
    page.show_dialog(
        ft.AlertDialog(
            modal=True,
            title=ft.Row(
                [
                    ft.Icon(ft.Icons.ERROR_OUTLINE, color=ft.Colors.RED_700),
                    ft.Text(titulo, size=18, weight=ft.FontWeight.BOLD, color=DARK, font_family="Arial", expand=True),
                ],
                spacing=8,
            ),
            content=ft.Text(mensagem, size=13, color=MUTED, font_family="Arial"),
            actions=[
                ft.FilledButton(
                    "Entendi",
                    on_click=lambda e: page.pop_dialog(),
                    style=ft.ButtonStyle(bgcolor=ACCENT, color=ft.Colors.WHITE),
                )
            ],
            actions_alignment=ft.MainAxisAlignment.END,
        )
    )


def mostrar_mensagem(page, mensagem, erro=False, titulo=None):
    # Erros e barreiras de acesso viram AlertDialog; sucessos continuam como aviso rápido.
    if erro:
        mostrar_alerta(page, mensagem, titulo or "Não foi possível continuar")
        return
    page.snack_bar = ft.SnackBar(
        content=ft.Text(mensagem, color=ft.Colors.WHITE),
        bgcolor=DARK,
    )
    page.snack_bar.open = True
    page.update()


def campo(label, hint="", password=False, multiline=False):
    """Cria um TextField já com o estilo padrão do app."""
    return ft.TextField(
        label=label,
        hint_text=hint,
        password=password,
        multiline=multiline,
        border_color=BORDER,
        focused_border_color=ACCENT,
        border_radius=10,
        text_size=14,
    )


# ============================================================
# APLICACAO
# ============================================================

def main(page: ft.Page):
    inicializar_banco()

    # ---------- Configuração da janela e tema ----------
    page.title = APP_NAME + " | Loja de roupas"
    page.theme_mode = ft.ThemeMode.LIGHT
    page.bgcolor = BG
    page.padding = 0
    page.spacing = 0
    page.window_min_width = 360
    page.window_min_height = 650
    page.theme = ft.Theme(
        color_scheme=ft.ColorScheme(
            primary=ACCENT,
            on_primary=ft.Colors.WHITE,
            surface=SURFACE,
        )
    )

    # ---------- Estado da sessão (vive enquanto o app está aberto) ----------
    carrinho = {}            # chave (produto_id, tamanho, cor) -> dados do item
    categoria_atual = "Todas"
    busca_atual = ""
    indice_atual = 0
    papel_atual = None       # "cliente" ou "admin"
    usuario_atual = None     # dict do usuário logado (None = visitante)
    apos_login = None        # "carrinho" = voltar ao carrinho depois de entrar
    conteudo = ft.Container(expand=True, padding=20)  # área central que troca de tela

    def usuario_tem_permissao_admin():
        """Reconfere no banco se o usuário logado ainda é admin ativo
        (evita usar permissão antiga caso a conta tenha sido alterada)."""
        if not usuario_atual:
            return False
        with conectar() as conn:
            registro = conn.execute(
                "SELECT tipo_acesso, ativo FROM usuarios WHERE id = ?",
                (usuario_atual["id"],),
            ).fetchone()
        return bool(registro and registro["ativo"] == 1 and registro["tipo_acesso"] == "admin")

    # --------------------------------------------------------
    # Componentes visuais reutilizáveis
    # --------------------------------------------------------

    def texto(t, tamanho=14, cor=DARK, peso=None):
        return ft.Text(
            str(t),
            size=tamanho,
            color=cor,
            weight=peso,
            font_family="Arial",
        )

    def botao(texto_botao, acao, destaque=True, icone=None):
        """Botão padrão: preenchido (destaque) ou com contorno."""
        if destaque:
            return ft.FilledButton(
                texto_botao,
                icon=icone,
                on_click=acao,
                style=ft.ButtonStyle(
                    bgcolor=ACCENT,
                    color=ft.Colors.WHITE,
                    shape=ft.RoundedRectangleBorder(radius=9),
                    padding=14,
                ),
            )
        return ft.OutlinedButton(
            texto_botao,
            icon=icone,
            on_click=acao,
            style=ft.ButtonStyle(
                color=DARK,
                side=ft.BorderSide(1, BORDER),
                shape=ft.RoundedRectangleBorder(radius=9),
                padding=14,
            ),
        )

    def cabecalho_secao(titulo, subtitulo=None, acao=None):
        itens = [ft.Column(
            [
                texto(titulo, 25, DARK, ft.FontWeight.BOLD),
                texto(subtitulo, 13, MUTED) if subtitulo else ft.Container(),
            ],
            spacing=4,
            expand=True,
        )]
        if acao:
            itens.append(acao)
        return ft.Row(itens, alignment=ft.MainAxisAlignment.SPACE_BETWEEN)

    def quantidade_carrinho():
        return sum(item["quantidade"] for item in carrinho.values())

    def atualizar_badge():
        """Atualiza o contador de itens no rótulo 'Carrinho (n)' da barra de navegação."""
        nav.destinations[1].label = f"Carrinho ({quantidade_carrinho()})"
        page.update()

    # --------------------------------------------------------
    # CARRINHO: adicionar, alterar quantidade, totalizar
    # --------------------------------------------------------

    def adicionar_carrinho(produto, tamanho, cor, quantidade):
        """Adiciona (ou soma) um item no carrinho, sempre respeitando o estoque."""
        pid = produto["id"]
        chave = (pid, tamanho, cor)
        if quantidade < 1:
            mostrar_mensagem(page, "A quantidade precisa ser de pelo menos 1 unidade.", True, "Quantidade inválida")
            return
        if quantidade > produto["estoque"]:
            mostrar_mensagem(page, f"Há apenas {produto['estoque']} unidade(s) em estoque desta peça. Reduza a quantidade.", True, "Estoque insuficiente")
            return

        if chave in carrinho:
            nova_qtd = carrinho[chave]["quantidade"] + quantidade
            if nova_qtd > produto["estoque"]:
                mostrar_mensagem(page, f"Você já tem {carrinho[chave]['quantidade']} no carrinho e há apenas {produto['estoque']} em estoque.", True, "Estoque insuficiente")
                return
            carrinho[chave]["quantidade"] = nova_qtd
        else:
            carrinho[chave] = {
                "produto_id": pid,
                "nome": produto["nome"],
                "preco": produto["preco"],
                "tamanho": tamanho,
                "cor": cor,
                "quantidade": quantidade,
                "estoque": produto["estoque"],
            }

        atualizar_badge()
        mostrar_mensagem(page, "Produto adicionado ao carrinho!")

    def alterar_quantidade(chave, delta):
        """Botões +/- do carrinho. Chegando a zero, o item é removido."""
        if chave not in carrinho:
            return
        nova = carrinho[chave]["quantidade"] + delta
        if nova <= 0:
            del carrinho[chave]
        elif nova <= carrinho[chave]["estoque"]:
            carrinho[chave]["quantidade"] = nova
        else:
            mostrar_mensagem(page, f"Há apenas {carrinho[chave]['estoque']} unidade(s) em estoque desta peça.", True, "Limite de estoque")
        abrir_carrinho()

    def total_carrinho():
        return sum(i["preco"] * i["quantidade"] for i in carrinho.values())

    # --------------------------------------------------------
    # DETALHES DO PRODUTO (diálogo com tamanho, cor e quantidade)
    # --------------------------------------------------------

    def abrir_produto(produto):
        tamanhos = [x.strip() for x in produto["tamanhos"].split(",") if x.strip()]
        cores = [x.strip() for x in produto["cores"].split(",") if x.strip()]
        tamanho = ft.Dropdown(
            label="Tamanho",
            value=tamanhos[0] if tamanhos else None,
            options=[ft.dropdown.Option(x) for x in tamanhos],
            border_color=BORDER,
            expand=True,
        )
        cor = ft.Dropdown(
            label="Cor",
            value=cores[0] if cores else None,
            options=[ft.dropdown.Option(x) for x in cores],
            border_color=BORDER,
            expand=True,
        )
        qtd = ft.TextField(
            label="Quantidade",
            value="1",
            width=120,
            keyboard_type=ft.KeyboardType.NUMBER,
            border_color=BORDER,
        )

        dialog = ft.AlertDialog(
            modal=True,
            title=texto(produto["nome"], 20, DARK, ft.FontWeight.BOLD),
            content=ft.Container(
                width=420,
                content=ft.Column(
                    [
                        ft.Image(
                            src=produto["imagem"] or "https://placehold.co/600x700?text=Produto",
                            height=230,
                            width=360,
                            fit=ft.BoxFit.CONTAIN,
                            border_radius=12,
                        ),
                        texto(produto["descricao"], 13, MUTED),
                        texto(dinheiro(produto["preco"]), 21, ACCENT, ft.FontWeight.BOLD),
                        texto(f"Estoque disponível: {produto['estoque']}", 12, MUTED),
                        ft.Row([tamanho, cor]),
                        qtd,
                    ],
                    tight=True,
                    spacing=12,
                    scroll=ft.ScrollMode.AUTO,
                ),
            ),
            actions_alignment=ft.MainAxisAlignment.END,
        )

        def confirmar(e):
            # Valida a quantidade e a seleção antes de mandar ao carrinho.
            try:
                quantidade = int(qtd.value)
            except (TypeError, ValueError):
                mostrar_mensagem(page, "Digite a quantidade usando apenas números inteiros, por exemplo: 1.", True, "Quantidade inválida")
                return
            if not tamanho.value or not cor.value:
                mostrar_mensagem(page, "Escolha um tamanho e uma cor antes de adicionar ao carrinho.", True, "Seleção incompleta")
                return
            adicionar_carrinho(produto, tamanho.value, cor.value, quantidade)
            page.pop_dialog()

        dialog.actions = [
            ft.TextButton("Fechar", on_click=lambda e: page.pop_dialog()),
            ft.FilledButton("Adicionar ao carrinho", on_click=confirmar),
        ]
        page.show_dialog(dialog)

    # --------------------------------------------------------
    # CATALOGO E PAGINA INICIAL (banner, busca, categorias, grade)
    # --------------------------------------------------------

    def cartao_produto(produto):
        """Card de um produto na vitrine."""
        imagem = ft.Image(
            src=produto["imagem"] or "https://placehold.co/600x700?text=Produto",
            width=220,
            height=220,
            fit=ft.BoxFit.COVER,
            border_radius=10,
        )
        return ft.Container(
            width=240,
            bgcolor=SURFACE,
            border=ft.Border.all(1, BORDER),
            border_radius=13,
            padding=10,
            content=ft.Column(
                [
                    ft.Container(
                        content=imagem,
                        clip_behavior=ft.ClipBehavior.ANTI_ALIAS,
                        border_radius=10,
                    ),
                    texto(produto["categoria"].upper(), 10, MUTED, ft.FontWeight.BOLD),
                    texto(produto["nome"], 15, DARK, ft.FontWeight.BOLD),
                    texto(dinheiro(produto["preco"]), 16, ACCENT, ft.FontWeight.BOLD),
                    texto(
                        "Últimas unidades" if produto["estoque"] <= 5 else "Disponível",
                        11,
                        MUTED,
                    ),
                    ft.Row(
                        [ft.Container(expand=True), botao(
                            "Ver produto",
                            lambda e, p=produto: abrir_produto(p),
                            True,
                        )],
                    ),
                ],
                spacing=7,
                tight=True,
            ),
        )

    def montar_grade(produtos):
        if not produtos:
            return ft.Container(
                padding=35,
                alignment=ft.Alignment.CENTER,
                content=ft.Column(
                    [
                        ft.Icon(ft.Icons.SEARCH_OFF, size=42, color=MUTED),
                        texto("Nenhum produto encontrado.", 15, MUTED),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                ),
            )

        # Os cartões ficam em uma linha com quebra automática. Assim, a
        # rolagem fica concentrada na página inteira, e não em uma grade
        # independente dentro da página.
        return ft.Row(
            controls=[cartao_produto(p) for p in produtos],
            wrap=True,
            spacing=12,
            run_spacing=12,
            vertical_alignment=ft.CrossAxisAlignment.START,
        )

    def abrir_inicio():
        """Tela inicial: banner + busca + filtro de categorias + grade de produtos."""
        nonlocal busca_atual, categoria_atual

        busca = campo("Buscar produtos", "Digite o nome de uma peça...")
        busca.value = busca_atual
        area_grade = ft.Container()

        categorias = ["Todas", "Camisetas", "Camisas", "Calças", "Vestidos", "Casacos", "Acessórios"]
        botoes_categoria = ft.Row(
            wrap=True,
            spacing=7,
            controls=[],
        )

        def carregar_grade():
            area_grade.content = montar_grade(
                ler_produtos(busca_atual, categoria_atual)
            )
            page.update()

        def selecionar_categoria(cat):
            # Destaca o botão da categoria escolhida e recarrega a grade.
            nonlocal categoria_atual
            categoria_atual = cat
            for b in botoes_categoria.controls:
                b.style = ft.ButtonStyle(
                    bgcolor=ACCENT if getattr(b, "data", "") == cat else SURFACE,
                    color=ft.Colors.WHITE if getattr(b, "data", "") == cat else DARK,
                    side=ft.BorderSide(1, BORDER),
                    shape=ft.RoundedRectangleBorder(radius=20),
                )
            carregar_grade()

        for cat in categorias:
            b = ft.OutlinedButton(
                cat,
                data=cat,
                on_click=lambda e, c=cat: selecionar_categoria(c),
                style=ft.ButtonStyle(
                    bgcolor=ACCENT if cat == categoria_atual else SURFACE,
                    color=ft.Colors.WHITE if cat == categoria_atual else DARK,
                    side=ft.BorderSide(1, BORDER),
                    shape=ft.RoundedRectangleBorder(radius=20),
                ),
            )
            botoes_categoria.controls.append(b)

        def pesquisar(e):
            # Busca em tempo real a cada letra digitada.
            nonlocal busca_atual
            busca_atual = busca.value or ""
            carregar_grade()

        busca.on_change = pesquisar
        busca.prefix_icon = ft.Icons.SEARCH

        banner = ft.Container(
            bgcolor="#EDE2D9",
            border_radius=16,
            padding=22,
            content=ft.Row(
                [
                    ft.Column(
                        [
                            texto("NOVA COLEÇÃO", 11, ACCENT_DARK, ft.FontWeight.BOLD),
                            texto("Vista seu estilo.", 26, DARK, ft.FontWeight.BOLD),
                            texto("Peças escolhidas para acompanhar você.", 13, MUTED),
                            botao("Explorar produtos", lambda e: selecionar_categoria("Todas")),
                        ],
                        spacing=9,
                        expand=True,
                    ),
                    ft.Icon(ft.Icons.CHECKROOM, size=72, color=ACCENT),
                ],
                vertical_alignment=ft.CrossAxisAlignment.CENTER,
            ),
        )

        area_grade.content = montar_grade(ler_produtos(busca_atual, categoria_atual))

        conteudo.content = ft.Column(
            [
                banner,
                ft.Container(height=5),
                cabecalho_secao("Encontre seu próximo look", "Explore as peças da nossa loja"),
                busca,
                botoes_categoria,
                area_grade,
            ],
            spacing=14,
            expand=True,
            scroll=ft.ScrollMode.AUTO,
        )
        page.update()

    # --------------------------------------------------------
    # TELA DO CARRINHO E FINALIZACAO DO PEDIDO (checkout)
    # --------------------------------------------------------

    def abrir_carrinho():
        linhas = []

        # Carrinho vazio: mostra um aviso com atalho para a vitrine.
        if not carrinho:
            conteudo.content = ft.Column(
                [
                    cabecalho_secao("Meu carrinho", "Seus produtos selecionados"),
                    ft.Container(
                        expand=True,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Column(
                            [
                                ft.Icon(ft.Icons.SHOPPING_BAG_OUTLINED, size=65, color=MUTED),
                                texto("Seu carrinho está vazio.", 18, DARK, ft.FontWeight.BOLD),
                                texto("Adicione produtos para continuar comprando.", 13, MUTED),
                                botao("Ver produtos", lambda e: navegar(0)),
                            ],
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                            alignment=ft.MainAxisAlignment.CENTER,
                        ),
                    ),
                ],
                expand=True,
            )
            page.update()
            return

        # Uma linha para cada item: nome, +/-, e botão de remover.
        for chave, item in list(carrinho.items()):
            linhas.append(
                ft.Container(
                    padding=12,
                    bgcolor=SURFACE,
                    border=ft.Border.all(1, BORDER),
                    border_radius=12,
                    content=ft.Row(
                        [
                            ft.Column(
                                [
                                    texto(item["nome"], 14, DARK, ft.FontWeight.BOLD),
                                    texto(f"Tamanho: {item['tamanho']}  •  Cor: {item['cor']}", 12, MUTED),
                                    texto(dinheiro(item["preco"]), 13, ACCENT, ft.FontWeight.BOLD),
                                ],
                                expand=True,
                                spacing=5,
                            ),
                            ft.Row(
                                [
                                    ft.IconButton(
                                        ft.Icons.REMOVE_CIRCLE_OUTLINE,
                                        on_click=lambda e, k=chave: alterar_quantidade(k, -1),
                                    ),
                                    texto(item["quantidade"], 14, DARK, ft.FontWeight.BOLD),
                                    ft.IconButton(
                                        ft.Icons.ADD_CIRCLE_OUTLINE,
                                        on_click=lambda e, k=chave: alterar_quantidade(k, 1),
                                    ),
                                ],
                                spacing=0,
                            ),
                            ft.IconButton(
                                ft.Icons.DELETE_OUTLINE,
                                icon_color=ft.Colors.RED_700,
                                on_click=lambda e, k=chave: remover_item(k),
                            ),
                        ],
                        vertical_alignment=ft.CrossAxisAlignment.CENTER,
                    ),
                )
            )

        subtotal = total_carrinho()
        conteudo.content = ft.Column(
            [
                cabecalho_secao("Meu carrinho", f"{quantidade_carrinho()} item(ns) selecionado(s)"),
                ft.Column(linhas, spacing=10, scroll=ft.ScrollMode.AUTO, expand=True),
                ft.Container(
                    bgcolor=SURFACE,
                    padding=18,
                    border_radius=12,
                    border=ft.Border.all(1, BORDER),
                    content=ft.Column(
                        [
                            ft.Row(
                                [
                                    texto("Subtotal", 14, MUTED),
                                    ft.Container(expand=True),
                                    texto(dinheiro(subtotal), 17, DARK, ft.FontWeight.BOLD),
                                ]
                            ),
                            texto(
                                "Faça login para concluir a compra."
                                if usuario_atual is None
                                else "Escolha a forma de pagamento na próxima etapa.",
                                11, MUTED,
                            ),
                            botao(
                                "Entrar para finalizar" if usuario_atual is None else "Finalizar pedido",
                                lambda e: abrir_checkout(),
                                True,
                                ft.Icons.LOGIN if usuario_atual is None else ft.Icons.CHECK_CIRCLE_OUTLINE,
                            ),
                        ],
                        spacing=10,
                    ),
                ),
            ],
            expand=True,
            spacing=14,
        )
        page.update()

    def remover_item(chave):
        carrinho.pop(chave, None)
        atualizar_badge()
        abrir_carrinho()

    def abrir_checkout():
        """Finalização: exige login, coleta dados de entrega e pagamento, grava o pedido
        e dá baixa no estoque (tudo na mesma transação)."""

        # Visitante precisa entrar ou criar conta (o carrinho é mantido).
        if usuario_atual is None:
            def entrar(ev):
                page.pop_dialog()
                ir_para_login()

            def criar_conta(ev):
                page.pop_dialog()
                ir_para_login(cadastro=True)

            page.show_dialog(
                ft.AlertDialog(
                    modal=True,
                    title=texto("Entre para concluir a compra", 19, DARK, ft.FontWeight.BOLD),
                    content=texto(
                        "Para finalizar o pedido e acompanhar seu histórico, faça login ou crie uma conta. "
                        "Seu carrinho será mantido.",
                        13, MUTED,
                    ),
                    actions=[
                        ft.TextButton("Cancelar", on_click=lambda ev: page.pop_dialog()),
                        ft.TextButton("Criar conta", on_click=criar_conta),
                        ft.FilledButton("Entrar", icon=ft.Icons.LOGIN, on_click=entrar),
                    ],
                )
            )
            return

        nome = campo("Nome completo")
        nome.value = usuario_atual["nome"]
        email = campo("E-mail")
        telefone = campo("Telefone / WhatsApp")
        endereco = campo("Endereço completo", "Rua, número, bairro, cidade", multiline=True)

        pagamento = ft.RadioGroup(
            value="Pix",
            content=ft.Column(
                [
                    ft.Radio(value="Pix", label="Pix"),
                    ft.Radio(value="Cartão de crédito", label="Cartão de crédito"),
                    ft.Radio(value="Boleto", label="Boleto"),
                ],
                spacing=0,
            ),
        )

        # Resumo simples dos itens do carrinho
        resumo = ft.Column(
            [
                texto(
                    f"{i['quantidade']}x {i['nome']} ({i['tamanho']}, {i['cor']})  —  "
                    f"{dinheiro(i['preco'] * i['quantidade'])}",
                    12, MUTED,
                )
                for i in carrinho.values()
            ],
            spacing=3,
        )

        dialog = ft.AlertDialog(
            modal=True,
            title=texto("Finalizar pedido", 20, DARK, ft.FontWeight.BOLD),
            content=ft.Container(
                width=430,
                content=ft.Column(
                    [
                        texto("Resumo do pedido", 14, DARK, ft.FontWeight.BOLD),
                        resumo,
                        texto(f"Total: {dinheiro(total_carrinho())}", 18, ACCENT, ft.FontWeight.BOLD),
                        ft.Divider(),
                        texto("Dados para entrega", 14, DARK, ft.FontWeight.BOLD),
                        nome, email, telefone, endereco,
                        ft.Divider(),
                        texto("Forma de pagamento", 14, DARK, ft.FontWeight.BOLD),
                        pagamento,
                        texto("Demonstração: nenhum pagamento real é processado.", 11, MUTED),
                    ],
                    tight=True,
                    spacing=10,
                    scroll=ft.ScrollMode.AUTO,
                ),
            ),
            actions_alignment=ft.MainAxisAlignment.END,
        )

        def pagar(e):
            if usuario_atual is None:
                mostrar_mensagem(page, "Faça login para concluir a compra.", True, "Login necessário")
                return
            problema = validar_dados_entrega(nome.value, email.value, telefone.value, endereco.value)
            if problema:
                mostrar_mensagem(page, problema[1], True, problema[0])
                return

            try:
                with conectar() as conn:
                    # 1) Registra o pedido
                    cursor = conn.execute(
                        """
                        INSERT INTO pedidos (cliente, email, telefone, endereco, total, status, data, pagamento, usuario_id)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        (
                            nome.value.strip(), email.value.strip(),
                            telefone.value.strip(), endereco.value.strip(),
                            total_carrinho(), "Pago",
                            datetime.now().strftime("%d/%m/%Y %H:%M"),
                            pagamento.value,
                            usuario_atual["id"],
                        ),
                    )
                    pedido_id = cursor.lastrowid

                    # 2) Grava cada item e dá baixa no estoque
                    for item in carrinho.values():
                        estoque_atual = conn.execute(
                            "SELECT estoque FROM produtos WHERE id = ? AND ativo = 1",
                            (item["produto_id"],),
                        ).fetchone()
                        if not estoque_atual or estoque_atual["estoque"] < item["quantidade"]:
                            # Levanta erro: a transação inteira é desfeita.
                            raise ValueError(f"Estoque insuficiente para {item['nome']}.")
                        conn.execute(
                            """
                            INSERT INTO itens_pedido
                            (pedido_id, produto_id, nome_produto, tamanho, cor, quantidade, preco_unitario)
                            VALUES (?, ?, ?, ?, ?, ?, ?)
                            """,
                            (
                                pedido_id, item["produto_id"], item["nome"],
                                item["tamanho"], item["cor"], item["quantidade"], item["preco"],
                            ),
                        )
                        conn.execute(
                            "UPDATE produtos SET estoque = estoque - ? WHERE id = ?",
                            (item["quantidade"], item["produto_id"]),
                        )
            except ValueError as exc:
                mostrar_mensagem(page, str(exc), True, "Estoque insuficiente")
                return
            except sqlite3.Error as exc:
                mostrar_mensagem(page, f"Não foi possível registrar o pedido: {exc}", True, "Erro ao registrar o pedido")
                return

            carrinho.clear()
            atualizar_badge()
            page.pop_dialog()

            def acompanhar(ev):
                page.pop_dialog()
                navegar(2)

            page.show_dialog(
                ft.AlertDialog(
                    modal=True,
                    title=texto("Compra concluída com sucesso! ✅", 19, DARK, ft.FontWeight.BOLD),
                    content=texto(
                        f"Pedido #{pedido_id} pago via {pagamento.value}.\nObrigado por comprar na VESTE+!",
                        13, MUTED,
                    ),
                    actions=[ft.FilledButton("Acompanhar pedido", on_click=acompanhar)],
                )
            )

        dialog.actions = [
            ft.TextButton("Voltar", on_click=lambda e: page.pop_dialog()),
            ft.FilledButton("Pagar", icon=ft.Icons.LOCK_OUTLINE, on_click=pagar),
        ]
        page.show_dialog(dialog)

    # --------------------------------------------------------
    # HISTORICO E ACOMPANHAMENTO DE PEDIDOS
    # --------------------------------------------------------

    ETAPAS = ["Pago", "Preparando", "Enviado", "Entregue"]

    def linha_do_tempo(status):
        """Desenha as etapas do pedido; as já concluídas ficam marcadas."""
        atual = ETAPAS.index(status) if status in ETAPAS else 0
        passos = []
        for i, etapa in enumerate(ETAPAS):
            feito = i <= atual
            passos.append(
                ft.Column(
                    [
                        ft.Icon(
                            ft.Icons.CHECK_CIRCLE if feito else ft.Icons.RADIO_BUTTON_UNCHECKED,
                            color=ACCENT if feito else BORDER,
                            size=22,
                        ),
                        texto(etapa, 10, DARK if feito else MUTED),
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=2,
                    expand=True,
                )
            )
        return ft.Row(passos)

    def avancar_status(pedido_id, status):
        """(Admin) Move o pedido para a próxima etapa da linha do tempo."""
        if not usuario_tem_permissao_admin():
            return
        atual = ETAPAS.index(status) if status in ETAPAS else 0
        if atual < len(ETAPAS) - 1:
            with conectar() as conn:
                conn.execute(
                    "UPDATE pedidos SET status = ? WHERE id = ?",
                    (ETAPAS[atual + 1], pedido_id),
                )
        abrir_pedidos()

    # ---------- NOVO: apagar registro de pedido ----------
    def apagar_pedido(pedido_id):
        """(Admin) Apaga um pedido do histórico, com confirmação.
        Os itens do pedido são removidos junto (ON DELETE CASCADE).
        Opcionalmente devolve as quantidades ao estoque."""
        if not usuario_tem_permissao_admin():
            mostrar_mensagem(page, "Somente o administrador pode apagar pedidos.", True, "Acesso negado")
            return

        devolver_estoque = ft.Checkbox(label="Devolver os itens ao estoque", value=False)

        def confirmar(ev):
            # Reconfere a permissão no momento da confirmação.
            if not usuario_tem_permissao_admin():
                page.pop_dialog()
                mostrar_mensagem(page, "Somente o administrador pode apagar pedidos.", True, "Acesso negado")
                return
            try:
                with conectar() as conn:
                    if devolver_estoque.value:
                        itens = conn.execute(
                            "SELECT produto_id, quantidade FROM itens_pedido WHERE pedido_id = ?",
                            (pedido_id,),
                        ).fetchall()
                        for it in itens:
                            # produto_id pode ser NULL se o produto foi apagado do banco
                            if it["produto_id"] is not None:
                                conn.execute(
                                    "UPDATE produtos SET estoque = estoque + ? WHERE id = ?",
                                    (it["quantidade"], it["produto_id"]),
                                )
                    conn.execute("DELETE FROM pedidos WHERE id = ?", (pedido_id,))
                    # Reaproveita a numeração: o contador (sqlite_sequence) volta para o
                    # maior id existente. Sem pedidos -> 0, e o próximo pedido será o nº 1.
                    conn.execute(
                        "UPDATE sqlite_sequence "
                        "SET seq = COALESCE((SELECT MAX(id) FROM pedidos), 0) "
                        "WHERE name = 'pedidos'"
                    )
            except sqlite3.Error as exc:
                page.pop_dialog()
                mostrar_mensagem(page, f"Não foi possível apagar o pedido: {exc}", True, "Erro ao apagar")
                return
            page.pop_dialog()
            mostrar_mensagem(page, f"Pedido #{pedido_id} apagado.")
            abrir_pedidos()

        page.show_dialog(
            ft.AlertDialog(
                modal=True,
                title=texto(f"Apagar pedido #{pedido_id}?", 18, DARK, ft.FontWeight.BOLD),
                content=ft.Column(
                    [
                        texto("Este registro será removido definitivamente do histórico. Essa ação não pode ser desfeita.", 13, MUTED),
                        devolver_estoque,
                    ],
                    tight=True,
                    spacing=8,
                ),
                actions=[
                    ft.TextButton("Cancelar", on_click=lambda ev: page.pop_dialog()),
                    ft.TextButton(
                        "Apagar",
                        on_click=confirmar,
                        style=ft.ButtonStyle(color=ft.Colors.RED_700),
                    ),
                ],
            )
        )

    def abrir_pedidos():
        """Cliente: vê só os próprios pedidos. Admin: vê todos, avança status e apaga."""

        # Visitante não tem histórico: convida a entrar.
        if usuario_atual is None:
            conteudo.content = ft.Column(
                [
                    cabecalho_secao("Meus pedidos", "Histórico de compras da sua conta"),
                    ft.Container(
                        expand=True,
                        alignment=ft.Alignment.CENTER,
                        content=ft.Column(
                            [
                                ft.Icon(ft.Icons.LOCK_OUTLINE, size=60, color=MUTED),
                                texto("Entre na sua conta para ver o histórico.", 17, DARK, ft.FontWeight.BOLD),
                                texto("Seus pedidos ficam salvos na sua conta.", 13, MUTED),
                                botao("Entrar ou criar conta", lambda e: ir_para_login(), True, ft.Icons.LOGIN),
                            ],
                            horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                            alignment=ft.MainAxisAlignment.CENTER,
                        ),
                    ),
                ],
                expand=True,
            )
            page.update()
            return

        eh_admin = papel_atual == "admin" and usuario_tem_permissao_admin()
        with conectar() as conn:
            if eh_admin:
                pedidos = conn.execute(
                    "SELECT * FROM pedidos ORDER BY id DESC"
                ).fetchall()
            else:
                pedidos = conn.execute(
                    "SELECT * FROM pedidos WHERE usuario_id = ? ORDER BY id DESC",
                    (usuario_atual["id"],),
                ).fetchall()

        if not pedidos:
            corpo = ft.Container(
                expand=True,
                alignment=ft.Alignment.CENTER,
                content=texto("Ainda não há pedidos registrados.", 15, MUTED),
            )
        else:
            cards = []
            for pedido in pedidos:
                with conectar() as conn:
                    itens = conn.execute(
                        "SELECT * FROM itens_pedido WHERE pedido_id = ?",
                        (pedido["id"],),
                    ).fetchall()
                descricao_itens = "\n".join(
                    f"• {i['quantidade']}x {i['nome_produto']} ({i['tamanho']}, {i['cor']})"
                    for i in itens
                )
                cards.append(
                    ft.Container(
                        bgcolor=SURFACE,
                        border=ft.Border.all(1, BORDER),
                        border_radius=12,
                        padding=15,
                        content=ft.Column(
                            [
                                ft.Row(
                                    [
                                        texto(f"Pedido #{pedido['id']}", 15, DARK, ft.FontWeight.BOLD),
                                        ft.Container(expand=True),
                                        ft.Chip(label=texto(pedido["status"], 11, DARK)),
                                    ]
                                ),
                                texto(pedido["data"], 11, MUTED),
                                texto(pedido["cliente"], 13, DARK, ft.FontWeight.BOLD),
                                texto(f"Pagamento: {pedido['pagamento']}", 12, MUTED),
                                linha_do_tempo(pedido["status"]),
                                texto(descricao_itens or "Sem itens", 12, MUTED),
                                ft.Row(
                                    [
                                        texto("Total", 13, MUTED),
                                        ft.Container(expand=True),
                                        texto(dinheiro(pedido["total"]), 16, ACCENT, ft.FontWeight.BOLD),
                                    ]
                                ),
                                # Ações exclusivas do administrador: avançar status e apagar pedido
                                ft.Row(
                                    [
                                        ft.OutlinedButton(
                                            "Avançar status",
                                            icon=ft.Icons.ARROW_FORWARD,
                                            visible=(eh_admin and pedido["status"] != "Entregue"),
                                            on_click=lambda e, pid=pedido["id"], st=pedido["status"]: avancar_status(pid, st),
                                        ),
                                        ft.OutlinedButton(
                                            "Apagar pedido",
                                            icon=ft.Icons.DELETE_OUTLINE,
                                            visible=eh_admin,
                                            style=ft.ButtonStyle(
                                                color=ft.Colors.RED_700,
                                                side=ft.BorderSide(1, ft.Colors.RED_200),
                                            ),
                                            on_click=lambda e, pid=pedido["id"]: apagar_pedido(pid),
                                        ),
                                    ],
                                    wrap=True,
                                    spacing=8,
                                ),
                            ],
                            spacing=7,
                        ),
                    )
                )
            corpo = ft.Column(cards, spacing=10, scroll=ft.ScrollMode.AUTO, expand=True)

        conteudo.content = ft.Column(
            [
                cabecalho_secao(
                    "Pedidos da loja" if eh_admin else "Meus pedidos",
                    "Todos os pedidos registrados" if eh_admin else "Seu histórico de compras",
                ),
                corpo,
            ],
            expand=True,
            spacing=14,
        )
        page.update()

    # --------------------------------------------------------
    # ADMINISTRACAO DE PRODUTOS (CRUD: criar, editar, remover)
    # --------------------------------------------------------

    def abrir_admin():
        if not usuario_tem_permissao_admin():
            mostrar_mensagem(page, "Acesso restrito ao administrador.", True)
            abrir_login()
            return

        nome = campo("Nome do produto")
        categoria = ft.Dropdown(
            label="Categoria",
            value="Camisetas",
            options=[ft.dropdown.Option(x) for x in [
                "Camisetas", "Camisas", "Calças", "Vestidos", "Casacos", "Acessórios"
            ]],
            border_color=BORDER,
        )
        preco = campo("Preço", "Ex.: 89.90")
        estoque = campo("Estoque", "Ex.: 10")
        tamanhos = campo("Tamanhos", "Ex.: P,M,G,GG")
        cores = campo("Cores", "Ex.: Preto,Branco,Azul")
        imagem = campo("URL da imagem", "https://...")
        descricao = campo("Descrição", multiline=True)

        def limpar_formulario():
            for f in [nome, preco, estoque, tamanhos, cores, imagem, descricao]:
                f.value = ""
            categoria.value = "Camisetas"

        def salvar_produto(e, produto_id=None):
            """Cria (produto_id None) ou atualiza um produto, validando todos os campos."""
            if not usuario_tem_permissao_admin():
                mostrar_mensagem(page, "Você não tem permissão para alterar produtos.", True)
                return
            faltando = [
                rotulo for rotulo, valor_campo in (
                    ("nome", nome.value), ("categoria", categoria.value),
                    ("preço", preco.value), ("estoque", estoque.value),
                ) if not (valor_campo or "").strip()
            ]
            if faltando:
                mostrar_mensagem(page, "Preencha os campos obrigatórios: " + ", ".join(faltando) + ".", True, "Campos obrigatórios")
                return
            try:
                valor = float(preco.value.strip().replace(",", "."))
            except ValueError:
                mostrar_mensagem(page, "Digite o preço usando apenas números, por exemplo: 89.90.", True, "Preço inválido")
                return
            if valor <= 0:
                mostrar_mensagem(page, "O preço precisa ser maior que zero.", True, "Preço inválido")
                return
            try:
                qtd = int(estoque.value.strip())
            except ValueError:
                mostrar_mensagem(page, "Digite o estoque como um número inteiro, por exemplo: 10.", True, "Estoque inválido")
                return
            if qtd < 0:
                mostrar_mensagem(page, "O estoque não pode ser negativo.", True, "Estoque inválido")
                return
            url_imagem = (imagem.value or "").strip()
            if url_imagem and not re.match(r"https?://\S+\.\S+", url_imagem):
                mostrar_mensagem(page, "A URL da imagem deve começar com http:// ou https://. Deixe em branco para usar uma imagem padrão.", True, "URL da imagem inválida")
                return

            dados = (
                nome.value.strip(), categoria.value, descricao.value or "",
                valor, qtd, tamanhos.value or "P,M,G",
                cores.value or "Preto", imagem.value or "",
            )
            with conectar() as conn:
                if produto_id is None:
                    conn.execute(
                        """
                        INSERT INTO produtos
                        (nome, categoria, descricao, preco, estoque, tamanhos, cores, imagem)
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                        """,
                        dados,
                    )
                else:
                    conn.execute(
                        """
                        UPDATE produtos SET nome=?, categoria=?, descricao=?, preco=?,
                        estoque=?, tamanhos=?, cores=?, imagem=? WHERE id=?
                        """,
                        dados + (produto_id,),
                    )
            limpar_formulario()
            mostrar_mensagem(page, "Produto salvo com sucesso!")
            abrir_admin()

        formulario = ft.Container(
            bgcolor=SURFACE,
            border=ft.Border.all(1, BORDER),
            border_radius=12,
            padding=15,
            content=ft.Column(
                [
                    texto("Cadastrar produto", 17, DARK, ft.FontWeight.BOLD),
                    nome,
                    categoria,
                    ft.Row([preco, estoque]),
                    tamanhos,
                    cores,
                    imagem,
                    descricao,
                    botao("Salvar produto", salvar_produto, True, ft.Icons.ADD),
                ],
                spacing=9,
            ),
        )

        with conectar() as conn:
            produtos = conn.execute(
                "SELECT * FROM produtos ORDER BY id DESC"
            ).fetchall()

        lista = []
        for p in produtos:
            def editar(e, produto=p):
                # Carrega o produto no formulário e troca o botão para "Atualizar".
                nome.value = produto["nome"]
                categoria.value = produto["categoria"]
                preco.value = str(produto["preco"])
                estoque.value = str(produto["estoque"])
                tamanhos.value = produto["tamanhos"]
                cores.value = produto["cores"]
                imagem.value = produto["imagem"]
                descricao.value = produto["descricao"]
                formulario.content.controls[0].value = f"Editando produto #{produto['id']}"
                formulario.content.controls[-1] = botao(
                    "Atualizar produto",
                    lambda ev, pid=produto["id"]: salvar_produto(ev, pid),
                    True,
                    ft.Icons.SAVE,
                )
                page.update()

            def excluir(e, produto=p):
                # "Exclusão lógica": o produto sai do catálogo (ativo = 0),
                # mas continua existindo nos pedidos antigos.
                def confirmar(ev):
                    with conectar() as conn:
                        conn.execute(
                            "UPDATE produtos SET ativo = 0 WHERE id = ?",
                            (produto["id"],),
                        )
                    page.pop_dialog()
                    mostrar_mensagem(page, "Produto removido do catálogo.")
                    abrir_admin()

                dialog = ft.AlertDialog(
                    modal=True,
                    title=texto("Remover produto?", 18, DARK, ft.FontWeight.BOLD),
                    content=texto(f"Deseja remover '{produto['nome']}' do catálogo?", 13, MUTED),
                    actions=[
                        ft.TextButton("Cancelar", on_click=lambda ev: page.pop_dialog()),
                        ft.TextButton("Remover", on_click=confirmar),
                    ],
                )
                page.show_dialog(dialog)

            lista.append(
                ft.Container(
                    bgcolor=SURFACE,
                    border=ft.Border.all(1, BORDER),
                    border_radius=10,
                    padding=10,
                    content=ft.Row(
                        [
                            ft.Column(
                                [
                                    texto(p["nome"], 13, DARK, ft.FontWeight.BOLD),
                                    texto(f"{dinheiro(p['preco'])} • Estoque: {p['estoque']}", 11, MUTED),
                                ],
                                expand=True,
                            ),
                            ft.IconButton(ft.Icons.EDIT_OUTLINED, tooltip="Editar", on_click=editar),
                            ft.IconButton(ft.Icons.DELETE_OUTLINE, tooltip="Remover", icon_color=ft.Colors.RED_700, on_click=excluir),
                        ]
                    ),
                )
            )

        conteudo.content = ft.Column(
            [
                cabecalho_secao("Administração", "Cadastre, edite e remova produtos do catálogo"),
                formulario,
                texto("Produtos cadastrados", 17, DARK, ft.FontWeight.BOLD),
                ft.Column(lista, spacing=8, scroll=ft.ScrollMode.AUTO, expand=True),
            ],
            spacing=12,
            expand=True,
            scroll=ft.ScrollMode.AUTO,
        )
        page.update()

    # --------------------------------------------------------
    # GERENCIAMENTO DE USUARIOS (somente administradores)
    # Cadastrar, editar e EXCLUIR contas
    # --------------------------------------------------------

    def abrir_usuarios():
        if not usuario_tem_permissao_admin():
            mostrar_mensagem(page, "Acesso restrito ao administrador.", True)
            return

        # ---------- Formulário: adicionar usuário ----------
        nome_novo = campo("Nome completo")
        login_novo = campo("Nome de usuário")
        senha_nova = campo("Senha inicial", "Mínimo de 6 caracteres", password=True)
        tipo_novo = ft.Dropdown(
            label="Tipo de acesso", value="cliente",
            options=[ft.dropdown.Option("cliente", "Cliente"), ft.dropdown.Option("admin", "Administrador")],
            border_color=BORDER,
        )

        def cadastrar_usuario(e):
            nome_v = (nome_novo.value or "").strip()
            login_v = (login_novo.value or "").strip()
            senha_v = senha_nova.value or ""
            if not nome_v or not login_v or not senha_v:
                mostrar_mensagem(page, "Preencha nome, usuário e senha.", True)
                return
            if len(login_v) < 3 or " " in login_v:
                mostrar_mensagem(page, "O nome de usuário precisa ter ao menos 3 caracteres e não pode ter espaços.", True, "Usuário inválido")
                return
            if len(senha_v) < 6:
                mostrar_mensagem(page, "A senha precisa ter pelo menos 6 caracteres.", True, "Senha muito curta")
                return
            try:
                with conectar() as conn:
                    conn.execute(
                        "INSERT INTO usuarios (nome, usuario, senha_hash, tipo_acesso, ativo, criado_em) VALUES (?, ?, ?, ?, 1, ?)",
                        (nome_v, login_v, gerar_hash_senha(senha_v), tipo_novo.value, datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                    )
                mostrar_mensagem(page, "Usuário cadastrado com sucesso!")
                abrir_usuarios()
            except sqlite3.IntegrityError:
                # UNIQUE no campo 'usuario': login já existe
                mostrar_mensagem(page, "Esse nome de usuário já está em uso. Escolha outro.", True, "Usuário indisponível")

        formulario_usuario = ft.Container(
            bgcolor=SURFACE, border=ft.Border.all(1, BORDER), border_radius=12, padding=15,
            content=ft.Column([
                texto("Adicionar usuário", 17, DARK, ft.FontWeight.BOLD),
                nome_novo, login_novo, senha_nova, tipo_novo,
                botao("Cadastrar usuário", cadastrar_usuario, True, ft.Icons.PERSON_ADD),
            ], spacing=9),
        )

        with conectar() as conn:
            usuarios = conn.execute("SELECT * FROM usuarios ORDER BY id DESC").fetchall()

        # ---------- Lista de contas, com botões Editar e Excluir ----------
        cards = []
        for registro in usuarios:
            usuario = dict(registro)

            def editar_usuario(ev, dados=usuario):
                """Diálogo de edição: nome, tipo de acesso, situação e nova senha."""
                nome_edit = campo("Nome", dados["nome"])
                login_edit = campo("Usuário", dados["usuario"])
                login_edit.read_only = True
                tipo_edit = ft.Dropdown(
                    label="Tipo de acesso", value=dados["tipo_acesso"],
                    options=[ft.dropdown.Option("cliente", "Cliente"), ft.dropdown.Option("admin", "Administrador")],
                    border_color=BORDER,
                )
                status_edit = ft.Dropdown(
                    label="Situação", value="1" if dados["ativo"] else "0",
                    options=[ft.dropdown.Option("1", "Ativo"), ft.dropdown.Option("0", "Desativado")],
                    border_color=BORDER,
                )
                nova_senha = campo("Nova senha (opcional)", "Deixe em branco para manter", password=True)

                def salvar_edicao(evento):
                    novo_nome = (nome_edit.value or "").strip()
                    if not novo_nome:
                        mostrar_mensagem(page, "Informe o nome do usuário.", True)
                        return
                    if nova_senha.value and len(nova_senha.value) < 6:
                        mostrar_mensagem(page, "A senha precisa ter pelo menos 6 caracteres.", True)
                        return
                    novo_tipo = tipo_edit.value
                    novo_status = int(status_edit.value)
                    # Proteção: o admin logado não pode se rebaixar nem se desativar.
                    if usuario_atual and dados["id"] == usuario_atual["id"] and (novo_tipo != "admin" or novo_status == 0):
                        mostrar_mensagem(page, "Você não pode retirar seu próprio acesso administrativo ou desativar sua conta.", True)
                        return
                    with conectar() as conn:
                        # Proteção: sempre deve restar ao menos um admin ativo.
                        if dados["tipo_acesso"] == "admin" and (novo_tipo != "admin" or novo_status == 0):
                            ativos = conn.execute(
                                "SELECT COUNT(*) FROM usuarios WHERE tipo_acesso='admin' AND ativo=1"
                            ).fetchone()[0]
                            if ativos <= 1:
                                mostrar_mensagem(page, "A loja precisa manter pelo menos um administrador ativo.", True)
                                return
                        if nova_senha.value:
                            conn.execute(
                                "UPDATE usuarios SET nome=?, tipo_acesso=?, ativo=?, senha_hash=? WHERE id=?",
                                (novo_nome, novo_tipo, novo_status, gerar_hash_senha(nova_senha.value), dados["id"]),
                            )
                        else:
                            conn.execute(
                                "UPDATE usuarios SET nome=?, tipo_acesso=?, ativo=? WHERE id=?",
                                (novo_nome, novo_tipo, novo_status, dados["id"]),
                            )
                    page.pop_dialog()
                    mostrar_mensagem(page, "Usuário atualizado com sucesso!")
                    abrir_usuarios()

                dialog = ft.AlertDialog(
                    modal=True,
                    title=texto(f"Editar usuário #{dados['id']}", 18, DARK, ft.FontWeight.BOLD),
                    content=ft.Container(width=420, content=ft.Column(
                        [nome_edit, login_edit, tipo_edit, status_edit, nova_senha],
                        tight=True, spacing=10,
                    )),
                    actions=[
                        ft.TextButton("Cancelar", on_click=lambda evento: page.pop_dialog()),
                        ft.TextButton("Salvar alterações", on_click=salvar_edicao),
                    ],
                )
                page.show_dialog(dialog)

            # ---------- NOVO: excluir usuário/cliente cadastrado ----------
            def excluir_usuario(ev, dados=usuario):
                """Exclui definitivamente uma conta, com confirmação.
                Regras de segurança:
                  - só administrador ativo pode excluir;
                  - ninguém pode excluir a própria conta;
                  - não é possível excluir o último administrador ativo.
                Os pedidos da conta são mantidos no histórico da loja
                (apenas o vínculo com o usuário é removido)."""
                if not usuario_tem_permissao_admin():
                    mostrar_mensagem(page, "Somente o administrador pode excluir contas.", True, "Acesso negado")
                    return
                if usuario_atual and dados["id"] == usuario_atual["id"]:
                    mostrar_mensagem(page, "Você não pode excluir a própria conta enquanto está logado nela.", True, "Exclusão não permitida")
                    return

                def confirmar_exclusao(evento):
                    # Reconfere tudo no momento da confirmação.
                    if not usuario_tem_permissao_admin():
                        page.pop_dialog()
                        mostrar_mensagem(page, "Somente o administrador pode excluir contas.", True, "Acesso negado")
                        return
                    try:
                        with conectar() as conn:
                            alvo = conn.execute(
                                "SELECT tipo_acesso, ativo FROM usuarios WHERE id = ?",
                                (dados["id"],),
                            ).fetchone()
                            if alvo is None:
                                page.pop_dialog()
                                abrir_usuarios()
                                return
                            # Não deixa a loja sem nenhum administrador ativo.
                            if alvo["tipo_acesso"] == "admin" and alvo["ativo"] == 1:
                                ativos = conn.execute(
                                    "SELECT COUNT(*) FROM usuarios WHERE tipo_acesso='admin' AND ativo=1"
                                ).fetchone()[0]
                                if ativos <= 1:
                                    page.pop_dialog()
                                    mostrar_mensagem(page, "A loja precisa manter pelo menos um administrador ativo.", True, "Exclusão não permitida")
                                    return
                            # Mantém os pedidos, mas desvincula da conta que será apagada.
                            conn.execute("UPDATE pedidos SET usuario_id = NULL WHERE usuario_id = ?", (dados["id"],))
                            conn.execute("DELETE FROM usuarios WHERE id = ?", (dados["id"],))
                    except sqlite3.Error as exc:
                        page.pop_dialog()
                        mostrar_mensagem(page, f"Não foi possível excluir a conta: {exc}", True, "Erro ao excluir")
                        return
                    page.pop_dialog()
                    mostrar_mensagem(page, f"Conta @{dados['usuario']} excluída.")
                    abrir_usuarios()

                page.show_dialog(
                    ft.AlertDialog(
                        modal=True,
                        title=texto("Excluir usuário?", 18, DARK, ft.FontWeight.BOLD),
                        content=texto(
                            f"Deseja excluir definitivamente a conta de {dados['nome']} (@{dados['usuario']})? "
                            "Essa ação não pode ser desfeita. Os pedidos dessa conta continuam no histórico da loja.",
                            13, MUTED,
                        ),
                        actions=[
                            ft.TextButton("Cancelar", on_click=lambda evento: page.pop_dialog()),
                            ft.TextButton(
                                "Excluir",
                                on_click=confirmar_exclusao,
                                style=ft.ButtonStyle(color=ft.Colors.RED_700),
                            ),
                        ],
                    )
                )

            # O botão de excluir não aparece na conta do próprio admin logado.
            eh_propria_conta = bool(usuario_atual and usuario["id"] == usuario_atual["id"])

            cards.append(ft.Container(
                bgcolor=SURFACE, border=ft.Border.all(1, BORDER), border_radius=10, padding=12,
                content=ft.Row([
                    ft.Column([
                        texto(usuario["nome"], 14, DARK, ft.FontWeight.BOLD),
                        texto(f"@{usuario['usuario']} • {'Administrador' if usuario['tipo_acesso'] == 'admin' else 'Cliente'}", 12, MUTED),
                        texto("Ativo" if usuario["ativo"] else "Desativado", 11, ACCENT_DARK if usuario["ativo"] else ft.Colors.RED_700),
                    ], expand=True, spacing=3),
                    ft.IconButton(ft.Icons.EDIT_OUTLINED, tooltip="Editar acesso", on_click=editar_usuario),
                    ft.IconButton(
                        ft.Icons.DELETE_OUTLINE,
                        tooltip="Excluir conta",
                        icon_color=ft.Colors.RED_700,
                        visible=not eh_propria_conta,
                        on_click=excluir_usuario,
                    ),
                ]),
            ))

        conteudo.content = ft.Column([
            cabecalho_secao("Gerenciar usuários", "Cadastre, edite e exclua contas, e controle quem administra a loja"),
            formulario_usuario,
            texto(f"Contas cadastradas ({len(usuarios)})", 17, DARK, ft.FontWeight.BOLD),
            ft.Column(cards, spacing=8),
        ], spacing=12, expand=True, scroll=ft.ScrollMode.AUTO)
        page.update()

    # --------------------------------------------------------
    # NAVEGACAO (barra inferior + topo)
    # --------------------------------------------------------

    def navegar(indice):
        """Troca de tela pelo índice da barra. Índices 3 e 4 (Produtos/Usuários) são só do admin."""
        nonlocal indice_atual
        if papel_atual is None:
            return
        if indice >= 3 and not usuario_tem_permissao_admin():
            mostrar_mensagem(page, "Acesso permitido apenas ao administrador.", True)
            return
        indice_atual = indice
        nav.selected_index = indice
        if indice == 0:
            abrir_inicio()
        elif indice == 1:
            abrir_carrinho()
        elif indice == 2:
            abrir_pedidos()
        elif indice == 3:
            abrir_admin()
        elif indice == 4:
            abrir_usuarios()
        page.update()

    destinos_cliente = [
        ft.NavigationBarDestination(icon=ft.Icons.HOME_OUTLINED, selected_icon=ft.Icons.HOME, label="Início"),
        ft.NavigationBarDestination(icon=ft.Icons.SHOPPING_BAG_OUTLINED, label="Carrinho (0)"),
        ft.NavigationBarDestination(icon=ft.Icons.RECEIPT_LONG_OUTLINED, label="Pedidos"),
    ]
    # O administrador ganha duas abas extras
    destinos_admin = destinos_cliente + [
        ft.NavigationBarDestination(icon=ft.Icons.INVENTORY_2_OUTLINED, label="Produtos"),
        ft.NavigationBarDestination(icon=ft.Icons.PEOPLE_OUTLINE, label="Usuários"),
    ]
    nav = ft.NavigationBar(
        selected_index=0,
        bgcolor=SURFACE,
        indicator_color="#F1E3DB",
        destinations=destinos_cliente,
        visible=False,
        on_change=lambda e: navegar(e.control.selected_index),
    )

    btn_sair = ft.IconButton(
        ft.Icons.LOGOUT,
        tooltip="Sair da conta",
        on_click=lambda e: sair_da_conta(),
    )

    # Barra superior com logo, atalho do carrinho e botão de sair/entrar
    topo = ft.Container(
        bgcolor=SURFACE,
        padding=ft.Padding.symmetric(horizontal=20, vertical=13),
        border=ft.Border(bottom=ft.BorderSide(1, BORDER)),
        content=ft.Row(
            [
                ft.Row(
                    [
                        ft.Container(
                            width=35,
                            height=35,
                            bgcolor=ACCENT,
                            border_radius=9,
                            alignment=ft.Alignment.CENTER,
                            content=ft.Icon(ft.Icons.CHECKROOM, color=ft.Colors.WHITE, size=21),
                        ),
                        ft.Column(
                            [
                                texto("VESTE+", 19, DARK, ft.FontWeight.BOLD),
                                texto("MODA • ESTILO • VOCÊ", 8, MUTED, ft.FontWeight.BOLD),
                            ],
                            spacing=0,
                        ),
                    ],
                    spacing=9,
                ),
                ft.Container(expand=True),
                ft.IconButton(
                    ft.Icons.SHOPPING_BAG_OUTLINED,
                    tooltip="Abrir carrinho",
                    on_click=lambda e: navegar(1) if papel_atual is not None else None,
                ),
                btn_sair,
            ]
        ),
    )

    # --------------------------------------------------------
    # LOGIN, CADASTRO E SESSAO
    # --------------------------------------------------------

    def entrar_como_usuario(usuario):
        """Inicia a sessão: define papel, monta a navegação certa (cliente/admin)
        e, se o login veio do carrinho, volta direto para ele."""
        nonlocal papel_atual, indice_atual, usuario_atual, apos_login
        usuario_atual = dict(usuario)
        papel_atual = usuario["tipo_acesso"]
        nav.destinations = destinos_admin if papel_atual == "admin" else destinos_cliente
        topo.visible = True
        nav.visible = True
        btn_sair.icon = ft.Icons.LOGOUT
        btn_sair.tooltip = "Sair da conta"
        voltar_ao_carrinho = apos_login == "carrinho" and bool(carrinho)
        apos_login = None
        if voltar_ao_carrinho:
            indice_atual = 1
            nav.selected_index = 1
            abrir_carrinho()
        else:
            indice_atual = 0
            nav.selected_index = 0
            abrir_inicio()
        atualizar_badge()
        mostrar_mensagem(page, f"Bem-vindo(a), {usuario['nome']}!")
        page.update()

    def entrar_como_visitante(e=None):
        """Modo visitante: pode navegar e montar carrinho, mas precisa de login para comprar."""
        nonlocal papel_atual, indice_atual, usuario_atual
        usuario_atual = None
        papel_atual = "cliente"
        indice_atual = 0
        nav.destinations = destinos_cliente
        nav.selected_index = 0
        topo.visible = True
        nav.visible = True
        btn_sair.icon = ft.Icons.LOGIN
        btn_sair.tooltip = "Entrar na conta"
        abrir_inicio()
        mostrar_mensagem(page, "Você está como visitante. Faça login para concluir a compra.")
        page.update()

    def ir_para_login(cadastro=False):
        """Leva o visitante à tela de login/cadastro lembrando de voltar ao carrinho depois."""
        nonlocal papel_atual, apos_login
        apos_login = "carrinho" if carrinho else None
        papel_atual = None
        topo.visible = False
        nav.visible = False
        if cadastro:
            abrir_cadastro_cliente()
        else:
            abrir_login_cliente()

    def abrir_login_cliente(e=None):
        usuario = campo("Usuário", "Seu nome de usuário")
        senha = campo("Senha", password=True)

        def autenticar(ev):
            # Só contas ativas conseguem entrar.
            with conectar() as conn:
                registro = conn.execute(
                    "SELECT * FROM usuarios WHERE usuario = ? AND ativo = 1",
                    ((usuario.value or "").strip(),),
                ).fetchone()
            if registro and verificar_senha(senha.value or "", registro["senha_hash"]):
                entrar_como_usuario(registro)
            else:
                mostrar_mensagem(page, "Verifique se o usuário e a senha estão corretos. Se estiverem, a conta pode estar desativada.", True, "Não foi possível entrar")

        conteudo.content = ft.Container(
            expand=True, alignment=ft.Alignment.CENTER, padding=20,
            content=ft.Container(
                width=430, bgcolor=SURFACE, border=ft.Border.all(1, BORDER),
                border_radius=16, padding=24,
                content=ft.Column([
                    ft.Icon(ft.Icons.PERSON_OUTLINE, size=45, color=ACCENT),
                    texto("Acesso do cliente", 23, DARK, ft.FontWeight.BOLD),
                    texto("Entre para comprar e acompanhar seus pedidos.", 13, MUTED),
                    usuario, senha,
                    botao("Entrar", autenticar, True, ft.Icons.LOGIN),
                    ft.TextButton("Criar uma conta", on_click=abrir_cadastro_cliente),
                    ft.TextButton("Voltar", on_click=lambda ev: abrir_login()),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=12, tight=True),
            ),
        )
        page.update()

    def abrir_cadastro_cliente(e=None):
        """Auto-cadastro de cliente, com validação de nome, usuário e senha."""
        nome = campo("Nome completo")
        usuario = campo("Nome de usuário", "Escolha um login")
        senha = campo("Senha", password=True)
        confirmar = campo("Confirmar senha", password=True)

        def cadastrar(ev):
            nome_v = (nome.value or "").strip()
            usuario_v = (usuario.value or "").strip()
            senha_v = senha.value or ""
            if not nome_v or not usuario_v or not senha_v:
                mostrar_mensagem(page, "Preencha todos os campos.", True)
                return
            if len(nome_v.split()) < 2:
                mostrar_mensagem(page, "Digite seu nome completo, com nome e sobrenome.", True, "Nome incompleto")
                return
            if len(usuario_v) < 3 or " " in usuario_v:
                mostrar_mensagem(page, "O nome de usuário precisa ter ao menos 3 caracteres e não pode ter espaços.", True, "Usuário inválido")
                return
            if len(senha_v) < 6:
                mostrar_mensagem(page, "A senha precisa ter pelo menos 6 caracteres.", True, "Senha muito curta")
                return
            if senha_v != (confirmar.value or ""):
                mostrar_mensagem(page, "A senha e a confirmação precisam ser iguais. Digite novamente.", True, "Senhas diferentes")
                return
            try:
                with conectar() as conn:
                    conn.execute(
                        "INSERT INTO usuarios (nome, usuario, senha_hash, tipo_acesso, ativo, criado_em) VALUES (?, ?, ?, 'cliente', 1, ?)",
                        (nome_v, usuario_v, gerar_hash_senha(senha_v), datetime.now().strftime("%Y-%m-%d %H:%M:%S")),
                    )
                mostrar_mensagem(page, "Conta criada! Faça seu login.")
                abrir_login_cliente()
            except sqlite3.IntegrityError:
                mostrar_mensagem(page, "Esse nome de usuário já está em uso. Escolha outro.", True, "Usuário indisponível")

        conteudo.content = ft.Container(
            expand=True, alignment=ft.Alignment.CENTER, padding=20,
            content=ft.Container(
                width=430, bgcolor=SURFACE, border=ft.Border.all(1, BORDER),
                border_radius=16, padding=24,
                content=ft.Column([
                    ft.Icon(ft.Icons.PERSON_ADD_ALT_1, size=45, color=ACCENT),
                    texto("Criar conta", 23, DARK, ft.FontWeight.BOLD),
                    nome, usuario, senha, confirmar,
                    botao("Cadastrar", cadastrar, True, ft.Icons.PERSON_ADD),
                    ft.TextButton("Voltar ao login", on_click=abrir_login_cliente),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=11, tight=True),
            ),
        )
        page.update()

    def abrir_login_admin(e=None):
        usuario = campo("Usuário", "Digite seu usuário administrativo")
        senha = campo("Senha", password=True)

        def autenticar(ev):
            # Exige conta ativa E do tipo admin.
            with conectar() as conn:
                registro = conn.execute(
                    "SELECT * FROM usuarios WHERE usuario = ? AND tipo_acesso = 'admin' AND ativo = 1",
                    ((usuario.value or "").strip(),),
                ).fetchone()
            if registro and verificar_senha(senha.value or "", registro["senha_hash"]):
                entrar_como_usuario(registro)
            else:
                mostrar_mensagem(page, "Usuário ou senha incorretos, ou esta conta não tem acesso administrativo.", True, "Acesso negado")

        conteudo.content = ft.Container(
            expand=True, alignment=ft.Alignment.CENTER,
            content=ft.Container(
                width=430, bgcolor=SURFACE, border=ft.Border.all(1, BORDER),
                border_radius=16, padding=24,
                content=ft.Column([
                    ft.Icon(ft.Icons.ADMIN_PANEL_SETTINGS_OUTLINED, size=48, color=ACCENT),
                    texto("Acesso administrativo", 23, DARK, ft.FontWeight.BOLD),
                    texto("Entre com uma conta autorizada para administrar a loja.", 13, MUTED),
                    usuario, senha,
                    botao("Entrar como administrador", autenticar, True, ft.Icons.LOGIN),
                    ft.TextButton("Voltar", on_click=lambda ev: abrir_login()),
                    texto("Primeiro acesso: admin / admin123. Altere a senha após entrar.", 11, MUTED),
                ], horizontal_alignment=ft.CrossAxisAlignment.CENTER, spacing=13, tight=True),
            ),
        )
        page.update()

    def sair_da_conta():
        """Logout: limpa a sessão e o carrinho. Visitante apenas é levado ao login."""
        nonlocal papel_atual, indice_atual, usuario_atual, apos_login
        if usuario_atual is None:
            # Visitante: o botão leva ao login e mantém o carrinho.
            ir_para_login()
            return
        papel_atual = None
        usuario_atual = None
        apos_login = None
        indice_atual = 0
        carrinho.clear()
        atualizar_badge()
        topo.visible = False
        nav.visible = False
        abrir_login()
        page.update()

    def abrir_login():
        """Tela de entrada: escolher cliente, administrador ou continuar como visitante."""
        topo.visible = False
        nav.visible = False
        conteudo.content = ft.Container(
            expand=True,
            alignment=ft.Alignment.CENTER,
            padding=20,
            content=ft.Container(
                width=520,
                bgcolor=SURFACE,
                border=ft.Border.all(1, BORDER),
                border_radius=18,
                padding=28,
                content=ft.Column(
                    [
                        ft.Container(
                            width=62,
                            height=62,
                            bgcolor=ACCENT,
                            border_radius=16,
                            alignment=ft.Alignment.CENTER,
                            content=ft.Icon(ft.Icons.CHECKROOM, color=ft.Colors.WHITE, size=34),
                        ),
                        texto("VESTE+", 30, DARK, ft.FontWeight.BOLD),
                        texto("MODA • ESTILO • VOCÊ", 10, ACCENT_DARK, ft.FontWeight.BOLD),
                        texto("Como deseja acessar a loja?", 17, DARK, ft.FontWeight.BOLD),
                        texto("Escolha o tipo de acesso para continuar.", 13, MUTED),
                        ft.Container(height=5),
                        botao("Entrar como cliente", abrir_login_cliente, True, ft.Icons.SHOPPING_BAG_OUTLINED),
                        botao("Entrar como administrador", abrir_login_admin, False, ft.Icons.ADMIN_PANEL_SETTINGS_OUTLINED),
                        ft.TextButton("Continuar sem login", icon=ft.Icons.PERSON_OUTLINE, on_click=entrar_como_visitante)
                    ],
                    horizontal_alignment=ft.CrossAxisAlignment.CENTER,
                    spacing=13,
                    tight=True,
                ),
            ),
        )
        page.update()

    # ---------- Montagem inicial da página ----------
    page.add(
        ft.Column(
            [
                topo,
                conteudo,
                nav,
            ],
            spacing=0,
            expand=True,
        )
    )

    abrir_login()


if __name__ == "__main__":
    ft.run(main)