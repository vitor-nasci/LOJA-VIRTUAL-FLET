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
6. Pagamento: Meramente ilustrativo, não há conexão bancária real.
7. Pedidos: histórico do cliente e acompanhamento por linha do tempo.
   Administrador vê todos os pedidos, avança o status e apaga pedidos.
8. Administração de produtos: cadastrar, editar e remover (CRUD).
9. Administração de usuários: cadastrar, editar e excluir contas.

TECNOLOGIAS
--------------------------
Python 3.13.2
Flet: 1.1.2
