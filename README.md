# GrokBotScribe

Local renderer for Grok Bot daily notes. It is not a downloader, and it is not GrokScribe.

If `docs/delivery/` exists, that folder is the private execution record. Do not copy it. In that checkout, a clean scan of `.` is not the export check.

`render_day` writes one bot's staging input. It does not write a vault tree. `merge_day` reads allowlisted staging folders only. The `other` folder is copied and is not mixed into the `primary` note. Every other allowlisted folder is combined into one note, one section per bot. A folder that is not allowlisted is skipped. The merge does not delete a file or remove a directory.

Default folder names are `primary` and `other`. Pass your own names if those are not the folders you use.

A replayed SendToUser with the same tool id is kept once. A user line whose stored text has a closing user_query tag and no opening tag is logged, and it is kept only when the text before that tag has no other tags.

`python -m grokbotscribe.preflight` is the publish path. It does not rewrite the file. Exit 0 means the check would not change the file. Exit 3 means do not upload. A value that is only the redaction marker is not a hit. `grokbotscribe-night` masks by default: it rewrites a matched value, keeps the label, logs the pattern and the line, and exits 0. `--strict` stops with exit 3 and does not rewrite. `python -m grokbotscribe.preflight --mask FILE` rewrites that one file. Do not pass `--mask` on a publish path.

How the finished notes move is in [docs/TRANSPORT.md](docs/TRANSPORT.md). Pick one method. Do not paste a key into chat.

## Install as a Grok Bot

Add the published template: https://x.ai/bot/nhToyoI1lVSaFmpS89g1P

Adding the template gives you a bot that asks a few setup questions, installs grokbotscribe, and creates the nightly archive routine and an optional weekly grok.com export routine. The grok.com export download is a manual click on the emailed link; see [TRANSPORT.md](docs/TRANSPORT.md).

## Install

```bash
pip install git+https://github.com/rickkeller/grokbotscribe
```

That install exposes the console script `grokbotscribe-night`.

## Run nightly

One invocation is one local day and one vault. Pass each bot as `--bot slug=path.json`. Repeat the flag for every bot that day. The JSON file is that bot's full projection. There is no slug refusal in this command. Which vault a slug uses is your configuration. The default vault name is `primary`.

```bash
grokbotscribe-night \
  --day 2026-12-12 \
  --bot assistant=assistant.json \
  --bot helper=helper.json \
  --staging ./staging \
  --tz America/New_York \
  --vault primary \
  --sender You
```

Flags:

- `--day` (required): `YYYY-MM-DD`
- `--bot` (repeatable): `slug=path.json`
- `--staging`: default `./staging`
- `--tz`: default the system zone, or UTC when that name cannot be read
- `--vault`: default `primary`
- `--sender`: default `You`
- `--strict`: stop on a real hit and do not rewrite the note

Each bot prints `kept`, `written`, and `refetch` on stderr. A mask prints `mask <pattern> line <n>` with no value. On success the last stdout line is the pull-file path for that day.

Exit codes:

- `0`: the pull file is ready. A vault run rewrites a matched value to `[REDACTED]`, keeps the label, and leaves a value that is already `[REDACTED]`.
- `2`: no records, a bad day or zone, a file that could not be read, or no pull file. The stderr line names the cause and the next command.
- `3`: `--strict` was set and a real hit remains, or masking the note failed. Do not upload.
- `4`: the pull file is ready, and at least one position still needs a re-fetch. Do not upload yet. Re-read each listed position whole and rerun the same day.

Upgrade an existing install after this is on the default branch. The package version is `0.1.1`:

```bash
pip install --upgrade git+https://github.com/rickkeller/grokbotscribe
```

## Tests

From the checkout:

```bash
PYTHONPATH=src python3 -m pytest
```

## License

MIT. See [LICENSE](LICENSE).
