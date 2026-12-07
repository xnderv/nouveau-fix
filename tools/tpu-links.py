#!/usr/bin/env python3
# Страница прямых ссылок на образы VBIOS коллекции TechPowerUp для скачивания ЧЕЛОВЕКОМ в браузере (07.12.2026).
# Сайт отдаёт списки любому клиенту, а на скачивании файла показывает проверку «вы не робот»; её проходит человек,
# поэтому и файлы качает человек — щелчками по ссылкам. Скрипт только читает списки (пауза между запросами) и пишет
# HTML со ссылками на образы, которых у нас ещё нет. Разрешение владельца сайта (W1zzard): 28.10.2026 и 07.12.2026.
# Запускает человек.
#
#   python3 -I tools/tpu-links.py СТРАНИЦА.html КАТАЛОГ_АРХИВА "GTX 580" "GTX 570" ...
#
# КАТАЛОГ_АРХИВА — где лежат уже скачанные подборки (в подкаталогах manifest.csv с колонкой id и сами *.rom).
import sys, os, re, csv, time, html, urllib.request, urllib.parse, urllib.error

BASE = 'https://www.techpowerup.com'
UA = ('Mozilla/5.0 (compatible; nouveau-fix-vbios-research/1.0; +https://github.com/xnderv/nouveau-fix; '
      'written permission of TechPowerUp editor-in-chief, 2026-10-28)')
DELAY = 3.0

def get(url):
    time.sleep(DELAY)
    req = urllib.request.Request(url, headers={'User-Agent': UA, 'Accept': '*/*'})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.read().decode('utf-8', 'replace')
    except urllib.error.HTTPError as e:
        sys.exit(f'СТОП: сервер ответил {e.code} на {url} — дальше не ходим')

def listing(model):
    seen, out, page = set(), [], 1
    while True:
        q = {'architecture': 'NVIDIA', 'model': model}
        if page > 1: q['page'] = page
        text = get(BASE + '/vgabios/?' + urllib.parse.urlencode(q))
        new = 0
        for m in re.finditer(r'href="/vgabios/(\d+)/([^"/?#]+\.rom)"', text):
            if m.group(1) in seen: continue
            seen.add(m.group(1)); out.append((m.group(1), html.unescape(m.group(2)))); new += 1
        print(f'  {model}: страница {page}, новых {new}, всего {len(out)}')
        if new == 0: break
        page += 1
    return out

def held(root):
    ids, names = set(), set()
    for d, _, files in os.walk(root):
        for f in files:
            if f.lower().endswith('.rom'): names.add(re.sub(r'^\d+-', '', f))
            if f == 'manifest.csv':
                with open(os.path.join(d, f), newline='') as h:
                    for row in csv.DictReader(h):
                        if row.get('id'): ids.add(row['id'])
    return ids, names

def main():
    if len(sys.argv) < 4: sys.exit(__doc__ or 'usage: tpu-links.py PAGE.html ARCHIVE_DIR MODEL...')
    page, root, models = sys.argv[1], os.path.expanduser(sys.argv[2]), sys.argv[3:]
    ids, names = held(root)
    rows, total, have = [], 0, 0
    for m in models:
        items = listing(m); total += len(items)
        todo = [(i, n) for i, n in items if i not in ids and n not in names]
        have += len(items) - len(todo)
        rows.append((m, len(items), todo))
    need = sum(len(t) for _, _, t in rows)
    with open(page, 'w') as f:
        f.write('<!doctype html><meta charset="utf-8"><title>VBIOS: ссылки</title>\n<style>'
                'body{font:15px/1.5 sans-serif;margin:24px;max-width:1100px}h2{margin:22px 0 6px;font-size:17px}'
                '.g{display:grid;grid-template-columns:repeat(auto-fill,minmax(250px,1fr));gap:2px 14px}'
                'a{display:block;padding:3px 6px;border-radius:4px;text-decoration:none;color:#0645ad;font-size:13px}'
                'a.d{color:#888;background:#e6f4e6;text-decoration:line-through}#c{position:sticky;top:0;background:#fff;'
                'padding:8px 0;border-bottom:1px solid #ccc;font-weight:600}</style>\n')
        f.write(f'<div id="c">Нажато <span id="n">0</span> из {need}</div>\n'
                f'<p>Образы TechPowerUp, которых у нас нет: {need} (в коллекции по этим моделям {total}, уже есть {have}). '
                'Щелчок по ссылке скачивает файл; нажатые ссылки зачёркиваются. Если сайт покажет проверку — пройти её и '
                'щёлкнуть ссылку ещё раз.</p>\n')
        for m, n, todo in rows:
            f.write(f'<h2>{html.escape(m)} — {len(todo)} из {n}</h2>\n<div class="g">\n')
            for i, name in todo:
                f.write(f'<a href="{BASE}/vgabios/{i}/{urllib.parse.quote(name)}">{html.escape(name)}</a>\n')
            f.write('</div>\n')
        f.write('<script>let k=0;document.querySelectorAll("a").forEach(a=>a.addEventListener("click",()=>{'
                'if(!a.classList.contains("d")){a.classList.add("d");document.getElementById("n").textContent=++k}}))</script>\n')
    print(f'ГОТОВО: {page} — ссылок {need} (в коллекции {total}, уже есть {have})')

if __name__ == '__main__':
    main()
