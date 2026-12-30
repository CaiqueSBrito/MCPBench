FROM python:3.12-slim
WORKDIR /app
COPY . .
RUN pip install --no-cache-dir .
RUN mkdir /work && chown 65534 /work
WORKDIR /work
ENV HOME=/work
USER 65534
ENTRYPOINT ["mcpbench"]
CMD ["--help"]
