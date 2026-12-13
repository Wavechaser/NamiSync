"""M2-B2 overlay scrollbar spike prototype (standalone; never imports namisync).

usage: python proto.py <mode> <out_dir> [env_var_value]
  mode baseline  - unmodified pywebview startup
  mode envvar    - WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS=<env_var_value> set in this process before start
  mode envopts+env - envopts plus the envvar setting
  mode envopts   - prototype-only monkeypatch of EdgeChrome.__init__: build the environment with
                   CoreWebView2EnvironmentOptions.ScrollBarStyle = FluentOverlay and pass it to
                   EnsureCoreWebView2Async instead of None
"""
import base64
import inspect
import json
import os
import subprocess
import sys
import textwrap
import threading
import time
import traceback

HERE = os.path.dirname(os.path.abspath(__file__))
mode = sys.argv[1]
out_dir = os.path.abspath(sys.argv[2])
os.makedirs(out_dir, exist_ok=True)
log_lines = []


def log(msg):
    line = f'{time.strftime("%H:%M:%S")} {msg}'
    print(line, flush=True)
    log_lines.append(line)


if mode in ('envvar', 'envopts+env'):
    os.environ['WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'] = sys.argv[3]
    log(f'set WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS={sys.argv[3]!r}')
else:
    os.environ.pop('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS', None)

import webview  # noqa: E402
from webview.platforms import edgechromium as ec  # noqa: E402
from System import Action, Func, Object, String  # noqa: E402
from System.Threading.Tasks import Task  # noqa: E402
from Microsoft.Web.WebView2.Core import (  # noqa: E402
    CoreWebView2Environment,
    CoreWebView2EnvironmentOptions,
    CoreWebView2ScrollbarStyle,
)

patch_state = {}

if mode.startswith('envopts'):
    def _m2b2_ensure(self, props):
        opts = CoreWebView2EnvironmentOptions(props.AdditionalBrowserArguments, None, None, False, None)
        opts.ScrollBarStyle = CoreWebView2ScrollbarStyle.FluentOverlay
        patch_state['options_args'] = str(opts.AdditionalBrowserArguments)
        patch_state['options_style'] = str(opts.ScrollBarStyle)
        task = CoreWebView2Environment.CreateAsync(props.BrowserExecutableFolder, props.UserDataFolder, opts)

        def done(t):
            try:
                env = t.Result
                co = env.CreateCoreWebView2ControllerOptions()
                co.IsInPrivateModeEnabled = props.IsInPrivateModeEnabled
                patch_state['creation_properties_still_set'] = self.webview.CreationProperties is not None
                self.webview.EnsureCoreWebView2Async(env, co)
                patch_state['ensure_called'] = True
            except Exception:
                patch_state['ensure_error'] = traceback.format_exc()

        task.ContinueWith(Action[Task[CoreWebView2Environment]](done), self.syncContextTaskScheduler)

    src = textwrap.dedent(inspect.getsource(ec.EdgeChrome.__init__))
    target = 'self.webview.EnsureCoreWebView2Async(None)'
    assert src.count(target) == 1
    ns = dict(vars(ec))
    ns['_m2b2_ensure'] = _m2b2_ensure
    exec(compile(src.replace(target, '_m2b2_ensure(self, props)'), ec.__file__, 'exec'), ns)
    ec.EdgeChrome.__init__ = ns['__init__']
    log('patched EdgeChrome.__init__: EnsureCoreWebView2Async(None) -> environment with ScrollBarStyle=FluentOverlay')

MEASURE_JS = r"""
(() => {
  const r = {};
  const de = document.documentElement;
  r.dpr = window.devicePixelRatio;
  r.forcedColors = matchMedia('(forced-colors: active)').matches;
  r.docGutter = window.innerWidth - de.clientWidth;
  r.docHGutter = window.innerHeight - de.clientHeight;
  for (const id of ['plain', 'custom', 'gutter', 'gutterCustom', 'thin', 'two']) {
    const el = document.getElementById(id);
    const ps = getComputedStyle(el, '::-webkit-scrollbar');
    r[id] = { vGutter: el.offsetWidth - el.clientWidth, hGutter: el.offsetHeight - el.clientHeight,
              pseudoWidth: ps.width, scrollbarGutter: getComputedStyle(el).scrollbarGutter,
              scrollbarWidth: getComputedStyle(el).scrollbarWidth };
  }
  const two = document.getElementById('two'), hdr = document.getElementById('hdr');
  r.two.headerVisibleWidth = Math.min(hdr.getBoundingClientRect().right, two.getBoundingClientRect().left + two.clientWidth) - two.getBoundingClientRect().left;
  r.two.clientWidth = two.clientWidth;
  de.classList.add('customdoc'); void de.offsetWidth;
  r.docGutterWithCustomRule = window.innerWidth - de.clientWidth;
  de.classList.remove('customdoc'); void de.offsetWidth;
  r.docGutterAfterRemove = window.innerWidth - de.clientWidth;
  return r;
})()
"""

SCROLL_JS = r"""
(() => { for (const id of ['plain','custom','thin','two']) { document.getElementById(id).scrollTop = 60; }
          document.getElementById('two').scrollLeft = 40; window.scrollTo(0, 80); return true; })()
"""


def ui(form, fn):
    box = {}

    def run():
        try:
            box['v'] = fn()
        except Exception:
            box['e'] = traceback.format_exc()
        return None

    form.Invoke(Func[Object](run))
    if 'e' in box:
        raise RuntimeError(box['e'])
    return box.get('v')


def cdp(form, method, params):
    done = threading.Event()
    box = {}

    def cont(t):
        box['v'] = ('ERR ' + str(t.Exception)) if t.IsFaulted else str(t.Result)
        done.set()

    def start():
        core = form.browser.webview.CoreWebView2
        core.CallDevToolsProtocolMethodAsync(method, json.dumps(params)).ContinueWith(Action[Task[String]](cont))

    ui(form, start)
    done.wait(20)
    return box.get('v', 'TIMEOUT')


def shot(form, name):
    res = cdp(form, 'Page.captureScreenshot', {'format': 'png'})
    if res.startswith('ERR') or res == 'TIMEOUT':
        log(f'screenshot {name} failed: {res[:300]}')
        return
    with open(os.path.join(out_dir, name), 'wb') as f:
        f.write(base64.b64decode(json.loads(res)['data']))
    log(f'screenshot {name} saved')


def cmdlines(root_pid):
    ps = ('Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,CommandLine | '
          'ConvertTo-Json -Compress')
    raw = subprocess.run(['pwsh', '-NoProfile', '-Command', ps], capture_output=True, text=True, timeout=60).stdout
    procs = json.loads(raw)
    keep, frontier = [], {root_pid}
    while frontier:
        nxt = set()
        for p in procs:
            if p['ProcessId'] in frontier and p not in keep:
                keep.append(p)
            if p['ParentProcessId'] in frontier and p['ProcessId'] not in frontier and p not in keep:
                nxt.add(p['ProcessId'])
        frontier = nxt - {p['ProcessId'] for p in keep}
    return keep


def drive(window):
    result = {'mode': mode, 'env_value': os.environ.get('WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS'),
              'pywebview_props_args': None}
    try:
        if not window.events.loaded.wait(60):
            raise RuntimeError('page did not load within 60 s')
        time.sleep(1.5)
        form = window.native
        info = ui(form, lambda: {
            'browser_version': str(form.browser.webview.CoreWebView2.Environment.BrowserVersionString),
            'browser_pid': int(form.browser.webview.CoreWebView2.BrowserProcessId),
            'props_args': (str(form.browser.webview.CreationProperties.AdditionalBrowserArguments)
                           if form.browser.webview.CreationProperties is not None else None),
        })
        result.update(info)
        result['patch_state'] = dict(patch_state)
        result['measure'] = window.evaluate_js(MEASURE_JS)
        log('measure: ' + json.dumps(result['measure']))
        shot(form, 'rest.png')
        window.evaluate_js(SCROLL_JS)
        time.sleep(0.15)
        shot(form, 'after_scroll.png')
        time.sleep(3.0)
        shot(form, 'after_scroll_3s.png')
        window.evaluate_js("window.scrollTo(0, 0); for (const id of ['plain','custom','thin','two']) "
                           "{ document.getElementById(id).scrollTop = 120; } true")
        time.sleep(0.15)
        shot(form, 'boxes_after_scroll.png')
        cdp(form, 'Emulation.setEmulatedMedia', {'features': [{'name': 'forced-colors', 'value': 'active'}]})
        time.sleep(0.5)
        result['measure_emulated_forced_colors'] = window.evaluate_js(MEASURE_JS)
        window.evaluate_js(SCROLL_JS.replace('= 60', '= 90'))
        time.sleep(0.15)
        shot(form, 'emulated_forced_colors.png')
        cdp(form, 'Emulation.setEmulatedMedia', {'features': []})
        procs = cmdlines(result['browser_pid'])
        result['processes'] = procs
        result['python_pid'] = os.getpid()
    except Exception:
        result['error'] = traceback.format_exc()
        log(result['error'])
    finally:
        with open(os.path.join(out_dir, 'result.json'), 'w', encoding='utf-8') as f:
            json.dump(result, f, indent=2)
        window.destroy()


with open(os.path.join(HERE, 'page.html'), encoding='utf-8') as f:
    html = f.read()
win = webview.create_window(f'M2-B2 probe {mode}', html=html, width=900, height=700)
webview.start(drive, win)
log('webview.start returned')
with open(os.path.join(out_dir, 'run.log'), 'w', encoding='utf-8') as f:
    f.write('\n'.join(log_lines) + '\n')
