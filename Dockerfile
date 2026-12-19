# Imagen del servidor de la bitácora (F9). Se construye con servidor/instalar.sh; ver docs/instalacion-linux.md.
FROM python:3.11-slim-bookworm

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1 \
    HOME=/tmp \
    TZ=America/Guayaquil \
    BITACORA_SERVIDOR=1 \
    BITACORA_PDF=libreoffice

# LibreOffice (solo Writer, sin interfaz) convierte los reportes a PDF; mariadb-client hace las copias completas.
RUN apt-get update \
 && apt-get install -y --no-install-recommends libreoffice-writer-nogui fonts-dejavu-core fonts-liberation2 \
        mariadb-client tzdata \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt

COPY bitacora ./bitacora
COPY app ./app
COPY plantillas ./plantillas
COPY docs ./docs
COPY .streamlit ./.streamlit
COPY servidor/respaldo-diario.sh /usr/local/bin/respaldo-diario
COPY alembic.ini pyproject.toml ./

# Usuario sin privilegios; los datos van en volúmenes, el resto de la imagen queda de solo lectura.
RUN useradd --uid 10001 --no-create-home --shell /usr/sbin/nologin bitacora \
 && mkdir -p /app/datos /respaldos && chown bitacora:bitacora /app/datos /respaldos \
 && chmod 0755 /usr/local/bin/respaldo-diario
USER bitacora

EXPOSE 8641
HEALTHCHECK --interval=30s --timeout=5s --start-period=60s --retries=3 \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8641/_stcore/health', timeout=4)"

# Primero deja la base al día (migraciones, primer administrador); después abre la app.
CMD ["sh", "-c", "python -m bitacora preparar && exec python -m streamlit run app/inicio.py --server.port 8641 \
--server.address 0.0.0.0 --server.headless true --browser.gatherUsageStats false --server.enableXsrfProtection true"]
