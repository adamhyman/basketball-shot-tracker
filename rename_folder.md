Renaming the folder on your Mac won't affect the code, GitHub, or Render. The code has no absolute paths in it: the local database, uploaded media, and static files are all found relative to the project (`BASE_DIR` in [settings.py](backend/config/settings.py)). The folder name also isn't part of the Git remote. A few local things would need a nudge, though:

1. **Python environment** (`backend/.venv`). Its scripts point to the old folder path; for example, `django-admin` starts with `#!/Users/adamhyman/Projects/basketball-shot-tracker/backend/.venv/bin/python`. After renaming, delete `backend/.venv`, and the next `uv run` rebuilds it. This takes a few seconds.
2. **Running servers.** Stop `runserver` and Expo before renaming, then start them again from the new folder.
3. **VS Code.** Reopen the project from the new folder. The old entry in recent projects will point nowhere.
4. **Claude Code memory.** My notes for this project, such as "commit directly on main", are stored under a name based on the folder path (`~/.claude/projects/-Users-adamhyman-Projects-basketball-shot-tracker/`). A session in the renamed folder starts without them. You can copy that folder to the new path-based name, or I can rewrite the one memory after you move.
5. **`node_modules`.** Should be fine, since its links are relative. If Metro complains, `npm install` fixes it.

**Renaming the GitHub repo is a separate decision.** `origin` is `github.com/adamhyman/basketball-shot-tracker`. Renaming the folder doesn't touch that. If you also rename the repo on GitHub:
- GitHub redirects the old address, so pushes keep working. Still, update the remote with `git remote set-url origin https://github.com/adamhyman/everygamehq.git`.
- Render deploys from that repo, so check in the Render dashboard that the services still point to it after the rename, and reconnect them if not.

If you rename the folder, also change the README heading to `# EveryGameHQ` so it matches.