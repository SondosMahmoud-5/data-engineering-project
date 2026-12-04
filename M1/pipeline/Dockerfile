# the cleaning pipeline in a container
FROM python:3.12-slim

# every following instruction runs inside /app
WORKDIR /app

# 1. dependencies 
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 2. raw data, which does not change
COPY data/ data/

# 3. code, which changes often
COPY clean_marketsim.py .
COPY metrics.py .
COPY load_to_postgres.py .
COPY run_pipeline.py .

# what the container does when it starts
ENTRYPOINT ["python", "run_pipeline.py"]
