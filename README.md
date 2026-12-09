# Upload automático para o TikTok — Lorak Loop Achados

Sobe os vídeos da fila (`queue.json`) como **rascunho na caixa de entrada
do TikTok @lorakloop**, pela API oficial Content Posting API (modo Upload,
escopo `video.upload`). Um vídeo por dia, às 07:00 de Fortaleza, via
GitHub Actions.

**O que NÃO faz:** não publica sozinho. Não existe Direct Post aqui, de
propósito — o post 100% automático e público precisa de auditoria do
TikTok, e a auditoria barra ferramenta feita só para as próprias contas.
O Junior abre o app, toca na notificação do rascunho, cola a legenda
sugerida e publica. É um toque por vídeo.

## Como funciona

```
repo (videos/ + queue.json)
  → GitHub Actions, todo dia 07:00 Fortaleza
  → renova o access token (o refresh token gira — o workflow atualiza
    o secret sozinho quando GH_PAT existe)
  → confere que o token é do @lorakloop (nunca sobe na conta errada)
  → init no TikTok → PUT dos chunks → poll até SEND_TO_USER_INBOX
  → Junior publica no app com a legenda sugerida
```

## Arquivos

| Arquivo | Para que serve |
|---|---|
| `upload_next.py` | O uploader (só biblioteca padrão, sem dependências pagas) |
| `mint_token.py` | Gera os tokens UMA vez (passo manual, com navegador) |
| `queue.json` | A fila: 5 vídeos, preços, links e legenda sugerida |
| `videos/` | Os 5 vídeos verticais 10s 720x1280 do kit Lorak |
| `callback.html` | Página de retorno da autorização (GitHub Pages) |
| `.github/workflows/upload.yml` | O agendamento diário + atualização do secret |
| `SETUP-PT-BR.md` | **Passo a passo exato do setup — comece por ele** |

## Limites que importam (documentação oficial, dez/2026)

- Access token: 2h. Refresh token: 180 dias, **gira a cada refresh**.
- Máximo 5 rascunhos pendentes por criador em 24h.
- Init: 6 requisições/min por token. Status: 30/min.
- `upload_url` vale 1h após o init. Chunks de 5–64 MB (último até 128 MB).
- O upload pela API **não define legenda, privacidade nem capa** — tudo
  isso o Junior define no app ao publicar o rascunho.
- A API não recebe `is_aigc` no modo Upload. Os vídeos são feitos com
  YouTube Create (assistência de IA): ao publicar o rascunho no app, o
  Junior marca o selo de conteúdo gerado por IA, se o TikTok pedir.
- Custo: US$0. API gratuita, Actions no plano gratuito do GitHub.

## Setup

Leia `SETUP-PT-BR.md` — são 8 passos, e só os passos 1, 2, 5 e 6 precisam
do Junior no navegador. O repositório é criado por ele no GitHub pelo
celular (a automação não consegue criar repos — a API retorna 403).
