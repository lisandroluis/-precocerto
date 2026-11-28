import base64
import json
import os
import time
import urllib.error
import urllib.request
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer

PORT = int(os.environ.get("PORT", "8000"))
DADOS_PATH = "dados.json"

GITHUB_TOKEN = os.environ.get("GITHUB_TOKEN", "").strip()
GITHUB_REPO = os.environ.get("GITHUB_REPO", "").strip()  # ex: "Lisandro/precocerto"
GITHUB_BRANCH = os.environ.get("GITHUB_BRANCH", "main").strip()


def ler_dados_locais():
    if os.path.exists(DADOS_PATH):
        with open(DADOS_PATH, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"banner": {}, "stores": [], "products": []}


def escrever_dados_locais(dados):
    with open(DADOS_PATH, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)


def github_api_request(method, path, payload=None):
    url = f"https://api.github.com/repos/{GITHUB_REPO}/contents/{path}"
    if method == "GET":
        url += f"?ref={GITHUB_BRANCH}"

    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "PrecoCerto-Server",
    }
    if GITHUB_TOKEN:
        headers["Authorization"] = f"Bearer {GITHUB_TOKEN}"

    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    if data is not None:
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as e:
        if e.code == 404 and method == "GET":
            return None
        corpo = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"Erro GitHub API ({e.code}): {corpo}")


def github_put_file(path, raw_bytes, mensagem):
    if not GITHUB_TOKEN or not GITHUB_REPO:
        return False

    atual = github_api_request("GET", path)
    sha = atual.get("sha") if isinstance(atual, dict) else None

    payload = {
        "message": mensagem,
        "content": base64.b64encode(raw_bytes).decode("ascii"),
        "branch": GITHUB_BRANCH,
    }
    if sha:
        payload["sha"] = sha

    github_api_request("PUT", path, payload)
    return True


def processar_imagens_base64(dados):
    """Converte imagens data:image/... em ficheiros uploads/... no GitHub e guarda o link em imgUrl."""
    produtos = dados.get("products", [])
    for prod in produtos:
        img = (prod.get("imgUrl") or "").strip()
        if img.startswith("data:image/") and ";base64," in img:
            cabecalho, b64_dados = img.split(";base64,", 1)
            ext = "jpg"
            if "png" in cabecalho:
                ext = "png"
            elif "webp" in cabecalho:
                ext = "webp"

            raw_bytes = base64.b64decode(b64_dados)
            nome_arq = f"prod_{prod.get('id', int(time.time() * 1000))}_{int(time.time())}.{ext}"
            caminho_repo = f"uploads/{nome_arq}"

            os.makedirs("uploads", exist_ok=True)
            with open(caminho_repo, "wb") as img_f:
                img_f.write(raw_bytes)

            if GITHUB_TOKEN and GITHUB_REPO:
                github_put_file(caminho_repo, raw_bytes, f"Adiciona imagem {nome_arq}")
                prod["imgUrl"] = f"https://raw.githubusercontent.com/{GITHUB_REPO}/{GITHUB_BRANCH}/{caminho_repo}"
            else:
                prod["imgUrl"] = f"/{caminho_repo}"

    return dados


class Handler(SimpleHTTPRequestHandler):
    def do_GET(self):
        if self.path.split("?")[0] == "/api/dados":
            dados = ler_dados_locais()
            corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(corpo)))
            self.end_headers()
            self.wfile.write(corpo)
            return
        super().do_GET()

    def do_POST(self):
        if self.path.split("?")[0] == "/api/dados":
            tamanho = int(self.headers.get("Content-Length", "0"))
            bruto = self.rfile.read(tamanho)
            try:
                dados = json.loads(bruto.decode("utf-8"))
                dados = processar_imagens_base64(dados)
                escrever_dados_locais(dados)

                if GITHUB_TOKEN and GITHUB_REPO:
                    conteudo_json = json.dumps(dados, ensure_ascii=False, indent=2).encode("utf-8")
                    github_put_file(DADOS_PATH, conteudo_json, "Atualiza dados.json via PreçoCerto")

                corpo = json.dumps(dados, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)
            except Exception as e:
                erro = json.dumps({"erro": str(e)}, ensure_ascii=False).encode("utf-8")
                self.send_response(500)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(erro)))
                self.end_headers()
                self.wfile.write(erro)
            return

        self.send_response(404)
        self.end_headers()


if __name__ == "__main__":
    print(f"Servidor a correr em http://0.0.0.0:{PORT}")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
