-- Her alışkanlığın en uzun serisi. Eşitlik varsa en erken başlayan seçilir.

DROP VIEW IF EXISTS longest_streaks CASCADE;

CREATE VIEW longest_streaks AS
SELECT DISTINCT ON (definition)
    definition,
    length,
    start_date,
    end_date
FROM streaks
ORDER BY definition, length DESC, start_date;
