# Setup — upload automático para o TikTok (passo a passo)

**O que já está pronto:** todos os arquivos do pipeline
(`upload_next.py`, `mint_token.py`, `queue.json` com os 5 vídeos,
`videos/` com os mp4, workflow do GitHub Actions, `callback.html`,
README). Falta só: criar o app no TikTok for Developers, autorizar a
conta, criar o repositório e rodar o teste.

**Conta do TikTok a usar em tudo:** `@lorakloop`
(e-mail `lorakloopachados@gmail.com`).
**Conta de desenvolvedor:** pode ser o e-mail `bodyjun@gmail.com` (a
conta de desenvolvedor é separada da conta que autoriza — a autorização
é feita depois, com o @lorakloop).

---

## Passo 1 — App no TikTok for Developers

1. Abra https://developers.tiktok.com com a conta `bodyjun@gmail.com`
   (crie a conta de desenvolvedor se ainda não tiver).
2. **My apps → Create an app.** Nome sugerido: `Lorak Uploader`.
   Preencha a descrição com o uso real: "Ferramenta para enviar os
   vídeos de ofertas do Lorak Loop Achados como rascunho para a caixa
   de entrada da conta @lorakloop, para publicação manual no app."
3. Anote a **Client Key** e o **Client Secret** (aba Credentials). O
   secret só aparece na criação — guarde-o. **Nunca** cole o secret
   em chat nem commite ele em arquivo.

## Passo 2 — Produtos, redirect URI e escopos (FAZER ANTES DO PASSO 5)

1. No app, **Add products**: adicione **Login Kit** e
   **Content Posting API**.
2. **NÃO ligue a configuração Direct Post** — este pipeline usa só o
   modo Upload (rascunho na caixa de entrada). Direct Post exigiria
   auditoria do TikTok.
3. Em **Login Kit → Redirect URIs**, cadastre exatamente:
   `https://juniorbarraa.github.io/tiktok-uploader-lorak/callback.html`
   (é a página `callback.html` deste repo, servida pelo GitHub Pages —
   passo 3. Se o repo tiver outro nome, ajuste a URL aqui e no
   `mint_token.py`).
4. Em **escopos**, peça: `user.info.basic` (vem com o Login Kit) e
   `video.upload`.
5. **Checkpoint de aprovação do escopo:** o TikTok precisa aprovar o
   app para o escopo `video.upload` antes de ele funcionar. Se ao
   rodar o teste der `scope_not_authorized`, volte ao portal e complete
   a revisão do app/escopo (o portal pede descrição do uso e às vezes
   um vídeo de demonstração). Enquanto o escopo não estiver aprovado,
   nada sobe — isso é do TikTok, não do script.

> ⚠️ Não pule o passo 2. Sem o produto Content Posting API e sem o
> escopo `video.upload` aprovado, o init devolve `scope_not_authorized`.

## Passo 3 — GitHub Pages no repo (para a página de callback)

1. Depois de criar o repo (passo 4), vá em **Settings → Pages**.
2. **Build and deployment → Source: Deploy from a branch**,
   branch `main`, pasta `/ (root)`. Salve.
3. Aguarde 1–2 minutos e abra
   `https://juniorbarraa.github.io/tiktok-uploader-lorak/callback.html`
   — tem que abrir a página "Autorização TikTok — Lorak Uploader".
   Se der 404, o Pages ainda não publicou: aguarde e tente de novo.

## Passo 4 — Criar o repositório no GitHub (pela web)

O `gh` CLI não está logado e a API do GitHub via automação retorna 403
para este usuário — por isso o repo é criado na interface web:

1. Em https://github.com/new (conta **juniorbarraa**), crie o
   repositório **`tiktok-uploader-lorak`** (pode ser privado; público dá
   minutos ilimitados de Actions — tanto faz, os secrets ficam secretos).
   **Não** marque "Add a README file".
2. Suba os arquivos pela web: **Add file → Upload files** e envie todos
   os arquivos da pasta local, mantendo a estrutura — inclusive
   `.github/workflows/upload.yml` e a pasta `videos/` (para subir pasta,
   arraste a pasta inteira ou use git pelo computador).
3. Arquivos do repo:
   - `upload_next.py`, `mint_token.py`, `queue.json`, `callback.html`,
     `requirements.txt`, `.gitignore`, `README.md`, `SETUP-PT-BR.md`,
     `.github/workflows/upload.yml`, `videos/*.mp4`
4. **Confira que NÃO subiu** `token.json`, `.tiktok_auth_state` nem
   `new_refresh_token.txt` (o `.gitignore` já os exclui).

## Passo 5 — Gerar os tokens (passo com navegador)

Na pasta do projeto, no computador (Python 3.12, sem dependências):

```bash
python3 mint_token.py --client-key SUA_CLIENT_KEY \
    --client-secret SUA_CLIENT_SECRET --step auth
```

1. O script imprime um link. Abra no navegador **logado como
   @lorakloop**.
2. Clique em **Autorizar** (escopos: informações básicas do perfil +
   envio de vídeos para a caixa de entrada).
3. O navegador abre a página de callback e mostra o **CÓDIGO**. Copie-o.
4. Rode:
   ```bash
   python3 mint_token.py --client-key SUA_CLIENT_KEY \
       --client-secret SUA_CLIENT_SECRET --step exchange --code CODIGO
   ```
5. O script salva `token.json` e imprime o **open_id** e o
   **refresh_token**. Anote os dois — vão para os secrets do passo 6.
6. Apague `token.json` e `.tiktok_auth_state` depois de copiar os valores.

> O código expira em poucos minutos e só pode ser usado uma vez. Se
> expirar, rode o `--step auth` de novo.

## Passo 6 — Secrets do repositório

Repo → **Settings → Secrets and variables → Actions → New repository secret**:

| Secret | Valor |
|---|---|
| `TIKTOK_CLIENT_KEY` | Client Key do passo 1 |
| `TIKTOK_CLIENT_SECRET` | Client Secret do passo 1 |
| `TIKTOK_REFRESH_TOKEN` | Refresh token do passo 5 |
| `EXPECTED_OPEN_ID` | open_id do passo 5 |
| `GH_PAT` | (recomendado) Personal Access Token com acesso de escrita aos secrets deste repo — sem ele, o refresh token girado vai para um artefato e o Junior atualiza o secret à mão a cada execução |

**Como criar o GH_PAT:** GitHub → Settings (do usuário) → Developer
settings → Personal access tokens → **Fine-grained tokens** → Generate
new token → Repository access: **Only select repositories** →
`tiktok-uploader-lorak` → Permissions → **Secrets: Read and write**.
Copie o token (ele só aparece na criação) e cole no secret `GH_PAT`.

> Sem o GH_PAT o pipeline funciona, mas toda execução gira o refresh
> token e o Junior precisa baixar o artefato `tiktok-refresh-token` e
> atualizar o secret `TIKTOK_REFRESH_TOKEN` à mão antes da próxima
> execução — senão o próximo run falha com `invalid_grant`.

## Passo 7 — PRIMEIRA EXECUÇÃO: TESTE (obrigatório)

1. Repo → **Actions → Upload to TikTok (inbox) → Run workflow** →
   `mode: test`.
2. Aguarde o run terminar (os logs mostram a conta confirmada e o
   status `SEND_TO_USER_INBOX`).
3. Abra o **TikTok no celular (@lorakloop)** → caixa de entrada → confira
   o rascunho de teste (vídeo preto de 3 s).
4. **Apague o rascunho de teste** no app antes do próximo passo.

> Se o teste falhar, veja "Problemas comuns" abaixo. Não rode a fila
> real antes do teste passar.

## Passo 8 — Subir a fila real + rotina diária

1. **Actions → Upload to TikTok (inbox) → Run workflow** → `mode: next`.
2. O run sobe o próximo vídeo da fila (creatina) como rascunho e marca
   o item como `inbox` no `queue.json`.
3. **No app do TikTok (@lorakloop):** abra a notificação do rascunho →
   cole a legenda sugerida do item (campo `suggested_caption` no
   `queue.json`) → marque o selo de conteúdo gerado por IA se o app
   pedir (os vídeos são feitos com YouTube Create) → publique.
4. Depois disso o cron (todo dia 07:00 Fortaleza) sobe o próximo
   rascunho sozinho. Um vídeo por dia, na ordem da fila:
   creatina → fone → liquidificador → tênis → escova.
5. Na próxima execução, o script confere os rascunhos anteriores: se o
   Junior já publicou, o item passa para `done` sozinho.

## Uso no dia a dia

- Novo vídeo na pasta `videos/` → adicione uma entrada em `queue.json`
  (copie a estrutura de um item, mude `id`, `file_name`, `size_bytes`,
  `product`, preços, `affiliate_link`, `location`, `suggested_caption`
  e deixe `status: "pending"`) → commit → aguarde o cron ou rode manual.
- Para subir só o próximo item: `mode: next`. Para subir todos os
  pendentes de uma vez (máx. 5): `mode: all`.
- Para validar a fila sem gastar nada: localmente,
  `python3 upload_next.py --dry-run` (não usa rede nem secrets).

## Problemas comuns

| Erro | Causa provável / solução |
|---|---|
| `scope_not_authorized` | O app ainda não foi aprovado para o escopo `video.upload`. Complete a revisão no portal (passo 2, checkpoint). |
| `invalid_grant` no refresh | Refresh token expirado (180 dias) ou o secret não foi atualizado após o giro. Gere um novo (passo 5) ou confira o artefato da última execução. |
| `spam_risk_too_many_pending_share` | 5 rascunhos pendentes em 24h. O Junior precisa publicar (ou apagar) um rascunho no app. |
| `access_token_invalid` | Token expirado antes do refresh — o script renova sozinho a cada execução; se persistir, gere os tokens de novo (passo 5). |
| `CONTA ERRADA` | O token é de outra conta TikTok. Gere o token logado como @lorakloop (passo 5). |
| `url_ownership_unverified` | Só aparece com `PULL_FROM_URL` — este pipeline usa `FILE_UPLOAD`, não deve acontecer. |
| `Tamanho divergente` | O arquivo em `videos/` mudou depois de entrar na fila. Confira o `size_bytes` no `queue.json`. |
| Workflow não dispara no cron | Cron só roda na branch padrão e pode atrasar alguns minutos. Use `Run workflow` manual se tiver pressa. |
| Upload trava no PUT | O `upload_url` vale 1h após o init. Se o run demorar mais que isso (rede lenta), rode de novo — o init é refeito. |

## Segurança

- Só a API oficial do TikTok (Content Posting API, modo Upload). Nada de
  bot, cookie, Selenium ou scraper.
- Nenhum vídeo é publicado sozinho: tudo vai como rascunho e o Junior
  publica no app.
- O script recusa subir se o token não for do @lorakloop.
- Secrets só vivem no GitHub (Settings → Secrets). Nunca em arquivo,
  chat ou commit. O `client_secret` nunca é impresso em log.
