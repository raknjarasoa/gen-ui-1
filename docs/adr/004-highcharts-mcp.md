# ADR-004 · Pas de Highcharts MCP au runtime

**Statut** : accepté (30/11/2026)

## Contexte
Highcharts propose des serveurs MCP (aide au développement, rendu d'images).

## Décision
Ne pas l'utiliser au runtime. Angular rend déjà Highcharts en natif et interactif, à partir de la config du widget.

## Raisons
- Ces serveurs servent un client LLM de type chat : ils renvoient des images ou des conseils.
- Une image ferait perdre le drill-down, le thème clair/sombre et l'accessibilité, et ajouterait latence et
  dépendance externe pour des chiffres internes.

## Usage possible
En développement, dans l'IDE, pour valider des options Highcharts.
