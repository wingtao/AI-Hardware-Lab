FROM python:3.12-slim
WORKDIR /srv
COPY requirements.txt .
RUN --mount=type=secret,id=trust if [ -f /run/secrets/trust ]; then export PIP_CERT=/run/secrets/trust; fi; pip install --no-cache-dir -r requirements.txt
COPY --chmod=644 app.py providers.py .
USER 65532:65532
EXPOSE 8766
CMD ["python","-B","-m","uvicorn","app:app","--host","0.0.0.0","--port","8766","--ws-max-size","524297","--no-access-log"]
