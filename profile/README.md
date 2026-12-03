# profile/

`render.py` generates every card in `cards/` as a self-contained animated SVG.

```bash
pip install fonttools pillow
python profile/render.py              # animated cards
STATIC=1 python profile/render.py     # final frame only (no animation)
GITHUB_TOKEN=ghp_xxx python profile/render.py   # live data instead of labelled sample data
```

* Edit the `CONFIG` block at the top of `render.py` (name, roles, college, projects, platform counts, links).
* `avatar.jpg` is the photo used for the header and chat avatar. Delete it to use your GitHub avatar instead.
* `icons.json` holds simple-icons path data; add a slug there to use another logo.
* `fonts/` caches the fonts. The script downloads Bricolage Grotesque and Fragment Mono from `@fontsource`
  on first run and falls back to the bundled TTFs if the download fails.
