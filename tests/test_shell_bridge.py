from backend.shell.bridge import ShellBridge
from backend.shell.navigator import Navigator
from backend.shell.screen import Screen


class Counter(Screen):
    kind = "counter"

    def __init__(self):
        super().__init__("Menu")
        self.n = 0
        self.ticks = 0

    def view(self):
        return {"n": self.n, "nested": {"list": [1, 2, None]}}

    def handle(self, action):
        if action == "Up":
            self.n += 1
            return True
        return False

    def tick(self, now):
        self.ticks += 1


def test_bridge_state_signal_mirror_and_tick(qapp):
    screen = Counter()
    nav = Navigator(screen)
    mirrored = []
    bridge = ShellBridge(nav, tick_hz=50, mirror=lambda name, state: mirrored.append((name, state)))
    emitted = []
    bridge.stateChanged.connect(lambda: emitted.append(1))
    assert bridge.state["base"]["n"] == 0
    bridge.input("Up")
    assert emitted and bridge.state["base"]["n"] == 1
    assert bridge.state["base"]["nested"] == {"list": [1, 2, None]}
    bridge.input_action("Up")
    assert bridge.property("state")["base"]["n"] == 2
    assert mirrored[0][0] == "shell" and mirrored[-1][1]["base"]["n"] == 2
    from PySide6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    QTimer.singleShot(120, loop.quit)
    loop.exec()
    assert screen.ticks >= 2
    bridge.stop()
