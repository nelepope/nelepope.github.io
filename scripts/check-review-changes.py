"""Checks whether reviewed sites have changed their pages since Pen's review.

For every reviews/*.html page, this finds the review's content (going back through
the repository's history for reviews that have since expired), opens the site's
live page, and looks for each line the review quoted. A quoted line that has gone
is a sign the site acted on that point.

It only catches changes to lines the review quoted word for word. Sites behind a
bot check ("Just a moment...") can't be read this way; they are listed at the end
to check in a browser.

The report is printed and saved to .scratch/review-changes.md. Each run remembers
what it found in .scratch/review-changes.json, so the next run can mark what is
new since then.

Run from the repository root: python3 scripts/check-review-changes.py
Check only some sites:        python3 scripts/check-review-changes.py sartoro clapoti
"""
import datetime
import glob
import html
import json
import os
import re
import subprocess
import sys

REPORT = '.scratch/review-changes.md'
MEMORY = '.scratch/review-changes.json'
UA = ('Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 '
      '(KHTML, like Gecko) Chrome/130.0 Safari/537.36')


def git(*args):
    return subprocess.run(['git', *args], capture_output=True, text=True).stdout


def load_review(path):
    """The review's content and the date it went up, from the newest version that has it."""
    commits = [line.split() for line in git('log', '--format=%H %ad', '--date=short', '--', path).splitlines() if line]
    if not commits:
        return None, None
    published = commits[-1][1]
    for sha, _ in commits:
        page = git('show', f'{sha}:{path}')
        m = re.search(r'id="bakedReview">(.*?)</script>', page, re.S)
        if m:
            return json.loads(m.group(1)), published
    return None, published


def tidy(text):
    text = html.unescape(text)
    for a, b in [('’', "'"), ('‘', "'"), ('“', '"'), ('”', '"'),
                 ('–', '-'), ('—', '-'), ('\xa0', ' '), ('​', '')]:
        text = text.replace(a, b)
    text = re.sub(r'\s+[\u2022\u00b7|]\s+', ' - ', text)  # bullets and bars read as dashes
    return re.sub(r'\s+', ' ', text).strip()


def fetch(url):
    """The page's readable text (with its title, meta tags and image alt text) and its full
    source, or None and why not. Uses curl, which more sites let through than Python's own fetcher."""
    # Some servers turn away a full browser name from something that isn't a browser,
    # and some drop the newer HTTP/2 connection, so fall back to plainer requests.
    for agent, extra in ((UA, []), ('Mozilla/5.0', []), ('Mozilla/5.0', ['--http1.1'])):
        r = subprocess.run(['curl', '-sL', *extra, '--max-time', '30', '-A', agent,
                            '-H', 'Accept-Language: en-GB,en;q=0.9', '-w', '\\n%{http_code}', url],
                           capture_output=True)
        raw, _, code = r.stdout.decode('utf-8', errors='ignore').rpartition('\n')
        if not r.returncode and code != '000':
            break
    if r.returncode or code == '000':
        return None, None, 'unreachable (the site did not answer)'
    if 'Just a moment' in raw[:3000] or code in ('403', '429', '503'):
        return None, None, 'blocked by a bot check'
    if not code.startswith('2'):
        return None, None, f'error {code}'
    extras = re.findall(r'<title[^>]*>(.*?)</title>', raw, re.S | re.I)
    extras += re.findall(r'<meta[^>]+content="([^"]*)"', raw, re.I)
    extras += re.findall(r'\balt="([^"]*)"', raw, re.I)
    body = re.sub(r'<(script|style|noscript)[^>]*>.*?</\1>', ' ', raw, flags=re.S | re.I)
    body = re.sub(r'<[^>]+>', ' ', body)
    return tidy(body + ' ' + ' '.join(extras)), tidy(raw.replace('\\/', '/')), None


def status(quote, text, source):
    """'still', 'case' (there, but in different capitals) or 'gone'. A line found only in
    the page's code (say, an Instagram feed built by a script) counts as still there."""
    q = tidy(quote).strip('"\' ').rstrip('.').strip()
    parts = [p.strip() for p in re.split(r'\s+/\s+|/(?=[A-Z])', q) if p.strip()] or [q]
    if all(p in text for p in parts):
        return 'still'
    low = text.lower()
    if all(p.lower() in low for p in parts):
        return 'case'
    if all(p.lower() in source.lower() for p in parts):
        return 'still'
    return 'gone'


def main():
    only = set(sys.argv[1:])
    before = json.load(open(MEMORY)) if os.path.exists(MEMORY) else {}
    now = {}
    changed, unchanged, unread = [], [], []

    for path in sorted(glob.glob('reviews/*.html')):
        name = os.path.basename(path)[:-5]
        if only and name not in only:
            continue
        review, published = load_review(path)
        if not review:
            continue
        url = review.get('homePage', '')
        print(f'Checking {name} ...', file=sys.stderr)
        text, source, why = fetch(url)
        if text is None:
            unread.append((name, url, published, why))
            continue

        lines = []
        for kind in ('issues', 'smallFixes'):
            for item in review.get(kind, []):
                quote = (item.get('quote') or '').strip()
                if not quote:
                    continue
                st = status(quote, text, source)
                if st == 'gone' and item.get('noImage'):
                    continue  # a note Pen added herself; its "quote" may be a label, not page text
                note = (item.get('title') or item.get('note') or '').strip().split('\n')[0]
                lines.append({'kind': kind, 'quote': quote, 'note': note, 'status': st})
        gone = [l for l in lines if l['status'] == 'gone']
        case = [l for l in lines if l['status'] == 'case' and 'capital' in l['note'].lower()]
        now[name] = [l['quote'] for l in gone]
        entry = (name, url, published, lines, gone, case, set(before.get(name, [])))
        (changed if gone or case else unchanged).append(entry)

    today = datetime.date.today().isoformat()
    out = [f'# Have reviewed sites changed? ({today})', '',
           'A quoted line that has gone is a sign the site acted on that point. '
           'A banner or sale line can also change for its own reasons, so check those.', '']
    if changed:
        out += ['## Changed', '']
        for name, url, published, lines, gone, case, seen in changed:
            out.append(f'### {name} - {len(gone)} of {len(lines)} quoted lines gone (reviewed {published})')
            out.append(url)
            for l in gone:
                label = 'quick fix' if l['kind'] == 'smallFixes' else 'issue'
                new = '' if l['quote'] in seen or not before else ' **(new since last check)**'
                out.append(f'- Gone ({label}){new}: "{l["quote"][:120]}" - {l["note"][:140]}')
            for l in case:
                out.append(f'- Capitals differ, may be fixed: "{l["quote"][:120]}" - {l["note"][:140]}')
            out.append('')
    if unchanged:
        out += ['## No change to quoted lines', '']
        out += [f'- {name} (reviewed {published}, {len(lines)} quoted lines)' for name, _, published, lines, *_ in unchanged]
        out.append('')
    if unread:
        out += ['## Could not read - check in a browser', '']
        out += [f'- {name} (reviewed {published}): {why} - {url}' for name, url, published, why in unread]
        out.append('')

    report = '\n'.join(out)
    print(report)
    os.makedirs('.scratch', exist_ok=True)
    open(REPORT, 'w').write(report)
    if not only:
        json.dump(now, open(MEMORY, 'w'), indent=1)
    print(f'\nSaved to {REPORT}', file=sys.stderr)


if __name__ == '__main__':
    main()
