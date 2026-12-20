# Canhões ao Vento

Jogo de artilharia por turnos, com uma IA que aprendeu a mirar sozinha.

## Como jogar
- `py jogo.py` (ou o atalho na Área de Trabalho)
- **A / D** andar · **↑ / ↓** ângulo · **segure ESPAÇO** para carregar a força e solte para atirar
- **1 a 6** itens (gastam energia; 100 por turno) · **U** liga o super quando a barra roxa enche
- O vento muda todo turno. O terreno quebra com as explosões; cair num buraco sem fundo é morte.

## Itens
| Tecla | Item | Energia |
|---|---|---|
| 1 | Tiro duplo | 70 |
| 2 | Tiro triplo (leque, 70% de dano cada) | 50 |
| 3 | Força +50% | 40 |
| 4 | Teleporte (vai para onde a bala cair) | 70 |
| 5 | Cura +250 | 60 |
| 6 | Escudo (metade do dano até seu próximo turno) | 50 |

## Arquivos
- `motor.py` física, terreno, itens e turnos (sem gráficos)
- `ia.py` rede neural (3 entradas → 32 neurônios → ângulo e força) e o treino por Estratégia Evolutiva
- `treinar.py` treina pelo terminal: `py treinar.py 600`
- `jogo.py` tela, menu e modos (vs IA, 2 jogadores, IA vs IA)
- `cerebro.npz` o cérebro treinado

## Modo Masmorra (menu 5 e 6)
- O mapa tem 3200 px e a tela mostra 1200: a câmera segue quem está agindo (você, a bala ou o inimigo da vez).
- **Minimapa** no canto superior direito mostra o mapa inteiro, os inimigos (vermelho) e o pedaço que a tela vê.
- **Q/E** ou a **rodinha do mouse** (ou encostar o mouse na borda) para olhar o mapa; **C** volta a câmera; **P** passa a vez.
- Ondas: os inimigos saem sempre dos mesmos portais (direita, céu e, a partir da onda 3, esquerda). Chefe a cada 5 ondas.
- Inimigos: Rastejante (corpo a corpo), Atirador (atira em você), Voador (vem pelo ar) e Chefe.
- No modo 6 a IA joga sozinha com **mira perfeita**: antes de cada tiro ela simula milhares de tiros possíveis
  (ângulo × força, com o vento e o terreno atuais) e escolhe o que acerta. Também prioriza ameaças e usa cura e escudo para sobreviver.

## Mapas de masmorra (terreno 2D)
- Cada pixel do mapa é ar, **terra** (a explosão cava) ou **pedra** (inquebrável). Isso permite plataformas no ar,
  tetos de caverna, túneis, paredes, fossos e buracos sem fundo. Cair no vazio é morte.
- Salas em rotação (troca a cada 5 ondas): Fosso da Ponte, Plataformas Suspensas, Caverna Baixa, Escadaria, Ilhas no Vazio,
  e depois todos os mapas que você salvar no editor.
- Cada sala tem pontos de nascimento fixos: herói, monstros de chão na frente, atrás e voadores.
- A mira perfeita, os monstros e o andar respeitam o terreno novo: não atravessam paredes nem tetos.

## Editor de mapas (opção 7 do menu)
1 terra, 2 pedra, 3 apagar/buraco (o botão direito também apaga), 4 herói, 5 monstro na frente, 6 monstro atrás, 7 voador.
+/- ou Shift+roda mudam o pincel. ←/→ ou a roda rolam o mapa. N renomeia, S salva (em `mapas/`), L abre um mapa salvo,
M carrega as salas prontas como modelo, T testa jogando e Y testa com a IA de mira perfeita.
