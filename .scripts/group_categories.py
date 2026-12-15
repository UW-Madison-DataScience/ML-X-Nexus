"""Quarto post-render step: group the category filter in listing sidebars.

Quarto lists every category tag in one alphabetical column. This reads the
groups in _category-groups.yml and rewrites each listing page's category list
into titled groups. Groups in SHOW_ALL are listed in full; the others show their
most-used tags, with a "Show all" button for the rest. Groups the left sidebar already covers (HIDDEN) are left
out. "All" stays at the top. Tags missing from the mapping land under "Other".

Quarto's listing script finds categories with the selector
".quarto-listing-category .category", so wrapping them in group elements keeps
filtering, counts and the URL hash working. A short inline script opens the
group that holds the active category when that tag is one of the hidden extras.
"""
import base64
import html
import os
import re
import sys
from urllib.parse import unquote

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MAPPING = os.path.join(ROOT, "_category-groups.yml")
HIDDEN = {"Resource type", "Events and series"}  # covered by the left sidebar; not shown in the filter
SHOW = 22  # tags shown per group before "Show all"
SHOW_ALL = {"Domains and data"}  # groups listed in full, with no "Show all" button

START = re.compile(r'<div class="quarto-listing-category[^"]*">')
ITEM = re.compile(r'\s*<div class="category[^"]*" data-category="([^"]*)">[^<]*<span class="quarto-category-count">[^<]*</span></div>')

OPEN_ACTIVE = """<script>
(function () {
  function setOpen(group, open) {
    group.classList.toggle('show-all', open);
    var b = group.querySelector('.category-toggle');
    if (b) { b.textContent = open ? b.dataset.less : b.dataset.more; }
  }
  document.querySelectorAll('.quarto-listing-category .category-toggle').forEach(function (b) {
    b.addEventListener('click', function () {
      var g = b.closest('.category-group'); setOpen(g, !g.classList.contains('show-all'));
    });
  });
  function showActive() {
    var el = document.querySelector('.quarto-listing-category .category-extra.active');
    if (el) { setOpen(el.closest('.category-group'), true); }
  }
  window.addEventListener('load', showActive);
  window.addEventListener('hashchange', function () { setTimeout(showActive, 0); });
})();
</script>"""


def load_groups(path):
    """Parse the simple 'Group:' / '  - tag' YAML without needing PyYAML."""
    groups, current = [], None
    with open(path, encoding="utf-8") as fh:
        for raw in fh:
            line = raw.split("#", 1)[0].rstrip() if not raw.lstrip().startswith("- ") else raw.rstrip()
            if not line.strip():
                continue
            if not line.startswith(" ") and line.endswith(":"):
                current = (line[:-1].strip(), [])
                groups.append(current)
            elif line.lstrip().startswith("- ") and current:
                current[1].append(line.lstrip()[2:].strip().strip('"'))
    return groups


def decode(cat):
    try:
        return unquote(base64.b64decode(cat).decode("utf-8"))
    except Exception:
        return None


COUNT = re.compile(r'<span class="quarto-category-count">\((\d+)\)</span>')


def regroup(inner, groups):
    items = [(m.group(0).strip(), decode(m.group(1))) for m in ITEM.finditer(inner)]
    if not items:
        return None
    tag_group = {t: g for g, tags in groups for t in tags}
    order = [g for g, _ in groups if g not in HIDDEN]
    buckets = {g: [] for g in order}
    head, other = [], []
    for markup, name in items:
        if name == "":
            head.append(markup)
        elif tag_group.get(name) in HIDDEN:
            continue
        elif name in tag_group:
            buckets[tag_group[name]].append(markup)
        else:
            other.append(markup)
    if other:
        order.append("Other")
        buckets["Other"] = other
    out = list(head)
    for g in order:
        tags = buckets[g]
        if not tags:
            continue
        def count(markup):
            m = COUNT.search(markup)
            return int(m.group(1)) if m else 0
        # the most-used tags stay visible; the rest show after "Show all", in the same alphabetical list
        limit = len(tags) if g in SHOW_ALL else SHOW
        top = {id(t) for t in sorted(tags, key=count, reverse=True)[:limit]}
        body = "".join(t if id(t) in top else t.replace('class="category"', 'class="category category-extra"', 1) for t in tags)
        toggle = (f'<button type="button" class="category-toggle" data-more="Show all {len(tags)}" data-less="Show fewer">Show all {len(tags)}</button>'
                  if len(tags) > limit else "")
        out.append(f'<div class="category-group"><div class="category-group-title">{html.escape(g)}</div>{body}{toggle}</div>')
    return "".join(out)


def main() -> int:
    groups = load_groups(MAPPING)
    out_dir = os.environ.get("QUARTO_PROJECT_OUTPUT_DIR", "_site")
    files = [f for f in os.environ.get("QUARTO_PROJECT_OUTPUT_FILES", "").split("\n") if f.endswith(".html")]
    if not files:
        files = [os.path.join(r, n) for r, _, ns in os.walk(out_dir) for n in ns if n.endswith(".html")]
    changed = 0
    for path in files:
        if not os.path.isfile(path):
            continue
        with open(path, encoding="utf-8") as fh:
            page = fh.read()
        if "quarto-listing-category" not in page or "category-group" in page:
            continue
        m = START.search(page)
        if not m:
            continue
        pos = m.end()
        while True:  # the category items run back to back after the container's opening tag
            it = ITEM.match(page, pos)
            if not it:
                break
            pos = it.end()
        new_inner = regroup(page[m.end():pos], groups)
        if new_inner is None:
            continue
        page = page[: m.end()] + new_inner + page[pos:]
        page = page.replace("</body>", OPEN_ACTIVE + "\n</body>", 1)
        with open(path, "w", encoding="utf-8") as fh:
            fh.write(page)
        changed += 1
    shown = [g for g, _ in groups if g not in HIDDEN]
    print(f"group_categories: {len(shown)} groups shown ({', '.join(shown)}); regrouped {changed} listing page(s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
