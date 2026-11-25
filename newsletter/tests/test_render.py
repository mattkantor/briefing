import pytest

from newsletter.render import UnsupportedBlock, links, render


def rt(text, href=None, **ann):
    return {"plain_text": text, "href": href, "annotations": ann}


def para(*items):
    return {"type": "paragraph", "paragraph": {"rich_text": list(items)}}


def bullet(*items):
    return {"type": "bulleted_list_item", "bulleted_list_item": {"rich_text": list(items)}}


def test_paragraph_bold_italic_link():
    html, text = render([para(rt("hi", bold=True), rt(" there", italic=True), rt("x", "https://x.com"))])
    assert "<p>" in html and "<strong>hi</strong>" in html and "<em> there</em>" in html
    assert '<a href="https://x.com">x</a>' in html
    assert "x (https://x.com)" in text


def test_bulleted_list_grouped():
    html, text = render([bullet(rt("a")), bullet(rt("b")), para(rt("p"))])
    assert html.count("<ul>") == 1 and "<li>a</li><li>b</li>" in html
    assert text == "- a\n- b\n\np"


def test_html_escaped():
    html, _ = render([para(rt("<script>"))])
    assert "&lt;script&gt;" in html and "<script>" not in html


def test_unsupported_block_raises():
    with pytest.raises(UnsupportedBlock, match="heading_2"):
        render([{"type": "heading_2", "heading_2": {"rich_text": []}}])


def test_empty_paragraphs_dropped():
    html, text = render([para(), para(rt("  ")), para(rt("a"))])
    assert html == "<p>a</p>" and text == "a"


def test_links_extracted():
    blocks = [para(rt("a", "https://a.com")), bullet(rt("b", "https://b.com"), rt("c", "https://a.com"))]
    assert links(blocks) == ["https://a.com", "https://b.com"]


def test_children_raise():
    b = bullet(rt("a"))
    b["has_children"] = True
    with pytest.raises(UnsupportedBlock, match="children"):
        render([b])


@pytest.mark.parametrize("ann", ["code", "strikethrough", "underline"])
def test_unsupported_annotation_raises(ann):
    with pytest.raises(UnsupportedBlock, match=ann):
        render([para(rt("a", **{ann: True}))])


def test_mention_raises():
    with pytest.raises(UnsupportedBlock, match="mention"):
        render([para({**rt("a"), "type": "mention"})])


def test_soft_break():
    html, text = render([para(rt("a\nb"))])
    assert html == "<p>a<br>b</p>" and text == "a\nb"
