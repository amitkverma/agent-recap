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

The page reads version 2 of the recap data, written by `../recap/pagedata.py`. Any other version gets a message instead of a page. The sample shows every state: interrupted, recovered, shared, unfinished, uncommitted, not fully recorded, merges, and files left out.

## Links

| Link | Page |
|---|---|
| `#/` | The branch |
| `#/prompt/<id>` | One prompt |
| `#/commit/<hash>`, `#/outside/<number>` | The branch, with that row open |

## Keys

Left and right move through the prompts, Enter opens one, Escape goes back. Home and End work inside the timeline.

## Rules

- Prompts, replies and diffs are untrusted. `src/lib/text.js` allows code, bold and headings; everything else is shown as typed.
- The page makes no request except for its own files, and has no inline scripts. The server's Content-Security-Policy enforces both.
- What the page shows is worked out in `src/lib/`, which has no React in it and is tested.
- Astryx puts its own short class names on components, such as `card`. Check a new class in `src/app.css` doesn't match one.

`AGENTS.md` holds the Astryx conventions.
