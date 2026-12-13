-- Ertesi gece: bir alışkanlığın yapıldığı ve yapılmadığı günlerin ardından
-- gelen gecelerin ne kadarı kısa (short) uykuydu?
-- "Ekran süresini aştığım günlerin gecesi daha mı kötü uyuyorum?"
--
-- d günü, (d -> d+1) gecesiyle eşleşir: sleep_nights.night_start = d.

DROP VIEW IF EXISTS sleep_after_habits CASCADE;

CREATE VIEW sleep_after_habits AS
SELECT
    dm.definition,
    dm.mark,
    count(*) AS days,
    count(*) FILTER (WHERE sn.sleep_band = 'short') AS short_nights,
    round(count(*) FILTER (WHERE sn.sleep_band = 'short')::numeric / count(*), 3) AS short_rate
FROM daily_marks AS dm
JOIN sleep_nights AS sn ON sn.night_start = dm.date
WHERE dm.definition IS NOT NULL
  AND dm.mark IN ('done', 'not_done')
GROUP BY dm.definition, dm.mark;
