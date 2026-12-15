# Moving notes to the vault

Read this at install. Pick one method. Do not paste a private key into chat.

## Questions to ask

1. Do you use grok.com, and should GrokScribe handle those chats? If yes, grok.com notes go in 01 Daily Archives/Grok. Grok Bot notes stay in their own daily note. If no, skip GrokScribe.
2. How often should grok.com be imported? Weekly is the usual answer. Grok Bot notes still run nightly.
3. How should a grok.com export arrive: the bot requests the export and pulls the emailed link, or you drop the zip yourself? The emailed-link step is not built yet. Until it is, drop the zip.

## Which method fits

Tailscale or SSH restricted copy. You have a vault machine and a bot machine on a private network. Use a login that can add and replace files in the inbox folders only. It cannot delete a file or remove a directory. That is the default. No shell. On OpenSSH, add `-P remove,rmdir` to internal-sftp in both the forced command on the key and the server ForceCommand. The bot machine creates the key. Send only the public half, and not through chat.

Private git repo. The vault machine can pull a private repo. The bot pushes finished notes there. The vault machine pulls. Do not push the vault itself if it is not a git repo.

Cloud drive folder. You already sync Google Drive, Dropbox, or iCloud into the vault. Write the finished notes into that synced folder. Do not share the folder more widely than the vault.

Manual download. You have no standing link. Download the finished notes and put them in the vault yourself.

Least privilege: the copy login adds and replaces files only in the inbox folders. It does not get a shell, it does not get the rest of the vault, and it cannot delete a file or remove a directory.
