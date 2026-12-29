from celery import shared_task


@shared_task(
    bind=True,
    soft_time_limit=900,
    time_limit=1200,
    autoretry_for=(Exception,),
    retry_backoff=60,
    max_retries=2,
)
def fill_portfolio_snapshots(self):
    """Daily: add the missing days to every user's value history, so it is ready
    before they open the app. Days missed by a skipped run are added by the next one."""
    from portfolio.services.portfolio_snapshots import fill_all_users_to_today

    return fill_all_users_to_today()
