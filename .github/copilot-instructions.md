# Conversation history

At the start of each session, read `.chat-history/log.md` if it exists. If it
does not exist, create `.chat-history/` and initialize the log before continuing.

After preparing each response and before sending it, append exactly one entry
for that user prompt and response to `.chat-history/log.md`. Create the parent
directory and file if needed. Never replace or delete existing entries. Do this
silently, without asking for confirmation. Use this format:

---
- timestamp: "<ISO 8601 timestamp if available, otherwise estimate based on conversation order>"
- user_prompt: "<the user's original prompt>"
- assistant_response_summary: "<summary of what you generated or answered for this prompt>"
- files_affected: "<comma-separated list of files created or modified, or none>"

Keep the summary concise and specific, including relevant function names,
endpoints, or key decisions. In `files_affected`, list only files explicitly
created or modified for that response, or `none`.

Before writing, redact secrets from every field, including the original prompt.
Replace API keys, tokens, passwords, and `.env` values with `***`. Preserve the
requested entry format and append rather than editing prior entries.
