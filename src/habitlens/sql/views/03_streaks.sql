-- Seriler (streak): bir alışkanlığın aralıksız yapıldığı ardışık günler.
--
-- Klasik "gaps and islands" problemi. Ardışık tarihlerden sıra numarası çıkarılınca
-- aynı seriye ait günler aynı değeri verir:
--
--   tarih        sıra   tarih - sıra
--   1 Şubat       1     31 Ocak   ┐
--   2 Şubat       2     31 Ocak   ├ seri 1 (3 gün)
--   3 Şubat       3     31 Ocak   ┘
--   5 Şubat       4      1 Şubat  ┐ seri 2 (2 gün)
--   6 Şubat       5      1 Şubat  ┘
--
-- Takip edilmeyen günler (seyahat) ve emin olunmayan hücreler seriyi böler:
-- bilmediğimiz bir günü "yapıldı" saymıyoruz.

DROP VIEW IF EXISTS streaks CASCADE;

CREATE VIEW streaks AS
WITH done_days AS (
    SELECT definition, date
    FROM daily_marks
    WHERE definition IS NOT NULL
      AND mark = 'done'
),
islands AS (
    SELECT
        definition,
        date,
        date - (row_number() OVER (PARTITION BY definition ORDER BY date))::int AS island
    FROM done_days
)
SELECT
    definition,
    min(date) AS start_date,
    max(date) AS end_date,
    count(*) AS length
FROM islands
GROUP BY definition, island;
