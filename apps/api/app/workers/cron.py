"""Recurring jobs, run by ``uv run rq cron app/workers/cron.py`` next to the workers.

The hourly alerts job decides by itself when to send (morning digest, once a day) and
remembers what it sent, so several schedulers or a missed hour do no harm. The notice
import runs every 2 hours, at :20 so that the next alerts run (at :05) sees its matches;
a lock per source keeps two passes from overlapping (services/tender_import.py). Every 15
minutes, the works left for dead are closed and their credits given back
(services/stale_works.py); closing twice does nothing. Every morning, the DCE retrieved by the
robot are checked for changes (services/dce_retrieval.py, spec « Récupération des DCE »).
Every 2 minutes, the DCE mailbox is read (services/inbound_mail.py, ADR-055): an advisory lock
keeps two passes apart; every night, « À classer » left too long is removed. Every night too,
the CRM contracts get their visits of the 8 weeks to come (services/crm_visits.py, ADR-059).
Every evening, the robot starts collecting the DCE of the open notices for « Tous les DCE »
(services/dce_collect.py, ADR-063), one per job; the old ones are removed at night. Every half
hour, the dossiers that no event served get the DCE Pilao has (services/dce_share.py, ADR-064).
The ones kept in one closed ZIP before ADR-067 are opened, a few every five minutes, by the
worker of the big files (services/admin/dce_pieces.py).
Every hour, the DCE whose sending was given up are removed (services/dce_upload.py, ADR-065).
Every ten minutes, the answers of the clients to the quotes whose notice did not leave are told
again (services/quote_answers.py, ADR-093).
Every fifteen minutes, the clients' requests go on (services/requests/dispatch.py, ADR-095).

Five of them take seconds and someone waits for them (the mailbox, the reminders, the answers to
the quotes, the requests, the credits of a dead work): they go with what people ask for. The others go apart (ADR-089).
"""

from rq import cron

from app.workers.jobs import (
    collect_dces_job,
    complete_price_readings_job,
    daily_alerts_job,
    import_tenders_job,
    open_dces_job,
    plan_visits_job,
    poll_dce_mail_job,
    prepare_invoices_job,
    purge_assistant_files_job,
    purge_dce_library_job,
    purge_dce_mail_job,
    purge_dce_uploads_job,
    purge_profile_reads_job,
    purge_quote_imports_job,
    send_reminders_job,
    share_dces_job,
    sweep_requests_job,
    sweep_stale_works_job,
    tell_quote_answers_job,
    watch_dces_job,
)
from app.workers.queue import BACKGROUND_QUEUE, LIBRARY_QUEUE

cron.register(daily_alerts_job, queue_name=BACKGROUND_QUEUE, cron="5 * * * *", job_timeout=1800)
cron.register(
    import_tenders_job, queue_name=BACKGROUND_QUEUE, cron="20 */2 * * *", job_timeout=3600
)
cron.register(sweep_stale_works_job, queue_name="default", cron="*/15 * * * *", job_timeout=600)
# 06:40 in Paris in winter (cron runs in UTC): the DCE retrieved by the robot, before the day
cron.register(watch_dces_job, queue_name=BACKGROUND_QUEUE, cron="40 5 * * *", job_timeout=3600)
# The DCE mailbox (ADR-055): nothing is done while it is switched off in the administration
cron.register(poll_dce_mail_job, queue_name="default", cron="*/2 * * * *", job_timeout=900)
cron.register(purge_dce_mail_job, queue_name=BACKGROUND_QUEUE, cron="17 2 * * *", job_timeout=900)
# 01:35 in Paris in winter: the CRM contracts' visits of the 8 weeks to come (ADR-059)
cron.register(plan_visits_job, queue_name=BACKGROUND_QUEUE, cron="35 0 * * *", job_timeout=1800)
# 01:50 in Paris in winter: the drafts of the CRM contracts' periods fallen due (ADR-060)
cron.register(
    prepare_invoices_job, queue_name=BACKGROUND_QUEUE, cron="50 0 * * *", job_timeout=1800
)
# 21:10 in Paris in winter, until 5:00 UTC at the latest: « Tous les DCE » (ADR-063)
cron.register(collect_dces_job, queue_name=BACKGROUND_QUEUE, cron="10 20 * * *", job_timeout=300)
cron.register(
    purge_dce_library_job, queue_name=BACKGROUND_QUEUE, cron="27 2 * * *", job_timeout=900
)
cron.register(
    purge_quote_imports_job, queue_name=BACKGROUND_QUEUE, cron="37 2 * * *", job_timeout=900
)
cron.register(
    purge_assistant_files_job, queue_name=BACKGROUND_QUEUE, cron="42 2 * * *", job_timeout=900
)
cron.register(  # the sheets and photos read for the profile, never saved (ADR-101)
    purge_profile_reads_job, queue_name=BACKGROUND_QUEUE, cron="47 2 * * *", job_timeout=900
)
# The clients' requests (ADR-095): a company that does not answer leaves its place
cron.register(sweep_requests_job, queue_name="default", cron="7-59/15 * * * *", job_timeout=600)
cron.register(send_reminders_job, queue_name="default", cron="*/5 * * * *", job_timeout=280)
cron.register(  # a client's answer to a quote whose notice did not leave (ADR-093)
    tell_quote_answers_job, queue_name="default", cron="*/10 * * * *", job_timeout=550
)
cron.register(
    purge_dce_uploads_job, queue_name=BACKGROUND_QUEUE, cron="47 * * * *", job_timeout=600
)
cron.register(
    share_dces_job, queue_name=BACKGROUND_QUEUE, cron="12,42 * * * *", job_timeout=300
)  # ADR-064
cron.register(  # ADR-107
    complete_price_readings_job, queue_name=BACKGROUND_QUEUE, cron="*/5 * * * *", job_timeout=280
)
cron.register(open_dces_job, queue_name=LIBRARY_QUEUE, cron="*/5 * * * *", job_timeout=1700)
