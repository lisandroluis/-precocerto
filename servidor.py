import base64
import json
import mimetypes
import os
import re
import uuid
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

HOST = "0.0.0.0"
PORT = int(os.environ.get("PORT", 8000))
BASE_DIR = os.path.dirname(os.path.abspath(__file__))
INDEX_FILE = os.path.join(BASE_DIR, "index.html")
DATA_FILE = os.path.join(BASE_DIR, "dados.json")
UPLOADS_DIR = os.path.join(BASE_DIR, "uploads")

DEFAULT_DATA = {
    "produtos": [],
    "categorias": ["Higiene", "Limpeza", "Promoções"],
    "atualizado_em": ""
}


def garantir_estrutura():
    os.makedirs(UPLOADS_DIR, exist_ok=True)
    if not os.path.exists(DATA_FILE):
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(DEFAULT_DATA, f, ensure_ascii=False, indent=2)


def ler_dados():
    garantir_estrutura()
    try:
        with open(DATA_FILE, "r", encoding="utf-8") as f:
            dados = json.load(f)
        if not isinstance(dados, dict):
            return dict(DEFAULT_DATA)
        dados.setdefault("produtos", [])
        dados.setdefault("categorias", list(DEFAULT_DATA["categorias"]))
        dados.setdefault("atualizado_em", "")
        return dados
    except Exception:
        return dict(DEFAULT_DATA)


def guardar_dados(dados):
    garantir_estrutura()
    with open(DATA_FILE, "w", encoding="utf-8") as f:
        json.dump(dados, f, ensure_ascii=False, indent=2)


def guardar_imagem_data_url(data_url):
    if not isinstance(data_url, str) or not data_url.startswith("data:"):
        return data_url
    match = re.match(r"^data:image/([a-zA-Z0-9+.-]+);base64,(.+)$", data_url, re.DOTALL)
    if not match:
        return data_url

    ext = match.group(1).lower()
    if ext == "jpeg":
        ext = "jpg"
    ext = re.sub(r"[^a-z0-9]", "", ext) or "png"

    try:
        raw = base64.b64decode(match.group(2), validate=True)
    except Exception:
        return data_url

    os.makedirs(UPLOADS_DIR, exist_ok=True)
    nome = f"{uuid.uuid4().hex}.{ext}"
    caminho = os.path.join(UPLOADS_DIR, nome)
    with open(caminho, "wb") as f:
        f.write(raw)
    return f"/uploads/{nome}"


def normalizar_payload(payload):
    if isinstance(payload, list):
        atual = ler_dados()
        atual["produtos"] = [
            {
                **item,
                "imagem": guardar_imagem_data_url(item.get("imagem", ""))
            } if isinstance(item, dict) else item
            for item in payload
        ]
        return atual

    if not isinstance(payload, dict):
        return ler_dados()

    atual = ler_dados()
    if "produtos" in payload and isinstance(payload["produtos"], list):
        produtos_limpos = []
        for item in payload["produtos"]:
            if isinstance(item, dict):
                copia = dict(item)
                if "imagem" in copia:
                    copia["imagem"] = guardar_imagem_data_url(copia.get("imagem", ""))
                produtos_limpos.append(copia)
            else:
                produtos_limpos.append(item)
        atual["produtos"] = produtos_limpos

    if "categorias" in payload and isinstance(payload["categorias"], list):
        atual["categorias"] = payload["categorias"]

    if "atualizado_em" in payload:
        atual["atualizado_em"] = payload["atualizado_em"]

    return atual


class PrecoCertoHandler(SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        super().end_headers()

    def do_OPTIONS(self):
        self.send_response(204)
        self.end_headers()

    def _enviar_json(self, status_code, obj):
        corpo = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def _enviar_ficheiro(self, caminho_ficheiro, content_type=None):
        if not os.path.isfile(caminho_ficheiro):
            self.send_error(404, "Ficheiro não encontrado")
            return
        if not content_type:
            guessed, _ = mimetypes.guess_type(caminho_ficheiro)
            content_type = guessed or "application/octet-stream"
        with open(caminho_ficheiro, "rb") as f:
            conteudo = f.read()
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(conteudo)))
        self.end_headers()
        self.wfile.write(conteudo)

    def do_GET(self):
        parsed = urlparse(self.path)
        caminho = parsed.path

        if caminho in ("/", "/index.html"):
            self._enviar_ficheiro(INDEX_FILE, "text/html; charset=utf-8")
            return

        if caminho in ("/api/dados", "/dados", "/api/produtos"):
            self._enviar_json(200, ler_dados())
            return

        if caminho.startswith("/uploads/"):
            nome_seguro = os.path.basename(caminho)
            ficheiro_upload = os.path.join(UPLOADS_DIR, nome_seguro)
            self._enviar_ficheiro(ficheiro_upload)
            return

        relativo = caminho.lstrip("/")
        alvo = os.path.abspath(os.path.join(BASE_DIR, relativo))
        if alvo.startswith(BASE_DIR) and os.path.isfile(alvo):
            self._enviar_ficheiro(alvo)
            return

        self.send_error(404, "Página não encontrada")

    def _processar_guardado(self):
        tamanho = int(self.headers.get("Content-Length", "0"))
        corpo_bruto = self.rfile.read(tamanho)
        try:
            payload = json.loads(corpo_bruto.decode("utf-8"))
        except Exception:
            self._enviar_json(400, {"ok": False, "erro": "JSON inválido"})
            return

        dados_atualizados = normalizar_payload(payload)
        guardar_dados(dados_atualizados)
        self._enviar_json(200, {"ok": True, "dados": dados_atualizados})

    def do_POST(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/api/dados", "/dados", "/api/guardar", "/guardar"):
            self._processar_guardado()
            return
        self.send_error(404, "Rota não encontrada")

    def do_PUT(self):
        parsed = urlparse(self.path)
        if parsed.path in ("/api/dados", "/dados", "/api/guardar", "/guardar"):
            self._processar_guardado()
            return
        self.send_error(404, "Rota não encontrada")

    def log_message(self, format, *args):
        print(f"[PreçoCerto] {self.address_string()} - {format % args}")


def main():
    garantir_estrutura()
    servidor = ThreadingHTTPServer((HOST, PORT), PrecoCertoHandler)
    print(f"Servidor PrecoCerto ativo em http://localhost:{PORT}")
    try:
        servidor.serve_forever()
    except KeyboardInterrupt:
        print("\nServidor encerrado.")
    finally:
        servidor.server_close()


if __name__ == "__main__":
    main()
