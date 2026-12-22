FROM python:3.12-slim
WORKDIR /srv
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_DISABLE_PIP_VERSION_CHECK=1
COPY requirements.txt ./
RUN python -m pip install --no-cache-dir -r requirements.txt \
 && groupadd -g 10001 liinc \
 && useradd --no-log-init -M -u 10001 -g liinc liinc \
 && install -d -m 0700 -o liinc -g liinc /srv/runtime
COPY admin.py auth.py config.py data.py legacy.py main.py management.py randstr.py shorten.py web_policy.py ./
COPY public ./public
USER 10001:10001
EXPOSE 8000
HEALTHCHECK --interval=20s --timeout=5s --start-period=12s --retries=3 \
 CMD ["python", "-c", "import urllib.request; from config import Settings; r=urllib.request.Request('http://127.0.0.1:8000/health', headers={'Host':Settings.load().domain}); urllib.request.urlopen(r,timeout=3).close()"]
CMD ["python", "-m", "uvicorn", "main:app", "--host", "0.0.0.0", "--port", "8000", "--no-access-log", "--no-proxy-headers"]
