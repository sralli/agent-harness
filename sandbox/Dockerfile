# Sandbox image stub (WP05 owns the real one: no network, read-only fs, limits at run time).
FROM python:3.12-slim
RUN useradd --no-create-home --shell /usr/sbin/nologin sandbox
USER sandbox
WORKDIR /tmp
CMD ["python", "-I", "-c", "print('sandbox stub')"]
