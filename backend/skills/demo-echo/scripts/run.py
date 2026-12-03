"""demo-echo: save one artifact through the SDK."""

from harness_sdk import artifacts, finish

ref = artifacts.save(kind="demo-note", content="Hello from demo-echo")
finish(f"{ref['artifact_id']}@{ref['version']}")
