# Fixture PnL calculable à la main

Clôtures ACME : 50 EUR (26/11) → 52 EUR (27/11). BETA : 30 → 29. GAMMA : 100 → **cours absent le 27/11**.

| Book | Trader | Calcul du 27/11 | PnL |
|---|---|---|---|
| EQ-PAR-01 | Alice | 60 × 2 + achat 10 à 51 → 10 × (52 − 51) | 130 |
| EQ-PAR-01 | Bob | 40 × 2 | 80 |
| **EQ-PAR-01** | | | **210** |
| EQ-PAR-02 | Carol | position courte −20 × (29 − 30) | 20 |
| EQ-PAR-02 | Dave | 50 × (29 − 30) + vente −10 à 29,5 → −10 × (29 − 29,5) | −45 |
| **EQ-PAR-02** | | | **−25** |
| EQ-PAR-03 | Erin | GAMMA sans cours le 27/11 : ligne signalée, PnL non calculé | — |
| EQ-PAR-03 | Zoe-SENTINEL-7f3a | 5 × 2 | 10 |
| **Desk Equity Cash** | | | **195** |

`Zoe-SENTINEL-7f3a` est la valeur sentinelle : elle ne doit apparaître dans aucune requête envoyée à un LLM.
