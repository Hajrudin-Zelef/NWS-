# PROVIDER_LOGOS — Logos fournisseurs

Icônes utilisées dans **Clés API** et **Sources**. Fichiers servis depuis
`admin/img/providers/`.

## LLM

> Cette table liste les **logos disponibles**, pas les modèles imposés. Le
> client choisit ses providers et ses modèles ; un provider sans logo peut être
> utilisé via LiteLLM ou un endpoint custom.

| Fournisseur | Fichier | Note |
|---|---|---|
| Nim | `llm/nim.svg` | Simple Icons « NVIDIA » |
| OpenRouter | `llm/openrouter.svg` | Simple Icons |
| DeepSeek | `llm/deepseek.svg` | Simple Icons |
| Groq | `llm/groq.png` | apple-touch-icon groq.com |
| FreeLLMAPI | `llm/freellmapi.svg` | logo fourni (carré noir, cercle blanc, pastille verte) |
| Mistral | `llm/mistral.svg` | Simple Icons |
| OpenCode Go | `llm/opencode-go.png` | apple-touch-icon opencode.ai |
| OpenCode Zen | `llm/opencode-zen.png` | même marque que Go |
| Anthropic | `llm/anthropic.svg` | Simple Icons |
| OpenAI | `llm/openai.png` | apple-touch-icon openai.com |
| Grok | `llm/grok.png` | favicon x.ai |
| Qwen | `llm/qwen.svg` | Simple Icons |
| Xiaomi Mimo | `llm/xiaomi-mimo.svg` | logo Xiaomi (pas de marque MiMo distincte) |
| Endpoint custom | `llm/endpoint-custom.svg` | placeholder générique |

## Recherche web

| Fournisseur | Fichier |
|---|---|
| Tavily | `web-search/tavily.png` |
| Brave | `web-search/brave.svg` |
| Exa | `web-search/exa.png` |
| You.com | `web-search/you-com.png` |
| Parallel | `web-search/parallel.png` |
| Oxylabs | `web-search/oxylabs.png` |
| Firecrawl | `web-search/firecrawl.png` |
| Wikipedia | `web-search/wikipedia.svg` (+ `wikipedia-blanc.svg`) |
| Wikipedia EN | `web-search/wikipedia-en.svg` (+ `wikipedia-en-blanc.svg`) |
| News | `web-search/news.svg` (placeholder générique) |
| Research | `web-search/research.svg` (placeholder générique) |

Les sources sans logo dédié (`datasets`, `querit`, `langsearch`) utilisent une
icône Lucide (`database` ou `search`) dans la carte.

## Connecteurs

| Connecteur | Fichier |
|---|---|
| Jina | `connecteurs/jina.png` |
| YouTube | `connecteurs/youtube.svg` |
| Twitter/X | `connecteurs/twitter-x.svg` |
| XiaoHongShu | `connecteurs/xiaohongshu.svg` |
| LinkedIn | `connecteurs/linkedin.png` |
| LinkedIn Password | `connecteurs/linkedin-password.png` |
| Bosszhipin | `connecteurs/bosszhipin.png` |

> Bosszhipin n'est disponible qu'en favicon 16×16 ; il reste net en petite
> icône. Les autres logos sont en SVG ou en PNG 64–256 px.

## À part

| Élément | Fichier |
|---|---|
| SearXNG | `a-part/searxng.svg` |
| LiteLLM | `a-part/litellm.svg` |

## Intégration UI

- Tuile fixe **32×32** dans les clés API, **18×18** dans le formulaire gratuit
  et **36×36** dans les cartes Sources.
- `object-fit: contain` + `overflow: hidden` : aucun débordement, pas de
  déformation.
- Fond clair `#f4f4f5` + bordure fine pour garder les logos noirs lisibles en
  thème sombre.
- **FreeLLMAPI** utilise le logo fourni (`llm/freellmapi.svg`).

Sources : Simple Icons (CC0) et icônes officielles des sites concernés. Les
marques restent la propriété de leurs détenteurs.
