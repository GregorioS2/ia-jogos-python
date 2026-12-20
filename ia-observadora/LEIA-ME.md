# IA Observadora

Programa separado do jogo. Ela não sabe nada sobre nenhum programa: recebe só a **imagem** da janela que você
escolher e só consegue **apertar teclas e clicar** dentro dela. Aprende por tentativa e erro (Ator-Crítico).

## Como usar
1. Abra a janela que quer que ela aprenda (o jogo, o Bloco de Notas, o Paint...).
2. Abra a IA Observadora, escolha a janela na lista e clique em **Começar a aprender**.
3. Clique na janela escolhida para ela ficar na frente. A IA só age quando ela está na frente.
4. **F12** pausa na hora. **Parar** salva o cérebro (fica em `cerebros/`, um por janela).

## O que aparece na tela da IA
- O que ela vê: a janela inteira e a versão 48×27 em tons de cinza que entra na rede.
- Os 96 neurônios da camada oculta acendendo (laranja = positivo, azul = negativo).
- A chance de cada uma das 30 ações. No começo é tudo parecido (aleatório); com o tempo, as ações que dão recompensa crescem.
- O gráfico de recompensa.

## De onde vem a recompensa
- **Canhões ao Vento**: o jogo publica um placar (dano causado, vida perdida, abatidos) em `%TEMP%\canhoes_placar.json`.
- **Qualquer outra janela**: curiosidade, ou seja, ganha ponto quando a ação muda a imagem.
  No Bloco de Notas ela tende a descobrir que apertar letras faz texto aparecer; no Paint, que arrastar desenha.

## Segurança
Só age com a janela escolhida na frente; nunca usa Ctrl, Alt ou Win; não clica na faixa de cima da janela (menus); F12 para tudo.

## Aula com a Professora (imitação)
O botão **Ter aula com a Professora** roda `imitacao.py`: o jogo roda escondido, a Professora joga olhando os números
e a Observadora aprende a copiar só pela imagem (120×65). No teste ela concordou com a Professora em ~81% das
situações que nunca tinha visto. O cérebro fica salvo para a janela "Canhões ao Vento".
