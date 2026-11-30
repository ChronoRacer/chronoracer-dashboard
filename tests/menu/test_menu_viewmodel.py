from backend.menu.viewmodel import MenuViewModel
from backend.menu.navigator import Navigator
from backend.menu.screen import Screen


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


def test_bridge_state_signal_and_tick(qapp):
    screen = Counter()
    nav = Navigator(screen)
    menu_vm = MenuViewModel(nav, tick_hz=50)
    emitted = []
    menu_vm.stateChanged.connect(lambda: emitted.append(1))
    assert menu_vm.state["base"]["n"] == 0
    menu_vm.input("Up")
    assert emitted and menu_vm.state["base"]["n"] == 1
    assert menu_vm.state["base"]["nested"] == {"list": [1, 2, None]}
    menu_vm.input_action("Up")
    assert menu_vm.property("state")["base"]["n"] == 2
    from PySide6.QtCore import QEventLoop, QTimer
    loop = QEventLoop()
    QTimer.singleShot(120, loop.quit)
    loop.exec()
    assert screen.ticks >= 2
    menu_vm.stop()
