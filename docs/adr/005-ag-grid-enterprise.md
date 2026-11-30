# ADR-005 · AG Grid Enterprise, un seul chemin

**Statut** : accepté (30/11/2026)

## Contexte
La demande initiale citait AG Grid Community ; le cockpit cible utilise le regroupement de lignes, réservé à
Enterprise. Supporter les deux éditions doublerait le code de référence.

## Décision
Enterprise uniquement : `RowGroupingModule`, regroupement `groupBy` puis grain book › trader, ligne de total.
Seuls les modules utilisés sont enregistrés (`apps/web/src/main.ts`).

## Conséquences
- Sans clé, filigrane et message dans la console. Clé à injecter au build (`define.AG_GRID_LICENSE_KEY`).
- Un lecteur sans licence peut basculer sur Community en agrégeant `groupBy` dans `compute_pnl`
  (les lignes arrivent déjà agrégées par DuckDB) et en retirant `rowGroup` du builder.
