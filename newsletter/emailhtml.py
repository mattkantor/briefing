"""The letter's HTML: cleaned to an email-safe allowlist, then rendered for email (inline styles) or plain text.

stdlib only. The editor (TipTap) and Claude's draft both produce HTML; nothing reaches an inbox without clean().
"""
import hashlib
from html import escape
from html.parser import HTMLParser

INLINE = {"strong", "b", "em", "i", "a"}
BLOCK = {"p", "h2", "h3", "ul", "ol", "li", "blockquote"}
VOID = {"br", "img"}
DROP = {"script", "style", "iframe", "object", "head", "title", "template", "noscript"}  # content too
HTML_VOID = {"area", "base", "col", "embed", "hr", "input", "link", "meta", "param", "source", "track", "wbr"}  # no end tag
SCHEMES = {"a": ("http://", "https://", "mailto:"), "img": ("https://",)}


class _Tree(HTMLParser):
    """Parses into nested [tag, attrs, children]; text is a str. Unknown tags are unwrapped."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = ["", {}, []]
        self.stack = [("", self.root)]  # (source tag, node); an unwrapped tag shares its parent's node
        self.drop = 0

    def handle_starttag(self, tag, attrs):
        if self.drop or tag in DROP:
            self.drop += tag in DROP
            return
        a = dict(attrs)
        if tag == "div" and "data-callout" in a:
            node = ["callout", {}, []]
        elif tag in INLINE | BLOCK | VOID:
            node = [tag, _attrs(tag, a), []]
            if tag in SCHEMES and node[1] is None:  # bad link: keep the text; bad image: drop it
                if tag == "img":
                    return
                node = None
        else:
            node = None
        parent = self.stack[-1][1]
        if node is None:
            if tag not in VOID | HTML_VOID:
                self.stack.append((tag, parent))  # unwrap: children go to the parent
            return
        parent[2].append(node)
        if tag not in VOID:
            self.stack.append((tag, node))

    def handle_startendtag(self, tag, attrs):
        if tag in DROP:  # <script/>: nothing inside, nothing to skip
            return
        self.handle_starttag(tag, attrs)
        if tag not in VOID and not self.drop:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if self.drop:
            self.drop -= tag in DROP
            return
        for i in range(len(self.stack) - 1, 0, -1):  # close the nearest matching open tag; stray ends are ignored
            if self.stack[i][0] == tag:
                del self.stack[i:]
                return

    def handle_data(self, data):
        if not self.drop:
            self.stack[-1][1][2].append(data)


def _attrs(tag, a):
    if tag == "a":
        href = (a.get("href") or "").strip()
        return {"href": href} if href.lower().startswith(SCHEMES["a"]) else None
    if tag == "img":
        src = (a.get("src") or "").strip()
        return {"src": src, "alt": a.get("alt") or ""} if src.lower().startswith(SCHEMES["img"]) else None
    return {}


def _parse(html):
    t = _Tree()
    t.feed(html or "")
    t.close()
    return t.root[2]


def _html(nodes, styled):
    out = []
    for n in nodes:
        if isinstance(n, str):
            out.append(escape(n, quote=False))
            continue
        tag, attrs, kids = n
        inner = _html(kids, styled)
        if tag == "callout":
            out.append(f'<table role="presentation" width="100%" cellpadding="0" cellspacing="0" style="margin:16px 0">'
                       f'<tr><td style="background:#f1f5f9;border-left:4px solid #2563eb;padding:12px 16px">{inner}</td></tr></table>'
                       if styled else f'<div data-callout="">{inner}</div>')
        elif tag == "br":
            out.append("<br>")
        elif tag == "img":
            style = ' style="max-width:100%;height:auto;display:block;margin:16px 0;border:0"' if styled else ""
            out.append(f'<img src="{escape(attrs["src"])}" alt="{escape(attrs["alt"])}"{style}>')
        elif tag == "a":
            out.append(f'<a href="{escape(attrs["href"])}">{inner}</a>')
        elif tag == "blockquote" and styled:
            out.append(f'<blockquote style="margin:16px 0;padding:0 0 0 12px;border-left:3px solid #cbd5e1;color:#475569">{inner}</blockquote>')
        else:
            out.append(f"<{tag}>{inner}</{tag}>")
    return "".join(out)


def clean(html):
    """Only the allowlisted tags and attributes; everything else unwrapped (text kept) or dropped."""
    return _html(_parse(html), styled=False)


def to_email(html):
    """Clean HTML with the inline styles email clients need (callout as a table)."""
    return _html(_parse(html), styled=True)


def _inline(nodes):
    out = []
    for n in nodes:
        if isinstance(n, str):
            out.append(n)
        elif n[0] == "br":
            out.append("\n")
        elif n[0] == "a":
            t = _inline(n[2])
            out.append(t if t.strip() == n[1]["href"] else f"{t} ({n[1]['href']})")
        elif n[0] == "img":
            out.append(f"[image: {n[1]['alt']}]")
        else:
            out.append(_inline(n[2]))
    return "".join(out)


def _blocks(nodes):
    """Plain-text blocks; inline runs between blocks become their own block."""
    out, run = [], []

    def flush():
        if "".join(_inline(run)).strip():
            out.append(_inline(run).strip())
        run.clear()

    for n in nodes:
        if isinstance(n, str) or n[0] in INLINE or n[0] == "br":
            run.append(n)
            continue
        flush()
        tag, _, kids = n
        if tag in ("ul", "ol"):
            items = [k for k in kids if not isinstance(k, str) and k[0] == "li"]
            out.append("\n".join(f"{f'{i}.' if tag == 'ol' else '-'} {' '.join(_blocks(k[2]))}" for i, k in enumerate(items, 1)))
        elif tag in ("blockquote", "callout", "li"):
            out.extend(_blocks(kids))
        elif tag == "img":
            out.append(_inline([n]))
        else:
            t = _inline(kids).strip()
            if t:
                out.append(t)
    flush()
    return out


def to_text(html):
    return "\n\n".join(_blocks(_parse(html)))


def links(html):
    seen = {}

    def walk(nodes):
        for n in nodes:
            if not isinstance(n, str):
                if n[0] == "a":
                    seen[n[1]["href"]] = None
                walk(n[2])
    walk(_parse(html))
    return list(seen)


def fingerprint(body, subject, preview):
    """What the reader gets, as one hash: a test counts only while this is unchanged."""
    return hashlib.sha256("\0".join((body, subject, preview)).encode()).hexdigest()
