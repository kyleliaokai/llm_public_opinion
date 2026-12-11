from unittest.mock import Mock

from app.sync.worker import run_embedded_worker


class Stop:
    def __init__(self, on_wait):
        self.stopped = False
        self.waits = []
        self.on_wait = on_wait

    def is_set(self):
        return self.stopped

    def wait(self, delay):
        self.waits.append(delay)
        self.on_wait(self)
        return self.stopped


def test_resume_rechecks_expired_wall_clock_deadline_without_waiting_remaining_hour(monkeypatch):
    import app.embedded.build as build
    # Before standby the snapshot has 30 minutes left. On resume wall time
    # has passed its deadline: no extra 30-minute wait may be scheduled.
    refresh = Mock(side_effect=[1800, 0])
    publish = Mock(return_value={'id': 'fresh'})
    monkeypatch.setattr(build, 'refresh_delay', refresh)
    monkeypatch.setattr(build, 'build_snapshot', publish)
    stop = Stop(lambda event: setattr(event, 'stopped', len(event.waits) == 2))
    run_embedded_worker(object(), object(), stop)
    assert stop.waits == [30, 30]
    publish.assert_called_once()


def test_failed_refresh_retries_after_one_minute_and_publishes_on_recovery(monkeypatch):
    import app.embedded.build as build
    monkeypatch.setattr(build, 'refresh_delay', Mock(return_value=0))
    publish = Mock(side_effect=[ConnectionError('source temporarily unavailable'), {'id': 'recovered'}])
    monkeypatch.setattr(build, 'build_snapshot', publish)
    stop = Stop(lambda event: setattr(event, 'stopped', len(event.waits) == 2))
    run_embedded_worker(object(), object(), stop)
    assert stop.waits == [60, 30]
    assert publish.call_count == 2


def test_busy_build_lock_is_rechecked_without_hour_long_backoff(monkeypatch):
    import app.embedded.build as build
    monkeypatch.setattr(build, 'refresh_delay', Mock(return_value=0))
    publish = Mock(side_effect=[None, {'id': 'ready'}])
    monkeypatch.setattr(build, 'build_snapshot', publish)
    stop = Stop(lambda event: setattr(event, 'stopped', len(event.waits) == 2))
    run_embedded_worker(object(), object(), stop)
    assert stop.waits == [30, 30]
    assert publish.call_count == 2


def test_fresh_snapshot_is_not_rebuilt_and_shutdown_interrupts_wait(monkeypatch):
    import app.embedded.build as build
    monkeypatch.setattr(build, 'refresh_delay', Mock(side_effect=[100, 10]))
    publish = Mock()
    monkeypatch.setattr(build, 'build_snapshot', publish)
    stop = Stop(lambda event: setattr(event, 'stopped', len(event.waits) == 2))
    run_embedded_worker(object(), object(), stop)
    assert stop.waits == [30, 10]
    publish.assert_not_called()
