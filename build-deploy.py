#!/usr/bin/env python3
"""Build deploy/ artifacts from the canonical news.json (which carries all translations).

deploy/news.json      - same editions structure, translations stripped (Chinese base)
deploy/i18n/<lang>.json - {key: {title, summary}} per language, keyed by
                          date + '|' + zh title (items) or zh summary prefix (briefs)
deploy/index.html     - copy of index.html
The page fetches news.json first, then lazily loads i18n/<lang>.json on language switch.
"""
import json, os, shutil, sys

SITE = os.path.dirname(os.path.abspath(__file__))
DEPLOY = os.path.join(SITE, 'deploy')
LANGS = ['en', 'id', 'vi', 'th']

def key_of(kind, date, title, summary):
    if kind == 'item':
        return f'{date}|{title}'
    return f'{date}|{summary[:40]}'

def main():
    news = json.load(open(os.path.join(SITE, 'news.json')))
    i18n = {l: {} for l in LANGS}
    stripped = json.loads(json.dumps(news))  # deep copy
    seen = set()
    for ed_s, ed in zip(stripped['editions'], news['editions']):
        week_start = ed['week'].split('~')[0].strip()
        for it_s, it in zip(ed_s['items'], ed['items']):
            tr = it_s.pop('translations', None)
            if tr:
                k = key_of('item', it['date'], it['title'], it['summary'])
                assert k not in seen, f'duplicate key: {k}'
                seen.add(k)
                for l in LANGS:
                    if l in tr:
                        i18n[l][k] = tr[l]
        new_briefs = []
        for b in ed['briefs']:
            if isinstance(b, str):
                new_briefs.append(b)
                continue
            b_s = dict(b)
            tr = b_s.pop('translations', None)
            if tr:
                k = key_of('brief', b.get('date', week_start), '', b['summary'])
                assert k not in seen, f'duplicate brief key: {k}'
                seen.add(k)
                for l in LANGS:
                    if l in tr:
                        i18n[l][k] = {'title': '', 'summary': tr[l]['summary']}
            new_briefs.append(b_s)
        ed_s['briefs'] = new_briefs
    os.makedirs(os.path.join(DEPLOY, 'i18n'), exist_ok=True)
    with open(os.path.join(DEPLOY, 'news.json'), 'w') as f:
        json.dump(stripped, f, ensure_ascii=False, separators=(',', ':'))
    for l in LANGS:
        with open(os.path.join(DEPLOY, 'i18n', f'{l}.json'), 'w') as f:
            json.dump(i18n[l], f, ensure_ascii=False, separators=(',', ':'))
    shutil.copy(os.path.join(SITE, 'index.html'), os.path.join(DEPLOY, 'index.html'))
    for root, _, files in os.walk(DEPLOY):
        for fn in sorted(files):
            p = os.path.join(root, fn)
            print(os.path.relpath(p, DEPLOY), os.path.getsize(p), 'bytes')

if __name__ == '__main__':
    main()
