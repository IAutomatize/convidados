# Convidados

Planejador visual de um casamento simples e econômico ao ar livre, com estrutura para 100 convidados.

- `index.html`: o espaço em 3D interativo. Pelo botão **Convidados** você digita o nome e a pessoa aparece sentada numa cadeira (individual, casal lado a lado, ou família com até 3 filhos), escolhendo mulher ou homem (menina ou menino) e a aparência (pele, cabelo, cor do cabelo, roupa). Para trocar de lugar, toque em **Mover** na lista ou direto na pessoa na cena, e depois num lugar marcado. Pelo botão **Padrinhos** você coloca casais ou padrinhos individuais de pé ao lado do altar, do lado da noiva ou do noivo. O padre fica sob o arco.
- **Planejar**: painel com o resumo do casamento (nomes, data, local, contagem regressiva), tarefas com prazo e responsável (com sugestões prontas), gastos com previsto, pago e vencimento contra o orçamento, fornecedores com situação, cronograma do dia hora a hora e notas livres. O nome do casal e a data aparecem na placa de boas-vindas da cena.
- Cada convidado tem presença (pendente, confirmado, não vai), lado (noiva, noivo, ambos), telefone e observação; a lista tem filtros, busca e botão de copiar para mandar no WhatsApp.
- `fotos.html`: galeria com fotos realistas da montagem vazia, renderizadas no Blender.

Tudo é compartilhado: fica no Supabase (projeto **convidados**, tabelas `casamento_convidados` e `casamento_planejamento`) e qualquer pessoa com o link vê e edita as mesmas pessoas, ao vivo, em qualquer aparelho. Se a conexão cair, a página continua funcionando e guarda uma cópia no navegador. O SQL que cria a tabela está em `supabase.sql`.

## O que tem no espaço

- 100 cadeiras brancas em 10 fileiras de 10 (5 de cada lado)
- Corredor central de 1,7 m com passadeira de juta e pétalas soltas
- Altar baixo de madeira com arco simples e voal branco
- Margaridas, mosquitinho e eucalipto em 15 potes de vidro sobre tocos de madeira
- 3 mesas de apoio: recepção (livro de recados), bebidas e mesinha do altar
- Cordões de lâmpadas presos em 6 postes de madeira
- Gramado, arbustos e árvores em volta
- Área ocupada: cerca de 11 × 17 m

## Fotos realistas (Blender)

As imagens em `fotos/` saem de `cena_blender.py`, que monta a cena inteira por código e renderiza com Cycles. Céus (HDRI), árvores, arbustos, grama, flores silvestres e texturas vêm do [Poly Haven](https://polyhaven.com) (CC0).

Para gerar de novo (Blender 5.2 ou mais novo):

```bash
python3 baixar_assets.py ~/assets-casamento
```

```bash
/Applications/Blender.app/Contents/MacOS/Blender -b --python cena_blender.py -- --assets ~/assets-casamento --out fotos --samples 160
```

Opções úteis: `--shots entrada-tarde,geral-noite` para renderizar só algumas vistas, `--res 40 --samples 48 --grass 0.3` para um teste rápido.

## 3D interativo

Abra `index.html` (precisa de internet para carregar o Three.js pela CDN). Arraste para girar; há vistas prontas e os horários de tarde e anoitecer. A página foi pensada primeiro para celular.

O cenário usa materiais reais do Poly Haven convertidos para a web em `assets/` (cerca de 19 MB): céu fotografado (HDRI) que também ilumina a cena, árvores e arbustos escaneados, tufos de grama, flores do campo e texturas de madeira, juta e linho. Para gerar de novo a partir dos assets baixados:

```bash
/Applications/Blender.app/Contents/MacOS/Blender -b --python exportar_web.py -- --assets ~/assets-casamento --out assets
```

Para rodar localmente:

```bash
python3 -m http.server 8000
```
