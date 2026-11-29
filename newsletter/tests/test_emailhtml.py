from newsletter import emailhtml as eh


def test_clean_keeps_allowlist():
    h = ('<p><strong>a</strong> <em>b</em> <a href="https://x">l</a></p><h2>H</h2><ul><li>i</li></ul><ol><li>o</li></ol>'
         '<blockquote><p>q</p></blockquote><div data-callout=""><p>c</p></div><img src="https://i/x.png" alt="x"><p>a<br>b</p>')
    assert eh.clean(h) == h


def test_clean_strips_dangerous():
    h = ('<script>alert(1)</script><style>p{}</style><p onclick="x()">t <a href="javascript:x()">j</a> '
         '<a href="mailto:m@x.co">m</a> <span style="color:red">s</span></p><img src="http://i/x.png"><iframe src="https://x"></iframe>')
    out = eh.clean(h)
    assert out == '<p>t j <a href="mailto:m@x.co">m</a> s</p>'


def test_clean_escapes_text_and_attrs():
    assert eh.clean('<p>a &lt;b&gt; &amp; "q"</p>') == '<p>a &lt;b&gt; &amp; "q"</p>'
    assert eh.clean('<a href="https://x?a=1&amp;b=&quot;2">l</a>') == '<a href="https://x?a=1&amp;b=&quot;2">l</a>'


def test_to_email_inlines_styles():
    out = eh.to_email('<div data-callout><p>c</p></div><img src="https://i/x.png" alt="x"><blockquote><p>q</p></blockquote>')
    assert '<table role="presentation"' in out and "background" in out and "<p" in out
    assert "max-width:100%" in out and "border-left" in out
    assert "data-callout" not in out


def test_to_text():
    assert eh.to_text('<p>Hi <a href="https://x">there</a></p><ul><li>a</li><li>b</li></ul>') == "Hi there (https://x)\n\n- a\n- b"
    assert eh.to_text('<p><a href="https://x">https://x</a></p>') == "https://x"
    assert eh.to_text('<p>a</p><img src="https://i/x.png" alt="chart"><p>b<br>c</p>') == "a\n\n[image: chart]\n\nb\nc"
    assert eh.to_text('<div data-callout><p>Note</p></div><ol><li>x</li></ol>') == "Note\n\n1. x"


def test_links():
    assert eh.links('<p><a href="https://a">1</a><a href="https://b">2</a><a href="https://a">3</a></p>') == ["https://a", "https://b"]


def test_fingerprint():
    assert len(eh.fingerprint("b", "s", "p")) == 64
    assert eh.fingerprint("b", "s", "p") != eh.fingerprint("b", "s", "q")


def test_clean_drop_nested_and_stray_ends():
    assert eh.clean("<object><b>x</b></object><p>ok</p>") == "<p>ok</p>"
    assert eh.clean("<p>a</span>b</p><p>c</p>") == "<p>ab</p><p>c</p>"


def test_clean_self_closing_and_void_dropped_tags_keep_the_rest():
    assert eh.clean("<p>a</p><script/><p>b</p>") == "<p>a</p><p>b</p>"
    assert eh.clean('<p>a</p><embed src="x"><p>b</p>') == "<p>a</p><p>b</p>"
