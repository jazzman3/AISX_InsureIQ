FROM python:3.13-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --uid 10001 --create-home insure && mkdir /app/data && chown insure:insure /app/data
COPY app app
USER insure
ENV INSUREIQ_DB=/app/data/insureiq.sqlite
EXPOSE 8000
CMD ["python","-m","uvicorn","app.main:app","--host","0.0.0.0","--port","8000","--no-access-log"]
