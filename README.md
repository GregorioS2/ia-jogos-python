# IA e jogos em Python

Três programas que conversam entre si, feitos só com Python, `numpy`, `pygame-ce`, `Pillow` e `tkinter`.

| Pasta | O que é |
|---|---|
| [`canhoes-ao-vento`](canhoes-ao-vento) | Jogo de artilharia por turnos (vento, ângulo, força, itens), com modo masmorra em mapas 2D destrutíveis (terra que quebra, pedra inquebrável, plataformas, cavernas, buracos) e editor de mapas. |
| [`ia-professora`](ia-professora) | Rede neural 3→32→2 treinada por **estratégias evolutivas**: recebe distância, altura e vento e decide ângulo e força (~63% de acertos). Tem tela própria mostrando as ligações dos neurônios e um modo que explora tiros novos e aprende com eles. |
| [`ia-observadora`](ia-observadora) | IA que **só vê pixels** de qualquer janela (120×65) e aprende por ator-crítico. Pode ter "aula" com a Professora por **imitação** (behavior cloning): chega a 81% de concordância em situações nunca vistas. |

## Destaques técnicos
- Física vetorizada com numpy para simular centenas de tiros de uma vez (mira perfeita por busca em grade grossa + fina).
- Estratégias evolutivas com amostragem antitética, ranking, Adam e validação para guardar o melhor cérebro.
- Captura de janela e envio de teclas via Win32 (`ctypes`), com parada de emergência em F12.
- Imitação: o jogo roda sem tela (`SDL_VIDEODRIVER=dummy`), a Professora joga e a Observadora aprende a copiar só pela imagem.

## Como rodar
```
pip install numpy pygame-ce pillow
python canhoes-ao-vento/jogo.py
python ia-professora/ia_professora.py
python ia-observadora/ia_observadora.py
```
As IAs que apertam teclas funcionam no Windows.
