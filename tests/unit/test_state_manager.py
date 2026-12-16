from tester.StateManager import StateManagerMixin


class FakeTimer:
    def __init__(self, interval, callback):
        self.interval = interval
        self.callback = callback
        self.daemon = False
        self.started = False

    def start(self):
        self.started = True


def test_update_timer_does_not_keep_process_alive(monkeypatch):
    manager = StateManagerMixin()
    manager.running = True
    manager._update_tester = lambda: None
    timers = []

    def make_timer(interval, callback):
        timer = FakeTimer(interval, callback)
        timers.append(timer)
        return timer

    monkeypatch.setattr("tester.StateManager.threading.Timer", make_timer)

    manager._timer_update()

    assert len(timers) == 1
    assert timers[0].daemon is True
    assert timers[0].started is True


def test_emit_coalesced_drops_intermediate_bursts_during_run(monkeypatch):
    manager = StateManagerMixin()
    manager.running = True
    manager.state = {"run": [{"idx": 0}]}
    emitted = []
    manager.interface = type("If", (), {"emit_event": lambda _self, evt, payload: emitted.append((evt, payload))})()
    timers = []

    def make_timer(interval, callback):
        timer = FakeTimer(interval, callback)
        timer.callback = callback
        timer.cancel = lambda: None
        timers.append(timer)
        return timer

    monkeypatch.setattr("tester.StateManager.threading.Timer", make_timer)

    # First emit goes through immediately; rapid subsequent updates coalesce into one pending timer
    manager._emit_coalesced("run", "run")
    manager.state["run"] = [{"idx": 1}]
    manager._emit_coalesced("run", "run")
    manager.state["run"] = [{"idx": 2}]
    manager._emit_coalesced("run", "run")

    assert len(emitted) == 1
    assert emitted[0] == ("run", [{"idx": 0}])
    assert len(timers) == 1

    # When the timer fires, it emits only the latest idempotent snapshot (idx=2)
    timers[0].callback()
    assert len(emitted) == 2
    assert emitted[1] == ("run", [{"idx": 2}])

    # Forced flush (or idle) always emits immediately
    manager.running = False
    manager.state["run"] = [{"idx": 3}]
    manager._emit_coalesced("run", "run")
    assert emitted[-1] == ("run", [{"idx": 3}])
