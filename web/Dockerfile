FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
RUN DJANGO_SECRET_KEY=build-only python manage.py collectstatic --noinput \
 && DJANGO_SECRET_KEY=build-only python manage.py migrate --noinput \
 && DJANGO_SECRET_KEY=build-only python manage.py load_snapshot \
 && useradd --system app && chown -R app /app
USER app
EXPOSE 8000
CMD ["gunicorn", "wireless.wsgi", "--bind", "0.0.0.0:8000", "--workers", "2", "--access-logfile", "-"]
