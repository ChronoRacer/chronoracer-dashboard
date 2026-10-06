def test_defaults_and_roundtrip(tmp_repo):
    from backend.dash.ui_settings import load_ui_settings, save_ui_settings
    assert load_ui_settings() == {"night": False}
    save_ui_settings({"night": True})
    assert load_ui_settings()["night"] is True
