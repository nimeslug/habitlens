-- Her tanımın aylık tamamlanma oranı.
--
-- Emin olunmayan (uncertain) hücreler yüzünden oran tek bir sayı değil, bir aralıktır:
--   rate_min: emin olunmayanların hiçbiri yapılmamış olsaydı
--   rate_max: emin olunmayanların hepsi yapılmış olsaydı

DROP VIEW IF EXISTS monthly_completion CASCADE;

CREATE VIEW monthly_completion AS
SELECT
    year,
    month,
    definition,
    count(*) FILTER (WHERE mark = 'done') AS done,
    count(*) FILTER (WHERE mark = 'uncertain') AS uncertain,
    count(*) AS tracked_days,
    round(count(*) FILTER (WHERE mark = 'done')::numeric / count(*), 3) AS rate_min,
    round(count(*) FILTER (WHERE mark IN ('done', 'uncertain'))::numeric / count(*), 3) AS rate_max
FROM daily_marks
WHERE definition IS NOT NULL
GROUP BY year, month, definition;
