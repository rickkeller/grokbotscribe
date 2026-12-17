# GrokBotScribe

Local renderer for Grok Bot daily notes. It is not a downloader, and it is not GrokScribe.

`render_day` writes one bot's staging input. It does not write a vault tree. `merge_day` reads allowlisted staging folders only. The `other` folder is copied and is not mixed into the `primary` note. Every other allowlisted folder is combined into one note, one section per bot. A folder that is not allowlisted is skipped. The merge does not delete a file or remove a directory.

Default folder names are `primary` and `other`. Pass your own names if those are not the folders you use.

A replayed SendToUser with the same tool id is kept once. A user line whose stored text has a closing user_query tag and no opening tag is logged, and it is kept only when the text before that tag has no other tags.

`python -m grokbotscribe.preflight` is the upload gate. It uses the same always-on card check. A digit run that fails that check is left alone. There is no second length rule. A labeled value on the same line is also a hit, unless that value is only the redaction marker. Exit 0 means the text would not change. Exit 3 means do not upload. `--mask` rewrites the file for a private vault run, logs the pattern and the line, and exits 0. Do not pass `--mask` when publishing.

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

Each bot prints `kept`, `written`, and `refetch` on stderr. On success the last stdout line is the pull-file path for that day.

Exit codes:

- `0`: the pull file is ready
- `2`: no records, or no pull file
- `3`: the upload gate flagged the written note
- `4`: the pull file is ready, and at least one position still needs a re-fetch

Do not upload on exit 3 or 4. A re-fetch uses the same day and `position=` for each listed position.

## Tests

From the checkout:

```bash
PYTHONPATH=src python3 -m pytest
```

## License

MIT. See [LICENSE](LICENSE).
