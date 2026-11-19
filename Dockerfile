FROM python:3.10-slim
WORKDIR /app
COPY . .
ENV PYTHONPATH=/app TOOLBOX_API_HOST=0.0.0.0
RUN pip install --no-cache-dir -r requirements.txt && pip install --no-cache-dir --no-deps .
EXPOSE 8000 8501
CMD ["python", "run.py"]
