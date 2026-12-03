# ADR-007 · Data-agent : calcul déterministe, LLM réservé à l'explication

**Statut** : accepté pendant l'implémentation (30/11/2026) · remplace le report prévu au plan v4

## Contexte
Le plan v4 reportait le « chemin data sans LLM ». À l'implémentation, deux problèmes sont apparus si le
data-agent passait par un LLM pour chaque calcul :
1. le LLM du data-agent recevrait les lignes (résultat d'outil MCP), donc la valeur sentinelle ;
2. il redéciderait le regroupement déjà fixé par le ViewSpec, avec un risque d'écart entre la grille et les données.

## Décision
`PnlDataAgent` (ADK `BaseAgent`) choisit selon le message A2A :
- **DataPart** `{measures, dimensions, filters, as_of}` → appel MCP direct, sans LLM, lignes renvoyées en DataPart ;
- **TextPart** (question) → `pnl_explainer` (LLM) qui n'a accès qu'aux outils agrégés.

## Conséquences
- Un seul appel LLM par question de chiffres (latence plus faible avec un modèle on-prem).
- A2A reste démontré dans les deux formes : données structurées et délégation en langage naturel.

## Mise à jour (03/12/2026, plan v5)
Le data-agent renvoie des **totaux, plus de lignes** : le DataPart `{measures, group_by, filters, as_of}` appelle
l'outil MCP `pnl_totals`. Les lignes ne prennent qu'un chemin, `app-api → widget` (`POST /api/compute`), et aucun
agent n'est dessus. Le calcul a quitté `mcp-pnl` pour `apps/app-api` ; `mcp-pnl` en est la façade MCP.
