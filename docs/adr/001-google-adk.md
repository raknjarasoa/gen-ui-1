# ADR-001 · Google ADK pour les agents Python

**Statut** : accepté (30/11/2026)

## Contexte
Agents en Python, sans Mastra, avec A2A, MCP et un LLM on-prem compatible OpenAI (pas de Gemini).

## Décision
Google ADK (`google-adk[a2a]`) : `to_a2a()` publie un agent en A2A avec sa carte, `McpToolset` consomme MCP,
`LiteLlm(model="openai/<modèle>", api_base=…)` parle à n'importe quelle API compatible OpenAI.

## Conséquences
- A2A sans code de serveur à écrire côté data-agent.
- Le serveur LLM doit gérer le tool calling. À vérifier sur le modèle réel (`LLM_MODE=live`).
- L'endpoint AG-UI n'utilise pas l'adaptateur `ag_ui_adk` (voir ADR-006).
