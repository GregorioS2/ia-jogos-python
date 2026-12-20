"""Treina a IA. Rode: py treinar.py   (ou: py treinar.py 500  para mais gerações)
O progresso fica salvo em cerebro.npz; rodar de novo continua de onde parou."""
import sys
import time
import ia

sys.stdout.reconfigure(encoding="utf-8")

if __name__ == "__main__":
    geracoes = int(sys.argv[1]) if len(sys.argv) > 1 else 600
    print(f"Treinando a IA por {geracoes} gerações...\n")
    t = time.time()
    ia.treinar(geracoes)
    print(f"\nPronto em {time.time() - t:.0f} s. Cérebro salvo em {ia.ARQUIVO}")
