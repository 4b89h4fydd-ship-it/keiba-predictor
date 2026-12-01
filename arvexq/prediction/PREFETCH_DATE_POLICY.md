# ARVEXQ Prefetch Date Policy

The Full Prefetch workflow has two distinct modes:

- Same-day runs collect race facts and execute the persisted-facts analysis stage to create pre-race forecasts for races that have not started.
- Day-ahead runs collect and publish verified racecards only. They intentionally skip prediction analysis and must not be treated as a completed prediction run.

A successful day-ahead collection is not evidence that forecasts exist. Verify the run's target date and confirm that the analysis and morning-pick steps ran before considering the day's predictions ready.
