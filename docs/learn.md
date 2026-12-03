# Apprendre l'UI agentique en lisant le code

Le projet montre comment un agent **pilote une application existante** : il ne dessine pas d'écran, il modifie
l'état des vues et des cockpits, comme un utilisateur. Ce parcours lit les fichiers dans l'ordre d'une requête.
Plan complet : [plan-v5.html](plan-v5.html).

## Le parcours

| # | Fichier | Ce qu'il apprend |
|---|---|---|
| 1 | `libs/contracts/src/contracts/widget.py` | ce que l'agent a le droit d'écrire : `WizardModel`, `Presentation` |
| 2 | `libs/contracts/src/contracts/agent_state.py` | ce que l'agent voit : `AgentState`, `WidgetState`, `rev` |
| 3 | `libs/web-widgets/src/wizard.ts` | intention ⇄ config sauvegardée : `configFromWizard`, `wizardFromConfig` |

La suite du parcours (store, AG-UI, outils, A2A, MCP) arrive avec les étapes suivantes du plan.

## 1 · Les contrats

L'agent écrit **exactement ce que le wizard de l'application produit** : un `WizardModel` (type, source, mesures,
regroupement, filtres, type de graphique, titre). Il n'écrit jamais de config AG Grid ou Highcharts.
Un widget qu'il crée est donc identique à un widget créé à la main.

Ce qui n'a pas d'écran dans l'app (tooltips, axes, légende, formats) passe par `Presentation` : des options
**nommées** (`"format": "keur"`), jamais du code. Le navigateur traduit chaque nom en fonction.

Pydantic est la source. `libs/contracts/export_schema.py` exporte le schéma JSON, et le même exemple
(`agent-state.example.json`) est vérifié par les deux suites :

```bash
uv run pytest libs/contracts              # chaque règle de validation a son test
npx vitest run --root libs/web-widgets    # contracts.spec.ts : mêmes champs, mêmes valeurs, aller-retour du wizard
```

Les mêmes noms partout : `WizardModel`, `Presentation`, `WidgetState`, `AgentState`, `rev`, en Python
comme en TypeScript (`libs/web-widgets/src/contracts.ts`). `WidgetConfig` n'existe qu'en TypeScript : c'est la
forme interne de l'app (une partie visuelle + le `gridConfig` lu par l'API de calcul).

Règle de sérialisation : Python envoie toujours `model_dump(mode="json", exclude_none=True)`.
Absent = valeur par défaut, comme dans la config de l'app.
