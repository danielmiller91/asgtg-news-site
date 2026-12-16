#!/usr/bin/env python3
"""Build deploy/ artifacts from the canonical news.json (which carries all translations).

deploy/news.json        - same editions structure, translations stripped (Chinese base);
                          every item / object brief also carries a `_k` lookup key.
deploy/i18n/<lang>/index.json - edition filenames in source order.
deploy/i18n/<lang>/<week_start>.json - {key: {title, summary}} for one edition.
Keys contain the date, '|', and the full Chinese item title or brief summary.
deploy/index.html       - homepage with edition links
deploy/{favicon.svg,apple-touch-icon.png,robots.txt,og-image.png} - copied from the project root if present

Validation: structure, required fields and key uniqueness are checked for ALL records
(not only translated ones). Any error aborts the build with a clear message and writes
nothing. Unknown item tags produce warnings, not failures.
The page fetches news.json first, then lazily loads the language index and its editions on language switch.
"""
from html import escape
from pathlib import Path
from xml.etree import ElementTree
import hashlib, json, os, re, shutil, sys, tempfile

SITE = os.path.dirname(os.path.abspath(__file__))
DEPLOY = os.path.join(SITE, 'deploy')
LANGS = ['en', 'id', 'vi', 'th']
KNOWN_TAGS = {'物流', '关税', '合规', '平台动态', '政策', '费用', '品牌限制', '平台故障'}
DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')

def key_of(kind, date, title, summary):
    if kind == 'item':
        return f'{date}|{title}'
    return f'{date}|{summary}'

HOME = 'https://asgtg-news-site.vercel.app/'
NAME = '跨境卖家小报'

def shorten(text, limit):
    if len(text) <= limit:
        return text
    prefix = text[:limit - 1]
    if re.match('[A-Za-z0-9]', text[limit - 1]):
        prefix = re.sub('[A-Za-z0-9]+$', '', prefix) or prefix
    return prefix.rstrip() + '…'

def write_page(root, path, title, summary, week, edition, body, schema):
    url = HOME + path
    description = shorten(summary, 150)
    schema.update({
        '@context': 'https://schema.org', 'url': url, 'description': description,
        'inLanguage': 'zh-CN', 'isPartOf': {'@type': 'WebSite', '@id': HOME + '#website', 'url': HOME},
        'publisher': {'@type': 'Organization', '@id': HOME + '#org', 'name': NAME}
    })
    data = json.dumps(schema, ensure_ascii=False).replace('<', r'\u003c')
    title, description = escape(title), escape(description)
    (root / path).write_text(f'''<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}｜{NAME}</title>
<meta name="description" content="{description}">
<link rel="canonical" href="{url}">
<meta property="og:type" content="article">
<meta property="og:site_name" content="{NAME}">
<meta property="og:title" content="{title}">
<meta property="og:description" content="{description}">
<meta property="og:url" content="{url}">
<meta property="og:image" content="{HOME}og-image.png">
<script type="application/ld+json">{data}</script>
<style>
body{{max-width:44rem;margin:auto;padding:2rem 5%;background:#FAF8F5;color:#1C1C1F;font:17px/1.85 system-ui;overflow-wrap:anywhere}}
a{{color:#d93a1e;text-underline-offset:.2em}}
h1,h2{{font-family:serif;line-height:1.45}}
h2 a{{color:inherit}}
article,footer{{border-top:1px solid #ddd6ce;margin-top:2rem;padding-top:1rem}}
small,footer{{font-size:.875rem}}
</style>
</head>
<body>
<header><a href="/">{NAME}</a></header>
<main>{body}</main>
<footer><a href="/{edition}">本期新闻 · {escape(week)}</a></footer>
</body>
</html>
''', encoding='utf-8')

def render_archive(root, editions):
    (root / 'editions').mkdir()
    (root / 'items').mkdir()
    dates, links = {}, []
    lines = [f'# {NAME}', '',
             '> 跨境电商卖家周报，涵盖 Amazon、TikTok Shop、Shopee、Tokopedia、Walmart 等平台的政策、物流、关税与合规动态。提供中文、英语、印尼语、越南语和泰语版本，每周日美东时间 20:00（ET）更新。']
    for ed in editions:
        week = ed['week']
        start = week.split('~')[0].strip()
        edition = f'editions/{start}.html'
        (root / 'items' / start).mkdir()
        links.append(f'<a href="/{edition}">{escape(week)}</a>')
        lines.extend(['', f'## {week}', ''])
        entries = ed['items'] + ed['briefs']
        dates[edition] = max(entry['date'] for entry in entries)
        articles, listing = [], []
        for entry in entries:
            date, summary = entry['date'], entry['summary']
            tag = entry.get('tag')
            title = entry.get('title') or shorten(re.split('[，。；：！？]', summary, 1)[0].strip(), 80)
            digest = hashlib.sha256(entry['_k'].encode()).hexdigest()[:8]
            path = f'items/{start}/{date}-{digest}.html'
            if path in dates:
                raise ValueError(f'duplicate item URL: {path}')
            dates[path] = date
            url = HOME + path
            lines.append(f'- [{title}]({url})')
            listing.append({'@type': 'ListItem', 'position': len(listing) + 1, 'url': url})
            schema = {'@type': 'NewsArticle', 'headline': title, 'datePublished': date, 'mainEntityOfPage': url}
            label = f'<time datetime="{date}">{date}</time>'
            if tag:
                schema['articleSection'] = tag
                label += ' · ' + escape(tag)
            content = f'<small>{label}</small><p>{escape(summary)}</p></article>'
            body = f'<article><h1>{escape(title)}</h1>{content}'
            write_page(root, path, title, summary, week, edition, body, schema)
            articles.append(f'<article><h2><a href="/{path}">{escape(title)}</a></h2>{content}')
        schema = {'@type': 'CollectionPage', 'name': week,
                  'mainEntity': {'@type': 'ItemList', 'itemListElement': listing}}
        body = f'<h1>{escape(week)}</h1>' + '\n'.join(articles)
        write_page(root, edition, week, ' '.join(e['summary'] for e in entries), week, edition, body, schema)

    index = (Path(SITE) / 'index.html').read_text(encoding='utf-8')
    nav = '<nav lang="zh-CN">按期浏览：' + ' '.join(links) + '</nav>'
    (root / 'index.html').write_text(index.replace('<!-- editions -->', nav), encoding='utf-8')
    (root / 'llms.txt').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    sitemap = ElementTree.Element('urlset', xmlns='http://www.sitemaps.org/schemas/sitemap/0.9')
    for path, date in {'': max(dates.values()), **dates}.items():
        node = ElementTree.SubElement(sitemap, 'url')
        ElementTree.SubElement(node, 'loc').text = HOME + path
        ElementTree.SubElement(node, 'lastmod').text = date
    ElementTree.ElementTree(sitemap).write(root / 'sitemap.xml', encoding='utf-8', xml_declaration=True)

def main():
    errors, warnings = [], []
    with open(os.path.join(SITE, 'news.json'), encoding='utf-8') as f:
        news = json.load(f)
    editions = news.get('editions')
    if not isinstance(editions, list):
        print('ERROR: news.json has no editions array', file=sys.stderr)
        return 1
    i18n = {}
    stripped = json.loads(json.dumps(news))  # deep copy
    seen = {}
    for ei, (ed_s, ed) in enumerate(zip(stripped['editions'], editions)):
        week = ed.get('week') or ''
        week_start = week.split('~')[0].strip()
        if not DATE_RE.fullmatch(week_start) or week_start in i18n:
            errors.append(f'edition {ei}: invalid or duplicate week start {week_start!r}')
            continue
        translations = {l: {} for l in LANGS}
        i18n[week_start] = translations
        items = ed.get('items') or []
        briefs = ed.get('briefs') or []
        ed_s['items'] = ed_s.get('items') or []
        for ii, (it_s, it) in enumerate(zip(ed_s['items'], items)):
            where = f'edition {ei} item {ii}'
            date, title = it.get('date'), it.get('title')
            if not date or not DATE_RE.match(str(date)):
                errors.append(f'{where}: missing/invalid date {date!r} (title: {str(title)[:30]})')
                continue
            if not title or not it.get('summary'):
                errors.append(f'{where}: missing title or summary (date: {date})')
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
                        translations[l][k] = {'title': tr[l].get('title', ''), 'summary': tr[l].get('summary', '')}
        new_briefs = []
        for bi, b in enumerate(briefs):
            where = f'edition {ei} brief {bi}'
            if isinstance(b, str):
                b = {'summary': b}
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
                        translations[l][k] = {'title': '', 'summary': tr[l].get('summary', '')}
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
        with open(os.path.join(tmp, 'news.json'), 'w', encoding='utf-8') as f:
            json.dump(stripped, f, ensure_ascii=False, separators=(',', ':'))
        for l in LANGS:
            directory = os.path.join(tmp, 'i18n', l)
            os.makedirs(directory)
            files = {f'{start}.json': edition[l] for start, edition in i18n.items()}
            files['index.json'] = list(files)
            for name, data in files.items():
                with open(os.path.join(directory, name), 'w', encoding='utf-8') as f:
                    json.dump(data, f, ensure_ascii=False, separators=(',', ':'))
        render_archive(Path(tmp), stripped['editions'])
        favicons = [f for f in ('favicon.svg', 'apple-touch-icon.png', 'robots.txt', 'og-image.png')
                    if os.path.exists(os.path.join(SITE, f))]
        for f in favicons:
            shutil.copy(os.path.join(SITE, f), os.path.join(tmp, f))
        for path in Path(tmp).rglob('*'):
            if path.is_file() and path.stat().st_size > 100_000:
                raise ValueError(f'{path.relative_to(tmp)} exceeds 100 KB')
        os.makedirs(DEPLOY, exist_ok=True)
        for name in ('i18n', 'editions', 'items'):
            target = os.path.join(DEPLOY, name)
            if os.path.exists(target):
                os.replace(target, os.path.join(tmp, 'previous-' + name))
            os.replace(os.path.join(tmp, name), target)
        for rel in ['news.json', 'index.html', 'sitemap.xml', 'llms.txt'] + favicons:
            os.replace(os.path.join(tmp, rel), os.path.join(DEPLOY, rel))
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    total = sum(len(ed.get('items') or []) + len(ed.get('briefs') or []) for ed in editions)
    print(f'entries: {total}, keys: {len(seen)}, per-lang translations: ' +
          ', '.join(f'{l}={sum(len(ed[l]) for ed in i18n.values())}' for l in LANGS))
    for root, _, files in os.walk(DEPLOY):
        for fn in sorted(files):
            p = os.path.join(root, fn)
            print(os.path.relpath(p, DEPLOY), os.path.getsize(p), 'bytes')
    return 0

if __name__ == '__main__':
    sys.exit(main())
