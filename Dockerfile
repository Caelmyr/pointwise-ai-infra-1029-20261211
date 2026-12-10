FROM python:3.11-slim
WORKDIR /wharf
COPY src ./src
ENV PYTHONPATH=/wharf/src PYTHONDONTWRITEBYTECODE=1
EXPOSE 8080
ENTRYPOINT ["python3", "-m", "harbormoe", "--db", "/data/wharf.db"]
CMD ["serve", "--bind", "0.0.0.0", "--port", "8080"]
