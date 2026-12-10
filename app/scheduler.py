import os
import math
import pytz
from datetime import datetime, timedelta
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.base import BaseTrigger
from apscheduler.triggers.cron import CronTrigger
from apscheduler.triggers.interval import IntervalTrigger
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.executors.pool import ThreadPoolExecutor
from sqlalchemy import text
from app.database import SCHEDULER_DIR, SessionLocal

# Get timezone from environment, default to America/Los_Angeles
TIMEZONE = os.getenv('TZ', 'America/Los_Angeles')
tz = pytz.timezone(TIMEZONE)

# Configure job stores
jobstores = {
    'default': SQLAlchemyJobStore(url=f'sqlite:///{SCHEDULER_DIR}/jobs.db')
}

executors = {
    'default': ThreadPoolExecutor(20)
}

job_defaults = {
    'coalesce': False,
    'max_instances': 1,
    'misfire_grace_time': 604800
}

scheduler = BackgroundScheduler(
    jobstores=jobstores,
    executors=executors,
    job_defaults=job_defaults,
    timezone=tz
)

def _localize_wall_clock(naive, timezone):
    try:
        return timezone.localize(naive, is_dst=None)
    except pytz.NonExistentTimeError:
        # Spring-forward gap: shift forward past the missing hour
        return timezone.normalize(timezone.localize(naive, is_dst=False))
    except pytz.AmbiguousTimeError:
        # Fall-back overlap: use the second occurrence so the run happens once
        return timezone.localize(naive, is_dst=False)


class WallClockIntervalTrigger(BaseTrigger):
    """Fires every N days/weeks at the same local wall-clock time across DST changes."""

    # Pickled into the job store: keep this class at app.scheduler.WallClockIntervalTrigger

    def __init__(self, interval, start_date, timezone):
        self.timezone = timezone
        self.interval = interval
        self.anchor_naive = start_date.astimezone(timezone).replace(tzinfo=None)
        self.jitter = None

    def _occurrence(self, n):
        return _localize_wall_clock(self.anchor_naive + self.interval * n, self.timezone)

    def _local_naive(self, dt):
        return dt.astimezone(self.timezone).replace(tzinfo=None)

    def get_next_fire_time(self, previous_fire_time, now):
        if previous_fire_time:
            elapsed = self._local_naive(previous_fire_time) - self.anchor_naive
            n = round(elapsed / self.interval)
            return self._occurrence(n + 1)

        if now <= self._occurrence(0):
            return self._occurrence(0)

        n = max(0, math.floor((self._local_naive(now) - self.anchor_naive) / self.interval))
        candidate = self._occurrence(n)
        while candidate < now:
            n += 1
            candidate = self._occurrence(n)
        return candidate

    def __getstate__(self):
        return {
            'version': 1,
            'timezone': self.timezone.zone,
            'interval_seconds': self.interval.total_seconds(),
            'anchor_naive': self.anchor_naive,
        }

    def __setstate__(self, state):
        self.timezone = pytz.timezone(state['timezone'])
        self.interval = timedelta(seconds=state['interval_seconds'])
        self.anchor_naive = state['anchor_naive']
        self.jitter = None

    def __str__(self):
        return f"wall_clock_interval[{self.interval} @ {self.anchor_naive.strftime('%H:%M')} {self.timezone.zone}]"

    def __repr__(self):
        return f"<WallClockIntervalTrigger (interval={self.interval!r}, anchor='{self.anchor_naive.isoformat()}', timezone='{self.timezone.zone}')>"


def parse_starts_at(starts_at):
    if not starts_at:
        return None
    if isinstance(starts_at, str):
        start_date = datetime.fromisoformat(starts_at.replace('Z', '+00:00'))
    else:
        start_date = starts_at
    if start_date.tzinfo is None:
        return tz.localize(start_date)
    return start_date.astimezone(tz)


_CRON_DAY_NAMES = ['sun', 'mon', 'tue', 'wed', 'thu', 'fri', 'sat']


def _cron_day_value(token):
    token = token.lower()
    if token in _CRON_DAY_NAMES:
        return _CRON_DAY_NAMES.index(token)
    if token.isdigit() and 0 <= int(token) <= 7:
        return int(token)
    raise ValueError(f"Invalid day of week: {token!r}")


def _cron_day_of_week(field):
    # APScheduler 3.x numbers weekdays 0=Monday; standard cron uses 0/7=Sunday, so translate to names.
    if field == '*':
        return '*'
    days = set()
    for part in field.split(','):
        base, _, step = part.partition('/')
        step = int(step) if step else 1
        if step <= 0:
            raise ValueError(f"Invalid day of week step: {part!r}")
        if base == '*':
            start, end = 0, 6
        elif '-' in base:
            lo, hi = base.split('-', 1)
            start, end = _cron_day_value(lo), _cron_day_value(hi)
            if start > end:
                raise ValueError(f"Invalid day of week range: {part!r}")
        else:
            start = _cron_day_value(base)
            end = 6 if step > 1 else start
        days.update(d % 7 for d in range(start, end + 1, step))
    if not days:
        raise ValueError(f"Invalid day of week: {field!r}")
    if len(days) == 7:
        return '*'
    return ','.join(_CRON_DAY_NAMES[d] for d in sorted(days, key=lambda d: (d + 6) % 7))


def build_trigger(schedule_type, cron_expression=None, interval_value=None, interval_unit=None, starts_at=None):
    if schedule_type == 'cron':
        parts = (cron_expression or '').split()
        if len(parts) != 5:
            raise ValueError(f"Invalid cron expression: {cron_expression!r}")
        return CronTrigger(
            minute=parts[0],
            hour=parts[1],
            day=parts[2],
            month=parts[3],
            day_of_week=_cron_day_of_week(parts[4]),
            timezone=tz
        )

    if schedule_type == 'interval':
        if interval_unit not in ('minutes', 'hours', 'days', 'weeks'):
            raise ValueError(f"Unknown interval unit: {interval_unit}")
        if not interval_value or int(interval_value) <= 0:
            raise ValueError("Interval value must be a positive number")
        interval_value = int(interval_value)
        start_date = parse_starts_at(starts_at)

        if interval_unit in ('days', 'weeks'):
            days = interval_value * 7 if interval_unit == 'weeks' else interval_value
            interval = timedelta(days=days)
            if start_date is None:
                start_date = datetime.now(tz) + interval
            return WallClockIntervalTrigger(interval, start_date, tz)

        kwargs = {interval_unit: interval_value, 'timezone': tz}
        if start_date is not None:
            kwargs['start_date'] = start_date
        return IntervalTrigger(**kwargs)

    raise ValueError(f"Unknown schedule type: {schedule_type}")


def get_next_run_times(schedule_type, cron_expression=None, interval_value=None, interval_unit=None, starts_at=None, count=5):
    """Return the next N run times, computed by the same trigger the scheduler uses."""
    try:
        trigger = build_trigger(schedule_type, cron_expression, interval_value, interval_unit, starts_at)
        next_runs = []
        fire = trigger.get_next_fire_time(None, datetime.now(tz))
        while fire and len(next_runs) < count:
            next_runs.append(fire)
            # Passing fire as "now" makes CronTrigger search strictly after it
            fire = trigger.get_next_fire_time(fire, fire)
        return next_runs
    except Exception as e:
        print(f"Error calculating next run times: {e}")
        return []

def cleanup_old_executions(task_id, keep_count=7):
    """
    Delete old task executions, keeping only the most recent N.

    Args:
        task_id: The scheduled task ID
        keep_count: Number of most recent executions to keep (default 7)
    """
    db = SessionLocal()
    try:
        # Get IDs of executions to delete (all except the most recent N)
        db.execute(text("""
            DELETE FROM task_executions
            WHERE task_id = :task_id
            AND id NOT IN (
                SELECT id FROM task_executions
                WHERE task_id = :task_id
                ORDER BY started_at DESC
                LIMIT :keep_count
            )
        """), {"task_id": task_id, "keep_count": keep_count})
        db.commit()
    except Exception as e:
        print(f"Error cleaning up old executions: {e}")
        db.rollback()
    finally:
        db.close()

def start_scheduler():
    """Start the scheduler if not already running"""
    if not scheduler.running:
        scheduler.start()
        print(f"✓ Scheduler started with timezone: {TIMEZONE}")

def shutdown_scheduler():
    """Shutdown the scheduler gracefully"""
    if scheduler.running:
        scheduler.shutdown(wait=True)
        print("✓ Scheduler shut down gracefully")
