#!/usr/bin/env python3.10
"""
Static server for the Gandiva dashboard, with HTTP caching disabled.

The stock http.server lets the browser cache results_embed.js, dashboard.html
and chart_viewer.html, which is how stale prices kept surviving a hard
refresh. Every response here carries no-store headers so the browser is
forced to re-fetch.

/api/* is the Workspace tab's JSON API (chart data, watchlist, drawings,
option chain, news), implemented in chart-pattern-viewer/workspace_api.py.
Writes (POST) are accepted from this machine only.

Run by the com.gandiva.webserver launchd agent, which restarts it if it
exits. To run by hand:  python3.10 deploy/serve.py
"""
import http.server
import json
import os
import sys
import urllib.parse

PORT = 8765
# deploy/ lives inside the scanner repo; the site root is two levels up,
# the directory that holds both projects.
ROOT = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
sys.path.insert(0, os.path.join(ROOT, 'chart-pattern-viewer'))

_api = None


def api():
    global _api
    if _api is None:
        import workspace_api
        _api = workspace_api
    return _api


class NoCacheHandler(http.server.SimpleHTTPRequestHandler):
    def end_headers(self):
        self.send_header('Cache-Control', 'no-cache, no-store, must-revalidate')
        self.send_header('Pragma', 'no-cache')
        self.send_header('Expires', '0')
        super().end_headers()

    def _send_json(self, status, payload):
        body = json.dumps(payload, separators=(',', ':')).encode()
        self.send_response(status)
        self.send_header('Content-Type', 'application/json')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _api(self, method):
        url = urllib.parse.urlsplit(self.path)
        body = None
        if method == 'POST':
            if self.client_address[0] not in ('127.0.0.1', '::1'):
                return self._send_json(403, {'error': 'writes are local-only'})
            n = int(self.headers.get('Content-Length') or 0)
            body = self.rfile.read(min(n, 2_000_000))
        try:
            status, payload = api().handle(method, url.path, url.query, body)
        except Exception as e:
            status, payload = 500, {'error': str(e)}
        self._send_json(status, payload)

    def do_GET(self):
        if self.path.startswith('/api/'):
            return self._api('GET')
        return super().do_GET()

    def do_POST(self):
        if self.path.startswith('/api/'):
            return self._api('POST')
        self.send_error(405)

    def log_message(self, *args):
        # Silent: under launchd this would otherwise grow an unbounded log.
        pass


if __name__ == '__main__':
    os.chdir(ROOT)
    http.server.test(HandlerClass=NoCacheHandler, port=PORT, bind='')
