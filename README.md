# GrokBotScribe

Local renderer for Grok Bot daily notes. It is not a downloader, and it is not GrokScribe.

`render_day` writes one bot's staging input. It does not write a vault tree. `merge_day` reads allowlisted staging folders only. The `other` folder is copied and is not mixed into the `primary` note. Every other allowlisted folder is combined into one note, one section per bot. A folder that is not allowlisted is skipped. The merge does not delete a file or remove a directory.

Default folder names are `primary` and `other`. Pass your own names if those are not the folders you use.

How the finished notes move is in [docs/TRANSPORT.md](docs/TRANSPORT.md). Pick one method. Do not paste a key into chat.

## Tests

This tree is not a packaged install. From the checkout:

```bash
PYTHONPATH=src python3 -m pytest
```

## License

MIT. See [LICENSE](LICENSE).
