"""M2-B2: reflect the WebView2 SDK bundled with pywebview for scrollbar-style API surface."""
import sys

import clr  # noqa: F401  (pythonnet, netfx default as in pywebview)
from webview.util import interop_dll_path

import System

clr.AddReference(interop_dll_path('Microsoft.Web.WebView2.Core.dll'))
clr.AddReference(interop_dll_path('Microsoft.Web.WebView2.WinForms.dll'))

out = []
for asm_name in ('Microsoft.Web.WebView2.Core', 'Microsoft.Web.WebView2.WinForms'):
    asm = [a for a in System.AppDomain.CurrentDomain.GetAssemblies() if a.GetName().Name == asm_name][0]
    out.append(f'== {asm.FullName} @ {asm.Location}')
    for t in asm.GetExportedTypes():
        hits = []
        if 'scroll' in t.Name.lower():
            hits.append(f'type {t.FullName} enum={t.IsEnum}')
            if t.IsEnum:
                for n in System.Enum.GetNames(t):
                    hits.append(f'   member {n} = {int(System.Enum.Parse(t, n))}')
        for p in t.GetProperties():
            if 'scroll' in p.Name.lower():
                hits.append(f'prop {t.FullName}.{p.Name}: {p.PropertyType.FullName} get={p.CanRead} set={p.CanWrite}')
        out.extend(hits)
    if asm_name.endswith('WinForms'):
        cp = asm.GetType('Microsoft.Web.WebView2.WinForms.CoreWebView2CreationProperties')
        out.append('CoreWebView2CreationProperties properties: ' + ', '.join(p.Name for p in cp.GetProperties()))
        wv = asm.GetType('Microsoft.Web.WebView2.WinForms.WebView2')
        for m in wv.GetMethods():
            if m.Name == 'EnsureCoreWebView2Async':
                out.append('WebView2.EnsureCoreWebView2Async(' + ', '.join(f'{p.ParameterType.Name} {p.Name}' for p in m.GetParameters()) + ')')
core = [a for a in System.AppDomain.CurrentDomain.GetAssemblies() if a.GetName().Name == 'Microsoft.Web.WebView2.Core'][0]
eo = core.GetType('Microsoft.Web.WebView2.Core.CoreWebView2EnvironmentOptions')
out.append('CoreWebView2EnvironmentOptions properties: ' + ', '.join(p.Name for p in eo.GetProperties()))
out.append('CoreWebView2EnvironmentOptions ctors: ' + ' | '.join(
    '(' + ', '.join(f'{p.ParameterType.Name} {p.Name}' for p in c.GetParameters()) + ')' for c in eo.GetConstructors()))
text = '\n'.join(out)
print(text)
with open(sys.argv[1], 'w', encoding='utf-8') as f:
    f.write(text + '\n')
