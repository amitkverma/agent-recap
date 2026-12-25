import {branchFiles, isShown} from './story.js';

// More files than this would hide the few that matter, so then only the described ones are shown.
const MOST = 40;

const statusOf = ({changes}) => {
  const statuses = changes.map(({file}) => file.status);
  if (statuses.includes('deleted')) return 'Deleted';
  if (statuses.includes('added')) return 'New';
  return statuses.includes('renamed') ? 'Renamed' : '';
};

/** `path` as its folders and name, without a slash at the end or "./" at the start. */
const split = (path) => path.replace(/^\.\//, '').split('/').filter(Boolean);

/**
 * The files a branch changed and the modules described in its write-up as one tree:
 * `{items: [{id, name, text, status, file, children}], left}`. Folders with nothing else in them are
 * joined into one row, and `left` counts the files left out.
 */
export function moduleTree({commits, design}) {
  const files = branchFiles(commits);
  const modules = design?.modules || [];
  const described = new Set(modules.map(({name}) => split(name).join('/')));
  const shown = files.length <= MOST ? files : files.filter((file) => described.has(file.path));
  const root = {children: new Map()};
  const place = (path) => split(path).reduce((folder, name) => {
    if (!folder.children.has(name)) folder.children.set(name, {name, text: '', status: '', file: null, children: new Map()});
    return folder.children.get(name);
  }, root);
  for (const file of shown) Object.assign(place(file.path), {status: statusOf(file), file: isShown(file) ? file : null});
  for (const {name, text} of modules) if (split(name).length) place(name).text = text;
  return {items: listOf(root, ''), left: files.length - shown.length};
}

function listOf(folder, above) {
  return [...folder.children.values()].map((node) => {
    let {name} = node;
    let item = node;
    // A folder that only holds a folder needs no row of its own.
    while (item.children.size === 1 && !item.text && !item.file && [...item.children.values()][0].children.size) {
      [item] = item.children.values();
      name = `${name}/${item.name}`;
    }
    const id = above + name;
    return {id, name: item.children.size ? `${name}/` : name, text: item.text, status: item.status, file: item.file, children: listOf(item, `${id}/`)};
  }).sort((a, b) => Boolean(b.children.length) - Boolean(a.children.length) || a.name.localeCompare(b.name));
}
