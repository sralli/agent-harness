-- One line per tool call for the chat: what the call was about, no secrets.
ALTER TABLE tool_calls ADD COLUMN args_summary text NOT NULL DEFAULT '';
