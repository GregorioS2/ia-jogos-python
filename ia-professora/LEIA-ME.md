# IA Professora

A IA antiga do jogo, agora como programa separado. Ela **não vê imagens**: só recebe 3 números que o
Canhões ao Vento publica em `%TEMP%\canhoes_estado.json` (distância até o alvo, diferença de altura e vento).
A rede neural (3 → 32 → 2) decide ângulo e força, e ela mesma aperta as setas e o espaço na janela escolhida.

- **Entrar na janela**: escolha o jogo (modo 1 contra a IA, ou modo 5 da masmorra). Ela joga como "Você".
- Em qualquer outra janela ela avisa que está **cega**, porque não recebe números.
- **Modo Explorar**: muda o tiro um pouco de propósito; se causou mais dano que a média, aprende com ele.
- A tela mostra a tabela com os números que entram, as ligações dos neurônios e um diário de tiros.
- O cérebro fica em `cerebro_professora.npz` (cópia do cérebro treinado no jogo).
