# GrokBotScribe

This is the public install note.

GrokBotScribe turns Grok Bot chats into one Markdown note per local day. It is a vault archive. It is not chat memory, and it is not the grok.com importer.

## What it does

`render_day` writes one bot's staging input and nothing else. It does not open a vault.

`merge_day` reads allowlisted folders under the staging root. The copy folder is copied as its own note and is not mixed into the combined note. Other allowlisted folders are combined, one section per bot. A folder that is not on the allowlist is skipped and is not read as a vault. The merge adds and replaces files. It does not delete a file or remove a directory.

Default folder names are `primary` (combined) and `other` (copied). Pass your own names.

The note path under a vault folder is `01 Daily Archives/Grok Bot/YYYY/YYYY-MM/YYYY-MM-DD.md`.

Visible user text and the user-visible reply are kept. Hidden prompts, thinking, and other tool calls are dropped. A truncated turn is logged for a later fetch and is not written. A repeat of the same day does not rewrite unchanged text. Text outside the generated region survives.

Narrow redaction always runs. Broad redaction, for email addresses, phone numbers, and long numbers, is opt-in.

## Moving the notes

Read `docs/TRANSPORT.md` and pick one method: a restricted copy, a private git repo, a cloud drive folder, or a manual download. The copy login adds and replaces files in the inbox folders only. It does not get a shell, and it cannot delete a file or remove a directory.
