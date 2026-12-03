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

## Précision (03/12/2026, plan v5) : le builder, c'est le wizard
Le ViewSpec a disparu avec A2UI (ADR-008), la décision reste : le code qui produit la config complète vit côté
Angular. L'agent écrit l'intention que le wizard de l'application produit déjà (`WizardModel`, `libs/contracts`),
et `configFromWizard` (`libs/web-widgets/src/wizard.ts`) en fait la config sauvegardée (partie visuelle +
`gridConfig`). Les builders (`build-*.ts`) la traduisent en options AG Grid et Highcharts, avec les réglages nommés
de `Presentation`. Contrats Python et miroir TypeScript, vérifiés sur `libs/contracts/agent-state.example.json`.
