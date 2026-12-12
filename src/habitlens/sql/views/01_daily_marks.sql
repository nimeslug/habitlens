-- Analizlerin temel tablosu: takip edilen her gün x kağıttaki her satır için bir kayıt.
--
-- Takip edilmeyen günler (ör. seyahat) ve "bu ay takip etmedim" denen satırlar
-- burada hiç görünmez; böylece hiçbir analiz onları yanlışlıkla "yapılmadı" saymaz.

DROP VIEW IF EXISTS daily_marks CASCADE;

CREATE VIEW daily_marks AS
SELECT
    d.date,
    m.year,
    m.month,
    r.row_number,
    r.raw_label,
    pd.slug AS definition,
    c.mark
FROM days AS d
JOIN months AS m ON m.id = d.month_id
JOIN sheet_rows AS r ON r.month_id = m.id
LEFT JOIN protocol_definitions AS pd ON pd.id = r.definition_id
LEFT JOIN cells AS c ON c.row_id = r.id AND c.day_id = d.id
WHERE d.tracking = 'tracked'
  AND r.tracked;
