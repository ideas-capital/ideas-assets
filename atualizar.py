"""Resumo do mercado sob pedido, com dados reais e sem abrir o app. Não usa IA e não lê a carteira.

  python atualizar.py                 lista do radar inteira
  python atualizar.py --grupo EUA     só um mercado (Brasil, EUA ou Cripto)
  python atualizar.py AAPL PETR4      análise detalhada só desses ativos
"""
import argparse
import sys
import warnings


def main() -> int:
    warnings.filterwarnings("ignore")
    p = argparse.ArgumentParser(description="Resumo do mercado com dados atualizados")
    p.add_argument("ativos", nargs="*")
    p.add_argument("--grupo", action="append", choices=["Brasil", "EUA", "Cripto"])
    a = p.parse_args()
    from pwass.services import briefing
    sys.stdout.reconfigure(encoding="utf-8")
    groups = a.grupo or ([] if a.ativos else ["Brasil", "EUA", "Cripto"])
    print(briefing.build(groups, a.ativos, lambda f, t="": print(f"{f:4.0%} {t}", file=sys.stderr)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
