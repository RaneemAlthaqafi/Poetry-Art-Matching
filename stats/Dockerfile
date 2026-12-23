# The keeper's page: one file of standard-library Python that reads the visit log.
FROM python:3.12-slim
WORKDIR /srv
COPY stats.py page.html ./
EXPOSE 8080
CMD ["python", "-u", "stats.py"]
