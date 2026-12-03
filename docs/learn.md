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
| 4 | `apps/web/src/app/layout.store.ts` | un seul point d'entrée pour modifier la page, `rev`, brouillon, versions |
| 5 | `apps/web/src/app/agent.service.ts` | AG-UI côté navigateur : projection, deltas, outils C |
| 6 | `apps/orchestrator/src/orchestrator/main.py` | AG-UI côté serveur : `RunAgentInput.state` reçu, `STATE_DELTA` émis |
| 7 | `apps/orchestrator/src/orchestrator/agent.py` (+ `browser_tools.py`) | la consigne et les 12 outils |
| 8 | `apps/orchestrator/src/orchestrator/agent_state.py` | patch, validation, `STATE_DELTA` |
| 9 | `apps/orchestrator/src/orchestrator/a2a_client.py` → `apps/data-agent/src/data_agent/agent.py` | A2A : l'orchestrateur délègue les totaux et les explications |
| 10 | `apps/mcp-pnl/src/mcp_pnl/server.py` → `apps/app-api/src/app_api/main.py` | MCP, porte des agents vers le backend ; puis le backend lui-même |
| 11 | `apps/web/src/app/widget.component.ts` + `libs/web-widgets/src/build-*.ts` | les lignes, sans agent : `/api/compute` → AG Grid ou Highcharts |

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

## 2 · Le backend et sa porte MCP

`apps/app-api` joue le rôle du backend de votre application (port 8103) : il calcule le PnL (`pnl.py`, DuckDB),
sert la bibliothèque de widgets et les versions de layout (`layouts.py`, en mémoire). Le navigateur l'appelle en
REST sous `/api/*` (proxy Angular).

Les **lignes ne prennent qu'un chemin** : `POST /api/compute` → widget. Aucun agent ne les voit.

`apps/mcp-pnl` est la **porte des agents** vers ce backend : trois outils MCP (`semantic_layer`, `pnl_totals`,
`pnl_explain`), chacun un appel HTTP à une route agrégée. Il ne calcule rien. C'est le montage réaliste chez vous :
le backend existe, on lui ajoute une façade MCP. `tests/test_backend_e2e.py::test_mcp_is_a_facade_of_app_api`
vérifie que la fixture donne 210 EUR par les deux chemins.

`/api/totals` calcule au même grain que `/api/compute` (book × trader, après le regroupement du widget) : l'agent
cite au centime le total que la grille affiche.

Un appel d'outil laisse une ligne par service, avec le même `trace_id` (= `runId` AG-UI) :

```
[info] a2a.send      service=orchestrator trace_id=r_1c2d to=data-agent kind=query
[info] a2a.task      service=data-agent   trace_id=r_1c2d path='compute (sans LLM)'
[info] mcp.tool      service=mcp-pnl      trace_id=r_1c2d tool=pnl_totals ms=12
[info] api.request   service=app-api      trace_id=r_1c2d method=POST path=/api/totals status=200 ms=9
```

## 3 · L'application, sans agent

Routes `/vue/:id` et `/cockpit/:id` : une Vue et un Cockpit sont le même objet, un layout de widgets
(`page.component.ts`). Tout part du **LayoutStore** (`layout.store.ts`), le seul point d'entrée des modifications :

| Qui | Appelle | Effet |
|---|---|---|
| bascule Grille ⇄ Graphique, drill, wizard | `store.edit(id, config)` | nouveau `rev`, page « Non enregistré » |
| bibliothèque, wizard en création | `store.add(config)` | nouvel id `w-N`, ajouté en fin de page |
| ✕ | `store.remove(id)` | |
| Enregistrer | `store.save(name)` | `POST /api/layouts/{id}/versions` |
| sélecteur de version | `store.revert(n)` | le brouillon est remplacé |

`rev` est un compteur unique au store, qui ne fait que croître : chaque édition manuelle (et chaque chargement)
prend un nouveau numéro. À l'étape 5, un delta de l'agent préparé sur un ancien `rev` échouera : l'utilisateur gagne.
Les brouillons restent en mémoire pour la session (on peut changer de page sans rien perdre) ; un rechargement les perd.

Un widget (`widget.component.ts`) charge ses lignes par `POST /api/compute` **quand il arrive à l'écran**
(IntersectionObserver) : le cockpit `stress` a 200 widgets et défile sans tâche longue. Il ne recharge que si son
`gridConfig` change ; une bascule ou un changement de `Presentation` redessine seulement.

Le drill (clic sur une barre) remplit le wizard autrement : `drillDown` ajoute le filtre et descend d'un niveau,
puis `configFromWizard` produit la config. Aucun serveur d'agent n'est sollicité. Un titre dérivé suit le widget
(`keepTitle`), un titre saisi reste.

Les builders (`build-chart-options.ts`, `build-grid-options.ts`) traduisent `Presentation` en options : chaque nom
de format (`format.ts`) devient une fonction, ce qui ne pourrait pas voyager en JSON.

```bash
npx vitest run --root apps/web/src         # layout.store.spec.ts : rev, ajout, retrait, enregistrer, revenir
npx playwright test -c apps/web/e2e/playwright.config.ts   # app.spec.ts : l'app seule, de bout en bout
```

## 4 · L'orchestrateur pilote l'état

Le navigateur envoie son état avec chaque message (`RunAgentInput.state`, un `AgentState`). `main.py` en fait une
**copie du run** (`agent_state.start`), le LLM ne reçoit que le message et un contexte court
(page, nombre de widgets, nombre de lignes sélectionnées, widgets en conflit). Il ouvre les widgets avec ses outils.

| Outil | Canal | Effet |
|---|---|---|
| `find_widgets`, `search_library` | lecture | la copie du run, la bibliothèque de l'app |
| `get_totals` | A2A | data-agent → MCP `pnl_totals` → app-api |
| `add_widget`, `update_widgets`, `remove_widgets` | B (état partagé) | un `STATE_DELTA` par widget |
| `explain_pnl`, `explain_selection` | B + A2A | `add /explain` : le waterfall |
| `open_page`, `open_widget_wizard`, `save_layout`, `export_csv` | C (navigateur) | vérifiés ici, exécutés par le navigateur |

Un outil B passe par **une seule fonction**, `agent_state.patch_widget` : appliquer les opérations à la copie,
valider le widget **complet** (`WidgetState` : `WizardModel` + `Presentation`), calculer le plus petit patch
(`jsonpatch.make_patch`) et le poser dans la boîte d'envoi. Une erreur repart au LLM, rien n'est envoyé.

```json
{ "type": "STATE_DELTA", "delta": [
  { "op": "test",    "path": "/widgets/w-1/rev",              "value": 1 },
  { "op": "replace", "path": "/widgets/w-1/display",          "value": "chart" },
  { "op": "replace", "path": "/widgets/w-1/wizard/groupBy/0", "value": "trader" } ] }
```

- Un événement par widget, qui commence par `test rev` : si l'utilisateur a touché ce widget pendant le run,
  seul ce widget est refusé par le navigateur.
- Les patches de l'agent ne changent jamais `rev` : deux outils du même run sur le même widget passent tous les deux.
- Un ajout prend un id aléatoire (`w-3f9a2c`) : il ne peut pas écraser un widget ajouté à la main entre-temps.
- Une suppression teste aussi la position dans `order` (`test /order/2 = w-7`) avant `remove` : si l'utilisateur
  a réordonné entre-temps, rien n'est retiré par erreur.

Les noms des lignes sélectionnées ne vont ni au LLM, ni dans un `STATE_DELTA`, ni dans un log d'agent :
`explain_selection` ne renvoie que le nombre de lignes, le total et les facteurs.
`tests/test_backend_e2e.py::test_no_row_ever_reaches_an_llm` le vérifie avec un trader sentinelle.

```
[info] agui.run.start    service=orchestrator trace_id=r_8b1e thread=t-vue
[info] agui.tool_call    service=orchestrator trace_id=r_8b1e tool=update_widgets
[info] agui.state_delta  service=orchestrator trace_id=r_8b1e ops=['test /widgets/w-1/rev', 'replace /widgets/w-1/display', ...]
```

```bash
uv run pytest apps/orchestrator   # test_tools.py : chaque outil sur l'exemple partagé, refus compris
uv run pytest tests               # services réels, replay : question → STATE_DELTA attendus, sentinelle
```

## 5 · Le navigateur pilotable

`agent.service.ts` envoie chaque message avec l'état de la page : `store.startAgentRun()` projette le
LayoutStore en `AgentState` (chaque widget passe par `wizardFromConfig`, la même fonction que le wizard).
Un nouveau run oublie l'annulation et les conflits du précédent : les conflits sont dits **une fois** à l'agent.

Les événements reçus :

| Événement | Où | Effet |
|---|---|---|
| `STATE_DELTA` | `onStateDeltaEvent` → `store.applyAgent(delta, page)` | appliqué ou refusé (conflit) ; la propagation s'arrête |
| `TOOL_CALL_RESULT` d'un outil C sans `erreur` | `browserTool` | naviguer, ouvrir le wizard, `store.save`, export CSV |
| `TEXT_MESSAGE_*` | chat | la réponse |

`@ag-ui/client` 1.0.5 tient sa propre copie de l'état et se contente d'un avertissement quand un patch échoue.
Ici le LayoutStore **est** l'état : le subscriber renvoie `{ stopPropagation: true }` et la copie du client
n'est pas utilisée.

`store.applyAgent` applique le patch (`fast-json-patch`) à la projection, puis repasse chaque widget modifié par
`configFromWizard` : un widget changé par l'agent est identique à un widget changé à la main. Si `test rev` échoue,
l'utilisateur a modifié ce widget pendant le run : le delta est ignoré, le widget noté dans `conflicts`, le chat le
dit. Un delta d'un run lancé sur une autre page est ignoré.

« Annuler l'action de l'agent » : à chaque delta appliqué, le store garde l'état d'avant de chaque widget touché
(ou son absence) ; un clic les restaure tous, d'un coup. C'est une modification manuelle (nouveau `rev`).

L'explication (`add /explain`) s'affiche en waterfall au-dessus de la page (`explain.component.ts`).

L'inspecteur montre trois canaux : `ag-ui` (chaque événement), `state` (chaque delta, appliqué ou refusé),
`action` (chaque outil C exécuté par le navigateur).

```bash
npx vitest run --config apps/web/vitest.config.ts    # store : delta, conflit, ajout, suppression, annulation
npx playwright test -c apps/web/e2e/playwright.config.ts chat.spec.ts   # les scénarios du chat, en replay
```

> **Les « vrais » outils front AG-UI (non implémentés).** Ici, un outil C est déclaré côté serveur, vérifié, puis
> exécuté par le navigateur quand il voit passer son résultat ; le LLM n'apprend jamais s'il a réussi. Avec les outils
> front du protocole, le navigateur déclarerait `open_page`, `save_layout`… dans `RunAgentInput.tools` ; le serveur
> les passerait au LLM sans les exécuter et finirait le run sur l'appel ; le navigateur exécuterait l'outil, ajouterait
> un message `role: "tool"` avec le résultat (« version 4 enregistrée », « export impossible ») et relancerait un run.
> On y gagne un résultat réel pour le LLM ; on y perd la simplicité (deux runs par action, état à resynchroniser).

## 6 · Rejouer, enregistrer

Par défaut, seul le modèle est rejoué (`LLM_MODE=replay`) : protocoles, calcul, navigateur tournent vraiment.
`apps/orchestrator/cassettes/ui_agent.json` contient d'abord les tours enregistrés avec le vrai modèle (le texte
exact de l'utilisateur, contexte compris), puis des tours écrits à la main (regex) qui servent de repli.

Pour réenregistrer, une seule passe, sur les scénarios du chat (règle de budget d'`AGENTS.md`) :

```bash
LLM_MODE=record LLM_MODEL=deepseek-flash LLM_BASE_URL=https://api.deepseek.com LLM_API_KEY=… \
  npx playwright test -c apps/web/e2e/playwright.config.ts chat.spec.ts
```

Les prompts enregistrés sont ainsi exactement ceux que le replay rejoue. Ce que le vrai modèle a montré lors de la
passe du 03/12/2026 (coût inférieur à 0,01 USD) : il appelle souvent `find_widgets` ou `search_library` en
parallèle avant d'agir, donne un titre aux widgets qu'il crée, et écrit « 195,0 EUR » là où la cassette manuelle
écrivait « 195 EUR » : les tests vérifient l'intention (les deltas, le chiffre), pas la formulation.
