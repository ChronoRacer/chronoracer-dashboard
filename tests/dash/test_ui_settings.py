def test_defaults_and_roundtrip(tmp_repo):
    from backend.dash.ui_settings import load_ui_settings, save_ui_settings
    assert load_ui_settings() == {"night": False}
    save_ui_settings({"night": True})
    assert load_ui_settings()["night"] is True


def test_path_can_be_given(tmp_repo):
    from backend.dash.ui_settings import load_ui_settings, save_ui_settings
    p = tmp_repo / "state" / "ui_settings.json"
    p.parent.mkdir()
    save_ui_settings({"night": True}, path=str(p))
    assert load_ui_settings(path=str(p))["night"] is True
    assert not (tmp_repo / "ui_settings.json").exists()
