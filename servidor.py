import os
import json
import base64
import urllib.request
import urllib.error
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
GITHUB_REPO_RAW = os.environ.get("GITHUB_REPO", "").strip()
GITHUB_OWNER = os.environ.get("GITHUB_OWNER", "").strip()
GITHUB_BRANCH = os.environ.get("GITHUB_BRANCH", "main").strip()
GITHUB_PATH = "dados.json"

# Aceita tanto GITHUB_REPO="lisandroluis/-precocerto" como GITHUB_OWNER + GITHUB_REPO separados
if "/" in GITHUB_REPO_RAW:
    REPO_FULL = GITHUB_REPO_RAW
elif GITHUB_OWNER and GITHUB_REPO_RAW:
    REPO_FULL = f"{GITHUB_OWNER}/{GITHUB_REPO_RAW}"
else:
    REPO_FULL = GITHUB_REPO_RAW


def salvar_no_github(conteudo_json_str):
    if not GITHUB_TOKEN or not REPO_FULL:
        print("AVISO: GITHUB_TOKEN ou GITHUB_REPO em falta no Render.")
        return False

    api_url = f"https://api.github.com/repos/{REPO_FULL}/contents/{GITHUB_PATH}"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "PrecoCerto-Render"
    }

    sha = None
    try:
        req_get = urllib.request.Request(f"{api_url}?ref={GITHUB_BRANCH}", headers=headers)
        with urllib.request.urlopen(req_get, timeout=15) as resp:
            info = json.loads(resp.read().decode("utf-8"))
            sha = info.get("sha")
    except urllib.error.HTTPError as e:
        if e.code != 404:
            print("Erro GET GitHub:", e.code, e.read().decode("utf-8", errors="ignore"))
            return False
    except Exception as e:
        print("Erro GET GitHub:", e)
        return False

    payload = {
        "message": "Atualizar dados PrecoCerto via Render",
        "content": base64.b64encode(conteudo_json_str.encode("utf-8")).decode("ascii"),
        "branch": GITHUB_BRANCH
    }
    if sha:
        payload["sha"] = sha

    try:
        data_bytes = json.dumps(payload).encode("utf-8")
        req_put = urllib.request.Request(api_url, data=data_bytes, headers={**headers, "Content-Type": "application/json"}, method="PUT")
        with urllib.request.urlopen(req_put, timeout=20) as resp:
            return resp.status in (200, 201)
    except urllib.error.HTTPError as e:
        print("Erro PUT GitHub:", e.code, e.read().decode("utf-8", errors="ignore"))
        return False
    except Exception as e:
        print("Erro PUT GitHub:", e)
        return False


def carregar_do_github_para_local():
    if not GITHUB_TOKEN or not REPO_FULL:
        return
    api_url = f"https://api.github.com/repos/{REPO_FULL}/contents/{GITHUB_PATH}?ref={GITHUB_BRANCH}"
    headers = {
        "Authorization": f"Bearer {GITHUB_TOKEN}",
        "Accept": "application/vnd.github+json",
        "User-Agent": "PrecoCerto-Render"
    }
    try:
        req = urllib.request.Request(api_url, headers=headers)
        with urllib.request.urlopen(req, timeout=15) as resp:
            info = json.loads(resp.read().decode("utf-8"))
            conteudo = base64.b64decode(info["content"]).decode("utf-8")
            with open(GITHUB_PATH, "w", encoding="utf-8") as f:
                f.write(conteudo)
            print("dados.json sincronizado do GitHub com sucesso.")
    except Exception as e:
        print("Aviso ao carregar dados.json inicial do GitHub:", e)


class Handler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate")
        super().end_headers()

    def do_POST(self):
        if self.path == "/api/salvar":
            length = int(self.headers.get("Content-Length", 0))
            raw = self.rfile.read(length).decode("utf-8")
            try:
                dados = json.loads(raw)
                formatado = json.dumps(dados, ensure_ascii=False, indent=2)
                with open(GITHUB_PATH, "w", encoding="utf-8") as f:
                    f.write(formatado)
                ok_gh = salvar_no_github(formatado)
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps({"ok": True, "github": ok_gh}).encode("utf-8"))
            except Exception as e:
                self.send_response(500)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.end_headers()
                self.wfile.write(json.dumps({"ok": False, "erro": str(e)}).encode("utf-8"))
        else:
            self.send_response(404)
            self.end_headers()


if __name__ == "__main__":
    carregar_do_github_para_local()
    port = int(os.environ.get("PORT", 8000))
    server = ThreadingHTTPServer(("0.0.0.0", port), Handler)
    print(f"Servidor PrecoCerto a correr na porta {port}")
    server.serve_forever()
