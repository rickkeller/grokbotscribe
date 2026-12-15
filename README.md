# GrokBotScribe

Local renderer for Grok Bot daily notes. It is not a downloader, and it is not GrokScribe.

`render_day` writes one bot's staging input. It does not write a vault tree. `merge_day` reads allowlisted staging folders only. The `other` folder is copied and is not mixed into the `primary` note. Every other allowlisted folder is combined into one note, one section per bot. A folder that is not allowlisted is skipped. The merge does not delete a file or remove a directory.

Default folder names are `primary` and `other`. Pass your own names if those are not the folders you use.

A replayed SendToUser with the same tool id is kept once. A user line whose stored text has a closing user_query tag and no opening tag is logged, and it is kept only when the text before that tag has no other tags.

`python -m grokbotscribe.preflight` is the upload gate. It uses the same always-on card check. A digit run that fails that check is left alone. There is no second length rule. Exit 0 means the text would not change. Exit 3 means do not upload.

How the finished notes move is in [docs/TRANSPORT.md](docs/TRANSPORT.md). Pick one method. Do not paste a key into chat.

## Tests

This tree is not a packaged install. From the checkout:

```bash
PYTHONPATH=src python3 -m pytest
```

## License

MIT. See [LICENSE](LICENSE).
