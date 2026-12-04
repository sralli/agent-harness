"""Typed exceptions. Raise these; never swallow them."""


class HarnessError(Exception):
    """Base class for every error the harness raises on purpose."""


class PermissionDenied(HarnessError):
    """A tool call is outside the agent's (or skill's) allowed list."""


class ToolFailure(HarnessError):
    """A tool failed in a way the caller should see."""


class ToolTimeout(ToolFailure):
    """A tool ran past its time limit."""


class LimitExceeded(HarnessError):
    """A budget (tool calls, CPU, memory, wall clock) was used up."""


class ReplayMismatch(HarnessError):
    """Replay mode was asked for a call key that was never recorded."""


class SandboxViolation(HarnessError):
    """Code tried something the sandbox forbids (bad import, escape)."""


class NotFound(HarnessError):
    """A record does not exist for this user."""


class BadChatName(HarnessError):
    """A chat was renamed to an empty or too long name."""


class StaleInput(HarnessError):
    """An input version changed since the step started."""


class ManifestInvalid(HarnessError):
    """An agent manifest or skill file is malformed or points at something missing."""


class ApprovalMismatch(HarnessError):
    """A decision does not match the pending approval (wrong fingerprint, or already decided)."""


class InterruptPending(HarnessError):
    """A run reached a point that needs a person; it pauses instead of continuing."""


class CodeRunFailed(HarnessError):
    """A code run ended in a state the caller cannot continue from."""


class MissingApiKey(HarnessError):
    """A required API key (for example ANTHROPIC_API_KEY) is not set in the environment."""


class EmptyModelReply(HarnessError):
    """The model was asked for text (a summary) and gave none."""


class UnsafeRecording(HarnessError):
    """A model recording looked like it held a secret, so it was not written."""


class MissingSetting(HarnessError):
    """A required setting (for example HARNESS_JWT_SECRET) is not set in the environment."""
