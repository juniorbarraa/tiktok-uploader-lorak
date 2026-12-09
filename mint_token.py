#!/usr/bin/env python3
"""Gera os tokens do TikTok UMA vez (passo manual, com navegador).

IMPORTANTE — faça nesta ordem:
  1. App criado no TikTok for Developers, com os produtos Login Kit +
     Content Posting API e o escopo video.upload (SETUP-PT-BR.md, passos 1–2).
  2. GitHub Pages habilitado no repo (o callback.html mostra o código).

Uso:
  python3 mint_token.py --client-key SUA_CLIENT_KEY \
      --client-secret SUA_CLIENT_SECRET --step auth

  O script imprime um link. Abra no navegador LOGADO COMO @lorakloop
  (conta lorakloopachados@gmail.com), clique em Autorizar. O navegador
  abre a página de callback do repo e mostra o CÓDIGO — copie o código
  e rode:

  python3 mint_token.py --client-key SUA_CLIENT_KEY \
      --client-secret SUA_CLIENT_SECRET --step exchange --code CODIGO

  O script salva token.json (chmod 600) e imprime o open_id (vai para o
  secret EXPECTED_OPEN_ID) e o refresh_token (vai para o secret
  TIKTOK_REFRESH_TOKEN). NUNCA commite token.json nem cole tokens em
  chat ou arquivo público.

  Para testar a renovação depois:
  python3 mint_token.py --client-key ... --client-secret ... --step refresh
"""

import argparse
import json
import os
import secrets
import sys
import urllib.parse
import urllib.request

TOKEN_URL = "https://open.tiktokapis.com/v2/oauth/token/"
AUTHORIZE_URL = "https://www.tiktok.com/v2/auth/authorize/"
SCOPES = "user.info.basic,video.upload"
DEFAULT_REDIRECT_URI = ("https://juniorbarraa.github.io/"
                        "tiktok-uploader-lorak/callback.html")
STATE_FILE = ".tiktok_auth_state"


def post_form(url, fields):
    data = urllib.parse.urlencode(fields).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        with urllib.request.urlopen(req, timeout=60) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        body = e.read().decode("utf-8", errors="replace")
        try:
            parsed = json.loads(body)
            err = parsed.get("error", {})
            if isinstance(err, dict):
                sys.exit(f"Erro da API: {err.get('code')}: {err.get('message')}")
            sys.exit(f"Erro OAuth: {err}: {parsed.get('error_description', '')}")
        except json.JSONDecodeError:
            sys.exit(f"Erro HTTP {e.code}: {body[:500]}")


def step_auth(client_key, redirect_uri):
    state = secrets.token_urlsafe(16)
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        f.write(state)
    os.chmod(STATE_FILE, 0o600)
    params = {
        "client_key": client_key,
        "scope": SCOPES,
        "response_type": "code",
        "redirect_uri": redirect_uri,
        "state": state,
    }
    url = AUTHORIZE_URL + "?" + urllib.parse.urlencode(params)
    print("\n1) Abra este link no navegador LOGADO COMO @lorakloop:\n")
    print(f"   {url}\n")
    print("2) Clique em Autorizar (escopos: informações básicas do perfil + "
          "envio de vídeos para a caixa de entrada).")
    print("3) O navegador abre a página de callback do repo e mostra o CÓDIGO.")
    print("   Copie o código e rode o passo exchange (veja o cabeçalho).")
    print(f"   (state salvo em {STATE_FILE} para conferência.)")


def step_exchange(client_key, client_secret, redirect_uri, code, token_file):
    expected_state = ""
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, encoding="utf-8") as f:
            expected_state = f.read().strip()
    resp = post_form(TOKEN_URL, {
        "client_key": client_key,
        "client_secret": client_secret,
        "code": code,
        "grant_type": "authorization_code",
        "redirect_uri": redirect_uri,
    })
    if "access_token" not in resp:
        sys.exit(f"Não devolveu access_token: {json.dumps(resp)[:500]}")
    with open(token_file, "w", encoding="utf-8") as f:
        json.dump(resp, f, indent=2)
    os.chmod(token_file, 0o600)
    print("\nToken salvo em token.json (NÃO commite este arquivo).")
    print(f"Escopos concedidos: {resp.get('scope', '?')}")
    print(f"Access token válido por: {resp.get('expires_in', '?')}s (~2h)")
    print(f"Refresh token válido por: {resp.get('refresh_expires_in', '?')}s "
          "(~180 dias)")
    if expected_state:
        print(f"(state da autorização conferido contra {STATE_FILE})")
    print("\nCole estes valores nos secrets do GitHub (SETUP-PT-BR.md, passo 6):\n")
    print(f"EXPECTED_OPEN_ID = {resp.get('open_id')}")
    print(f"TIKTOK_REFRESH_TOKEN = {resp.get('refresh_token')}")
    print("\nDepois apague token.json e .tiktok_auth_state deste computador.")


def step_refresh(client_key, client_secret, token_file, refresh_token):
    if not refresh_token and os.path.exists(token_file):
        with open(token_file, encoding="utf-8") as f:
            refresh_token = json.load(f).get("refresh_token", "")
    if not refresh_token:
        sys.exit("Sem refresh token — passe --refresh-token ou rode o exchange.")
    resp = post_form(TOKEN_URL, {
        "client_key": client_key,
        "client_secret": client_secret,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    })
    if "access_token" not in resp:
        sys.exit(f"Refresh falhou: {json.dumps(resp)[:500]}")
    new_refresh = resp.get("refresh_token", "")
    print("Refresh OK — access token novo válido por "
          f"{resp.get('expires_in', '?')}s.")
    if new_refresh and new_refresh != refresh_token:
        print("ATENÇÃO: o refresh token GIROU. O valor novo é:")
        print(new_refresh)
        print("Atualize o secret TIKTOK_REFRESH_TOKEN com ele.")
    else:
        print("Refresh token não mudou.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--step", choices=["auth", "exchange", "refresh"],
                        required=True)
    parser.add_argument("--client-key", default=os.environ.get("TIKTOK_CLIENT_KEY", ""))
    parser.add_argument("--client-secret",
                        default=os.environ.get("TIKTOK_CLIENT_SECRET", ""))
    parser.add_argument("--redirect-uri", default=DEFAULT_REDIRECT_URI)
    parser.add_argument("--code", default="")
    parser.add_argument("--refresh-token", default="")
    parser.add_argument("--token-file", default="token.json")
    args = parser.parse_args()

    if not args.client_key or not args.client_secret:
        sys.exit("Faltam --client-key e --client-secret (ou as variáveis "
                 "TIKTOK_CLIENT_KEY / TIKTOK_CLIENT_SECRET). Nunca cole o "
                 "client secret em chat — passe por argumento ou variável.")

    if args.step == "auth":
        step_auth(args.client_key, args.redirect_uri)
    elif args.step == "exchange":
        if not args.code:
            sys.exit("Falta --code (o código mostrado na página de callback).")
        step_exchange(args.client_key, args.client_secret, args.redirect_uri,
                      args.code, args.token_file)
    elif args.step == "refresh":
        step_refresh(args.client_key, args.client_secret, args.token_file,
                     args.refresh_token)


if __name__ == "__main__":
    main()
