"""Protokol tanımlarının mantığı.

Kağıttaki bir satır (protokol), alışkanlıklar üzerinde bir formüldür:
    "(HT) Coffee Care"  =  (herbal_tea VEYA coffee) VE care

Formüller CNF (conjunctive normal form) biçiminde tutulur:
    dış liste = VE, içteki kümeler = VEYA
    [{"herbal_tea", "coffee"}, {"care"}]

Üç değerli mantık kullanılır: True / False / None (bilinmiyor).
Kaydedilmemiş bir bilgi sessizce "yapılmadı" (False) sayılmaz.
"""

from collections.abc import Iterable, Mapping

Tri = bool | None
Clauses = list[set[str]]


def tri_or(values: Iterable[Tri]) -> Tri:
    """VEYA: biri doğruysa doğru; hepsi yanlışsa yanlış; yoksa bilinmiyor."""
    values = list(values)
    if any(v is True for v in values):
        return True
    if all(v is False for v in values):
        return False
    return None


def tri_and(values: Iterable[Tri]) -> Tri:
    """VE: biri yanlışsa yanlış; hepsi doğruysa doğru; yoksa bilinmiyor."""
    values = list(values)
    if any(v is False for v in values):
        return False
    if all(v is True for v in values):
        return True
    return None


def evaluate_cnf(clauses: Clauses, habit_status: Mapping[str, Tri]) -> Tri:
    """Bir tanımın sağlanıp sağlanmadığı. Durumu bilinmeyen alışkanlık None sayılır."""
    return tri_and(tri_or(habit_status.get(habit) for habit in clause) for clause in clauses)


def derive_habit_status(observations: Iterable[tuple[Clauses, Tri]]) -> dict[str, Tri]:
    """Bir günün protokol sonuçlarından tek tek alışkanlıkların durumunu çıkarır.

    * Saf VE tanım (her kümede tek alışkanlık) yapıldıysa: tüm parçalar yapıldı.
      Ör. "Coffee+Meditate" X'li ise coffee ve meditation yapıldı.
    * Tek alışkanlıklı tanım yapılmadıysa: o alışkanlık yapılmadı.
    * Diğer durumlarda hiçbir şey çıkarılamaz:
      çok parçalı tanım yapılmadıysa hangi parçanın eksik olduğu bilinmez;
      VEYA içeren tanım yapıldıysa hangi seçeneğin yapıldığı bilinmez.
    """
    status: dict[str, Tri] = {}
    for clauses, done in observations:
        habits = [habit for clause in clauses for habit in clause]
        is_pure_and = all(len(clause) == 1 for clause in clauses)
        if done is True and is_pure_and:
            for habit in habits:
                status[habit] = True
        elif done is False and len(habits) == 1:
            status[habits[0]] = False
    return status
