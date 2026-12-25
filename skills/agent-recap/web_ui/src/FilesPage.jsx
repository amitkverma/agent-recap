import {useMemo, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Heading} from '@astryxdesign/core/Heading';
import {HStack} from '@astryxdesign/core/HStack';
import {Link} from '@astryxdesign/core/Link';
import {Text} from '@astryxdesign/core/Text';
import {VStack} from '@astryxdesign/core/VStack';
import {REPO_HREF} from './lib/route.js';
import {branchFiles, filesName, isShown} from './lib/story.js';
import {Changes, FileChanges} from './parts.jsx';

/** The last step through a branch: every file it changed, and the changes to the chosen one. */
export function FilesPage({archive, onReveal}) {
  const files = useMemo(() => branchFiles(archive.commits), [archive]);
  const [path, setPath] = useState(null);
  const file = files.find((item) => item.path === path) || files[0];
  return (
    <VStack gap={6}>
      <div className="files-head">
        <VStack gap={0.5}>
          <Heading level={1} id="page-title" tabIndex={-1}>{filesName(files.length)}</Heading>
          <Text color="secondary" display="block">The last step: what this branch comes to in code.</Text>
        </VStack>
        <HStack gap={2}>
          <Button label="Back to the change" href={archive.storyHref} />
          <Button variant="primary" label="Close review" href={REPO_HREF} />
        </HStack>
      </div>
      <section className="columns">
        <ul className="files">
          {files.map((item) => (
            <li key={item.path}>
              <button type="button" className="file" aria-pressed={item === file} onClick={() => setPath(item.path)}>
                <span>{item.path}</span>
                {isShown(item) ? <Changes {...item} /> : <Text type="supporting">Not shown</Text>}
              </button>
            </li>
          ))}
        </ul>
        <section key={file.path} aria-label="Changes">
          <FileChanges
            file={file}
            titleOf={({commit}) => <Link type="inherit" hasUnderline href={commit.href} onClick={() => onReveal([`commit/${commit.hash}`])}>{commit.title || commit.short}</Link>}
          />
        </section>
      </section>
    </VStack>
  );
}
