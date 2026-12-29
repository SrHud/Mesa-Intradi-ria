"""Consulta pública pontual, sem alterar o histórico ou ativar provedores de pagamento."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta

import canais4
import cobertura4
import cotacoes
from motor import BR

CANAIS = (
    "Agenda BCE",
    "Agenda BLS",
    "Agenda Fed NY",
    "Agenda EIA",
    "CoinDesk",
    "Cointelegraph",
    "Decrypt",
    "YouTube · Fed",
    "Fed · discursos",
    "YouTube · BCB",
)


def main():
    agora = datetime.now(UTC)
    universo = set(cotacoes.AMPLIADO)
    print("MESA V8 • Verificação das fontes públicas")
    print(agora.astimezone(BR).strftime("%d/%m/%Y %Hh%M BRT"), "• sem IA, API com chave ou Apify\n")
    estados, registros = {}, []
    with ThreadPoolExecutor(max_workers=5) as pool:
        jobs = {k: pool.submit(canais4._consultar, k, agora, universo) for k in CANAIS}
        for k, job in jobs.items():
            try:
                itens, estados[k] = job.result()
                registros.extend(itens)
            except Exception as erro:
                estados[k] = f"Indisponível ({type(erro).__name__})"
    registros, estados = cobertura4.contingencia(registros, estados, agora, universo)
    for k, detalhe in estados.items():
        print(f"{k:<22} {detalhe}")
    print("\nLacunas nos calendários adicionais para os próximos 30 minutos")
    for s in ("EURUSD=X", "USO", "BTC-USD"):
        motivos = cobertura4.lacunas(s, agora, agora + timedelta(minutes=30), estados)
        print(f"{s:<12}", " ".join(motivos) or "Sem lacuna detectada nesse recorte.")
    print(
        "\nReservas podem bloquear. Esta verificação não analisa preços, eventos na janela ou votos."
    )
    print(
        "Uma resposta sem registro no recorte pode significar que não houve conteúdo recente pertinente."
    )


if __name__ == "__main__":
    main()
