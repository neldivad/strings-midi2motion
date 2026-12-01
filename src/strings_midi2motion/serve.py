"""serve.py: a local static server of the page, bound to 127.0.0.1 only. The page is the built app in web/dist/ (checked in, so no Node is needed);
/presets/, /sounds/ and /assets/ are served from web/public/ (the data folders: Vite does not copy them into dist/).

Local install only. The server reads files and nothing else (GET/HEAD; no uploads, no writes)."""
import http.server, pathlib, posixpath, socketserver, sys, urllib.parse

STATIC = ("presets", "sounds", "assets")      # served from web/public/ (the data folders), everything else from web/dist/ (the built page)


class Handler(http.server.SimpleHTTPRequestHandler):
    dist = None; public = None

    def translate_path(self, path):
        path = posixpath.normpath(urllib.parse.unquote(urllib.parse.urlparse(path).path))
        parts = [p for p in path.split("/") if p and p not in (".", "..")]
        if parts and parts[0] in STATIC and (self.public / parts[0]).is_dir(): return str(self.public.joinpath(*parts))
        return str(self.dist.joinpath(*parts))

    def end_headers(self):
        self.send_header("Cache-Control", "no-store"); super().end_headers()

    def log_message(self, fmt, *a): pass


def run(web, port=8827):
    web = pathlib.Path(web).resolve(); Handler.dist = web / "dist"; Handler.public = web / "public"
    if not (Handler.dist / "index.html").exists(): sys.exit(f"{Handler.dist}/index.html not found: the built page is missing (cd web && npm ci && npm run build)")
    socketserver.TCPServer.allow_reuse_address = True
    with socketserver.ThreadingTCPServer(("127.0.0.1", port), Handler) as srv:
        print(f"strings-midi2motion: http://127.0.0.1:{port}/  (page: {Handler.dist}; data: {Handler.public})  Ctrl-C to stop", flush=True)
        try: srv.serve_forever()
        except KeyboardInterrupt: print("stopped")
