"""Takes down published reviews seven days after they first went up.

Each reviews/*.html page is dated by the commit that first added it. Once that is
more than seven days ago, the page is replaced with a short "this review has
expired" note, so the link still works but the review itself is gone from the
site. (It stays in the repository's history.)

Run from the repository root: python3 scripts/expire-reviews.py
"""
import glob
import subprocess
import sys
import time

DAYS = 7
MARKER = '<meta name="review-expired" content="yes">'

EXPIRED_PAGE = """<!DOCTYPE html>
<html lang="en-GB">
<head>
<meta charset="UTF-8">
""" + MARKER + """
<meta name="robots" content="noindex, nofollow">
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Review expired - Penelope Saint-George</title>
<link rel="icon" href="/favicon.ico" sizes="any">
<link rel="icon" href="/favicon.svg" type="image/svg+xml">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>
<link href="https://fonts.googleapis.com/css2?family=Jost:wght@300;400&display=swap" rel="stylesheet">
<style>
  :root { --paper: #fff9f5; --ink: #1a1814; --mid: #5c574f; --accent: #c8553d; }
  @media (prefers-color-scheme: dark) { :root { --paper: #1f1e1d; --ink: #f3ede6; --mid: #b9b2a8; --accent: #e88a74; } }
  body { margin: 0; min-height: 100vh; display: grid; place-items: center; background: var(--paper); color: var(--ink);
         font-family: 'Jost', system-ui, sans-serif; font-weight: 300; line-height: 1.7; padding: 0 16px; }
  main { max-width: 34rem; text-align: center; }
  h1 { font-family: Georgia, 'Times New Roman', serif; font-weight: 400; font-size: clamp(1.8rem, 5vw, 2.6rem); line-height: 1.2; margin: 0 0 1rem; }
  p { color: var(--mid); font-size: 1.05rem; margin: 0 0 1rem; }
  a { color: var(--accent); }
</style>
</head>
<body>
<main>
  <h1>This review has expired</h1>
  <p>Reviews stay up for seven days.</p>
  <p>For a full website review, and if you&rsquo;d like help rewriting, <a href="/#contact">get in touch</a>.</p>
</main>
</body>
</html>
"""


def first_published(path):
    out = subprocess.run(
        ['git', 'log', '--diff-filter=A', '--follow', '--format=%ct', '--', path],
        capture_output=True, text=True, check=True,
    ).stdout.split()
    return int(out[-1]) if out else None


def main():
    now = time.time()
    expired = []
    for path in sorted(glob.glob('reviews/*.html')):
        with open(path, encoding='utf-8') as f:
            if MARKER in f.read():
                continue
        added = first_published(path)
        if added is None or now - added <= DAYS * 86400:
            continue
        with open(path, 'w', encoding='utf-8') as f:
            f.write(EXPIRED_PAGE)
        expired.append(path)
    for path in expired:
        print('expired', path)
    if not expired:
        print('nothing to expire')
    return 0


if __name__ == '__main__':
    sys.exit(main())
