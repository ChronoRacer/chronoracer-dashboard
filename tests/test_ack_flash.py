from backend.dash.ack_flash import AckFlash


def test_inactive_before_any_trigger():
    af = AckFlash()
    assert af.active(1000.0) is False


def test_active_immediately_after_trigger():
    af = AckFlash(duration=1.2)
    af.trigger(1000.0)
    assert af.active(1000.0) is True


def test_active_within_window():
    af = AckFlash(duration=1.2)
    af.trigger(1000.0)
    assert af.active(1001.1) is True


def test_inactive_at_and_after_window_end():
    af = AckFlash(duration=1.2)
    af.trigger(1000.0)
    assert af.active(1001.2) is False
    assert af.active(1002.0) is False


def test_default_duration_is_1_2_seconds():
    af = AckFlash()
    af.trigger(0.0)
    assert af.active(1.19) is True
    assert af.active(1.2) is False


def test_retrigger_resets_the_window():
    af = AckFlash(duration=1.2)
    af.trigger(1000.0)
    af.trigger(1000.5)
    assert af.active(1001.5) is True    # 1.0 s after the second trigger
    assert af.active(1001.71) is False  # 1.21 s after the second trigger
