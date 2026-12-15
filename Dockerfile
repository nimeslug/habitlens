# HabitLens API imajı.
#   Sadece imaj:           docker build -t habitlens-api .
#   Veritabanıyla birlikte: docker compose up -d --build

FROM python:3.12-slim

# .pyc yazma, çıktıyı tamponlama (loglar anında görünsün), pip önbelleği tutma
ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /app

# 1) Bağımlılıklar. Bu katman sadece pyproject.toml değişince yeniden kurulur;
#    kod değişikliklerinde Docker onu önbellekten alır. Boş bir paket iskeleti,
#    kod henüz kopyalanmadan kurulumu mümkün kılıyor.
COPY pyproject.toml README.md ./
RUN mkdir -p src/habitlens \
    && touch src/habitlens/__init__.py \
    && pip install . \
    && rm -rf src build

# 2) Uygulama kodu ve migration'lar (bağımlılıklar zaten kurulu: --no-deps)
COPY src ./src
COPY alembic.ini ./
COPY migrations ./migrations
RUN pip install --no-deps . && rm -rf build

# Yönetici (root) olmayan bir kullanıcıyla çalış
RUN useradd --create-home --uid 1000 app
USER app

EXPOSE 8000

# Başlarken: şemayı güncelle, view'ları kur, API'yi başlat
CMD ["sh", "-c", "alembic upgrade head && python -m habitlens.views && uvicorn habitlens.api:app --host 0.0.0.0 --port 8000"]
