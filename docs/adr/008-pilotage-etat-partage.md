# ADR-008 · Pilotage par état partagé, A2UI retiré

**Statut** : accepté (03/12/2026) · plan v5 · remplace l'usage d'A2UI décidé avec le plan v4 (ADR-006)

## Contexte
Le but réel n'est pas qu'un agent dessine un écran, mais qu'il **pilote une application existante** : ses vues, ses
cockpits de centaines de widgets, son wizard de création, ses versions de layout. L'écran existe déjà ; l'agent doit
le modifier comme un utilisateur, et l'utilisateur doit pouvoir annuler, reprendre la main, enregistrer.
Avec A2UI, l'écran n'existe que parce que l'agent l'a décrit (`createSurface`, `updateComponents`) : c'est une
surface de l'agent, pas l'application.

## Décision
- L'application garde ses pages et ses widgets Angular. Un **LayoutStore** (signals) est le seul point d'entrée des
  modifications : clic, wizard, drill et agent passent par lui. Chaque widget porte un `rev` que les éditions
  manuelles font croître.
- Le navigateur envoie l'état de la page avec chaque message (`RunAgentInput.state`, un `AgentState` validé par
  Pydantic). L'orchestrateur patche une copie et renvoie **un `STATE_DELTA` par widget**, qui commence par
  `test rev` : l'utilisateur gagne en cas d'édition simultanée.
- L'agent écrit la **sortie du wizard** (`WizardModel`) et des réglages nommés (`Presentation`), jamais une config
  AG Grid ou Highcharts : `configFromWizard` (Angular) produit la config sauvegardée, comme pour un widget créé à la
  main (ADR-002 précisé).
- Ce qui n'existe que dans le navigateur (naviguer, ouvrir le wizard, enregistrer, exporter) passe par des outils
  « C » : vérifiés par le serveur, exécutés par le navigateur.
- `@a2ui/angular`, `@a2ui/web_core`, le catalogue, le ViewSpec, `render.py` et `surfaces.py` sont retirés.

## Conséquences
- Un widget de l'agent est identique à un widget fait à la main : même sauvegarde, même rendu, même builder.
- Annuler l'action de l'agent tient en quelques lignes (l'état d'avant de chaque widget touché) ; les versions de
  layout restent le filet durable.
- Le LLM ne voit qu'un contexte court (page, nombre de widgets) et ouvre les widgets avec `find_widgets` : un cockpit
  de 200 widgets ne remplit pas le prompt.
- Les lignes ne passent plus par l'agent du tout : `app-api → widget` est leur seul chemin (ADR-007).
- Côté application, le seul changement structurant est le point d'entrée unique des éditions.

## Ce qu'A2UI ferait mieux
- Un écran **nouveau**, qui n'existe dans aucune application (une réponse ponctuelle, une maquette) : l'agent
  compose librement à partir d'un catalogue, sans que l'app ait prévu la page.
- Un client sans application à piloter (un chat seul, un autre front) : le même JSON s'affiche partout où un
  renderer A2UI existe.
- Un contrat d'affichage standard entre éditeurs d'agents, là où le pilotage dépend des contrats propres à l'app.
