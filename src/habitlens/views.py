"""Analiz katmanı: sql/views klasöründeki SQL view'larını veritabanında (yeniden) oluşturur.

View'lar veri saklamaz; tablolardan hesaplanır. Bu yüzden istenildiği zaman silinip
yeniden oluşturulabilirler. Dosyalar ad sırasıyla çalışır (01_, 02_ ...): sonra gelen
view'lar öncekileri kullanabilir.

Kullanım:
    python -m habitlens.views
"""

from importlib import resources

from sqlalchemy import Connection


def view_files() -> list[tuple[str, str]]:
    """(dosya adı, SQL) çiftleri, ad sırasıyla."""
    folder = resources.files("habitlens") / "sql" / "views"
    files = sorted(f for f in folder.iterdir() if f.name.endswith(".sql"))
    return [(f.name, f.read_text(encoding="utf-8")) for f in files]


def apply_views(connection: Connection) -> list[str]:
    applied = []
    for name, sql in view_files():
        connection.exec_driver_sql(sql)
        applied.append(name)
    return applied


def main() -> None:
    from habitlens.config import get_settings
    from habitlens.db import create_db_engine

    with create_db_engine(get_settings()).begin() as connection:
        for name in apply_views(connection):
            print(f"Oluşturuldu: {name}")


if __name__ == "__main__":
    main()
