FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY . .
# Cloud Run sets $PORT
CMD streamlit run dashboard.py --server.port=${PORT:-8080} --server.address=0.0.0.0 --server.headless=true
