"""Fase 0 — ingestão do estabelecimentos.csv (~6 GB) em arrays compactos.

Roda UMA vez; gera grafo_cache/estabelecimentos.npz (poucas centenas de MB) alinhado aos
nós do grafo. Depois o dash carrega só esse artefato.

    .venv/bin/python ingerir_estab.py
"""
import sys
sys.path.insert(0, "src")
import redesocios as rds

if __name__ == "__main__":
    g = rds.carregar_grafo()
    rds.ingerir_estabelecimentos(g)
