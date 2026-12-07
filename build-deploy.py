#!/usr/bin/env python3
"""Build deploy/ artifacts from the canonical news.json (which carries all translations).

deploy/news.json        - same editions structure, translations stripped (Chinese base);
                          every item / object brief also carries a `_k` lookup key.
deploy/i18n/<lang>.json - {key: {title, summary}} per language. Keys are
                          date + '|' + full zh title (items) or full zh summary (briefs);
                          the page reads `_k` from deploy/news.json, so keys never have to
                          be recomputed in JS (no cross-language slicing mismatches).
deploy/index.html       - copy of index.html
deploy/{favicon.svg,apple-touch-icon.png,robots.txt,sitemap.xml,og-image.png} - copied from the project root if present

Validation: structure, required fields and key uniqueness are checked for ALL records
(not only translated ones). Any error aborts the build with a clear message and writes
nothing. Unknown item tags produce warnings, not failures.
The page fetches news.json first, then lazily loads i18n/<lang>.json on language switch.
"""
import json, os, re, shutil, sys, tempfile

SITE = os.path.dirname(os.path.abspath(__file__))
DEPLOY = os.path.join(SITE, 'deploy')
LANGS = ['en', 'id', 'vi', 'th']
KNOWN_TAGS = {'物流', '关税', '合规', '平台动态', '政策', '费用', '品牌限制', '平台故障'}
DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')

def key_of(kind, date, title, summary):
    if kind == 'item':
        return f'{date}|{title}'
    return f'{date}|{summary}'

def main():
    errors, warnings = [], []
    with open(os.path.join(SITE, 'news.json'), encoding='utf-8') as f:
        news = json.load(f)
    editions = news.get('editions')
    if not isinstance(editions, list):
        print('ERROR: news.json has no editions array', file=sys.stderr)
        return 1
    i18n = {l: {} for l in LANGS}
    stripped = json.loads(json.dumps(news))  # deep copy
    seen = {}
    for ei, (ed_s, ed) in enumerate(zip(stripped['editions'], editions)):
        week = ed.get('week') or ''
        week_start = week.split('~')[0].strip()
        items = ed.get('items') or []
        briefs = ed.get('briefs') or []
        ed_s['items'] = ed_s.get('items') or []
        for ii, (it_s, it) in enumerate(zip(ed_s['items'], items)):
            where = f'edition {ei} item {ii}'
            date, title = it.get('date'), it.get('title')
            if not date or not DATE_RE.match(str(date)):
                errors.append(f'{where}: missing/invalid date {date!r} (title: {str(title)[:30]})')
                continue
            if not title:
                errors.append(f'{where}: missing title (date: {date})')
                continue
            tag = it.get('tag')
            if tag and tag not in KNOWN_TAGS:
                warnings.append(f'{where}: unknown tag {tag!r} (page will show it untranslated, without a preset label)')
            k = key_of('item', date, title, it.get('summary') or '')
            if k in seen:
                errors.append(f'duplicate key at {where} and {seen[k]}: {k[:60]}')
                continue
            seen[k] = where
            it_s['_k'] = k
            tr = it_s.pop('translations', None)
            if tr:
                for l in LANGS:
                    if l in tr:
                        i18n[l][k] = {'title': tr[l].get('title', ''), 'summary': tr[l].get('summary', '')}
        new_briefs = []
        for bi, b in enumerate(briefs):
            where = f'edition {ei} brief {bi}'
            if isinstance(b, str):
                new_briefs.append(b)
                continue
            b_s = dict(b)
            summary = b.get('summary')
            if not summary:
                errors.append(f'{where}: missing summary')
                continue
            date = b.get('date') or week_start
            if not DATE_RE.match(str(date)):
                errors.append(f'{where}: missing/invalid date {date!r} (summary: {summary[:30]})')
                continue
            b_s['date'] = date
            k = key_of('brief', date, '', summary)
            if k in seen:
                errors.append(f'duplicate key at {where} and {seen[k]}: {k[:60]}')
                continue
            seen[k] = where
            b_s['_k'] = k
            tr = b_s.pop('translations', None)
            if tr:
                for l in LANGS:
                    if l in tr:
                        i18n[l][k] = {'title': '', 'summary': tr[l].get('summary', '')}
            new_briefs.append(b_s)
        ed_s['briefs'] = new_briefs
    for w in warnings:
        print('WARNING:', w)
    if errors:
        for e in errors:
            print('ERROR:', e, file=sys.stderr)
        print(f'build aborted: {len(errors)} error(s); deploy/ left untouched', file=sys.stderr)
        return 1
    tmp = tempfile.mkdtemp(dir=SITE, prefix='.deploy-tmp-')
    try:
        os.makedirs(os.path.join(tmp, 'i18n'), exist_ok=True)
        with open(os.path.join(tmp, 'news.json'), 'w', encoding='utf-8') as f:
            json.dump(stripped, f, ensure_ascii=False, separators=(',', ':'))
        for l in LANGS:
            with open(os.path.join(tmp, 'i18n', f'{l}.json'), 'w', encoding='utf-8') as f:
                json.dump(i18n[l], f, ensure_ascii=False, separators=(',', ':'))
        shutil.copy(os.path.join(SITE, 'index.html'), os.path.join(tmp, 'index.html'))
        favicons = [f for f in ('favicon.svg', 'apple-touch-icon.png', 'robots.txt', 'sitemap.xml', 'og-image.png')
                    if os.path.exists(os.path.join(SITE, f))]
        for f in favicons:
            shutil.copy(os.path.join(SITE, f), os.path.join(tmp, f))
        os.makedirs(os.path.join(DEPLOY, 'i18n'), exist_ok=True)
        for rel in ['news.json', 'index.html'] + favicons + [f'i18n/{l}.json' for l in LANGS]:
            os.replace(os.path.join(tmp, rel), os.path.join(DEPLOY, rel))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    total = sum(len(ed.get('items') or []) + len(ed.get('briefs') or []) for ed in editions)
    print(f'entries: {total}, keys: {len(seen)}, per-lang translations: ' +
          ', '.join(f'{l}={len(i18n[l])}' for l in LANGS))
    for root, _, files in os.walk(DEPLOY):
        for fn in sorted(files):
            p = os.path.join(root, fn)
            print(os.path.relpath(p, DEPLOY), os.path.getsize(p), 'bytes')
    return 0

if __name__ == '__main__':
    sys.exit(main())
