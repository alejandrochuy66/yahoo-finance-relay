#!/usr/bin/env python3
"""
Yahoo_Finance_Relay.py
=======================
Relevo OPCIONAL para Technical_Analysis_Dashboard_Yahoo.html (y su versión iPhone).

QUE HACE:
El dashboard funciona solo como archivo HTML (doble clic, sin instalar nada). Para
precio, indicadores técnicos y noticias, el navegador ya se conecta directo a Yahoo
Finance. Pero la cadena de OPCIONES real (bid/ask/IV/Delta) exige que Yahoo reciba
una cookie de sesión + un "crumb", algo que un navegador solo no puede conseguir de
forma fiable. Este script SÍ puede: abre una sesión real con Yahoo (igual que haría
tu navegador normal) y se la sirve al dashboard.

DOS FORMAS DE USARLO (podés usar una o ambas a la vez):

A) LOCAL, en tu propia PC (datos reales solo cuando abrís el dashboard en esa PC):
   1. Doble clic en este archivo (o "python Yahoo_Finance_Relay.py" en una terminal).
   2. Deja la ventana abierta mientras usás el dashboard.
   3. El HTML detecta automáticamente el relevo en 127.0.0.1:8765. No hace falta
      configurar nada más.

B) EN LA NUBE, con Render.com gratis (datos reales desde cualquier lugar, incluido
   el iPhone con datos móviles, sin depender de que tu PC esté encendida):
   1. Sube este archivo (junto con render.yaml y requirements.txt) a un repositorio
      de GitHub.
   2. Crea un "Web Service" en Render.com apuntando a ese repositorio (Render detecta
      render.yaml automáticamente).
   3. Render te da una URL pública como https://tu-app.onrender.com
   4. Pega esa URL en el campo "Relevo remoto" del dashboard (arriba, junto a los
      controles). El dashboard la guarda en tu navegador y la usa como respaldo
      cuando el relevo local no está disponible.
   Ver LEEME.txt para el paso a paso completo.

Este script NO envía tus datos a ningún lado excepto a Yahoo Finance: solo reenvía
las consultas de mercado que el dashboard necesita.
"""
import http.server, urllib.parse, urllib.request, urllib.error, http.cookiejar, json, os, threading, time

PORT = int(os.environ.get("PORT", 8765))
# Si Render (u otro host en la nube) define la variable de entorno PORT, la usamos.
# En tu PC local, sin esa variable, sigue usando 8765 como siempre.
IS_CLOUD = bool(os.environ.get("PORT")) or bool(os.environ.get("RENDER"))
YF = "https://query1.finance.yahoo.com"
YF2 = "https://query2.finance.yahoo.com"
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 Chrome/126 Safari/537.36"

# --- Sesión persistente de Yahoo (cookie + crumb) -------------------------
_cj = http.cookiejar.CookieJar()
_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_cj))
_crumb = None
_crumb_lock = threading.Lock()
_crumb_time = 0
CRUMB_TTL = 60 * 30  # 30 minutos

def _fetch_crumb(force=False):
    global _crumb, _crumb_time
    with _crumb_lock:
        if _crumb and not force and (time.time() - _crumb_time) < CRUMB_TTL:
            return _crumb
        try:
            req_cookie = urllib.request.Request("https://fc.yahoo.com", headers={"User-Agent": UA})
            try:
                _opener.open(req_cookie, timeout=15).read()
            except Exception:
                pass
            if not list(_cj):
                req_home = urllib.request.Request("https://finance.yahoo.com/", headers={"User-Agent": UA})
                _opener.open(req_home, timeout=15).read()
            req_crumb = urllib.request.Request(YF2 + "/v1/test/getcrumb", headers={"User-Agent": UA})
            crumb = _opener.open(req_crumb, timeout=15).read().decode("utf-8").strip()
            if crumb and "Too Many Requests" not in crumb and "<html" not in crumb.lower():
                _crumb = crumb
                _crumb_time = time.time()
        except Exception:
            pass
        return _crumb

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        pass  # consola limpia; comenta esta línea si quieres ver cada petición

    def _cors(self):
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "*")

    def do_OPTIONS(self):
        self.send_response(204)
        self._cors()
        self.end_headers()

    def _proxy(self, target, use_session=False):
        try:
            headers = {"User-Agent": UA, "Accept": "application/json,text/plain,*/*"}
            req = urllib.request.Request(target, headers=headers)
            opener = _opener if use_session else urllib.request
            data = (opener.open(req, timeout=20) if use_session else urllib.request.urlopen(req, timeout=20)).read()
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self._cors()
            self.end_headers()
            self.wfile.write(data)
        except Exception as e:
            body = json.dumps({"error": str(e)}).encode()
            self.send_response(502)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self._cors()
            self.end_headers()
            self.wfile.write(body)

    def _proxy_options(self, symbol, query_params):
        crumb = _fetch_crumb()
        for attempt in (1, 2):
            params = dict(query_params)
            if crumb:
                params["crumb"] = crumb
            qs = urllib.parse.urlencode(params)
            target = YF + "/v7/finance/options/" + urllib.parse.quote(symbol, safe="^=.-")
            if qs:
                target += "?" + qs
            try:
                req = urllib.request.Request(target, headers={"User-Agent": UA, "Accept": "application/json,text/plain,*/*"})
                data = _opener.open(req, timeout=20).read()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Cache-Control", "no-store")
                self._cors()
                self.end_headers()
                self.wfile.write(data)
                return
            except urllib.error.HTTPError as e:
                if e.code in (401, 403, 429) and attempt == 1:
                    crumb = _fetch_crumb(force=True)
                    continue
                body = json.dumps({"error": f"HTTP {e.code}: {e.reason}"}).encode()
                self.send_response(502)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self._cors()
                self.end_headers()
                self.wfile.write(body)
                return
            except Exception as e:
                if attempt == 1:
                    crumb = _fetch_crumb(force=True)
                    continue
                body = json.dumps({"error": str(e)}).encode()
                self.send_response(502)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self._cors()
                self.end_headers()
                self.wfile.write(body)
                return

    def do_GET(self):
        p = urllib.parse.urlparse(self.path)
        if p.path.startswith("/api/chart/"):
            symbol = urllib.parse.unquote(p.path[len("/api/chart/"):])
            query = ("?" + p.query) if p.query else ""
            return self._proxy(YF + "/v8/finance/chart/" + urllib.parse.quote(symbol, safe="^=.-") + query)
        if p.path == "/api/search":
            return self._proxy(YF + "/v1/finance/search?" + p.query)
        if p.path.startswith("/api/options/"):
            symbol = urllib.parse.unquote(p.path[len("/api/options/"):])
            query_params = dict(urllib.parse.parse_qsl(p.query))
            return self._proxy_options(symbol, query_params)
        if p.path == "/health":
            self.send_response(200)
            self._cors()
            self.end_headers()
            self.wfile.write(b"OK")
            return
        self.send_response(404)
        self._cors()
        self.end_headers()

if __name__ == "__main__":
    print("=" * 70)
    print("Yahoo Finance Relay — datos reales para el Technical Analysis Dashboard")
    print("=" * 70)
    if IS_CLOUD:
        print(f"Modo NUBE: escuchando en 0.0.0.0:{PORT}")
        print("Copia la URL pública que te dio tu hosting (ej: https://tu-app.onrender.com)")
        print("y pégala en el campo 'Relevo remoto' del dashboard.")
    else:
        print(f"Modo LOCAL: escuchando en http://127.0.0.1:{PORT}")
        print("Deja esta ventana abierta y abre el dashboard (el .html) normalmente.")
        print("Para detenerlo: cierra esta ventana o presiona Ctrl+C.")
    print("-" * 70)
    threading.Thread(target=_fetch_crumb, daemon=True).start()  # precalienta cookie+crumb
    http.server.ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
