def test_register_fonts_returns_saira_families(qapp):
    from backend.dash.fonts import register_fonts
    fams = register_fonts(str(__import__("tests.conftest", fromlist=["REPO"]).REPO))
    assert "Saira" in fams
    assert "Saira Condensed" in fams
    assert any(f.startswith("Saira Condensed") and "SemiBold" in f for f in fams)
