# The recap page

A React and Astryx app that shows how a branch came to be: its commits, the prompts behind them and what each one changed. The built page is checked in at `../page/`, so people who use the skill don't need Node.

## Work on it

```bash
npm install
npm run dev      # invented sample data, on 127.0.0.1
npm test         # Node's built-in runner
npm run build    # writes ../page/, which must be committed
```

`npm run dev` shows `src/sample-data.json` unless there is a `public/data.json`, which git ignores and the build leaves out. The built page has no sample: it reads only `./data.json`, which the recap server provides.

## Data

The page reads version 2 of the recap data, written by `../recap/pagedata.py`. Any other version gets a message instead of a page. `summary`, `intent` and `highlights` are optional; `src/lib/highlights.js` ties them to the prompts and says when they are missing or behind. The sample shows a summary that is behind, highlights with prompts that aren't next to each other, a main change left out, one whose prompt is gone, text the user changed, and a summary the user changed that later prompts have passed by, and every prompt state: stopped by the user, ended early, recovered, shared, unfinished, no commit found, not fully recorded, merges, and files left out.

## Links

| Link | Page |
|---|---|
| `#/` | The branch |
| `#/highlight/<id>` | One highlight. The ID of a merged highlight opens the one that took it in |
| `#/prompt/<id>` | One prompt |
| `#/commit/<hash>`, `#/outside/<number>` | The branch, with that row open |

## Keys

Left and right move through the prompts, Enter opens one, Escape goes back. On a highlight's page, or with a highlight's bar focused in the timeline, they move through the highlights instead. Home and End work inside the timeline.

## Rules

- Prompts, replies and diffs are untrusted. `src/lib/text.js` allows code, bold and headings; everything else is shown as typed.
- The page makes no request except for its own files, and has no inline scripts. The server's Content-Security-Policy enforces both.
- Text the agent wrote, and the `corrected` signal, are its reading. The page says so wherever it shows them next to recorded facts.
- What the page shows is worked out in `src/lib/`, which has no React in it and is tested.
- Astryx puts its own short class names on components, such as `card`. Check a new class in `src/app.css` doesn't match one.

`AGENTS.md` holds the Astryx conventions.
