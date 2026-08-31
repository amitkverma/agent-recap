# Session Archive

A branch-review page: intent, AI session excerpts, a diff, and a commit timeline.
Everything you see comes from one JSON file.

---

## Run it

Two commands:

```bash
cd web_ui
python3 -m http.server 8080
```

Then open **http://localhost:8080/**

> **It has to be a web server.** Double-clicking `index.html` shows a
> "Needs a web server" card instead of the page. Browsers block a page opened
> from `file://` from reading a local `.json` file, so the data never arrives.
> Any static server works — `npx serve`, `php -S localhost:8080`, whatever.

---

## Use your own JSON

**Option A — replace the default.** Put your data in `data.json` and reload.

**Option B — keep several files.** Drop `my-branch.json` next to `index.html` and open:

```
http://localhost:8080/?data=my-branch.json
```

Two examples ship with it:

```
http://localhost:8080/                            → data.json
http://localhost:8080/?data=sample-data.json      → a different branch
```

Nothing is cached — save the file, hit reload, done. Keys the page doesn't
recognise are ignored, so extra fields are harmless.

---

## The JSON

Ten top-level keys. All optional — leave one out and that section is just empty.

```jsonc
{
  "branch":  "feature/nearby-grid",   // big title; split at the last "/"
  "status":  "open",                  // open | in review | merged | closed
  "summary": "One sentence under the title.",

  "stats": {                          // the six figures, they count up on load
    "added": 847, "removed": 203, "files": 12,
    "commits": 6, "prompts": 14, "responses": 14
  },

  "intent": [                         // the arrowed list
    { "text": "What changed and why", "ref": "src/utils/distance.ts" },
    { "text": "Something you asked for", "ref": "session #2" }
  ],

  "files": {                          // path: [added, removed]
    "src/components/NearbyGrid.vue": [312, 45],
    "src/utils/distance.ts": [18, 26]
  },

  "session": { "tool": "claude_code", "duration": "28 min" },

  "transcript": [                     // the role IS the key
    { "user": "Do the thing." },
    { "claude": "Done.", "refs": ["src/utils/distance.ts"] }
  ],

  "diff": {
    "file": "src/components/ProfileCard.vue",
    "code": "…see below…"
  },

  "timeline": [                       // left to right along the bottom rail
    { "label": "Branch created", "at": "2026-01-17T09:12", "tone": "seed" },
    { "label": "Shipped",        "at": "2026-01-20T16:38", "tone": "risk", "mark": "warn" }
  ]
}
```

### A few rules worth knowing

**`ref` is one string, and it styles itself.** A path like `src/utils/distance.ts`
shows as a grey `distance.ts` chip; anything starting with `session` shows purple.
Clicking any chip copies the full path.

**`files` is a map, so totals are free.** `12 files · +847 −203` is added up for
you — don't write it anywhere.

**`timeline` only needs `label` and `at`.** Two extras when you want them:

| key | values | what it does |
|---|---|---|
| `tone` | `seed` `notable` `risk` | dot colour (default is a plain blue commit) |
| `mark` | `ai` `warn` | small glyph under the dot |

Spacing, the zigzag label heights, the grey tick marks, the date axis and the
ring on the final commit are all worked out from the list.

---

## Pasting a real diff

`diff.code` takes the output of `git diff` **as-is**. Copy, paste, done:

```bash
git diff HEAD~1 -- app/services/eligibility.py | pbcopy
```

All the git noise is stripped automatically and never shows up:
`diff --git`, `index 024a5cd..0d6b464`, `--- a/…`, `+++ b/…`, `@@ -11,9 +11,13 @@`,
mode and rename lines, `\ No newline at end of file`.

The `@@` line isn't just thrown away — it's read, so the line numbers in the
gutter are the real ones from your file.

If you paste a patch covering several files, set `diff.file` to the one you want
shown. Leave `diff.file` out and it shows everything and works the filename out
from the patch.

Hand-written diffs work too — first character of each line is `+`, `-`, or a space:

```json
"code": " unchanged line\n-removed line\n+added line"
```

---

## Changing the look

Styling is Tailwind, and `styles.css` is **built output** — the source that
produced it is not distributed with the skill.

To restyle, add your own `<style>` block near the top of `index.html` and
override there; it loads after the stylesheet, so your rules win. To rebuild
the stylesheet properly instead, work from the
[source repo](https://github.com/amitkverma/agent-recap).

Colours, fonts and the type scale are Tailwind `@theme` variables — `--color-accent`
and friends — so overriding one on `:root` updates everywhere it is used.

---

## Files

```
index.html          the page + the renderer
sample-data.json    a demo branch, no repo required
data.json           written by the skill, gitignored — not shipped
styles.css          built output — never edit
```
