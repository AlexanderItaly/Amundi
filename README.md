## Confronto rendimento XEON vs Conto Deposito

Script Python che:
- recupera l'€STR odierno dalla ECB Data API
- calcola il rendimento netto di ETF XEON (tassazione 13,39%) vs Conto Deposito (tassazione 26%)
- ipotizza tassi costanti nel periodo

### Requisiti

```
pip install -r requirements.txt
```

### Uso

Esempio base (10.000 EUR per 365 giorni, CDP al tasso €STR, XEON = €STR + 0 bps):

```
python compare_xeon_cdp.py --amount 10000 --days 365
```

Specificare uno spread per XEON (in basis points), es. 7 bps = 0,07%:

```
python compare_xeon_cdp.py --amount 10000 --days 365 --xeon-extra-bps 7
```

Impostare il tasso lordo del conto deposito (in %):

```
python compare_xeon_cdp.py --cdp-lordo 3.5
```

Le aliquote sono personalizzabili:

```
python compare_xeon_cdp.py --xeon-tax 13.39 --cdp-tax 26
```

Note: l'€STR è prelevato come serie `EST.B.EU000A2X2A25.WT` (Volume-weighted trimmed mean rate) con ultima osservazione disponibile.