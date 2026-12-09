#!/usr/bin/env python3
import http.client, http.server, json, os, re, socket, socketserver, urllib.parse

UP_HOST, UP_PORT, LISTEN_PORT = "127.0.0.1", 8021, 8028
CACHE = {}
STREAM_RE = re.compile(r"^/(?:emby/)?videos/([^/]+)/(?:stream|original)", re.I)
HOP = {"connection","keep-alive","proxy-authenticate","proxy-authorization","te","trailers","transfer-encoding","upgrade","host","accept-encoding"}

def find_strm(p):
    if not p: return None
    cands = [p, "/tmp/zfsv3" + p]
    parts = p.strip("/").split("/", 1)
    if len(parts) == 2:
        disk, sub = parts
        cands += [
            f"/data_n002/data/udata/real/YOUR_NAS_USER/{sub}",
            f"/tmp/zfsv3/{disk}/YOUR_NAS_USER/{sub}",
            f"/tmp/zfsv3/{disk}/{sub}",
            f"/data_n002/{sub}",
        ]
        for root in ("/data_n002/data/udata/real", f"/tmp/zfsv3/{disk}", "/tmp/zfsv3"):
            try:
                for n in os.listdir(root):
                    cands.append(os.path.join(root, n, sub))
                    cands.append(os.path.join(root, n, "YOUR_NAS_USER", sub))
            except OSError: pass
    for c in cands:
        if os.path.isfile(c): return c
    return None

def cache_json(data):
    try: obj = json.loads(data.decode("utf-8", "ignore"))
    except Exception: return
    def walk(x):
        if isinstance(x, dict):
            p = x.get("Path")
            if isinstance(p, str) and p.lower().endswith(".strm"):
                for k in ("Id", "ItemId"):
                    if isinstance(x.get(k), str): CACHE[x[k]] = p
            for v in x.values(): walk(v)
        elif isinstance(x, list):
            for i in x: walk(i)
    walk(obj)

def get_path(iid, qs, hdrs):
    if iid in CACHE: return CACHE[iid]
    q = urllib.parse.parse_qs(qs)
    tk = (q.get("api_key") or q.get("X-Emby-Token") or [hdrs.get("X-Emby-Token")])[0]
    url = f"/emby/Items/{iid}/PlaybackInfo" + (f"?api_key={urllib.parse.quote(tk)}" if tk else "")
    fh = {"Content-Type": "application/json", "Accept": "application/json"}
    for h in ("X-Emby-Token", "X-Emby-Authorization", "Authorization", "User-Agent"):
        if hdrs.get(h): fh[h] = hdrs.get(h)
    try:
        c = http.client.HTTPConnection(UP_HOST, UP_PORT, timeout=10)
        c.request("POST", url, body=b"{}", headers=fh)
        cache_json(c.getresponse().read())
        c.close()
    except Exception: pass
    return CACHE.get(iid)

def get_302(strm_file, ua):
    url = ""
    with open(strm_file, "r", encoding="utf-8", errors="ignore") as f:
        for line in f:
            s = line.strip()
            if s and not s.startswith("#"): url = s; break
    if not url.startswith(("http://", "https://")): return None
    u = urllib.parse.urlsplit(url)
    host = u.hostname or ""
    if host.startswith(("127.", "192.168.", "10.", "172.")) or host == "localhost":
        port = u.port or (443 if u.scheme == "https" else 80)
        tp = urllib.parse.quote((u.path or "/") + (("?" + u.query) if u.query else ""), safe="/:?=&%+-_.~!$'()*,;@")
        for m, extra in (("HEAD", {}), ("GET", {"Range": "bytes=0-0"})):
            c = http.client.HTTPConnection("127.0.0.1", port, timeout=15)
            try:
                c.request(m, tp, headers={"User-Agent": ua or "Mozilla/5.0", **extra})
                r = c.getresponse()
                loc = r.getheader("Location")
                if r.status in (301, 302, 303, 307, 308) and loc: return loc
            finally: c.close()
        return None
    return url

class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    def log_message(self, *a): pass
    def go(self):
        u = urllib.parse.urlsplit(self.path)
        m = STREAM_RE.match(u.path)
        if m and self.command in ("GET", "HEAD"):
            iid = m.group(1)
            raw = get_path(iid, u.query, self.headers)
            lf = find_strm(raw)
            pass
            if lf:
                try:
                    cdn = get_302(lf, self.headers.get("User-Agent"))
                    if cdn:
                        pass
                        self.send_response(302)
                        self.send_header("Location", cdn)
                        self.send_header("Content-Length", "0")
                        self.send_header("Connection", "close")
                        self.end_headers()
                        return
                except Exception as e:
                    pass
        ln = int(self.headers.get("Content-Length", "0") or "0")
        body = self.rfile.read(ln) if ln > 0 else None
        fh = {k: v for k, v in self.headers.items() if k.lower() not in HOP}
        fh["Host"] = f"{UP_HOST}:{UP_PORT}"
        c = http.client.HTTPConnection(UP_HOST, UP_PORT, timeout=60)
        try:
            c.request(self.command, self.path, body=body, headers=fh)
            r = c.getresponse()
            ct = r.getheader("Content-Type", "")
            if "application/json" in ct.lower() or r.getheader("Content-Length") is None:
                d = r.read()
                if "application/json" in ct.lower(): cache_json(d)
                self.send_response(r.status, r.reason)
                for k, v in r.getheaders():
                    if k.lower() not in HOP and k.lower() != "content-length": self.send_header(k, v)
                self.send_header("Content-Length", str(len(d)))
                self.send_header("Connection", "close")
                self.end_headers()
                if self.command != "HEAD": self.wfile.write(d)
            else:
                self.send_response(r.status, r.reason)
                for k, v in r.getheaders():
                    if k.lower() not in HOP: self.send_header(k, v)
                self.send_header("Connection", "close")
                self.end_headers()
                if self.command != "HEAD":
                    while True:
                        ck = r.read(65536)
                        if not ck: break
                        self.wfile.write(ck)
        except BrokenPipeError: pass
        finally: c.close()
    do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = do_OPTIONS = go

class S(socketserver.ThreadingMixIn, http.server.HTTPServer):
    address_family, daemon_threads, allow_reuse_address = socket.AF_INET6, True, True
    def server_bind(self):
        self.socket.setsockopt(socket.IPPROTO_IPV6, socket.IPV6_V6ONLY, 0)
        super().server_bind()

if __name__ == "__main__":
    S(("::", LISTEN_PORT), H).serve_forever()
