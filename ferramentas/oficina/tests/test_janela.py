import janela_app


def test_documento_embute_css_e_js():
    doc = janela_app.documento()
    assert "<!--STYLE-->" not in doc and "<!--SCRIPTS-->" not in doc
    assert "<style>" in doc and "pywebviewready" in doc
    assert "http://" not in doc and "https://" not in doc
