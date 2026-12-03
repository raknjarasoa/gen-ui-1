# ADR-003 · Explorer un builder de GridConfig côté back

**Statut** : écarté (03/12/2026) · voir ADR-002 précisé : la config est produite par le code du wizard, côté
Angular ; la réécrire côté serveur ferait une double implémentation à garder alignée.

## Idée
Exposer le builder comme tool `build_view(spec)` côté serveur ; le front reçoit un GridConfig JSON où les
formatters et renderers sont référencés par nom (registre côté Angular).

## Avantages attendus
- Une seule implémentation si d'autres clients (Excel, autre front) consomment la même vue.
- Le GridConfig produit peut être journalisé, comparé, testé sans navigateur.

## Contraintes à évaluer
- Maintenir un registre nom → fonction côté front, et sa compatibilité de version.
- Messages A2UI plus volumineux (config complète au lieu de l'intention).
- Où vit la logique déjà présente dans le cockpit existant.
