from html import escape


class UnsupportedBlock(Exception):
    pass


def _items(block):
    t = block["type"]
    if t not in ("paragraph", "bulleted_list_item"):
        raise UnsupportedBlock(f"Unsupported Notion block type: {t}")
    return t, block[t]["rich_text"]


def _html(items):
    out = []
    for i in items:
        s = escape(i["plain_text"])
        a = i.get("annotations") or {}
        if a.get("bold"):
            s = f"<strong>{s}</strong>"
        if a.get("italic"):
            s = f"<em>{s}</em>"
        if i.get("href"):
            s = f'<a href="{escape(i["href"], quote=True)}">{s}</a>'
        out.append(s)
    return "".join(out)


def _text(items):
    out = []
    for i in items:
        s, href = i["plain_text"], i.get("href")
        out.append(s if not href or s == href else f"{s} ({href})")
    return "".join(out)


def render(blocks):
    """Return (html, text). Raises UnsupportedBlock on anything but paragraphs/bullets."""
    html, text, bullets = [], [], []

    def flush():
        if bullets:
            html.append("<ul>" + "".join(f"<li>{h}</li>" for h, _ in bullets) + "</ul>")
            text.append("\n".join(f"- {t}" for _, t in bullets))
            bullets.clear()

    for b in blocks:
        t, items = _items(b)
        if not "".join(i["plain_text"] for i in items).strip():
            continue
        if t == "bulleted_list_item":
            bullets.append((_html(items), _text(items)))
        else:
            flush()
            html.append(f"<p>{_html(items)}</p>")
            text.append(_text(items))
    flush()
    return "".join(html), "\n\n".join(text)


def links(blocks):
    seen = {}
    for b in blocks:
        _, items = _items(b)
        for i in items:
            if i.get("href"):
                seen[i["href"]] = None
    return list(seen)
