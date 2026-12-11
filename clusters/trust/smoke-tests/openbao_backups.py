"""Check the scheduled production backup and isolated restore Jobs."""

from datetime import UTC, datetime, timedelta

from smoke_support import TrustCase, condition, mapping, objects

# Daily schedules can be 25 hours apart across a clock change, with up to
# 30 minutes each for a late start and job execution.
MAX_SCHEDULE_AGE = timedelta(hours=27)
SCHEDULED_AT = "batch.kubernetes.io/cronjob-scheduled-timestamp"


def scheduled_job_result(
    cronjob: dict[str, object], jobs: list[dict[str, object]], now: datetime
) -> str:
    if mapping(cronjob.get("spec")).get("suspend") is True:
        raise AssertionError("CronJob is suspended")

    uid = mapping(cronjob.get("metadata")).get("uid")
    finished: list[tuple[datetime, bool]] = []
    for job in jobs:
        metadata = mapping(job.get("metadata"))
        timestamp = mapping(metadata.get("annotations")).get(SCHEDULED_AT)
        if (
            not isinstance(timestamp, str)
            or not uid
            or not any(
                owner.get("kind") == "CronJob"
                and owner.get("uid") == uid
                and owner.get("controller") is True
                for owner in objects(metadata.get("ownerReferences"))
            )
        ):
            continue
        failed = condition(job, "Failed")
        if failed or condition(job, "Complete"):
            finished.append((datetime.fromisoformat(timestamp), failed))

    if not finished:
        raise AssertionError("No finished Job from this CronJob")
    scheduled, failed = max(finished)
    age = now - scheduled
    age_text = f"{age.total_seconds() / 3600:.1f}h since scheduled start"
    if failed:
        raise AssertionError(f"Latest scheduled Job failed ({age_text})")
    if age < timedelta(0) or age > MAX_SCHEDULE_AGE:
        raise AssertionError(
            f"Latest scheduled Job is outside the freshness window ({age_text})"
        )
    return age_text


class OpenBaoBackups(TrustCase):
    def check_schedule(self, namespace: str, name: str) -> None:
        cronjob = self.session.get("-n", namespace, "cronjob", name)
        jobs = objects(self.session.get("-n", namespace, "jobs").get("items"))
        # The restore Job only succeeds after checking that the imported snapshot is sealed.
        self.detail = scheduled_job_result(cronjob, jobs, datetime.now(UTC))

    def test_latest_scheduled_backup_succeeded(self) -> None:
        self.check_schedule("openbao", "openbao-backup")

    def test_latest_scheduled_isolated_restore_succeeded(self) -> None:
        self.check_schedule("openbao-restore", "openbao-restore")
