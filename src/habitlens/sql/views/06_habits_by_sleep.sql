-- Aynı gün: önceki gecenin uykusuna göre alışkanlıkların yapılma oranı.
-- "Az uyuduğum günlerde neyi bırakıyorum?"
--
-- Emin olunmayan hücreler bu karşılaştırmanın dışında tutulur.
-- days sütunu her oranın kaç güne dayandığını gösterir: az günlük oranlara temkinli bak.

DROP VIEW IF EXISTS habits_by_sleep CASCADE;

CREATE VIEW habits_by_sleep AS
SELECT
    dm.definition,
    sn.sleep_band,
    count(*) AS days,
    count(*) FILTER (WHERE dm.mark = 'done') AS done,
    round(count(*) FILTER (WHERE dm.mark = 'done')::numeric / count(*), 3) AS rate
FROM daily_marks AS dm
JOIN sleep_nights AS sn ON sn.wake_date = dm.date
WHERE dm.definition IS NOT NULL
  AND dm.mark IN ('done', 'not_done')
GROUP BY dm.definition, sn.sleep_band;
