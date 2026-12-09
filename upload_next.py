#!/usr/bin/env python3
"""Sobe os vídeos da fila (queue.json) para a caixa de entrada do TikTok
do @lorakloop, pela API oficial Content Posting API (modo Upload).

O que isto faz: envia o vídeo como RASCUNHO para a caixa de entrada do
TikTok. O Junior abre o app, toca na notificação, cola a legenda sugerida
(campo suggested_caption da fila) e publica. NADA é publicado sozinho —
não existe Direct Post aqui, de propósito (sem auditoria).

Modos:
  test — gera um vídeo de teste de 3 s e sobe como rascunho (não toca na fila)
  next — sobe o próximo item pendente da fila (padrão)
  all  — sobe todos os itens pendentes, em ordem (máx. 5 por execução)

Segurança (nunca mudar sem revisar):
  - o upload só acontece se o token for da conta EXPECTED_OPEN_ID;
  - o access token é renovado a cada execução; o refresh token do TikTok
    GIRA a cada refresh — o workflow atualiza o secret sozinho quando
    GH_PAT está configurado; sem ele, o novo token vai para um artefato
    e o Junior atualiza o secret à mão antes da próxima execução;
  - no máximo 5 rascunhos pendentes por 24h (limite do TikTok);
  - só a API oficial. Nada de bot, cookie, Selenium ou scraper.
"""

import argparse
import json
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone

API_BASE = "https://open.tiktokapis.com"
TOKEN_URL = API_BASE + "/v2/oauth/token/"
USER_INFO_URL = API_BASE + "/v2/user/info/?fields=open_id,display_name"
INBOX_INIT_URL = API_BASE + "/v2/post/publish/inbox/video/init/"
STATUS_URL = API_BASE + "/v2/post/publish/status/fetch/"

CHUNK_SIZE = 10 * 1024 * 1024  # 10 MB — dentro do limite de 5–64 MB por chunk
MAX_PER_RUN = 5
MAX_PENDING_24H = 5
POLL_INTERVAL_SEC = 10
POLL_MAX_ATTEMPTS = 30  # ~5 minutos de espera pelo processamento
DEFAULT_QUEUE = "queue.json"
DEFAULT_VIDEOS_DIR = "videos"
NEW_REFRESH_TOKEN_FILE = "new_refresh_token.txt"


class TikTokAPIError(Exception):
    """Erro devolvido pela API do TikTok (error.code / error.message)."""

    def __init__(self, code, message, http_status=None):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message
        self.http_status = http_status


def _parse_error_body(body, http_status):
    """Extrai code/message de um corpo de erro (JSON TikTok ou OAuth)."""
    try:
        parsed = json.loads(body)
    except json.JSONDecodeError:
        return TikTokAPIError(f"http_{http_status}", body[:500], http_status)
    if isinstance(parsed.get("error"), dict):
        err = parsed["error"]
        return TikTokAPIError(err.get("code", f"http_{http_status}"),
                              str(err.get("message", body))[:500], http_status)
    if isinstance(parsed.get("error"), str):
        return TikTokAPIError(parsed["error"],
                              str(parsed.get("error_description", body))[:500],
                              http_status)
    return TikTokAPIError(f"http_{http_status}", body[:500], http_status)


def http_json(method, url, token=None, payload=None, timeout=60):
    """Chamada JSON à API do TikTok. Devolve o JSON decodificado."""
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=UTF-8"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise _parse_error_body(e.read().decode("utf-8", errors="replace"), e.code)
    except urllib.error.URLError as e:
        raise TikTokAPIError("network_error", f"Falha de rede em {url}: {e}", None)


def http_form(url, fields, timeout=60):
    """POST application/x-www-form-urlencoded (endpoint de token OAuth)."""
    data = urllib.parse.urlencode(fields).encode("utf-8")
    req = urllib.request.Request(url, data=data, method="POST")
    req.add_header("Content-Type", "application/x-www-form-urlencoded")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        raise _parse_error_body(e.read().decode("utf-8", errors="replace"), e.code)
    except urllib.error.URLError as e:
        raise TikTokAPIError("network_error", f"Falha de rede em {url}: {e}", None)


def refresh_access_token(client_key, client_secret, refresh_token):
    """Troca o refresh token por um access token novo (2h).

    O TikTok GIRA o refresh token: a resposta traz um refresh_token novo
    e o antigo morre na hora. Quem chama precisa guardar o novo.
    """
    resp = http_form(TOKEN_URL, {
        "client_key": client_key,
        "client_secret": client_secret,
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
    })
    if "access_token" not in resp:
        raise TikTokAPIError(resp.get("error", "token_error"),
                            resp.get("error_description",
                                     "Falha ao renovar o access token."))
    return resp


def get_user_info(access_token):
    """Confere quem é o dono do token (escopo user.info.basic)."""
    resp = http_json("GET", USER_INFO_URL, token=access_token)
    user = (resp.get("data") or {}).get("user") or {}
    open_id = user.get("open_id")
    if not open_id:
        raise SystemExit(
            "Não consegui confirmar a conta (user.info sem open_id). "
            f"Resposta: {json.dumps(resp)[:300]}")
    return open_id, user.get("display_name", "?")


def init_inbox_upload(access_token, video_size, chunk_size, total_chunks):
    """POST /v2/post/publish/inbox/video/init/ — devolve publish_id e upload_url."""
    resp = http_json("POST", INBOX_INIT_URL, token=access_token, payload={
        "source_info": {
            "source": "FILE_UPLOAD",
            "video_size": video_size,
            "chunk_size": chunk_size,
            "total_chunk_count": total_chunks,
        }
    })
    data = resp.get("data") or {}
    publish_id = data.get("publish_id")
    upload_url = data.get("upload_url")
    if not publish_id or not upload_url:
        raise TikTokAPIError(
            "init_failed",
            f"init sem publish_id/upload_url: {json.dumps(resp)[:300]}")
    return publish_id, upload_url


def put_chunk(upload_url, chunk, start, end, total, attempts=3):
    """PUT de um chunk no upload_url (válido por 1h após o init)."""
    last_exc = None
    for attempt in range(1, attempts + 1):
        req = urllib.request.Request(upload_url, data=chunk, method="PUT")
        req.add_header("Content-Type", "video/mp4")
        req.add_header("Content-Length", str(len(chunk)))
        req.add_header("Content-Range", f"bytes {start}-{end}/{total}")
        try:
            with urllib.request.urlopen(req, timeout=300) as resp:
                resp.read()
                return
        except Exception as exc:  # transitório — tenta de novo
            last_exc = exc
            print(f"  chunk {start}-{end}: tentativa {attempt} falhou ({exc}); "
                  "tentando de novo...")
            time.sleep(5 * attempt)
    raise SystemExit(
        f"Upload do chunk {start}-{end} falhou após {attempts} tentativas: "
        f"{last_exc}")


def fetch_status(access_token, publish_id):
    """POST /v2/post/publish/status/fetch/ — (status, fail_reason, post_ids)."""
    resp = http_json("POST", STATUS_URL, token=access_token,
                     payload={"publish_id": publish_id})
    data = resp.get("data") or {}
    return (data.get("status"),
            data.get("fail_reason", ""),
            data.get("publicaly_available_post_id") or [])


def poll_until_terminal(access_token, publish_id):
    """Espera o processamento terminar. Sucesso do nosso fluxo é
    SEND_TO_USER_INBOX (rascunho na caixa de entrada do criador)."""
    for attempt in range(1, POLL_MAX_ATTEMPTS + 1):
        status, fail_reason, post_ids = fetch_status(access_token, publish_id)
        print(f"  status: {status} (tentativa {attempt})")
        if status in ("SEND_TO_USER_INBOX", "PUBLISH_COMPLETE", "FAILED"):
            return status, fail_reason, post_ids
        time.sleep(POLL_INTERVAL_SEC)
    return "TIMEOUT", "poll excedeu ~5 minutos sem status terminal", []


def load_queue(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def save_queue(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, indent=2, ensure_ascii=False)
        f.write("\n")


def now_iso():
    return datetime.now(timezone.utc).isoformat().replace("+00:00", "Z")


def validate_item(item):
    required = ["id", "file_name", "product"]
    missing = [k for k in required if not item.get(k)]
    if missing:
        raise SystemExit(
            f"Item da fila incompleto ({item.get('id', '?')}): faltam {missing}")


def check_video_limits(path):
    """Se ffprobe existir, recusa vídeo com mais de 10 min (limite da API)."""
    if not shutil.which("ffprobe"):
        return
    cmd = ["ffprobe", "-v", "error", "-show_entries", "format=duration",
           "-of", "json", path]
    res = subprocess.run(cmd, capture_output=True, text=True)
    try:
        duration = float(json.loads(res.stdout)["format"]["duration"])
    except (json.JSONDecodeError, KeyError, ValueError):
        print("  AVISO: ffprobe não conseguiu ler a duração — seguindo assim mesmo.")
        return
    if duration > 600:
        raise SystemExit(
            f"Vídeo com {duration:.0f}s — a API do TikTok aceita no máximo "
            "10 minutos.")
    print(f"  duração: {duration:.1f}s")


def sync_inbox_items(access_token, items):
    """Reconfere os rascunhos já enviados: se o Junior publicou no app,
    o status vira PUBLISH_COMPLETE e o item passa para done."""
    pending_24h = 0
    now = datetime.now(timezone.utc)
    for item in items:
        if item.get("status") != "inbox" or not item.get("publish_id"):
            continue
        uploaded_at = item.get("uploaded_at")
        if uploaded_at:
            try:
                dt = datetime.fromisoformat(uploaded_at.replace("Z", "+00:00"))
                if (now - dt).total_seconds() < 86400:
                    pending_24h += 1
            except ValueError:
                pass
        try:
            status, fail_reason, post_ids = fetch_status(
                access_token, item["publish_id"])
        except TikTokAPIError as e:
            print(f"  sync {item['id']}: não consegui conferir ({e.code}) — "
                  "mantido como inbox.")
            continue
        if status == "PUBLISH_COMPLETE":
            item["status"] = "done"
            item["posted_at"] = now_iso()
            if post_ids:
                item["post_id"] = post_ids[0]
            print(f"  sync {item['id']}: publicado pelo Junior no app — done.")
        elif status == "FAILED":
            item["status"] = "error"
            item["fail_reason"] = fail_reason
            print(f"  sync {item['id']}: FAILED ({fail_reason}) — marcado error.")
    return pending_24h


def process_item(access_token, item, videos_dir):
    """Envia um item da fila para a caixa de entrada. Devolve True/False."""
    validate_item(item)
    path = os.path.join(videos_dir, item["file_name"])
    if not os.path.exists(path):
        print(f"ERRO: arquivo não encontrado: {path}")
        item["status"] = "error"
        item["fail_reason"] = "file_not_found"
        return False
    size = os.path.getsize(path)
    expected = item.get("size_bytes")
    if expected and size != expected:
        print(f"ERRO: tamanho divergente em {item['file_name']}: esperado "
              f"{expected}, atual {size}. Atualize size_bytes no queue.json.")
        item["status"] = "error"
        item["fail_reason"] = "size_mismatch"
        return False
    check_video_limits(path)
    chunk_size = min(CHUNK_SIZE, size)
    total_chunks = (size + chunk_size - 1) // chunk_size
    print(f"Enviando {item['id']} ({item['product']}) — {size} bytes em "
          f"{total_chunks} chunk(s)...")
    try:
        publish_id, upload_url = init_inbox_upload(
            access_token, size, chunk_size, total_chunks)
    except TikTokAPIError as e:
        if e.code == "spam_risk_too_many_pending_share":
            print("ERRO: limite de 5 rascunhos pendentes em 24h atingido. "
                  "O Junior precisa publicar (ou apagar) um rascunho no app "
                  "antes do próximo envio.")
        else:
            print(f"ERRO no init: {e.code}: {e.message}")
        item["status"] = "error"
        item["fail_reason"] = e.code
        return False
    with open(path, "rb") as f:
        for i in range(total_chunks):
            chunk = f.read(chunk_size)
            start = i * chunk_size
            end = start + len(chunk) - 1
            put_chunk(upload_url, chunk, start, end, size)
            print(f"  chunk {i + 1}/{total_chunks} enviado ({len(chunk)} bytes)")
    print(f"Upload enviado. Aguardando o TikTok processar "
          f"(publish_id={publish_id})...")
    status, fail_reason, post_ids = poll_until_terminal(access_token, publish_id)
    if status == "SEND_TO_USER_INBOX":
        item["status"] = "inbox"
        item["publish_id"] = publish_id
        item["uploaded_at"] = now_iso()
        item["fail_reason"] = ""
        print(f"OK: {item['id']} na caixa de entrada do @lorakloop.")
        print("    O Junior abre o TikTok, toca na notificação e publica "
              "com a legenda sugerida (suggested_caption).")
        return True
    if status == "PUBLISH_COMPLETE":
        item["status"] = "done"
        item["publish_id"] = publish_id
        item["uploaded_at"] = now_iso()
        item["posted_at"] = now_iso()
        if post_ids:
            item["post_id"] = post_ids[0]
        print(f"OK: {item['id']} já publicado (PUBLISH_COMPLETE).")
        return True
    print(f"ERRO: {item['id']} falhou no processamento: {status} {fail_reason}")
    item["status"] = "error"
    item["publish_id"] = publish_id
    item["fail_reason"] = f"{status}: {fail_reason}"
    return False


def test_upload(access_token, workdir):
    """Sobe um vídeo de teste de 3 s como rascunho. Não toca na fila."""
    if not shutil.which("ffmpeg"):
        raise SystemExit("ffmpeg não encontrado — o modo test precisa dele.")
    os.makedirs(workdir, exist_ok=True)
    test_path = os.path.join(workdir, "test-upload.mp4")
    print("Gerando vídeo de teste (3 s, 720x1280, preto)...")
    cmd = ["ffmpeg", "-y",
           "-f", "lavfi", "-i", "color=c=black:s=720x1280:d=3",
           "-f", "lavfi", "-i", "anullsrc=r=44100:cl=stereo",
           "-t", "3", "-c:v", "libx264", "-pix_fmt", "yuv420p",
           "-c:a", "aac", "-shortest", test_path]
    res = subprocess.run(cmd, capture_output=True, text=True)
    if res.returncode != 0:
        raise SystemExit(f"ffmpeg falhou: {res.stderr.strip()[-500:]}")
    size = os.path.getsize(test_path)
    chunk_size = min(CHUNK_SIZE, size)
    publish_id, upload_url = init_inbox_upload(access_token, size, chunk_size, 1)
    with open(test_path, "rb") as f:
        put_chunk(upload_url, f.read(), 0, size - 1, size)
    status, fail_reason, _ = poll_until_terminal(access_token, publish_id)
    print(f"TESTE: status final {status} {fail_reason}")
    print("Confira a caixa de entrada do TikTok (@lorakloop) e APAGUE o "
          "rascunho de teste no app antes da fila real.")


def env(name, required=True):
    value = os.environ.get(name, "")
    if required and not value:
        raise SystemExit(
            f"Secret/ambiente ausente: {name} — veja SETUP-PT-BR.md, passo 6.")
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--mode", choices=["test", "next", "all"], default="next")
    parser.add_argument("--queue", default=DEFAULT_QUEUE)
    parser.add_argument("--videos-dir", default=DEFAULT_VIDEOS_DIR)
    parser.add_argument("--workdir", default="downloads")
    parser.add_argument("--dry-run", action="store_true",
                        help="só valida a fila e mostra o plano, sem rede")
    args = parser.parse_args()

    data = load_queue(args.queue)
    items = data.get("items", [])
    account = data.get("account", {})

    if args.dry_run:
        print(f"Fila: {args.queue} — {len(items)} item(ns), conta "
              f"{account.get('handle', '?')}")
        for item in items:
            validate_item(item)
            path = os.path.join(args.videos_dir, item["file_name"])
            exists = os.path.exists(path)
            size = os.path.getsize(path) if exists else None
            ok_size = (size == item.get("size_bytes")) if exists else False
            print(f"  [{item.get('status')}] {item['id']}: "
                  f"\"{item.get('product')}\" arquivo={'OK' if exists else 'FALTA'} "
                  f"tamanho={'OK' if ok_size else 'DIVERGENTE'} "
                  f"legenda_sugerida={'sim' if item.get('suggested_caption') else 'não'}")
        missing_env = [n for n in ("TIKTOK_CLIENT_KEY", "TIKTOK_CLIENT_SECRET",
                                   "TIKTOK_REFRESH_TOKEN", "EXPECTED_OPEN_ID")
                       if not os.environ.get(n)]
        print(f"Secrets presentes: "
              f"{'todos' if not missing_env else 'faltam: ' + ', '.join(missing_env)}")
        print(f"ffmpeg: {'sim' if shutil.which('ffmpeg') else 'não'} | "
              f"ffprobe: {'sim' if shutil.which('ffprobe') else 'não'}")
        print("DRY-RUN OK — fila válida, nada foi enviado.")
        return

    client_key = env("TIKTOK_CLIENT_KEY")
    client_secret = env("TIKTOK_CLIENT_SECRET")
    refresh_token = env("TIKTOK_REFRESH_TOKEN")
    expected_open_id = env("EXPECTED_OPEN_ID")

    # 1) Renova o access token (2h). O refresh token gira a cada refresh.
    print("Renovando o access token...")
    try:
        tokens = refresh_access_token(client_key, client_secret, refresh_token)
    except TikTokAPIError as e:
        if e.code in ("invalid_grant", "invalid_request"):
            raise SystemExit(
                "Refresh token inválido ou expirado (180 dias). Gere um novo "
                "com mint_token.py e atualize o secret TIKTOK_REFRESH_TOKEN "
                "(SETUP-PT-BR.md, passo 5).")
        raise SystemExit(f"Falha ao renovar o token: {e.code}: {e.message}")
    access_token = tokens["access_token"]
    new_refresh = tokens.get("refresh_token", "")
    if new_refresh and new_refresh != refresh_token:
        with open(NEW_REFRESH_TOKEN_FILE, "w", encoding="utf-8") as f:
            f.write(new_refresh)
        os.chmod(NEW_REFRESH_TOKEN_FILE, 0o600)
        print(f"Refresh token GIROU — novo valor salvo em "
              f"{NEW_REFRESH_TOKEN_FILE} (o workflow atualiza o secret).")

    # 2) Confere que o token é da conta certa — nunca subir na conta errada.
    open_id, display_name = get_user_info(access_token)
    print(f"Conta confirmada: {display_name} (open_id {open_id[:8]}...)")
    if open_id != expected_open_id:
        raise SystemExit(
            "CONTA ERRADA: o token é de outra conta TikTok, não do @lorakloop. "
            "Gere o token logado como @lorakloop (SETUP-PT-BR.md, passo 5).")

    # 3) Sincroniza rascunhos anteriores (o Junior pode já ter publicado).
    pending_24h = sync_inbox_items(access_token, items)
    save_queue(args.queue, data)
    print(f"Rascunhos pendentes (últimas 24h): {pending_24h}/5")

    if args.mode == "test":
        test_upload(access_token, args.workdir)
        return

    pending = [i for i in items if i.get("status") == "pending"]
    if not pending:
        print("Nada pendente na fila.")
        return
    if pending_24h >= MAX_PENDING_24H:
        raise SystemExit(
            "Limite de 5 rascunhos pendentes em 24h atingido. O Junior precisa "
            "publicar (ou apagar) um rascunho no app antes do próximo envio.")
    todo = pending if args.mode == "all" else pending[:1]
    if len(todo) > MAX_PER_RUN:
        todo = todo[:MAX_PER_RUN]
    print(f"Modo {args.mode}: {len(todo)} vídeo(s) desta vez.")
    failures = 0
    for item in todo:
        if not process_item(access_token, item, args.videos_dir):
            failures += 1
        save_queue(args.queue, data)  # salva após cada item
    print("Fila atualizada e salva.")
    if failures:
        raise SystemExit(f"{failures} item(ns) falharam — veja o log acima.")


if __name__ == "__main__":
    main()
