# Convidados

Visualização 3D de um casamento simples e econômico ao ar livre, com estrutura para 100 convidados. O espaço aparece montado e vazio, sem pessoas.

## O que tem na cena

- 100 cadeiras brancas em 10 fileiras de 10 (5 de cada lado)
- Corredor central de 1,7 m com passadeira de juta e pétalas soltas
- Altar baixo de madeira com arco simples e voal branco
- Flores do campo em potes de vidro sobre tocos de madeira
- 3 mesas de apoio: recepção (livro de recados), bebidas e mesinha do altar
- Cordões de lâmpadas presos em 6 postes de madeira
- Gramado, arbustos e árvores em volta
- Área ocupada: cerca de 11 × 17 m

## Como usar

Abra o `index.html` no navegador (precisa de internet para carregar o Three.js pela CDN).

- Arraste para girar a câmera; role ou use pinça para aproximar.
- Vistas prontas: Visão geral, Entrada, Do altar e Aérea.
- Horário: Tarde ou Anoitecer (com as lâmpadas acesas).

Para rodar localmente:

```bash
python3 -m http.server 8000
```

e abra http://localhost:8000.

## Tecnologia

Uma única página HTML com [Three.js](https://threejs.org) 0.170: sombras suaves, céu físico, brilho das lâmpadas (bloom) e grama instanciada. Tudo é gerado por código, sem imagens ou modelos externos.
