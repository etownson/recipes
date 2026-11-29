"""Convert downloaded WordPress JSON into Markdown recipe files.
Usage: python3 -I build.py <project_dir>
"""
import html, json, os, re, sys
from html.parser import HTMLParser

root = sys.argv[1]
raw = os.path.join(root, "raw")
load = lambda n: json.load(open(os.path.join(raw, n)))
posts, cats, tags = load("posts.json"), load("categories.json"), load("tags.json")
media = load("media.json")
recipes = {r["id"]: r["recipe"] for r in load("wprm_recipes.json")}
cat_name = {c["id"]: html.unescape(c["name"]) for c in cats}
tag_name = {t["id"]: html.unescape(t["name"]) for t in tags}

# map remote image URL (any size variant / CDN form) -> local path
def norm(u):
    u = re.sub(r"^https?://i\d\.wp\.com/", "https://", u.split("?")[0])
    u = re.sub(r"-\d+x\d+(\.\w+)$", r"\1", u)
    return u
local_img = {}
for m in media:
    src = m["source_url"]
    rel = "images/" + src.split("/wp-content/uploads/")[-1]
    local_img[norm(src)] = rel
def img_ref(u, depth="../"):
    rel = local_img.get(norm(u))
    return depth + rel if rel else u


class MD(HTMLParser):
    SKIP = {"script", "style", "svg", "noscript", "button", "form"}
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.out, self.skip, self.list, self.href = [], 0, [], None
    def nl(self, n=2):
        self.out.append("\n" * n)
    def handle_starttag(self, t, a):
        a = dict(a)
        if t in self.SKIP: self.skip += 1; return
        if self.skip: return
        if re.fullmatch(r"h[1-6]", t): self.nl(); self.out.append("#" * max(int(t[1]), 2) + " ")
        elif t == "p": self.nl()
        elif t == "br": self.out.append("  \n")
        elif t in ("ul", "ol"): self.list.append([t, 0]); self.nl(1)
        elif t == "li":
            l = self.list[-1] if self.list else ["ul", 0]
            l[1] += 1
            self.out.append("\n" + "  " * (len(self.list) - 1) + ("%d. " % l[1] if l[0] == "ol" else "- "))
        elif t in ("strong", "b"): self.out.append("**")
        elif t in ("em", "i"): self.out.append("*")
        elif t == "a": self.href = a.get("href"); self.out.append("[")
        elif t == "img":
            src = a.get("data-orig-file") or a.get("data-src") or a.get("src") or ""
            if src and not src.startswith("data:"):
                self.nl(); self.out.append("![%s](%s)" % (a.get("alt") or "", img_ref(src))); self.nl()
        elif t == "blockquote": self.nl(); self.out.append("> ")
    def handle_endtag(self, t):
        if t in self.SKIP: self.skip -= 1; return
        if self.skip: return
        if t in ("ul", "ol") and self.list: self.list.pop(); self.nl()
        elif t in ("strong", "b"): self.out.append("**")
        elif t in ("em", "i"): self.out.append("*")
        elif t == "a":
            h = self.href or ""
            self.out.append("](%s)" % h if h else "]")
        elif re.fullmatch(r"h[1-6]|p|div|figure", t): self.nl()
    def handle_data(self, d):
        if not self.skip: self.out.append(re.sub(r"\s+", " ", d))
    def text(self):
        s = "".join(self.out)
        s = re.sub(r"\[([^\]]*)\]\(\)", r"\1", s)
        s = re.sub(r"\*\*\s*\*\*", "", s)
        s = re.sub(r"[ \t]+\n", "\n", s)
        s = re.sub(r"\n{3,}", "\n\n", s)
        return s.strip()

def to_md(h):
    p = MD(); p.feed(h); return p.text()

def strip_wprm(h):
    """Remove WP Recipe Maker card markup (rendered from structured data instead)."""
    start = h.find('<div id="recipe"></div>')
    if start < 0:
        start = h.find('<div id="wprm-recipe-container')
    if start < 0: return h, ""
    # walk balanced divs from the container
    i = h.find("<div", start + (23 if h.startswith('<div id="recipe"></div>', start) else 0))
    depth, j = 0, i
    for m in re.finditer(r"<(/?)div\b", h[i:]):
        depth += -1 if m.group(1) else 1
        if depth == 0:
            j = i + m.end(); j = h.find(">", j) + 1; break
    return h[:start], h[j:]

def fmt_time(m):
    m = int(m or 0)
    if not m: return ""
    h, mm = divmod(m, 60)
    return " ".join(x for x in (f"{h} hr" if h else "", f"{mm} min" if mm else "") if x)

def render_recipe(r):
    o = [f"## {html.unescape(r['name'])}"]
    if r.get("image_url"): o.append(f"![{html.unescape(r['name'])}]({img_ref(r['image_url'])})")
    if r.get("summary"): o.append(to_md(r["summary"]))
    meta = []
    for k, lbl in (("prep_time", "Prep"), ("cook_time", "Cook"), ("custom_time", r.get("custom_time_label") or "Other"), ("total_time", "Total")):
        t = fmt_time(r.get(k))
        if t: meta.append(f"**{lbl}:** {t}")
    if r.get("servings"): meta.append(f"**Servings:** {r['servings']} {r.get('servings_unit','')}".strip())
    for tax, lbl in (("course", "Course"), ("cuisine", "Cuisine"), ("keyword", "Keywords")):
        terms = (r.get("tags") or {}).get(tax) or []
        if terms: meta.append(f"**{lbl}:** " + ", ".join(html.unescape(t["name"]) for t in terms))
    if meta: o.append("  \n".join(meta))
    if r.get("equipment"):
        o.append("### Equipment\n\n" + "\n".join("- " + html.unescape(e["name"]) for e in r["equipment"]))
    if r.get("ingredients"):
        s = ["### Ingredients"]
        for g in r["ingredients"]:
            if g.get("name"): s.append(f"#### {to_md(g['name'])}")
            lines = []
            for ing in g["ingredients"]:
                parts = [ing.get("amount", ""), ing.get("unit", ""), ing.get("name", "")]
                line = " ".join(to_md(p) for p in parts if p)
                if ing.get("notes"): n = to_md(ing['notes']).strip("() "); line += f" *({n})*"
                lines.append("- " + line)
            s.append("\n".join(lines))
        o.append("\n\n".join(s))
    if r.get("instructions"):
        s = ["### Instructions"]
        for g in r["instructions"]:
            if g.get("name"): s.append(f"#### {to_md(g['name'])}")
            lines = []
            for n, st in enumerate(g["instructions"], 1):
                lines.append(f"{n}. " + to_md(st.get("text", "")).replace("\n\n", "\n   "))
                if st.get("image_url"): lines.append(f"   ![]({img_ref(st['image_url'])})")
            s.append("\n".join(lines))
        o.append("\n\n".join(s))
    if r.get("notes"): o.append("### Notes\n\n" + to_md(r["notes"]))
    nut = {k: v for k, v in (r.get("nutrition") or {}).items() if v not in ("", None, 0, "0") and k != "serving_unit"}
    if nut: o.append("### Nutrition\n\n" + "\n".join(f"- {k.replace('_',' ').title()}: {v}" for k, v in nut.items()))
    return "\n\n".join(o)

out = os.path.join(root, "recipes")
os.makedirs(out, exist_ok=True)
index = []
by_parent = {}
for rid, r in recipes.items():
    by_parent.setdefault(r.get("parent_post_id"), []).append(r)
for p in sorted(posts, key=lambda p: p["date"]):
    title = html.unescape(p["title"]["rendered"])
    content = p["content"]["rendered"]
    ids = [int(x) for x in re.findall(r'data-recipe-id="(\d+)"', content)]
    rs = [recipes[i] for i in dict.fromkeys(ids) if i in recipes] or by_parent.get(p["id"], [])
    before, after = strip_wprm(content) if rs else (content, "")
    cs = [cat_name.get(c, str(c)) for c in p["categories"]]
    ts = [tag_name.get(t, str(t)) for t in p["tags"]]
    fm = ["---", f'title: "{title}"', f"date: {p['date'][:10]}", f"original_url: {p['link']}",
          f"categories: [{', '.join(cs)}]"]
    if ts: fm.append(f"tags: [{', '.join(ts)}]")
    fm.append("---")
    body = [f"# {title}"]
    fid = p.get("featured_media")
    fm_m = next((m for m in media if m["id"] == fid), None)
    if fm_m: body.append(f"![{title}]({img_ref(fm_m['source_url'])})")
    if before.strip(): body.append(to_md(before))
    for r in rs: body.append(render_recipe(r))
    if after.strip(): body.append(to_md(after))
    fn = f"{p['date'][:10]}-{p['slug']}.md"
    open(os.path.join(out, fn), "w").write("\n".join(fm) + "\n\n" + "\n\n".join(b for b in body if b) + "\n")
    index.append((p["date"][:10], title, fn, cs, bool(rs)))

with open(os.path.join(root, "README.md"), "w") as f:
    f.write("# Surefire Vegan recipes\n\nArchived from https://surefirevegan.com on 2026-11-29.\n\n"
            "- `recipes/` — one Markdown file per post\n- `images/` — all uploaded media\n"
            "- `pages/` — About / Contact / Subscribe pages\n- `html/` — full rendered post HTML (backup)\n"
            "- `raw/` — original WordPress REST API JSON (posts, structured WPRM recipes, media, taxonomies)\n\n"
            "| Date | Recipe | Categories |\n|---|---|---|\n")
    for d, t, fn, cs, _ in reversed(index):
        f.write(f"| {d} | [{t}](recipes/{fn}) | {', '.join(cs)} |\n")

pd = os.path.join(root, "pages"); os.makedirs(pd, exist_ok=True)
for pg in load("pages.json"):
    t = html.unescape(pg["title"]["rendered"])
    open(os.path.join(pd, pg["slug"] + ".md"), "w").write(f"# {t}\n\n" + to_md(pg["content"]["rendered"]) + "\n")
print("wrote", len(index), "recipes;", sum(1 for x in index if x[4]), "with structured recipe cards")
