# ADR-006 · Endpoint AG-UI écrit à la main, A2UI dans un événement CUSTOM

**Statut** : accepté pendant l'implémentation (30/11/2026)

## Contexte
Le plan prévoyait l'adaptateur `ag_ui_adk`. Il fallait aussi faire voyager l'A2UI vers le navigateur
**sans** le faire passer par le contexte du LLM.

## Décision
- L'endpoint `/agui` (`apps/orchestrator/src/orchestrator/main.py`, ~130 lignes) transforme lui-même les
  événements ADK en événements AG-UI, avec `ag-ui-protocol`.
- Les tools déposent les messages A2UI dans une boîte d'envoi par conversation (`surfaces.py`) ; l'endpoint
  les émet en `CUSTOM {name: "a2ui"}`. Le résultat d'outil rendu au LLM ne contient que des totaux.

## Raisons
- Chaque événement du protocole est lisible et journalisé : c'est un projet de référence.
- Un résultat d'outil normal repasserait dans le prompt suivant : les lignes de PnL fuiraient vers le LLM.

## Mise à jour (03/12/2026, plan v5)
L'endpoint écrit à la main reste : chaque événement est toujours visible et journalisé. Le `CUSTOM a2ui` et la
boîte d'envoi `surfaces.py` disparaissent avec A2UI (ADR-008). La boîte d'envoi est désormais celle du run
(`agent_state.py`) : elle contient des `STATE_DELTA`, un par widget, émis juste après chaque outil. Le résultat
d'outil rendu au LLM ne contient toujours que des totaux et des ids.
