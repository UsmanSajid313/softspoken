import pytest

from softspoken.hotkey import VK_ESCAPE, Gesture, parse_hotkey

LCTRL, RCTRL, LWIN, RWIN, VK_C, F9, SPACE, LSHIFT = 0xA2, 0xA3, 0x5B, 0x5C, 0x43, 0x78, 0x20, 0xA0


def make(hotkey="ctrl+win", busy=False):
    state = {"busy": busy}
    return Gesture(hotkey, 350, lambda: state["busy"]), state


def acts(g, vk, down, t):
    return g.on_key(vk, down, t).actions


def test_hold_then_release_stops():
    g, _ = make()
    assert acts(g, LCTRL, True, 0.0) == ()
    assert acts(g, LWIN, True, 0.05) == ("start",)
    assert acts(g, LWIN, True, 0.10) == ()  # auto-repeat
    assert acts(g, LCTRL, False, 1.0) == ("stop",)
    assert acts(g, LWIN, False, 1.05) == ()
    # fully reset: can start again
    acts(g, RCTRL, True, 2.0)
    assert acts(g, RWIN, True, 2.0) == ("start",)


def test_tap_is_hands_free_then_second_press_stops():
    g, st = make()
    acts(g, LCTRL, True, 0.0)
    assert acts(g, LWIN, True, 0.0) == ("start",)
    assert acts(g, LWIN, False, 0.1) == ("hands_free",)
    acts(g, LCTRL, False, 0.12)
    st["busy"] = True
    acts(g, LCTRL, True, 3.0)
    assert acts(g, LWIN, True, 3.0) == ("stop",)
    assert acts(g, LWIN, False, 3.2) == ()
    assert acts(g, LCTRL, False, 3.2) == ()
    acts(g, LCTRL, True, 5.0)
    assert acts(g, LWIN, True, 5.0) == ("start",)


def test_other_key_while_held_cancels():
    g, _ = make()
    acts(g, LCTRL, True, 0.0)
    acts(g, LWIN, True, 0.0)
    res = g.on_key(0x27, True, 0.2)  # Right arrow
    assert res.actions == ("cancel",) and not res.swallow
    assert acts(g, LCTRL, False, 0.5) == ()  # no stop after cancel
    assert acts(g, LWIN, False, 0.5) == ()


def test_chord_with_extra_modifier_does_not_start():
    g, _ = make()
    acts(g, LSHIFT, True, 0.0)
    acts(g, LCTRL, True, 0.0)
    assert acts(g, LWIN, True, 0.0) == ()


def test_esc_while_busy_cancels_and_is_swallowed():
    g, st = make()
    st["busy"] = True
    res = g.on_key(VK_ESCAPE, True, 1.0)
    assert res.actions == ("cancel",) and res.swallow
    assert g.on_key(VK_ESCAPE, False, 1.1).swallow


def test_esc_while_idle_ignored():
    g, _ = make()
    res = g.on_key(VK_ESCAPE, True, 1.0)
    assert res.actions == () and not res.swallow
    assert not g.on_key(VK_ESCAPE, False, 1.1).swallow


def test_win_release_after_chord_requests_start_menu_mask_once():
    g, _ = make()
    acts(g, LCTRL, True, 0.0)
    g.on_key(LWIN, True, 0.0)
    assert g.on_key(LWIN, False, 1.0).mask_win
    assert not g.on_key(LWIN, False, 1.1).mask_win


def test_single_non_modifier_key_is_swallowed():
    g, _ = make("f9")
    res = g.on_key(F9, True, 0.0)
    assert res.actions == ("start",) and res.swallow
    res = g.on_key(F9, False, 1.0)
    assert res.actions == ("stop",) and res.swallow
    assert not g.on_key(LCTRL, True, 2.0).swallow


def test_modifier_only_hotkey_never_swallowed():
    g, _ = make("rctrl")
    res = g.on_key(RCTRL, True, 0.0)
    assert res.actions == ("start",) and not res.swallow


def test_parse_hotkey():
    assert parse_hotkey("ctrl+shift+space")[2] == frozenset({SPACE})
    assert parse_hotkey("F9") == [frozenset({F9})]
    with pytest.raises(ValueError):
        parse_hotkey("ctrl+bogus")
