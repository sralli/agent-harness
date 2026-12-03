# Sandbox image: Python plus the harness_sdk package, nothing else.
# Built by harness.adapters.sandbox.build_image, which copies harness_sdk/ beside this file.
FROM python:3.12-slim
COPY harness_sdk /opt/harness_sdk
USER 65534:65534
WORKDIR /tmp
