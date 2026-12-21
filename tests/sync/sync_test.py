#!/usr/bin/env python3
"""Two-device sync regression test for the webapps.

A fake GitHub Gist API (with GitHub's caching headers: ETag + `Cache-Control: max-age=60`) and the app
pages run on a local server; two headless Chrome profiles play two devices of one user and the script
drives both through the same story: create the gist, join, edit on one device and read on the other,
reload, push over a stale read, hide the page, delete, rate limit, newer app version in the cloud.

  py tests/sync/sync_test.py                  # all apps, working tree
  py tests/sync/sync_test.py workout tea      # some apps
  py tests/sync/sync_test.py --rev HEAD~3     # the same checks on an older commit (control run)
  py tests/sync/sync_test.py -j 1 -v          # one app at a time, with progress

Only the standard library. Fake tokens and data only; Chrome runs with its own throw-away profiles under
C:\\Temp\\claude-test-profile\\sync-tests and every request outside 127.0.0.1 is blocked.
See README.md next to this file.
"""
import argparse, hashlib, http.server, json, os, re, secrets, shutil, subprocess, sys, threading, time
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlparse, parse_qs

REPO = os.path.abspath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
CHROME = os.environ.get('CHROME', r'C:\Program Files\Google\Chrome\Application\chrome.exe')
PROFILE_ROOT = os.environ.get('SYNC_TEST_PROFILES', r'C:\Temp\claude-test-profile\sync-tests')
PASSPHRASE = 'violet tractor maple lantern quiet'   # dip-app test passphrase (fake data only)
STALE_READ_MS = 2000      # PUSH_PULL_MAX_AGE in the test copies — a read older than this counts as stale

# Per app: folder, localStorage prefix, a JS expression for a valid library entry (%ID% / %NAME%),
# whether it has the shared general notes, whether the gist content is encrypted (dip-app).
APPS = {
    'workout':  dict(dir='workout-app', prefix='workout-',
                     mk="{ id: %ID%, name: %NAME%, data: JSON.parse(JSON.stringify(tplFromWk())), mt: Date.now() }",
                     general=True),
    'tea':      dict(dir='tea-app', prefix='cajovy-',
                     mk="{ id: %ID%, name: %NAME%, data: entryData(), logs: [], mt: Date.now() }",
                     general=True),
    'vision':   dict(dir='vision-app', prefix='vision-',
                     mk="{ id: %ID%, name: %NAME%, mt: Date.now(), data: JSON.parse(JSON.stringify(getSessionData())) }",
                     general=True,
                     texthist='vision'),   # text editor + ⏱ history of a block + 🗑 deleted items
    'todo':     dict(dir='todo-app', prefix='todo-app-',
                     mk="{ id: %ID%, name: %NAME%, type: 'day', data: (d => (d.items = stripDone(d.items), d))(getSessionData()), mt: Date.now() }",
                     itemhist=True),   # ⏱ item history (reads gist revisions) + 🗑 deleted items
    'dip':      dict(dir='dip-app', prefix='dip-app-',
                     mk="normSolution({ id: %ID%, name: %NAME%, desc: '', note: '', vars: [defaultVariant()], mt: Date.now() })",
                     encrypted=True),
    'template': dict(dir='_template', prefix='APP_NAME-',
                     mk="{ id: %ID%, name: %NAME%, data: {}, mt: Date.now() }",
                     texthist='template'),   # text editor + ⏱ history of a library item + 🗑 deleted items
}

# ── injected into the test copies ─────────────────────────────────────────────────────────────────
SEED = """<script>/* sync-test seed: first load of this profile only */(function () {
  var S = %s, N = %s;
  try { if (localStorage.getItem('__seed') !== N) { for (var k in S) localStorage.setItem(k, S[k]); localStorage.setItem('__seed', N); } } catch (e) {}
  window.__errs = [];
  addEventListener('error', function (e) { __errs.push(String(e.message || e)); });
  addEventListener('unhandledrejection', function (e) { __errs.push('rejection: ' + String((e.reason && e.reason.message) || e.reason)); });
})();</script>"""

HOOK = """<script>
/* sync-test hook (before the sync script): no modal dialogs, gist requests counted, helpers for the driver */
window.__log = [];
window.customAlert = function (m) { __log.push('alert: ' + m); return Promise.resolve(); };
window.customConfirm = function (m) { __log.push('confirm: ' + m); return Promise.resolve(true); };
window.showStatusMsg = function (m) { __log.push('status: ' + m); };
window.__inflight = 0;
(function () {
  const of = window.fetch;
  window.fetch = function (u) {
    const p = of.apply(this, arguments);
    if (String((u && u.url) || u).indexOf('/gists') >= 0) { __inflight++; p.then(() => { __inflight--; }, () => { __inflight--; }); }
    return p;
  };
})();
window.__sleep = ms => new Promise(r => setTimeout(r, ms));
window.__busy = () => { const s = (window.__t && window.__t.st()) || {}; return !!(__inflight || s.pushing || s.pulling || s.timer); };
window.__waitIdle = async max => {   // idle = no gist request, push, pull or pending push for 5 samples in a row
  const t0 = Date.now(); let k = 0;
  while (Date.now() - t0 < (max || 20000)) { k = __busy() ? 0 : k + 1; if (k >= 5) return true; await __sleep(150); }
  return false;
};
window.__focus = () => { window.dispatchEvent(new Event('focus')); };
window.__visibility = hidden => {
  if (hidden) {
    Object.defineProperty(document, 'visibilityState', { configurable: true, get: () => 'hidden' });
    Object.defineProperty(document, 'hidden', { configurable: true, get: () => true });
  } else { delete document.visibilityState; delete document.hidden; }
  document.dispatchEvent(new Event('visibilitychange'));
};
</script>
"""

PROBE = """  window.__t = {   // sync-test probe: the sync script's private state
    st: () => {
      const g = f => { try { return f(); } catch (e) { return null; } };
      return { pushing: g(() => pushing), pulling: g(() => pulling), timer: g(() => !!pushTimer),
               schemaAhead: g(() => cloudSchemaAhead), deferred: g(() => pushDeferred),
               cooldown: g(() => Math.max(0, pushCooldownUntil - Date.now())) };
    }
  };
"""

DRIVER = """<script>
(function () {   // sync-test driver: runs the harness's commands in the page, posts the results back
  const dev = new URLSearchParams(location.search).get('dev');
  if (!dev) return;
  const q = 'dev=' + encodeURIComponent(dev);
  const wait = ms => new Promise(r => setTimeout(r, ms));
  (async () => {
    let load = 0;
    for (;;) { try { const r = await fetch('/__hello?' + q, { method: 'POST', cache: 'no-store' }); load = (await r.json()).load; break; } catch (e) { await wait(300); } }
    for (;;) {
      let cmd = null;
      try { const r = await fetch('/__cmd?' + q + '&load=' + load, { cache: 'no-store' }); cmd = await r.json(); }
      catch (e) { await wait(300); continue; }
      if (!cmd || !cmd.id) continue;
      let out;
      try { const v = await (0, eval)('(async () => {\\n' + cmd.js + '\\n})()'); out = { id: cmd.id, ok: true, val: v === undefined ? null : v }; }
      catch (e) { out = { id: cmd.id, ok: false, err: String((e && e.stack) || e) }; }
      let body;
      try { body = JSON.stringify(out); } catch (e) { body = JSON.stringify({ id: cmd.id, ok: false, err: 'result is not serialisable' }); }
      try { await fetch('/__res?' + q, { method: 'POST', body, cache: 'no-store' }); } catch (e) {}
    }
  })();
})();
</script>
"""


class BuildError(Exception):
    pass


def build_page(html):
    """Test copy of an app: fake API, short intervals, the hook, the probe and the driver."""
    h = html.replace('\r\n', '\n')
    h, n = re.subn(r"(GIST_API\s*=\s*)'https://api\.github\.com/gists'", r"\1location.origin + '/gists'", h)
    if n != 1:
        raise BuildError('GIST_API = ... not found exactly once (%d)' % n)
    h = re.sub(r'(PULL_MIN_INTERVAL\s*=\s*)\d+', r'\g<1>0', h)                 # pulls on every trigger
    h = re.sub(r'(PUSH_PULL_MAX_AGE\s*=\s*)\d+', r'\g<1>%d' % STALE_READ_MS, h)  # a read goes stale in 2 s
    i = h.find('\n  window.openGistHistory')
    if i < 0:
        i = h.find('\n  window.checkCloudOnStartup')
    if i < 0:
        raise BuildError('no anchor for the probe (window.openGistHistory / window.checkCloudOnStartup)')
    h = h[:i + 1] + PROBE + h[i + 1:]
    g = re.search(r'GIST_API\s*=', h).start()
    s = h.rfind('<script', 0, g)
    if s < 0:
        raise BuildError('the sync <script> was not found')
    h = h[:s] + HOOK + h[s:]
    b = h.rfind('</body>')
    if b < 0:
        raise BuildError('</body> not found')
    return h[:b] + DRIVER + h[b:]


def js_str(v):
    return json.dumps(v).replace('</', '<\\/')


# ── fake GitHub + command hub ─────────────────────────────────────────────────────────────────────
class Hub:
    def __init__(self):
        self.cv = threading.Condition()
        self.gists = {}       # id → {'files': {name: content}, 'history': [...]}
        self.log = []         # gist API requests: {'t', 'dev', 'm', 'gid', 'st'}
        self.rules = []       # injected failures: {'dev', 'm', 'status', 'left', 'headers'}
        self.pages = {}       # device → {'html', 'seed', 'nonce'}
        self.loads = {}       # device → page loads so far
        self.queue = {}       # device → pending commands
        self.results = {}     # command id → result
        self.next_id = 0

    # gist state
    def mark(self):
        with self.cv:
            return len(self.log)

    def entries(self, dev, methods, since=0, kind=None):
        if isinstance(methods, str):
            methods = (methods,)
        with self.cv:
            return [e for e in self.log[since:] if e['dev'] == dev and e['m'] in methods and (kind is None or e.get('k') == kind)]

    def count(self, dev, methods, since=0, kind=None):
        return len(self.entries(dev, methods, since, kind))

    def record(self, gid):
        with self.cv:
            g = self.gists.get(gid)
            content = next(iter(g['files'].values()), None) if g else None
        try:
            return json.loads(content) if content else None
        except ValueError:
            return None

    def edit_record(self, gid, fn):
        with self.cv:
            g = self.gists[gid]
            name = next(iter(g['files']))
            rec = json.loads(g['files'][name])
            fn(rec)
            g['files'][name] = json.dumps(rec)
            self._version(g)

    def _version(self, g):
        """A new revision of the gist as it stands now. GitHub embeds only the newest ones in the gist itself;
        the whole list is at /gists/{id}/commits and each revision's content at /gists/{id}/{version}."""
        v = {'version': secrets.token_hex(20), 'committed_at': time.strftime('%Y-%m-%dT%H:%M:%SZ', time.gmtime()),
             'change_status': {}, 'user': {'login': 'test'}}
        g.setdefault('commits', []).insert(0, v)
        g.setdefault('revs', {})[v['version']] = dict(g['files'])
        g['history'].insert(0, v)
        del g['history'][30:]

    def add_rule(self, dev, m, status, left, headers=None):
        with self.cv:
            self.rules.append({'dev': dev, 'm': m, 'status': status, 'left': left, 'headers': headers or {}})

    def clear_rules(self, dev):
        with self.cv:
            self.rules = [r for r in self.rules if r['dev'] != dev]

    # commands for the pages
    def cmd(self, dev, js, timeout=40):
        with self.cv:
            self.next_id += 1
            cid = self.next_id
            self.queue.setdefault(dev, []).append({'id': cid, 'js': js})
            self.cv.notify_all()
            end = time.time() + timeout
            while cid not in self.results:
                left = end - time.time()
                if left <= 0:
                    raise TimeoutError('%s did not answer within %d s: %s' % (dev, timeout, js[:80]))
                self.cv.wait(left)
            r = self.results.pop(cid)
        if not r.get('ok'):
            raise RuntimeError('%s: %s' % (dev, (r.get('err') or '')[:400]))
        return r.get('val')

    def wait_load(self, dev, n, timeout=40):
        with self.cv:
            end = time.time() + timeout
            while self.loads.get(dev, 0) < n:
                left = end - time.time()
                if left <= 0:
                    raise TimeoutError('%s: page load %d did not come' % (dev, n))
                self.cv.wait(left)


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = 'HTTP/1.1'
    hub = None

    def log_message(self, *a):
        pass

    def send(self, code, body=b'', ctype='application/json; charset=utf-8', headers=None):
        if isinstance(body, str):
            body = body.encode('utf-8')
        self.send_response(code)
        for k, v in (headers or {}).items():
            self.send_header(k, v)
        if code == 304:
            self.end_headers()
            return
        self.send_header('Content-Type', ctype)
        self.send_header('Content-Length', str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get('Content-Length') or 0)
        return self.rfile.read(n) if n else b''

    def do_GET(self):
        self.route('GET')

    def do_POST(self):
        self.route('POST')

    def do_PATCH(self):
        self.route('PATCH')

    def route(self, m):
        u = urlparse(self.path)
        qs = {k: v[0] for k, v in parse_qs(u.query).items()}
        if u.path == '/gists' or u.path.startswith('/gists/'):
            return self.gist_api(m, u.path)
        hub = self.hub
        if u.path == '/__hello':
            with hub.cv:
                dev = qs.get('dev', '')
                hub.loads[dev] = hub.loads.get(dev, 0) + 1
                n = hub.loads[dev]
                hub.cv.notify_all()
            return self.send(200, json.dumps({'load': n}))
        if u.path == '/__cmd':
            dev, load = qs.get('dev', ''), int(qs.get('load') or 0)
            cmd = None
            with hub.cv:
                end = time.time() + 20
                while hub.loads.get(dev) == load:   # a page that was reloaded meanwhile gets nothing
                    q = hub.queue.get(dev)
                    if q:
                        cmd = q.pop(0)
                        break
                    left = end - time.time()
                    if left <= 0:
                        break
                    hub.cv.wait(left)
            return self.send(200, json.dumps(cmd or {}))
        if u.path == '/__res':
            r = json.loads(self.body() or b'{}')
            with hub.cv:
                hub.results[r.get('id')] = r
                hub.cv.notify_all()
            return self.send(200, '{}')
        if m != 'GET':
            return self.send(405, '{}')
        dev = qs.get('dev')
        if dev and dev in hub.pages and u.path.endswith('/index.html'):
            p = hub.pages[dev]
            seed = SEED % (js_str(p['seed']), js_str(p['nonce']))
            html = p['html'].replace('<head>', '<head>\n' + seed, 1)
            return self.send(200, html, 'text/html; charset=utf-8', {'Cache-Control': 'no-store'})
        return self.static(u.path)

    def static(self, path):
        rel = os.path.normpath(path.lstrip('/'))
        full = os.path.join(REPO, rel)
        if rel.startswith('..') or rel.split(os.sep)[0] == '.git' or not os.path.isfile(full):
            return self.send(404, '{}')
        ext = os.path.splitext(full)[1].lower()
        ctype = {'.html': 'text/html; charset=utf-8', '.js': 'text/javascript', '.css': 'text/css', '.json': 'application/json',
                 '.webmanifest': 'application/manifest+json', '.png': 'image/png', '.svg': 'image/svg+xml', '.ico': 'image/x-icon'}.get(ext, 'application/octet-stream')
        with open(full, 'rb') as f:
            return self.send(200, f.read(), ctype)

    def gist_json(self, gid, g):
        files = {n: {'filename': n, 'type': 'application/json', 'truncated': False, 'size': len(c), 'content': c} for n, c in g['files'].items()}
        return json.dumps({'id': gid, 'public': False, 'files': files, 'history': g['history'], 'updated_at': g['history'][0]['committed_at'] if g['history'] else ''})

    def gist_api(self, m, path):
        hub = self.hub
        tok = (self.headers.get('Authorization') or '').replace('Bearer ', '').strip()
        dev = tok[4:] if tok.startswith('tok-') else '?'
        parts = path.strip('/').split('/')
        gid = parts[1] if len(parts) > 1 else ''
        body = self.body()
        # what a GET reads: the gist ('') / its revision list ('commits') / one old revision ('rev')
        kind = ('commits' if parts[2] == 'commits' else 'rev') if len(parts) == 3 else ''

        def done(code, out=b'', headers=None):
            with hub.cv:
                hub.log.append({'t': time.time(), 'dev': dev, 'm': m, 'gid': gid, 'st': code, 'k': kind})
                hub.cv.notify_all()
            self.send(code, out, headers=headers)

        with hub.cv:
            rule = next((r for r in hub.rules if r['dev'] == dev and r['m'] == m and r['left'] > 0), None)
            if rule:
                rule['left'] -= 1
        if rule:
            return done(rule['status'], json.dumps({'message': 'API rate limit exceeded (sync test)'}), rule['headers'])
        if m == 'POST' and len(parts) == 1:
            try:
                files = json.loads(body).get('files') or {}
            except ValueError:
                return done(422, '{"message":"bad json"}')
            gid = secrets.token_hex(16)
            g = {'files': {n: (f or {}).get('content', '') for n, f in files.items()}, 'history': []}
            with hub.cv:
                hub._version(g)
                hub.gists[gid] = g
                out = self.gist_json(gid, g)
            return done(201, out)
        with hub.cv:
            g = hub.gists.get(gid)
        if not g:
            return done(404, '{"message":"Not Found"}')
        if m == 'GET' and kind == 'commits':
            qs = {k: v[0] for k, v in parse_qs(urlparse(self.path).query).items()}
            per, page = max(1, min(100, int(qs.get('per_page') or 30))), max(1, int(qs.get('page') or 1))
            with hub.cv:
                out = json.dumps(g['commits'][(page - 1) * per:page * per])
            return done(200, out)
        if m == 'GET' and kind == 'rev':
            with hub.cv:
                files = g['revs'].get(parts[2])
                out = self.gist_json(gid, dict(g, files=files)) if files is not None else None
            return done(200, out) if out else done(404, '{"message":"Not Found"}')
        if m == 'GET' and len(parts) <= 3:
            with hub.cv:
                out = self.gist_json(gid, g)
            etag = 'W/"%s"' % hashlib.sha1(out.encode('utf-8')).hexdigest()
            headers = {'ETag': etag, 'Cache-Control': 'private, max-age=60, s-maxage=60',   # what GitHub sends
                       'Vary': 'Accept, Authorization, Cookie, X-GitHub-OTP'}
            if (self.headers.get('If-None-Match') or '').strip() == etag:
                return done(304, headers=headers)
            return done(200, out, headers)
        if m == 'PATCH' and len(parts) == 2:
            try:
                files = json.loads(body).get('files') or {}
            except ValueError:
                return done(422, '{"message":"bad json"}')
            with hub.cv:
                for n, f in files.items():
                    if f is None:
                        g['files'].pop(n, None)
                    else:
                        g['files'][n] = f.get('content', g['files'].get(n, ''))
                hub._version(g)
                out = self.gist_json(gid, g)
            return done(200, out)
        return done(404, '{"message":"Not Found"}')


# ── devices (one headless Chrome profile each) ────────────────────────────────────────────────────
class Device:
    def __init__(self, hub, port, name, app_dir, html, profile_dir):
        self.hub, self.port, self.name, self.app_dir, self.html = hub, port, name, app_dir, html
        self.profile = profile_dir
        self.proc = None

    @property
    def token(self):
        return 'tok-' + self.name

    def launch(self, seed, headed=False):
        self.hub.pages[self.name] = {'html': self.html, 'seed': seed, 'nonce': secrets.token_hex(8)}
        os.makedirs(self.profile, exist_ok=True)
        url = 'http://127.0.0.1:%d/%s/index.html?dev=%s' % (self.port, self.app_dir, self.name)
        args = [CHROME, '--user-data-dir=' + self.profile, '--remote-debugging-port=0', '--no-first-run',
                '--no-default-browser-check', '--disable-background-timer-throttling', '--disable-renderer-backgrounding',
                '--disable-backgrounding-occluded-windows', '--disable-extensions', '--window-size=1280,900',
                '--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1', url]
        if not headed:
            args[1:1] = ['--headless=new', '--disable-gpu']
        self.proc = subprocess.Popen(args, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    def js(self, code, timeout=40):
        return self.hub.cmd(self.name, code, timeout)

    def wait_load(self, n):
        self.hub.wait_load(self.name, n)

    def idle(self, max_ms=20000):
        return self.js('return await __waitIdle(%d);' % max_ms, timeout=max_ms / 1000 + 10)

    def settle(self):
        time.sleep(1.0)
        self.idle()

    def close(self):
        if self.proc and self.proc.poll() is None:
            subprocess.run(['taskkill', '/PID', str(self.proc.pid), '/T', '/F'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(5):
            shutil.rmtree(self.profile, ignore_errors=True)
            if not os.path.exists(self.profile):
                break
            time.sleep(1)


# ── the scenario ──────────────────────────────────────────────────────────────────────────────────
class Abort(Exception):
    pass


class AppRun:
    def __init__(self, key, label, html, hub, port, verbose, headed):
        self.key, self.app, self.label, self.hub, self.port = key, APPS[key], label, hub, port
        self.html, self.verbose, self.headed = html, verbose, headed
        self.results = []     # (ok, name, detail)
        self.notes = []
        self.tag = '%s-%s-%s' % (key, re.sub(r'[^a-z0-9]', '', label.lower())[:10] or 'x', secrets.token_hex(2))
        root = os.path.join(PROFILE_ROOT, self.tag)
        self.A = Device(hub, port, self.tag + '-a', self.app['dir'], html, os.path.join(root, 'a'))
        self.B = Device(hub, port, self.tag + '-b', self.app['dir'], html, os.path.join(root, 'b'))
        self.root = root

    def say(self, msg):
        if self.verbose:
            print('  [%s] %s' % (self.key, msg), flush=True)

    def check(self, name, ok, detail=''):
        self.results.append((bool(ok), name, '' if ok else detail))
        self.say(('ok   ' if ok else 'FAIL ') + name + ('' if ok or not detail else ' — ' + detail))

    def wait(self, pred, timeout, what):
        end = time.time() + timeout
        while time.time() < end:
            if pred():
                return
            time.sleep(0.15)
        raise Abort('timed out: ' + what)

    def poll(self, pred, timeout):
        end = time.time() + timeout
        while time.time() < end:
            if pred():
                return True
            time.sleep(0.3)
        return False

    def seed(self, dev, gid=''):
        p = self.app['prefix']
        s = {p + 'gist-token': dev.token, p + 'autosync': '1', p + 'device': 'test ' + dev.name[-1]}
        if gid and not self.app.get('encrypted'):
            s[p + 'gist-id'] = gid
        return s

    # page snippets
    def add(self, iid, name):
        mk = self.app['mk'].replace('%ID%', str(iid)).replace('%NAME%', js_str(name))
        return 'library.push(%s); saveLibrary(); try { renderLibrary(); } catch (e) {} return %d;' % (mk, iid)

    @staticmethod
    def rename(iid, name):
        return ('const e = library.find(x => x.id === %d); if (!e) throw new Error("no item %d");'
                ' e.name = %s; e.mt = Date.now(); saveLibrary(); return true;') % (iid, iid, js_str(name))

    @staticmethod
    def name_of(iid):
        return 'const e = library.find(x => x.id === %d); return e ? e.name : null;' % iid

    @staticmethod
    def remove(iid):
        return 'library = library.filter(x => x.id !== %d); saveLibrary(); try { renderLibrary(); } catch (e) {} return true;' % iid

    def dip_setup(self, dev, gid):
        return ('openJsonBinSettings(); el("jbKeyInput").value = %s; el("jbIdInput").value = %s;'
                ' el("jbPassInput").value = %s; el("jbPass2Input").value = %s; await saveJsonBinSettings(); return true;'
                ) % (js_str(dev.token), js_str(gid), js_str(PASSPHRASE), js_str(PASSPHRASE))

    @staticmethod
    def cloud_name(rec, iid):
        for x in (rec or {}).get('items') or (rec or {}).get('teas') or []:
            if isinstance(x, dict) and x.get('id') == iid:
                return x.get('name')
        return None

    def wait_write(self, dev, since, n=1, timeout=20, what='upload'):
        self.wait(lambda: self.hub.count(dev.name, ('PATCH', 'POST'), since) >= n, timeout, '%s from %s' % (what, dev.name[-1].upper()))

    def pull(self, dev):
        dev.js('__focus(); return 1;')
        time.sleep(0.3)
        dev.idle()

    def run(self):
        try:
            self.story()
        except Abort as e:
            self.results.append((False, 'harness', str(e)))
        except Exception as e:  # noqa: BLE001 — anything else is a harness failure worth seeing
            self.results.append((False, 'harness', '%s: %s' % (type(e).__name__, e)))
        finally:
            for d in (self.A, self.B):
                if d.proc and d.proc.poll() is None:
                    try:
                        errs = d.js('return window.__errs || [];', timeout=5)
                        if errs:
                            self.notes.append('page errors on %s: %s' % (d.name[-1].upper(), ' | '.join(e[:160] for e in errs[:3])))
                    except Exception:  # noqa: BLE001
                        pass
                d.close()
            shutil.rmtree(self.root, ignore_errors=True)
        return self

    def story(self):
        A, B, hub, enc = self.A, self.B, self.hub, self.app.get('encrypted')
        base = int(time.time() * 1000)
        I1, I2 = base + 1, base + 2

        # 1 · device A switches sync on and creates the gist
        self.say('A starts')
        A.launch(self.seed(A), self.headed)
        A.wait_load(1)
        A.settle()
        if enc:
            A.js(self.dip_setup(A, ''))
            A.settle()
        m = hub.mark()
        A.js(self.add(I1, 'one'))
        self.wait_write(A, m, what='first upload')
        A.idle()
        gid = A.js('return localStorage.getItem(%s);' % js_str(self.app['prefix'] + 'gist-id'))
        if not gid or gid not in hub.gists:
            raise Abort('device A has no gist id after its first upload (%r)' % gid)
        self.check('bootstrap: A creates the gist with its item', enc or self.cloud_name(hub.record(gid), I1) == 'one',
                   'cloud item: %r' % self.cloud_name(hub.record(gid), I1))

        # 2 · device B joins with the same gist
        self.say('B joins')
        B.launch(self.seed(B, gid), self.headed)
        B.wait_load(1)
        if enc:
            B.settle()
            B.js(self.dip_setup(B, gid))
        got = self.poll(lambda: B.js(self.name_of(I1)) == 'one', 20)
        self.check('join: B downloads the data on startup', got, 'B has %r' % B.js(self.name_of(I1)))
        B.idle()
        A.idle()

        # 3 · edit on A → B's next pull sees it (GitHub's 60 s cache must not serve an old copy)
        self.say('fresh read')
        m = hub.mark()
        A.js(self.rename(I1, 'two'))
        self.wait_write(A, m)
        A.idle()
        m2 = hub.mark()
        self.pull(B)
        self.check('fresh read: B\'s pull reaches GitHub (no copy from the browser cache)', hub.count(B.name, 'GET', m2) >= 1,
                   'no request reached the server')
        self.check('fresh read: B sees A\'s edit right away', B.js(self.name_of(I1)) == 'two', 'B has %r' % B.js(self.name_of(I1)))
        n = hub.count(B.name, ('PATCH', 'POST'), m2)
        self.check('no echo: a pull that brings only cloud data uploads nothing', n == 0, '%d upload(s) after the pull' % n)

        # 3b · the shared general notes (the case that was reported)
        if self.app.get('general') and B.js('return typeof setGeneralText === "function";'):
            self.say('general notes')
            m = hub.mark()
            A.js('setGeneralText("general note from A"); return 1;')
            self.wait_write(A, m)
            A.idle()
            self.pull(B)
            g = B.js('return general.text;')
            self.check('general notes: B sees the text written on A', g == 'general note from A', 'B has %r' % g)

        # 4 · reload (F5 keeps sessionStorage) still pulls
        self.say('reload')
        m = hub.mark()
        A.js(self.rename(I1, 'three'))
        self.wait_write(A, m)
        A.idle()
        B.js('setTimeout(() => location.reload(), 50); return 1;')
        B.wait_load(2)
        B.settle()
        v = B.js(self.name_of(I1))
        self.check('reload: B pulls on every page load', v == 'three', 'B has %r' % v)

        # 5 · B uploads after its read went stale → it must read (and merge) first
        self.say('stale read')
        time.sleep(STALE_READ_MS / 1000 + 0.4)
        m = hub.mark()
        A.js(self.rename(I1, 'four'))
        self.wait_write(A, m)
        A.idle()
        m2 = hub.mark()
        B.js(self.add(I2, 'from B'))
        self.wait_write(B, m2)
        B.idle()
        if not enc:
            rec = hub.record(gid)
            c1, c2 = self.cloud_name(rec, I1), self.cloud_name(rec, I2)
            self.check('read before push: B\'s upload keeps A\'s newer edit', c1 == 'four' and c2 == 'from B',
                       'cloud: item 1 %r, item 2 %r' % (c1, c2))
        v = B.js(self.name_of(I1))
        self.check('read before push: B merged A\'s edit before uploading', v == 'four', 'B has %r' % v)

        # 6 · page hidden with an upload pending → it leaves at once (a phone may freeze the tab)
        self.say('hide')
        m = hub.mark()
        B.js(self.rename(I2, 'hide 1'))
        self.wait_write(B, m)
        B.idle()
        st = B.js(self.rename(I2, 'hide 2').replace('return true;', 'return __t.st();'))
        t0 = time.time()
        B.js('__visibility(true); return 1;')
        self.poll(lambda: hub.count(B.name, 'PATCH', m) >= 2, 8)
        w = hub.entries(B.name, 'PATCH', m)
        dt = (w[1]['t'] - t0) if len(w) >= 2 else None
        self.check('hidden page: a pending upload leaves at once', st.get('timer') and dt is not None and dt < 1.5,
                   'push timer pending: %s, upload %s' % (st.get('timer'), 'never' if dt is None else '%.1f s after hiding' % dt))
        B.js('__visibility(false); return 1;')
        B.idle()

        # 7 · delete on A → gone on B
        self.say('delete')
        m = hub.mark()
        A.js(self.remove(I1))
        self.wait_write(A, m)
        A.idle()
        self.pull(B)
        v = B.js(self.name_of(I1))
        self.check('delete: the item deleted on A disappears on B', v is None, 'B still has %r' % v)

        # 8 · GitHub rate-limits B's reads → no blind upload, no hammering, the upload goes out later
        self.say('rate limit')
        time.sleep(STALE_READ_MS / 1000 + 0.4)
        hub.add_rule(B.name, 'GET', 403, 1000, {'Retry-After': '1'})
        m = hub.mark()
        B.js(self.rename(I2, 'after 403'))
        time.sleep(5)
        nw, nr = hub.count(B.name, ('PATCH', 'POST'), m), hub.count(B.name, 'GET', m)
        self.check('rate limit: no upload while the cloud cannot be read', nw == 0, '%d upload(s)' % nw)
        self.check('rate limit: B backs off instead of retrying', nr <= 2, '%d reads in 5 s' % nr)
        hub.clear_rules(B.name)
        first = hub.entries(B.name, 'GET', m)
        if first:
            time.sleep(max(0.0, first[0]['t'] + 10.5 - time.time()))   # the apps back off for at least 10 s
        B.js('__focus(); return 1;')
        sent = self.poll(lambda: hub.count(B.name, ('PATCH', 'POST'), m) >= 1, 12)
        B.idle()
        c2 = self.cloud_name(hub.record(gid), I2)
        self.check('rate limit: the held-back upload goes out after the limit clears', sent and (enc or c2 == 'after 403'),
                   'uploaded: %s, cloud item 2 %r' % (sent, c2))

        # 8b · ⏱ item history (from the gist's revisions) and 🗑 deleted items
        if self.app.get('itemhist'):
            self.item_history(gid, base)
        elif self.app.get('texthist'):
            self.text_history(gid, base, I1)
            if self.app['texthist'] == 'vision':
                self.vision_edits(gid, base, self.vision_cats(gid, base))

        # 9 · the cloud was written by a newer app version → this (older) build must not upload
        if not enc:
            self.say('newer schema')
            hub.edit_record(gid, lambda r: r.__setitem__('schema', 999))
            self.pull(B)
            m = hub.mark()
            B.js(self.rename(I2, 'older build'))
            time.sleep(5.5)
            n = hub.count(B.name, ('PATCH', 'POST'), m)
            self.check('newer app version in the cloud: no upload from the older build', n == 0, '%d upload(s)' % n)

    def item_history(self, gid, base):
        """todo-app: the versions of an Inbox item are found in the gist's revisions (stretches where it did not
        change are skipped unread, a second look comes from the local cache), one is put back and syncs; a
        deleted item is kept on the device that deleted it and on the one the deletion reached by sync, and
        put back from there (past the tombstone); a block goes into the trash with its tasks and comes back so."""
        A, B, hub = self.A, self.B, self.hub
        X, H = base + 50, base + 60
        inb = 'const x = inbox.find(x => x.id === %d); return x ? x.text + "|" + x.note : null;' % X

        self.say('item history')
        for i, (text, note) in enumerate((('h1', 'v1'), ('h1', 'v2'), ('h1b', 'v2'))):   # three versions, each uploaded
            m = hub.mark()
            if i == 0:
                A.js('inbox.push(normItem({ id: %d, text: %s, note: %s })); INBOXCTX.save(); renderInbox(); return 1;'
                     % (X, js_str(text), js_str(note)))
            else:
                A.js('const x = inbox.find(x => x.id === %d); x.text = %s; x.note = %s; INBOXCTX.save(); renderInbox(); return 1;'
                     % (X, js_str(text), js_str(note)))
            self.wait_write(A, m)
            A.idle()
        for k in range(60):                     # then 60 revisions in which the item does not change
            hub.edit_record(gid, lambda r, k=k: r.__setitem__('filler', k))
        self.pull(B)
        total = len(hub.gists[gid]['commits'])
        hist = ('const i = inbox.findIndex(x => x.id === %d); if (i < 0) throw new Error("no item on this device");'
                ' openItemEdit(INBOXCTX, i); await openItemHistory(); return 1;') % X
        done = 'return !!_ih && !_ih.running && (!_ih.stack.length || _ih.paused || !!_ih.err);'
        state = ('return { err: _ih.err, paused: _ih.paused,'
                 ' vers: ihRuns(_ih).filter(r => r.k.ok && r.k.present).map(r => r.k.item.text + "|" + r.k.item.note) };')
        m = hub.mark()
        B.js(hist)
        self.wait(lambda: B.js(done), 60, 'the item history on B')
        st = B.js(state)
        nread = hub.count(B.name, 'GET', m, kind='rev')
        self.check('item history: the three versions, newest first', st['vers'] == ['h1b|v2', 'h1|v2', 'h1|v1'] and not st['err'],
                   'B lists %r (error %r, paused %r)' % (st['vers'], st['err'], st['paused']))
        self.check('item history: revisions where the item did not change are skipped unread', 0 < nread <= total // 3,
                   '%d of %d revisions read' % (nread, total))
        time.sleep(1)                           # the cache writes are not awaited
        B.js('closeModal("itemHistModal"); closeModal("itemEditModal"); return 1;')
        m = hub.mark()
        B.js(hist)
        self.wait(lambda: B.js(done), 60, 'the item history on B, second look')
        n2, st2 = hub.count(B.name, 'GET', m, kind='rev'), B.js(state)
        self.check('item history: a second look reads no revision from GitHub (local cache)', n2 == 0 and st2['vers'] == st['vers'],
                   '%d revision(s) read, lists %r' % (n2, st2['vers']))
        m = hub.mark()
        B.js('const i = ihRuns(_ih).findIndex(r => r.k.ok && r.k.present && r.k.item.note === "v1"); await ihRestore(i); return 1;')
        v = B.js(inb)
        back = B.js('return el("itemEditModal").classList.contains("open") && !el("itemHistModal").classList.contains("open");')
        self.check('item history: restore puts the old version back, the detail opens again', v == 'h1|v1' and back,
                   'B has %r, detail open again: %s' % (v, back))
        B.js('closeModal("itemEditModal"); return 1;')
        self.wait_write(B, m)
        B.idle()
        self.pull(A)
        v = A.js(inb)
        self.check('item history: the restored version reaches the other device', v == 'h1|v1', 'A has %r' % v)

        self.say('deleted items')
        trash = ('await __sleep(50); await trashFlush();'
                 ' return (await trashAll()).filter(e => e.item && e.item.id === %d).map(e => e.via + ":" + e.kind);')
        put_back = ('await openTrash(); const i = _trashList.findIndex(e => e.item.id === %d); if (i < 0) throw new Error("not in the trash");'
                    ' await restoreTrash(i); closeModal("trashModal"); return 1;')
        m = hub.mark()
        B.js('iDeleteItem(inbox.findIndex(x => x.id === %d)); return 1;' % X)
        ok = self.poll(lambda: B.js(trash % X) == [':inbox'], 6)
        self.check('deleted items: the device that deleted the item keeps it', ok, 'B has %r' % B.js(trash % X))
        self.wait_write(B, m)
        B.idle()
        self.pull(A)
        ok = self.poll(lambda: A.js(trash % X) == ['sync:inbox'], 6)
        v = A.js(inb)
        self.check('deleted items: a deletion that came by sync is kept too, marked so', ok and v is None,
                   'A has %r in the trash, %r in the Inbox' % (A.js(trash % X), v))
        m = hub.mark()
        A.js(put_back % X)
        v, left = A.js(inb), A.js(trash % X)
        self.check('deleted items: restore puts it back and takes it off the list', v == 'h1|v1' and left == [],
                   'A has %r, trash %r' % (v, left))
        self.wait_write(A, m)
        A.idle()
        self.pull(B)
        v = B.js(inb)
        self.check('deleted items: the restored item is back on the other device (past its tombstone)', v == 'h1|v1', 'B has %r' % v)
        A.js(('items.push(normItem({ id: %d, text: "Blk", blockType: "TASK" }), normItem({ id: %d, text: "s1", isSubtask: true }),'
              ' normItem({ id: %d, text: "s2", isSubtask: true })); DAYCTX.save(); renderAll(); return 1;') % (H, H + 1, H + 2))
        time.sleep(1)                           # flushed into the day (300 ms) and seen by the trash (250 ms)
        A.js('deleteItem(items.findIndex(x => x.id === %d)); return 1;' % H)
        blk = ('await trashFlush(); const e = (await trashAll()).find(e => e.item && e.item.id === %d);'
               ' return e ? e.kind + ":" + e.subs.map(s => s.text).join(",") : null;') % H
        ok = self.poll(lambda: A.js(blk) == 'day:s1,s2', 6)
        self.check('deleted items: a deleted block goes in as one entry with its tasks', ok, 'A has %r' % A.js(blk))
        A.js(put_back % H)
        order = A.js('const i = items.findIndex(x => x.id === %d); return i < 0 ? null : items.slice(i, i + 3).map(x => x.text + (x.isSubtask ? "*" : ""));' % H)
        self.check('deleted items: the block comes back with its tasks under it', order == ['Blk', 's1*', 's2*'], 'A has %r' % order)
        A.idle()
        errs = [e for d in (A, B) for e in (d.js('return window.__errs || [];') or [])]
        self.check('item history / deleted items: no page errors', not errs, ' | '.join(errs)[:300])

    def text_history(self, gid, base, I1):
        """vision-app / _template: the item deleted in step 7 is kept in 🗑 on both devices and put back from the
        one the deletion reached by sync (past the tombstone); a text written in the text editor (a vision's block /
        a library item) has its versions found in the gist's revisions — in vision-app the whole vision changes in
        the fillers too, so the stretches are skipped by equal text (sigSpan) —, one is put back from ⏱, the editor
        opens again, it syncs; deleted from the editor, it is kept in 🗑 on both devices and put back."""
        A, B, hub, vis = self.A, self.B, self.hub, self.app['texthist'] == 'vision'
        V = base + 50                       # vision-app: the vision holding the block · _template: the library item
        kind_top, kind = ('vision', 'block') if vis else ('item', 'item')
        trash = ('await __sleep(50); await trashFlush(); const ID = %s;'
                 ' return (await trashAll()).filter(e => e.item && String(e.item.id) === String(ID)).map(e => e.via + ":" + e.kind);')
        put_back = ('const ID = %s; await openTrash(); const i = _trashList.findIndex(e => String(e.item.id) === String(ID));'
                    ' if (i < 0) throw new Error("not in the trash"); await restoreTrash(i); closeModal("trashModal"); return 1;')

        # the item deleted on A in step 7
        self.say('deleted items (step 7)')
        ok = self.poll(lambda: A.js(trash % I1) == [':' + kind_top], 6)
        self.check('deleted items: the device that deleted the item keeps it', ok, 'A has %r' % A.js(trash % I1))
        ok = self.poll(lambda: B.js(trash % I1) == ['sync:' + kind_top], 6)
        self.check('deleted items: a deletion that came by sync is kept too, marked so', ok, 'B has %r' % B.js(trash % I1))
        m = hub.mark()
        B.js(put_back % I1)
        v, left = B.js(self.name_of(I1)), B.js(trash % I1)
        self.check('deleted items: restore puts it back and takes it off the list', v is not None and left == [],
                   'B has %r, trash %r' % (v, left))
        self.wait_write(B, m)
        B.idle()
        self.pull(A)
        v = A.js(self.name_of(I1))
        self.check('deleted items: the restored item is back on the other device (past its tombstone)', v is not None, 'A has %r' % v)

        # three versions of a text, each written in the text editor and uploaded
        self.say('text history')
        if vis:
            m = hub.mark()
            A.js(('library.push({ id: %d, name: "hist", mt: Date.now(), data: Object.assign(defaultVisionData(), { title: "hist", blocks: [] }) });'
                  ' saveLibrary(); selectVision(%d); return 1;') % (V, V))
            self.wait_write(A, m)
            A.idle()
            open_ed = 'selectVision(%d); openBlockEditor(%%s, null, null);' % V
            fields = ('heading', 'text')
            # the block as this device has it: the live buffer when its vision is open, else the stored vision
            read = ('const ID = %%s, d = String(activeLibId) === String(%d) ? { blocks }'
                    ' : ((library.find(x => String(x.id) === String(%d)) || {}).data || {});'
                    ' const b = (d.blocks || []).find(x => String(x.id) === String(ID)); return b ? b.heading + "|" + b.text : null;') % (V, V)
        else:
            open_ed = 'openLibItemEditor(%s, null, null);'
            fields = ('name', 'note')
            read = 'const ID = %s, e = library.find(x => String(x.id) === String(ID)); return e ? e.name + "|" + e.note : null;'
        tid = None
        for i, (a, b) in enumerate((('h1', 'v1'), ('h1', 'v2'), ('h1b', 'v2'))):
            m = hub.mark()
            if i == 0 and vis:                  # a new block is made in the editor
                tid = A.js(('openBlockEditor(null, null, null); mdEdSet("heading", %s); mdEdSet("text", %s); mdEdSave();'
                            ' return blocks[blocks.length - 1].id;') % (js_str(a), js_str(b)))
            elif i == 0:                        # _template: the item exists first, its texts are edited
                tid = V
                A.js('library.push({ id: %d, name: %s, note: %s, data: {}, mt: Date.now() }); saveLibrary(); renderLibrary(); return 1;'
                     % (V, js_str(a), js_str(b)))
            else:
                A.js((open_ed % js_str(tid)) + ' mdEdSet(%s, %s); mdEdSet(%s, %s); mdEdSave(); return 1;'
                     % (js_str(fields[0]), js_str(a), js_str(fields[1]), js_str(b)))
            self.wait_write(A, m)
            A.idle()
        tjs = js_str(tid)
        v = A.js(read % tjs)
        self.check('text editor: what is saved in the editor is stored', v == 'h1b|v2', 'A has %r' % v)
        for k in range(60):                     # 60 revisions in which the text does not change
            if vis:                             # … while its vision does (title, mt): the vision is one synced record
                def fill(r, k=k):
                    for x in r.get('items') or []:
                        if x.get('id') == V:
                            x['mt'] = int(time.time() * 1000) + k
                            x.setdefault('data', {})['title'] = 'filler %d' % k
                hub.edit_record(gid, fill)
            else:
                hub.edit_record(gid, lambda r, k=k: r.__setitem__('filler', k))
        self.pull(B)
        total = len(hub.gists[gid]['commits'])
        hist = (open_ed % tjs) + ' if (!_mdEd) throw new Error("no editor"); mdEdHistory(); return 1;'
        done = 'return !!_ih && !_ih.running && (!_ih.stack.length || _ih.paused || !!_ih.err);'
        state = ('return { err: _ih.err, paused: _ih.paused, vers: ihRuns(_ih).filter(r => r.k.ok && r.k.present)'
                 '.map(r => r.k.item[%s] + "|" + r.k.item[%s]) };') % (js_str(fields[0]), js_str(fields[1]))
        m = hub.mark()
        B.js(hist)
        self.wait(lambda: B.js(done), 60, 'the text history on B')
        st = B.js(state)
        nread = hub.count(B.name, 'GET', m, kind='rev')
        self.check('text history: the three versions, newest first', st['vers'] == ['h1b|v2', 'h1|v2', 'h1|v1'] and not st['err'],
                   'B lists %r (error %r, paused %r)' % (st['vers'], st['err'], st['paused']))
        self.check('text history: revisions where the text did not change are skipped unread', 0 < nread <= total // 3,
                   '%d of %d revisions read' % (nread, total))
        time.sleep(1)                           # the cache writes are not awaited
        B.js('closeModal("itemHistModal"); mdEdClose(); return 1;')
        m = hub.mark()
        B.js(hist)
        self.wait(lambda: B.js(done), 60, 'the text history on B, second look')
        n2, st2 = hub.count(B.name, 'GET', m, kind='rev'), B.js(state)
        self.check('text history: a second look reads no revision from GitHub (local cache)', n2 == 0 and st2['vers'] == st['vers'],
                   '%d revision(s) read, lists %r' % (n2, st2['vers']))
        m = hub.mark()
        B.js('const i = ihRuns(_ih).findIndex(r => r.k.ok && r.k.present && r.k.item[%s] === "v1"); await ihRestore(i); return 1;'
             % js_str(fields[1]))
        v = B.js(read % tjs)
        back = B.js('return el("mdEdModal").classList.contains("open") && !el("itemHistModal").classList.contains("open");')
        self.check('text history: restore puts the old version back, the editor opens again', v == 'h1|v1' and back,
                   'B has %r, editor open again: %s' % (v, back))
        B.js('mdEdClose(); return 1;')
        self.wait_write(B, m)
        B.idle()
        self.pull(A)
        v = A.js(read % tjs)
        self.check('text history: the restored version reaches the other device', v == 'h1|v1', 'A has %r' % v)

        # deleted from the editor → 🗑 on both devices → put back
        self.say('deleted items (editor)')
        m = hub.mark()
        B.js((open_ed % tjs) + ' await mdEdDelete(); return 1;')
        gone = B.js(read % tjs) is None and not B.js('return !!_mdEd;')
        ok = self.poll(lambda: B.js(trash % tjs) == [':' + kind], 6)
        self.check('deleted items: deleted in the editor, it is gone and kept in the trash', gone and ok,
                   'gone: %s, B has %r' % (gone, B.js(trash % tjs)))
        self.wait_write(B, m)
        B.idle()
        self.pull(A)
        ok = self.poll(lambda: A.js(trash % tjs) == ['sync:' + kind], 6)
        v = A.js(read % tjs)
        self.check('deleted items: the other device gets the deletion and keeps it, marked so', ok and v is None,
                   'A has %r in the trash, %r in place' % (A.js(trash % tjs), v))
        m = hub.mark()
        A.js(put_back % tjs)
        v, left = A.js(read % tjs), A.js(trash % tjs)
        self.check('deleted items: restore puts the text back where it was', v == 'h1|v1' and left == [], 'A has %r, trash %r' % (v, left))
        self.wait_write(A, m)
        A.idle()
        self.pull(B)
        v = B.js(read % tjs)
        self.check('deleted items: the put-back text is back on the other device', v == 'h1|v1', 'B has %r' % v)
        errs = [e for d in (A, B) for e in (d.js('return window.__errs || [];') or [])]
        self.check('text editor / history / deleted items: no page errors', not errs, ' | '.join(errs)[:300])

    def vision_cats(self, gid, base):
        """vision-app: project categories travel with the vision (a category made on A, a project tagged with it,
        the Categories tab on B counts it); a field of the vision data this build does not know (a newer build wrote
        it) is not uploaded back after a mere pull, and it survives an edit of the vision and its upload."""
        A, B, hub = self.A, self.B, self.hub
        V = base + 50                           # the vision of the text-history step (open on both devices)
        self.say('project categories')
        m = hub.mark()
        pid = A.js(('selectVision(%d); el("catNewName").value = "Health"; addCategory();'
                    ' openProjEditor(null, "name", null); mdEdSet("name", "Run a marathon"); mdEdSave();'
                    ' const p = projects[projects.length - 1]; openProjCats(p.id); toggleProjCat(cats[0].id);'
                    ' closeModal("catPickModal"); flushEdit(); return p.id;') % V)
        self.wait_write(A, m)
        A.idle()
        self.pull(B)
        v = B.js(('const e = library.find(x => String(x.id) === String(%d)), d = (e && e.data) || {};'
                  ' const c = (d.cats || [])[0], p = (d.projects || []).find(x => String(x.id) === String(%s));'
                  ' return c && p ? c.name + "|" + (p.cats || []).includes(c.id) : null;') % (V, js_str(pid)))
        self.check('categories: a category and a project tagged with it reach the other device', v == 'Health|true', 'B has %r' % v)
        v = B.js('selectVision(%d); const r = el("catStats").querySelector(".cat-nums"); return r ? r.textContent : null;' % V)
        self.check('categories: the Categories tab counts the project', v == '1 project · 0 current · 1 in pool · 0 done', 'B shows %r' % v)

        self.say('unknown vision field')
        def add_future(r):
            for x in r.get('items') or []:
                if str(x.get('id')) == str(V):
                    x.setdefault('data', {})['future'] = {'k': 'kept'}
                    x['mt'] = int(time.time() * 1000)
        hub.edit_record(gid, add_future)
        m = hub.mark()
        self.pull(A)
        time.sleep(1.5)                         # a save it would trigger is debounced
        A.idle()
        n = hub.count(A.name, ('PATCH', 'POST'), m)
        self.check('unknown vision field: a pull alone uploads nothing (the record is not rewritten)', n == 0, '%d upload(s)' % n)
        m = hub.mark()
        A.js('selectVision(%d); el("visTitle").value = "hist future"; onTitleInput(); flushEdit(); return 1;' % V)
        self.wait_write(A, m)
        A.idle()
        d = next(((x.get('data') or {}) for x in (hub.record(gid) or {}).get('items') or [] if str(x.get('id')) == str(V)), {})
        self.check('unknown vision field: it survives an edit of the vision and its upload',
                   d.get('future') == {'k': 'kept'} and d.get('title') == 'hist future',
                   'cloud has future=%r, title=%r' % (d.get('future'), d.get('title')))
        errs = [e for d in (A, B) for e in (d.js('return window.__errs || [];') or [])]
        self.check('categories / unknown field: no page errors', not errs, ' | '.join(errs)[:300])
        return pid

    def vision_edits(self, gid, base, P1):
        """vision-app: the everyday edits reach the other device — a saved version (new, renamed, its note, ★,
        deleted while the other device is looking at it), a project (done + its date, reopened, its text, moved,
        its categories), a category (made, renamed, deleted), a strengths answer, the vision's name and note, the
        date of birth, the guide; the receiving device's open vision (live buffer) matches what it stores. Then
        both devices change different records at once (a version's note / a project of the vision): both survive."""
        A, B, hub = self.A, self.B, self.hub
        V = base + 50                           # the vision of the text-history step (open on both devices)
        read = ('const V = %d, S = %s, S2 = %s;'
                ' const e = library.find(x => String(x.id) === String(V)); if (!e) return null;'
                ' const live = String(activeLibId) === String(V), d = live ? getSessionData() : (e.data || {});'
                ' const cn = id => ((d.cats || []).find(c => String(c.id) === String(id)) || {}).name || null;'
                ' const ver = id => { const s = archive.find(x => String(x.id) === String(id));'
                '   return s ? { name: s.name, note: s.note || "", star: !!s.star } : null; };'
                ' return { flushed: !live || JSON.stringify(d) === JSON.stringify(e.data), vname: e.name, vnote: e.note || "",'
                '   s1: ver(S), s2: ver(S2), cats: (d.cats || []).map(c => c.name),'
                '   proj: (d.projects || []).map(p => ({ name: p.name, status: p.status, day: projDoneDay(p), next: p.nextStep || "",'
                '     cats: (p.cats || []).map(cn).filter(Boolean) })),'
                '   q1: (d.strengths || {}).q1 || "", birth: mmBirth, guide: guide && guide.sections[0] ? guide.sections[0].h : null,'
                '   preview: previewId == null ? null : String(previewId) };')

        def diff(got, want):
            if not isinstance(got, dict):
                return 'got %r' % (got,)
            bad = ['%s: %r (want %r)' % (k, got.get(k), w) for k, w in want.items() if got.get(k) != w]
            return '; '.join(bad)[:400]

        # 1 · A changes a lot at once, B gets it all
        self.say('vision edits A → B')
        m = hub.mark()
        S, S2, P2 = A.js(('const V = %d, P1 = %s; selectVision(V);'
                          ' saveVersion(); const S = archive[archive.length - 1].id;'
                          ' await __sleep(5); saveVersion(); const S2 = archive[archive.length - 1].id;'
                          ' openItemEdit("version", S); el("itemEditName").value = "v-main"; el("itemEditNote").value = "note A"; saveItemEdit();'
                          ' toggleVersionStar(S);'
                          ' await setProjStatus(P1, "done"); setProjDoneDate(P1, "2026-03-15");'
                          ' renameCategory(cats[0].id); el("catNameIn").value = "Fitness"; saveCatName();'
                          ' el("catNewName").value = "Work"; addCategory();'
                          ' openProjEditor(null, "name", null); mdEdSet("name", "Write a book"); mdEdSave();'
                          ' const P2 = projects[projects.length - 1].id;'
                          ' openProjCats(P2); toggleProjCat(cats.find(c => c.name === "Work").id); closeModal("catPickModal");'
                          ' openStrengthEditor("q1", null); mdEdSet("text", "strong A"); mdEdSave();'
                          ' onBirthChange("1985-06-01");'
                          ' openItemEdit("vision", V); el("itemEditName").value = "Vision V"; el("itemEditNote").value = "vnote"; saveItemEdit();'
                          ' onGuideHead(0, "G-A"); saveGuide();'
                          ' flushEdit(); return [S, S2, P2];') % (V, js_str(P1)))
        self.wait_write(A, m)
        A.settle()
        self.pull(B)
        rd = read % (V, js_str(S), js_str(S2))
        got = B.js(rd)
        want = {'flushed': True, 'vname': 'Vision V', 'vnote': 'vnote', 'cats': ['Fitness', 'Work'],
                'proj': [{'name': 'Run a marathon', 'status': 'done', 'day': '2026-03-15', 'next': '', 'cats': ['Fitness']},
                         {'name': 'Write a book', 'status': 'pool', 'day': '', 'next': '', 'cats': ['Work']}]}
        self.check('vision edits A → B: project done + its date, a category renamed / added, a new tagged project, the vision name / note',
                   not diff(got, want), diff(got, want))
        want = {'s1': {'name': 'v-main', 'note': 'note A', 'star': True}, 'q1': 'strong A', 'birth': '1985-06-01', 'guide': 'G-A'}
        self.check('vision edits A → B: version name / note / ★, strengths answer, date of birth, guide',
                   not diff(got, want) and isinstance(got, dict) and got.get('s2') is not None, diff(got, want) or 's2 %r' % (got or {}).get('s2'))
        ui = B.js('const t = el("versionList").textContent, n = el("catStats").querySelector(".cat-nums");'
                  ' return [t.includes("v-main") && t.includes("note A") && t.includes("★"), n ? n.textContent : null];')
        self.check('vision edits A → B: shown on B (versions list with the note and ★, the Categories counts)',
                   ui[0] and str(ui[1] or '').startswith('1 project · 0 current · 0 in pool · 1 done'), 'B shows %r' % (ui,))

        # 2 · B changes them back and deletes; A is looking at the version B deletes
        self.say('vision edits B → A')
        A.js('viewSnapshot(%s); return 1;' % js_str(S2))
        m = hub.mark()
        B.js(('const P1 = %s, P2 = %s, S = %s, S2 = %s;'
              ' openItemEdit("version", S); el("itemEditName").value = "v-main"; el("itemEditNote").value = "note B"; saveItemEdit();'
              ' toggleVersionStar(S);'
              ' await setProjStatus(P1, "pool");'
              ' openProjEditor(P1, "nextStep", null); mdEdSet("nextStep", "step B"); mdEdSave();'
              ' await deleteCategory(cats.find(c => c.name === "Work").id);'
              ' reorderProjects(P2, P1, true);'
              ' await deleteVersion(S2);'
              ' flushEdit(); return 1;') % (js_str(P1), js_str(P2), js_str(S), js_str(S2)))
        self.wait_write(B, m)
        B.settle()
        self.pull(A)
        got = A.js(rd)
        want = {'flushed': True, 'cats': ['Fitness'],
                'proj': [{'name': 'Write a book', 'status': 'pool', 'day': '', 'next': '', 'cats': []},
                         {'name': 'Run a marathon', 'status': 'pool', 'day': '', 'next': 'step B', 'cats': ['Fitness']}]}
        self.check('vision edits B → A: project reopened, its text, moved; a category deleted (taken off its project)',
                   not diff(got, want), diff(got, want))
        want = {'s1': {'name': 'v-main', 'note': 'note B', 'star': False}, 's2': None, 'preview': None}
        self.check('vision edits B → A: version note / ★ off; the deleted version is gone and A stops looking at it',
                   not diff(got, want), diff(got, want))

        # 3 · both at once, different records: A a version's note, B a project of the vision
        self.say('vision edits at once')
        time.sleep(STALE_READ_MS / 1000 + 0.4)  # both reads are stale now: each push reads the cloud first
        ma, mb = hub.mark(), hub.mark()
        A.js(('openItemEdit("version", %s); el("itemEditName").value = "v-main"; el("itemEditNote").value = "note A2"; saveItemEdit();'
              ' return 1;') % js_str(S))
        B.js(('openProjEditor(%s, "name", null); mdEdSet("name", "Run B"); mdEdSave(); flushEdit(); return 1;') % js_str(P1))
        self.wait_write(A, ma)
        self.wait_write(B, mb)
        A.settle(); B.settle()
        self.pull(A); A.settle()
        self.pull(B); B.settle()
        ga, gb = A.js(rd), B.js(rd)
        rec = hub.record(gid) or {}
        cs = next((x for x in rec.get('archive') or [] if str(x.get('id')) == str(S)), {})
        cv = next(((x.get('data') or {}) for x in rec.get('items') or [] if str(x.get('id')) == str(V)), {})
        cp = next((p for p in cv.get('projects') or [] if str(p.get('id')) == str(P1)), {})
        ok = all(isinstance(g, dict) and (g.get('s1') or {}).get('note') == 'note A2'
                 and any(p.get('name') == 'Run B' for p in g.get('proj') or []) for g in (ga, gb))
        self.check('vision edits at once: a version note (A) and a project (B) both reach both devices and the cloud',
                   ok and cs.get('note') == 'note A2' and cp.get('name') == 'Run B',
                   'A %r / B %r / cloud note %r, project %r' % ((ga or {}).get('s1'), (gb or {}).get('s1'), cs.get('note'), cp.get('name')))
        errs = [e for d in (A, B) for e in (d.js('return window.__errs || [];') or [])]
        self.check('vision edits: no page errors', not errs, ' | '.join(errs)[:300])


# ── main ──────────────────────────────────────────────────────────────────────────────────────────
def source(app_dir, rev):
    if not rev:
        with open(os.path.join(REPO, app_dir, 'index.html'), encoding='utf-8') as f:
            return f.read()
    r = subprocess.run(['git', 'show', '%s:%s/index.html' % (rev, app_dir)], cwd=REPO, capture_output=True)
    if r.returncode:
        raise BuildError(r.stderr.decode('utf-8', 'replace').strip())
    return r.stdout.decode('utf-8')


def main():
    try:
        sys.stdout.reconfigure(encoding='utf-8', errors='replace')
    except Exception:  # noqa: BLE001
        pass
    ap = argparse.ArgumentParser(description='Two-device sync test against a fake GitHub Gist API.')
    ap.add_argument('apps', nargs='*', help='apps to test: %s (default: all)' % ', '.join(APPS))
    ap.add_argument('--rev', help='test this git revision instead of the working tree (control run)')
    ap.add_argument('-j', '--jobs', type=int, default=3, help='apps tested at once (2 Chromes each), default 3')
    ap.add_argument('-v', '--verbose', action='store_true', help='print each step')
    ap.add_argument('--headed', action='store_true', help='show the Chrome windows (debugging)')
    ap.add_argument('--mutate', action='append', default=[], metavar='OLD=>NEW',
                    help='replace text in the test copies, e.g. take a fix out to see that a check catches it '
                         '(--mutate "cache:\'no-cache\',=>"); repeatable')
    a = ap.parse_args()
    keys = a.apps or list(APPS)
    bad = [k for k in keys if k not in APPS]
    if bad:
        ap.error('unknown app(s): %s — choose from %s' % (', '.join(bad), ', '.join(APPS)))
    if not os.path.isfile(CHROME):
        sys.exit('Chrome not found at %s (set CHROME=...)' % CHROME)
    muts = []
    for mu in a.mutate:
        if '=>' not in mu:
            ap.error('--mutate needs OLD=>NEW')
        muts.append(mu.split('=>', 1))
    label = (a.rev or 'working tree') + (' + %d mutation(s)' % len(muts) if muts else '')

    def prepare(k):
        html = source(APPS[k]['dir'], a.rev)
        for old, new in muts:
            if old not in html:
                raise BuildError('mutation not found: %r' % old)
            html = html.replace(old, new)
        return build_page(html)

    hub = Hub()
    Handler.hub = hub
    srv = http.server.ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    srv.daemon_threads = True
    srv.handle_error = lambda *x: None    # a killed Chrome resets its connections — not worth a traceback
    port = srv.server_address[1]
    threading.Thread(target=srv.serve_forever, daemon=True).start()

    runs = []
    for k in keys:
        try:
            runs.append(AppRun(k, label, prepare(k), hub, port, a.verbose, a.headed))
        except BuildError as e:
            print('%s: cannot build the test copy — %s' % (APPS[k]['dir'], e))
    t0 = time.time()
    print('sync test · %s · %d app(s) · fake GitHub on 127.0.0.1:%d' % (label, len(runs), port), flush=True)
    failed = 0
    with ThreadPoolExecutor(max_workers=max(1, a.jobs)) as ex:
        for r in ex.map(lambda r: r.run(), runs):
            bad = [x for x in r.results if not x[0]]
            failed += len(bad)
            print('\n%s  %s' % (r.app['dir'], 'OK' if not bad else '%d FAILED' % len(bad)))
            for ok, name, detail in r.results:
                print('  %s %s%s' % ('✓' if ok else '✗', name, '' if ok else '  — ' + detail))
            for n in r.notes:
                print('  · ' + n)
            sys.stdout.flush()
    srv.shutdown()
    total = sum(len(r.results) for r in runs)
    print('\n%d check(s), %d failed · %.0f s' % (total, failed, time.time() - t0))
    sys.exit(1 if failed or len(runs) < len(keys) else 0)


if __name__ == '__main__':
    main()
