# ADR-002 · Le LLM écrit un ViewSpec, Angular construit le GridConfig

**Statut** : accepté (30/11/2026)

## Contexte
Un cockpit PnL réel repose sur un GridConfig énorme (colonnes, regroupements, filtres, formatters).

## Décision
Le LLM produit un **ViewSpec** court et validé (`libs/catalog`). Un builder déterministe côté Angular
(`libs/web-genui/src/build-*.ts`) le transforme en options AG Grid et Highcharts.

## Raisons
- Un GridConfig AG Grid contient des fonctions (formatters, renderers, comparateurs) qui ne passent pas en JSON.
- Schéma court = moins d'erreurs avec un modèle on-prem de taille moyenne.
- Le même builder sert un cockpit sans IA. Le builder se teste unitairement.

## Conséquences
- Le ViewSpec est dupliqué en Python (source) et en TypeScript (miroir). Un exemple commun
  (`view-spec.example.json`) est vérifié par les deux suites de tests.
