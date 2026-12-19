"""Serve the exported track over HTTP for the three.js preview pages.

Browsers refuse fetch/XHR requests made from a ``file://`` page, which is
why opening ``out/preview_obj.html`` directly gives::

    MTL ERROR TypeError: NetworkError when attempting to fetch resource

Run this script instead and open the printed ``http://`` URL::

    python tools/serve_preview.py
    python tools/serve_preview.py --port 8199 --no-browser
    python tools/serve_preview.py --root out/US_M1_V2 --page US_M1_V2.glb
"""
import argparse
import functools
import http.server
import json
import os
import socket
import sys
import webbrowser

PROJECT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#: Preferred order for the preview picker; unknown regions sort last.
REGION_ORDER = {'US': 0, 'EU': 1, 'AS': 2}


def split_output_base(base):
    """Split ``US_M1_V2`` into ``('US', 'M1_V2')``.

    Output folders are region-qualified, so the first token is the region for
    the three shipped regions. Anything else (a custom ``--out`` folder, a
    hand-made export) is reported as ``OTHER``.
    """
    region, sep, track = base.partition('_')
    if sep and region.upper() in REGION_ORDER:
        return region.upper(), track
    return 'OTHER', base



class Handler(http.server.SimpleHTTPRequestHandler):
    """Static file handler with CORS, no-cache and sensible MIME types."""

    extensions_map = {
        **http.server.SimpleHTTPRequestHandler.extensions_map,
        '.glb': 'model/gltf-binary',
        '.gltf': 'model/gltf+json',
        '.obj': 'text/plain; charset=utf-8',
        '.mtl': 'text/plain; charset=utf-8',
        '.js': 'text/javascript',
        '.html': 'text/html; charset=utf-8',
        '.png': 'image/png',
    }

    def end_headers(self):
        # harmless for local preview, required if the page is ever framed
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Cache-Control', 'no-store')
        self.send_header('Cross-Origin-Opener-Policy', 'same-origin')
        super().end_headers()

    def do_GET(self):
        # The preview pages ask ``<page dir>/__tracks`` when no ?track= is
        # given, so they can offer a list instead of assuming one export.
        path = self.path.split('?', 1)[0].split('#', 1)[0]
        if path.rstrip('/').endswith('/__tracks'):
            self._send_tracks(path)
            return
        super().do_GET()

    def _send_tracks(self, path):
        rel = path.rstrip('/')[:-len('__tracks')].lstrip('/')
        base_dir = self.translate_path(rel or '/')
        tracks = []
        try:
            entries = sorted(os.listdir(base_dir))
        except OSError:
            entries = []
        for entry in entries:
            folder = os.path.join(base_dir, entry)
            if not os.path.isdir(folder):
                continue
            has_glb = os.path.isfile(os.path.join(folder, entry + '.glb'))
            has_obj = os.path.isfile(os.path.join(folder, entry + '.obj'))
            if has_glb or has_obj:
                region, track = split_output_base(entry)
                tracks.append({'base': entry, 'region': region,
                               'track': track, 'glb': has_glb, 'obj': has_obj})
        tracks.sort(key=lambda t: (REGION_ORDER.get(t['region'], 9),
                                   t['region'], t['track']))
        body = json.dumps({'tracks': tracks}).encode('utf-8')
        self.send_response(200)
        self.send_header('Content-Type', 'application/json; charset=utf-8')
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, fmt, *args):
        if not self.server.verbose:
            return
        sys.stderr.write('%s - %s\n' % (self.address_string(), fmt % args))


def free_port(preferred):
    """Return ``preferred`` if free, otherwise the first free port above it."""
    for port in range(preferred, preferred + 40):
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
            s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            try:
                s.bind(('127.0.0.1', port))
            except OSError:
                continue
            return port
    raise SystemExit('no free port found near %d' % preferred)


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument('--root', default=PROJECT_ROOT,
                    help='directory to serve (default: the project root)')
    ap.add_argument('--port', type=int, default=8137)
    ap.add_argument('--page', default='out/preview_glb.html',
                    help='page to open, relative to --root')
    ap.add_argument('--no-browser', action='store_true')
    ap.add_argument('--verbose', action='store_true', help='log every request')
    args = ap.parse_args()

    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        raise SystemExit('not a directory: %s' % root)
    page = args.page.replace('\\', '/').lstrip('/')
    if not os.path.exists(os.path.join(root, page)):
        print('warning: %s does not exist yet under %s' % (page, root))

    port = free_port(args.port)
    handler = functools.partial(Handler, directory=root)
    httpd = http.server.ThreadingHTTPServer(('127.0.0.1', port), handler)
    httpd.verbose = args.verbose

    url = 'http://127.0.0.1:%d/%s' % (port, page)
    print('serving %s' % root)
    print('open     %s' % url)
    print('press Ctrl+C to stop')
    if not args.no_browser:
        webbrowser.open(url)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print('\nstopped')
    finally:
        httpd.server_close()


if __name__ == '__main__':
    main()
