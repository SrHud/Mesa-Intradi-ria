"""Diagnóstico local opcional. Sem banco, serviços de IA ou envio de ordens."""

from datetime import datetime
from time import time
import os

import mt5xp as xp


def diagnosticar(*, api=None, relogio=time):
    print("Mesa V8  /  Diagnóstico local da XP")
    print("Use o MT5 já aberto e conectado. Exiba PETR4 e BOVA11 na Observação do Mercado.")
    print("A leitura é temporária. O teste não grava cotações e não muda as opções da mesa.\n")
    sucesso = True
    with xp.sessao(api=api, relogio=relogio):
        try:
            for s in ("PETR4.SA", "BOVA11.SA"):
                d = xp.retrato(s)
                estado = xp.estado()
                if not estado["conectado"]:
                    print(estado["status"])
                    return 1
                motivo = d.get("erro_referencia", d["erro"])
                if motivo:
                    print(f"{s:<10} {motivo}")
                    sucesso = False
                    continue
                hora = datetime.fromisoformat(d["instante"]).astimezone(xp.BRT)
                leitura = "negócio e ofertas válidos"
                if estado["livro"]:
                    leitura += " · livro " + (
                        "válido" if d["oferta7"]["qtd_bid"] else "indisponível"
                    )
                series, _ = xp.series(s, relogio())
                print(f"{s:<10} {hora:%Hh%Mmin%Ss} BRT · {leitura}")
                print(
                    f"           Velas fechadas em M1 e M5 · {len(series[60])} e {len(series[300])}"
                )
        finally:
            xp.drenar()
    if sucesso:
        print("\nLeitura disponível para a amostra neste instante.")
        return 0
    print("\nConexão reconhecida. Repita durante o pregão, após as primeiras velas completas.")
    return 2


if __name__ == "__main__":
    os.environ["MESA_MT5"] = "1"
    try:
        raise SystemExit(diagnosticar())
    except (Exception, KeyboardInterrupt):
        print("Diagnóstico interrompido. Confira o terminal e a instalação local do Python.")
        raise SystemExit(1) from None
