#!/usr/bin/env python3
import argparse
import csv
import io
import math
import sys
from dataclasses import dataclass
from typing import Optional

import requests


ECB_ESTR_CSV_URL = (
    "https://data-api.ecb.europa.eu/service/data/EST/B.EU000A2X2A25.WT?lastNObservations=1"
)


@dataclass
class Inputs:
    principal_eur: float
    num_days: int
    xeon_tax_rate: float
    cdp_tax_rate: float
    xeon_extra_bps: float
    cdp_gross_apr_percent: Optional[float]


def fetch_estr_percent(session: Optional[requests.Session] = None) -> float:
    """Fetch the latest €STR (percent) from ECB Data API using CSV output.

    Returns a float in percentage units, e.g. 1.926 for 1.926%.
    """
    http = session or requests.Session()
    headers = {"Accept": "application/vnd.ecb.data+csv;version=1.0.0"}
    resp = http.get(ECB_ESTR_CSV_URL, headers=headers, timeout=20)
    resp.raise_for_status()

    # The CSV has a header row and one data row for the last observation
    csv_text = resp.text
    reader = csv.DictReader(io.StringIO(csv_text))
    for row in reader:
        value_str = row.get("Observation value") or row.get("OBS_VALUE")
        if value_str is None:
            continue
        try:
            return float(value_str)
        except ValueError:
            continue
    raise RuntimeError("Impossibile estrarre l'€STR dall'output ECB CSV")


def annual_percent_to_daily_rate_decimal(annual_percent: float) -> float:
    """Convert an APR in percent to a daily rate as a decimal using 365-day basis."""
    return (annual_percent / 100.0) / 365.0


def compound_net_interest(principal: float, daily_rate: float, days: int, tax_rate: float) -> float:
    """Compute net interest after tax with daily compounding.

    - principal: invested amount (EUR)
    - daily_rate: gross daily rate (decimal)
    - days: number of days
    - tax_rate: tax rate as decimal, e.g. 0.1339
    """
    if days <= 0 or principal <= 0:
        return 0.0
    gross_factor = (1.0 + daily_rate) ** days
    gross_interest = principal * (gross_factor - 1.0)
    net_interest = gross_interest * (1.0 - tax_rate)
    return net_interest


def compute(inputs: Inputs) -> None:
    session = requests.Session()
    estr_percent = fetch_estr_percent(session)

    # XEON gross APR approximation: €STR + extra bps
    xeon_gross_apr_percent = estr_percent + (inputs.xeon_extra_bps / 100.0)

    # CDP gross APR: user-provided or fallback to €STR
    cdp_gross_apr_percent = (
        inputs.cdp_gross_apr_percent if inputs.cdp_gross_apr_percent is not None else estr_percent
    )

    xeon_daily_rate = annual_percent_to_daily_rate_decimal(xeon_gross_apr_percent)
    cdp_daily_rate = annual_percent_to_daily_rate_decimal(cdp_gross_apr_percent)

    xeon_net_interest = compound_net_interest(
        inputs.principal_eur, xeon_daily_rate, inputs.num_days, inputs.xeon_tax_rate
    )
    cdp_net_interest = compound_net_interest(
        inputs.principal_eur, cdp_daily_rate, inputs.num_days, inputs.cdp_tax_rate
    )

    xeon_final = inputs.principal_eur + xeon_net_interest
    cdp_final = inputs.principal_eur + cdp_net_interest

    def fmt_pct(p: float) -> str:
        return f"{p:.4f}%"

    def fmt_eur(v: float) -> str:
        return f"€{v:,.2f}".replace(",", "_").replace("_", ".")  # enforce dot as thousands separator off

    print("=== Confronto rendimento: ETF XEON vs Conto Deposito ===")
    print(f"€STR odierno (WT): {fmt_pct(estr_percent)}")
    print(f"Periodo: {inputs.num_days} giorni | Capitale iniziale: {fmt_eur(inputs.principal_eur)}")
    print("")
    print("-- Ipotesi --")
    print(f"Tassazione XEON: {inputs.xeon_tax_rate*100:.2f}% | Tassazione CDP: {inputs.cdp_tax_rate*100:.2f}%")
    print(f"XEON APR lordo: €STR + {inputs.xeon_extra_bps:.2f} bps = {fmt_pct(xeon_gross_apr_percent)}")
    print(
        f"CDP APR lordo: {fmt_pct(cdp_gross_apr_percent)} (default: pari a €STR, modificabile con --cdp-lordo)"
    )
    print("")
    print("-- Risultati --")
    # Compute equivalent APR net for the period by annualizing net gain
    xeon_period_net_return = xeon_net_interest / inputs.principal_eur if inputs.principal_eur > 0 else 0.0
    cdp_period_net_return = cdp_net_interest / inputs.principal_eur if inputs.principal_eur > 0 else 0.0
    # Annualized net returns (simple comp conversion): (1+r_period)^(365/days)-1
    def annualize(period_return: float, days: int) -> float:
        if days <= 0:
            return 0.0
        return (1.0 + period_return) ** (365.0 / days) - 1.0

    xeon_annualized_net = annualize(xeon_period_net_return, inputs.num_days)
    cdp_annualized_net = annualize(cdp_period_net_return, inputs.num_days)

    print(f"XEON interesse netto: {fmt_eur(xeon_net_interest)} | Valore finale: {fmt_eur(xeon_final)}")
    print(f"CDP  interesse netto: {fmt_eur(cdp_net_interest)} | Valore finale: {fmt_eur(cdp_final)}")
    print(f"Rendimento netto annualizzato (XEON): {fmt_pct(xeon_annualized_net*100)}")
    print(f"Rendimento netto annualizzato (CDP):  {fmt_pct(cdp_annualized_net*100)}")

    print("")
    if xeon_final > cdp_final:
        delta = xeon_final - cdp_final
        print(f"Conclusione: XEON superiore di {fmt_eur(delta)} nel periodo scelto.")
    elif xeon_final < cdp_final:
        delta = cdp_final - xeon_final
        print(f"Conclusione: Conto deposito superiore di {fmt_eur(delta)} nel periodo scelto.")
    else:
        print("Conclusione: Parità nel periodo scelto.")


def parse_args(argv: list[str]) -> Inputs:
    parser = argparse.ArgumentParser(
        description=(
            "Confronta il rendimento di XEON vs conto deposito usando l'€STR odierno. "
            "Ipotizza tassi costanti nel periodo."
        )
    )
    parser.add_argument(
        "--amount",
        type=float,
        default=10000.0,
        help="Capitale iniziale in EUR (default: 10000)",
    )
    parser.add_argument(
        "--days",
        type=int,
        default=365,
        help="Numero di giorni del confronto (default: 365)",
    )
    parser.add_argument(
        "--xeon-extra-bps",
        type=float,
        default=0.0,
        help=(
            "Spread in basis points da aggiungere a €STR per approssimare il lordo di XEON (default: 0 bps). "
            "Esempio: 7 = +0,07%."
        ),
    )
    parser.add_argument(
        "--cdp-lordo",
        type=float,
        default=None,
        help="Tasso lordo annuo del conto deposito in percento. Se omesso, usa €STR.",
    )
    parser.add_argument(
        "--xeon-tax",
        type=float,
        default=13.39,
        help="Tassazione XEON in percento (default: 13,39)",
    )
    parser.add_argument(
        "--cdp-tax",
        type=float,
        default=26.0,
        help="Tassazione conto deposito in percento (default: 26)",
    )

    ns = parser.parse_args(argv)
    return Inputs(
        principal_eur=ns.amount,
        num_days=ns.days,
        xeon_tax_rate=ns.xeon_tax / 100.0,
        cdp_tax_rate=ns.cdp_tax / 100.0,
        xeon_extra_bps=ns.xeon_extra_bps,
        cdp_gross_apr_percent=ns.cdp_lordo,
    )


def main(argv: list[str]) -> None:
    try:
        inputs = parse_args(argv)
        compute(inputs)
    except requests.HTTPError as e:
        print(f"Errore HTTP dal servizio ECB: {e}")
        sys.exit(2)
    except Exception as e:
        print(f"Errore: {e}")
        sys.exit(1)


if __name__ == "__main__":
    main(sys.argv[1:])

