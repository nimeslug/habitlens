-- Her uyku kaydı: hangi gece olduğu ve uyku grubu.
--
-- Uyku, uyanılan güne yazılır (wake_date); gece bir önceki gün başlar (night_start).
--
-- Neden ortalama yerine grup? "5 saatten az" (below_chart) kayıtlarının kesin değeri yok.
-- Bunları 5 sayıp ortalamaya katmak sonucu yukarı çeker; dışarıda bırakmak en kötü
-- geceleri atmak olur. Gruplara ayırınca her kayıt, kesin değeri bilinmese bile
-- doğru gruba girer: "5 saatten az" her durumda "short".

DROP VIEW IF EXISTS sleep_nights CASCADE;

CREATE VIEW sleep_nights AS
SELECT
    d.date AS wake_date,
    d.date - 1 AS night_start,
    s.hours,
    s.below_chart,
    CASE
        WHEN s.below_chart OR s.hours < 6 THEN 'short'
        WHEN s.hours < 8 THEN 'medium'
        ELSE 'long'
    END AS sleep_band
FROM sleep_records AS s
JOIN days AS d ON d.id = s.day_id;
