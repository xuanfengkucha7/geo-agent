"""Geo-Agent 独立产品官网本地预览服务器（端口 8089，自动修正 Windows .js MIME 类型）。"""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import mimetypes

mimetypes.add_type("application/javascript", ".js")
mimetypes.add_type("application/javascript", ".mjs")
mimetypes.add_type("text/css", ".css")


class SiteHandler(SimpleHTTPRequestHandler):
    extensions_map = {
        **SimpleHTTPRequestHandler.extensions_map,
        ".js": "application/javascript; charset=utf-8",
        ".mjs": "application/javascript; charset=utf-8",
        ".css": "text/css; charset=utf-8",
        ".html": "text/html; charset=utf-8",
        ".svg": "image/svg+xml",
    }


if __name__ == "__main__":
    server = ThreadingHTTPServer(("127.0.0.1", 8089), SiteHandler)
    print("🗺️ Geo-Agent 独立展示网站已启动：http://localhost:8089", flush=True)
    server.serve_forever()
