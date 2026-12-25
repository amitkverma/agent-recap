# The recap page

A React and Astryx app that shows a repo's recent branches on a timeline and how each one came to be: its commits, the prompts behind them and what each one changed. The built page is checked in at `../page/`, so people who use the skill don't need Node.

## Work on it

```bash
npm install
npm run dev      # invented sample data, on 127.0.0.1
npm test         # Node's built-in runner
npm run build    # writes ../page/, with the licenses of the libraries in it; commit it all
```

`npm run dev` shows invented data from `src/sample-repo.js` and `src/sample-data.json`. To develop against a real recap, save the server's answers as `public/repo.json` and `public/branch.json`; git ignores that folder and the build leaves it out. The built page has no sample.

Add `?sample=` to the address to see the repo page in another state: `many` (150 branches), `one`, `only-main`, `empty`, `no-main`, `unrecorded`, `shallow`, `loading` or `error`.

## Data

The page asks the recap server for two things, and keeps each answer until a reload:

- `./repo.json?days=N`: version 1 of the repo data, from `../recap/timeline.py`.
- `./branch.json?id=ID`: version 2 of a branch's data, from `../recap/pagedata.py`.

Any other version gets a message instead of a page. A refusal comes as `{"error": "one sentence"}`, which the page shows as it is.

In the branch data, `summary`, `design`, `intent` and `highlights` are optional. A branch with any of them opens with three steps (`src/lib/steps.js`), and any other is one page. `design` holds `quality`, `decisions`, `architecture`, `diagram`, `modules` and `interfaces`. The page draws `diagram`, its boxes and arrows, itself: `src/lib/diagram.js` places them with [dagre](https://github.com/dagrejs/dagre) (MIT). `src/lib/modules.js` joins `modules` with the files in the commits to make the tree; `design` is null in write-ups from before it existed and on shared branches, and the page says so. A summary holds one functional requirement a line (`src/lib/summary.js`); one with a single line is shown as a paragraph; `src/lib/highlights.js` ties them to the prompts and says when they are missing. The branch page doesn't say who wrote them or how many prompts they cover; it lists the tools and skills used instead (`src/lib/tools.js`). `documents` lists the PRDs, ADRs, technical specs and Jira tickets that `../recap/documents.py` found, each with a link or the reason there is none; `src/lib/documents.js` words them. The sample branch `feature/photo-sizes` shows a summary that is behind, highlights with prompts that aren't next to each other, a main change left out, one whose prompt is gone, text the user changed, and a summary the user changed that later prompts have passed by, and every prompt state: stopped by the user, ended early, recovered, shared, unfinished, no commit found, not fully recorded, merges, and files left out.

A teammate's branch has no recording here. When they committed a shared file, `branch.shared.used` is true and the text comes from that file: `src/lib/shared.js` words where it came from, and the highlights have no prompts. The sample branch `feature/map-view` is one.

## Links

| Link | Page |
|---|---|
| `#/` | The repo |
| `#/branch/<id>` | A branch. The ID is its name, or `name~hash` for an earlier use of a name, percent-encoded as one part |
| `#/branch/<id>/design`, `.../change` | The second and third step. The first is the branch's own link |
| `#/branch/<id>/highlight/<id>` | One highlight. The ID of a merged highlight opens the one that took it in |
| `#/branch/<id>/prompt/<id>` | One prompt |
| `#/branch/<id>/files` | The last step: every file the branch changed, with a way back to the repo |
| `#/branch/<id>/commit/<hash>`, `.../outside/<number>` | The branch, with that commit or change open. A branch with a story shows its commits only this way; one without lists them all |

## Keys

`?` opens the help, and the pages' own keys rest while it is open. Escape goes up one level: from a prompt or highlight to its branch, and from a branch to the repo.

- **Repo:** in the timeline, the arrow keys move between lines and Enter opens one. Home and End work too.
- **Branch:** left and right do what the two arrows beside the path do: from the branch's page through its highlights, or on a prompt's page through the prompts. With a point of the timeline focused, they move along the points instead, Enter opens one, and Home and End work too.

## Finding the way

`PathBar` in `src/parts.jsx` stays over every page of a branch. It shows the way there, the position, and arrows to the stops on either side; `src/lib/path.js` works them out. They are the only step buttons, and the timeline marks the same place with "You are here".

`src/Help.jsx` has the bar on top, the help, and the box for a first visit, which stays away once closed (`localStorage`). Their words are in `src/lib/help.js`; keep its commands in step with `../SKILL.md`. Every recorded sample branch opens with prompts and highlights that agree with the repo page, and a test checks it.

## The branch's timeline

The line at the bottom has one column per prompt. Each highlight is a bar over the prompts it covers, joined to a numbered point where it began. Its title is in the bar, or if the bar is too short (`fitsBar()` in `src/lib/story.js`), over it, where `placeTitles()` keeps titles from touching. "Minimize" leaves only the top row, and is remembered (`localStorage`). "Zoom in to every prompt" shows the words of each prompt and reply instead. `src/lib/story.js` also picks the exchange quoted under each highlight: from the prompt that made its main change, or else the one that changed most.

## The repo's timeline

`src/lib/repo-timeline.js` works out every place in pixels, and the stylesheet draws to the same sizes. Three things are not strictly to scale: a very short branch is drawn long enough to hold its marks, points stay on the level part of a line, and marks that would touch become one.

## Rules

- Prompts, replies and diffs are untrusted. `src/lib/text.js` allows code, bold and headings; everything else is shown as typed.
- A shared file was written by someone else. It is shown as plain text with no formatting, with who shared it, and never as something the user recorded or something that was checked.
- The page makes no request except for its own files, and has no inline scripts. The server's Content-Security-Policy enforces both.
- Text the agent wrote, and the `corrected` signal, are its reading. The page says so wherever it shows them next to recorded facts.
- What the page shows is worked out in `src/lib/`, which has no React in it and is tested.
- Astryx puts its own short class names on components, such as `card`. Check a new class in `src/app.css` doesn't match one.

The look is minimal and direct: `src/theme/recapTheme.js` extends Astryx's neutral theme and holds every colour, font, corner and outline, for light and dark. Run `npm run theme` after changing it; the other files in that folder are generated.

`AGENTS.md` holds the Astryx conventions.
