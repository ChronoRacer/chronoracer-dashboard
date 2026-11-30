from backend.menu.navigator import TOAST_SECS, Navigator
from backend.menu.screen import Screen


class Clock:
    def __init__(self):
        self.now = 100.0

    def __call__(self):
        return self.now


class Page(Screen):
    kind = "page"

    def __init__(self, title, log=None, text=False):
        super().__init__(title)
        self.log = log if log is not None else []
        self.n = 0
        self.got = []
        self._text = text

    @property
    def accepts_text(self):          # instance-level switch for the router test
        return self._text

    def view(self):
        return {"n": self.n}

    def handle(self, action):
        self.got.append(action)
        if action == "Up":
            self.n += 1
        return True

    def on_enter(self):
        self.log.append(("enter", self.title))

    def on_resume(self):
        self.log.append(("resume", self.title))

    def on_leave(self):
        self.log.append(("leave", self.title))

    def tick(self, now):
        self.log.append(("tick", self.title))


class Dialog(Page):
    kind = "dialog"
    overlay = True


def test_stack_lifecycle():
    log = []
    nav = Navigator(Page("Menu", log))
    a, b = Page("A", log), Page("B", log)
    nav.push(a)
    nav.push(b)
    nav.pop()
    assert log == [("enter", "Menu"), ("enter", "A"), ("enter", "B"), ("leave", "B"), ("resume", "A")]
    assert nav.top is a and b.nav is None and a.nav is nav
    nav.replace(Page("C", log))
    assert log[-2:] == [("leave", "A"), ("enter", "C")]
    nav.pop_to_root()
    assert nav.top.title == "Menu" and log[-1] == ("resume", "Menu")
    nav.pop()                                    # the root never leaves
    assert nav.top.title == "Menu"


def test_remove_from_the_middle():
    nav = Navigator(Page("Menu"))
    a, b = Page("A"), Page("B")
    nav.push(a)
    nav.push(b)
    nav.remove(a)
    assert nav.screens == (nav.screens[0], b) and a.nav is None


def test_snapshot_base_overlay_crumbs():
    nav = Navigator(Page("Menu"))
    nav.push(Page("Tory"))
    nav.push(Dialog("Usunąć?"))
    snap = nav.snapshot()
    assert snap["base"]["kind"] == "page" and snap["base"]["title"] == "Tory"
    assert snap["overlay"]["kind"] == "dialog"
    assert snap["crumbs"] == ["Menu", "Tory"]
    assert len(nav.screens) == 3


def test_listener_only_on_change_and_once_per_key():
    nav = Navigator(Page("Menu"))
    seen = []
    nav.add_listener(seen.append)
    nav.handle("Up")
    assert len(seen) == 1 and seen[0]["base"]["n"] == 1
    nav.handle("Left")                            # no visible change
    assert len(seen) == 1


def test_toast_expires_on_tick():
    clock = Clock()
    nav = Navigator(Page("Menu"), clock=clock)
    nav.toast("Zapisano", "ok")
    assert nav.snapshot()["toast"] == {"text": "Zapisano", "level": "ok"}
    seen = []
    nav.add_listener(seen.append)
    clock.now += TOAST_SECS + 0.1
    nav.tick()
    assert seen and seen[-1]["toast"] is None


def test_text_routed_only_to_text_screens():
    nav = Navigator(Page("Menu"))
    plain = Page("Plain")
    nav.push(plain)
    for a in ("text:a", "text:3", "text:backspace"):
        nav.handle(a)
    assert plain.got == ["config:2", "Cancel"]
    field = Page("Field", text=True)
    nav.push(field)
    for a in ("text:a", "text:3", "text:backspace"):
        nav.handle(a)
    assert field.got == ["text:a", "text:3", "text:backspace"]


def test_screen_error_becomes_toast_not_crash():
    class Broken(Page):
        def handle(self, action):
            raise RuntimeError("boom")

    nav = Navigator(Page("Menu"))
    nav.push(Broken("X"))
    nav.handle("OK")
    assert nav.snapshot()["toast"]["level"] == "error"


def test_close_leaves_every_screen_top_first():
    log = []
    nav = Navigator(Page("Menu", log))
    nav.push(Page("Jazda", log))
    nav.close()
    assert log[-2:] == [("leave", "Jazda"), ("leave", "Menu")]
    assert nav.snapshot()["base"] is None


def test_tick_goes_to_top_only():
    log = []
    nav = Navigator(Page("Menu", log))
    nav.push(Page("Nagrywanie", log))
    nav.tick(5.0)
    assert ("tick", "Nagrywanie") in log and ("tick", "Menu") not in log


def test_after_close_keys_and_ticks_do_nothing():
    nav = Navigator(Page("Menu"))
    nav.close()
    nav.handle("OK")
    nav.tick(1.0)                                 # the view model's timer may still fire once
    assert nav.snapshot()["base"] is None


def test_static_screens_are_not_rerendered_on_tick():
    class Counting(Page):
        renders = 0

        def view(self):
            type(self).renders += 1
            return {"n": self.n}

    class Live(Counting):
        live = True

    nav = Navigator(Page("Menu"))
    static = Counting("Statyczny")
    nav.push(static)
    before = Counting.renders
    for i in range(8):
        nav.tick(float(i))
    assert Counting.renders == before and ("tick", "Statyczny") in static.log
    nav.push(Live("Na żywo"))
    before = Live.renders
    nav.tick(9.0)
    assert Live.renders > before
