# checkout-api runbook

1. If the logs show `pool_exhausted`, raise the pool ceiling to 40 and restart the
   deployment one pod at a time, then watch `/v1/pay` 5xx for five minutes.
2. If the logs show a recent deploy within 15 minutes of the first 5xx, roll back to
   the previous revision instead of tuning the pool.
3. Never page on-call for pool warnings alone; page when 5xx lasts longer than ten
   minutes or when payments are double-charged.
