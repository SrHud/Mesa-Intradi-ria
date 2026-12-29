"""Confirma os quatro conectores por metadados, sem executar Actors."""

from conector4 import ATORES, ErroConector, verificar


def main():
    falhas = 0
    print("Apify • consulta de metadados, sem iniciar Actors\n", flush=True)
    for servidor, actor in ATORES.items():
        try:
            verificar(servidor, actor)
        except ErroConector as erro:
            falhas += 1
            print(f"[!] {actor} — {erro}")
            print(f"    Confira a conexão e o registro {servidor}. Para renovar o acesso, use codex mcp login {servidor}", flush=True)
        else:
            print(f"[OK] {actor} ({servidor})", flush=True)
    print(f"\n{len(ATORES) - falhas}/{len(ATORES)} conexões verificadas. Nenhum Actor iniciado.")
    return int(bool(falhas))


if __name__ == "__main__":
    raise SystemExit(main())
