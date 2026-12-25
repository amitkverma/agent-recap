import {useMemo, useState} from 'react';
import {Banner} from '@astryxdesign/core/Banner';
import {Heading} from '@astryxdesign/core/Heading';
import {HStack} from '@astryxdesign/core/HStack';
import {Icon} from '@astryxdesign/core/Icon';
import {Link} from '@astryxdesign/core/Link';
import {Text} from '@astryxdesign/core/Text';
import {Token} from '@astryxdesign/core/Token';
import {VStack} from '@astryxdesign/core/VStack';
import {noCommitFilesReason, noCommitsReason, noPromptsNotice, periodText, totals} from './lib/archive.js';
import {count, formatDays, formatMoment, formatNumber, formatRange} from './lib/format.js';
import {authorText, editedText, turnsText, writingStatus} from './lib/highlights.js';
import {branchFiles, isShown, keyExchange} from './lib/story.js';
import {alsoShared, commitsText, ownPromptsText, sharedFacts, sharedNote} from './lib/shared.js';
import {Command, Intro} from './Help.jsx';
import {Changes, FileChanges, FileList, Fold, Panel, Path, PromptLinks, PromptRefs, Signals} from './parts.jsx';

function Stat({value, label, className}) {
  return (
    <VStack gap={0}>
      <span className={`stat ${className || ''}`}>{value}</span>
      <Text type="supporting">{label}</Text>
    </VStack>
  );
}

function Stats({counts}) {
  return (
    <HStack gap={5} align="center" wrap="wrap">
      {/* With no commits found, zeros here would claim more than is known. */}
      {counts.commits ? (
        <>
          <Stat value={`+${formatNumber(counts.added)}`} label="Added" className="added" />
          <Stat value={`−${formatNumber(counts.removed)}`} label="Removed" className="removed" />
          <Stat value={counts.files} label={counts.files === 1 ? 'File' : 'Files'} />
          <Stat value={counts.commits} label={counts.commits === 1 ? 'Commit' : 'Commits'} />
        </>
      ) : null}
      {counts.prompts ? (
        <>
          <Stat value={counts.prompts} label={counts.prompts === 1 ? 'Prompt' : 'Prompts'} />
          <Stat value={counts.sessions} label={counts.sessions === 1 ? 'Session' : 'Sessions'} />
        </>
      ) : null}
    </HStack>
  );
}

function CommitBody({commit, recorded}) {
  return (
    <VStack gap={5} paddingBlockEnd={4}>
      {commit.body?.trim() ? (
        <Text as="p" display="block" color="secondary" className="recorded">{commit.body.trim()}</Text>
      ) : null}
      {recorded ? (
        <VStack gap={1}>
          <Heading level={4}>Prompts that produced it</Heading>
          {commit.turns.length
            ? <PromptLinks turns={commit.turns} />
            : <Text color="secondary" display="block">No recorded prompt matches this commit.</Text>}
        </VStack>
      ) : null}
      {commit.nearby.length ? (
        <VStack gap={1}>
          <Heading level={4}>Earlier prompts with no commit found</Heading>
          <PromptLinks turns={commit.nearby} />
        </VStack>
      ) : null}
      <VStack gap={1}>
        <Heading level={4}>{commit.merge && commit.files.length ? 'Changed by the merge itself' : 'Files changed'}</Heading>
        {commit.cut ? (
          <Text display="block">This commit is too large to show in full. Its files are listed without their changes.</Text>
        ) : null}
        {commit.files.length
          ? <FileList files={commit.files} commit={commit} openFirst={commit.files.length === 1} />
          : <Text color="secondary" display="block">{noCommitFilesReason(commit)}</Text>}
      </VStack>
    </VStack>
  );
}

function EventTitle({title, detail, changes}) {
  return (
    <span className="row">
      <span className="grow">
        <Text display="block" weight="semibold">{title}</Text>
        <Text type="supporting" display="block">{detail}</Text>
      </span>
      <Changes {...changes} />
    </span>
  );
}

function Story({archive, open, onToggle}) {
  return (
    <VStack gap={0} className="rows">
      {archive.story.map(({kind, key, at, commit, change}) => (
        <Fold
          key={key}
          id={key}
          isOpen={open.has(key)}
          onToggle={(isOpen) => onToggle(key, isOpen)}
          trigger={kind === 'commit' ? (
            <EventTitle
              title={commit.title || commit.short}
              detail={[commit.short, formatMoment(at), commit.author, commit.turns.length && count(commit.turns.length, 'prompt')].filter(Boolean).join(' · ')}
              changes={commit}
            />
          ) : (
            <EventTitle
              title="Changed between prompts, outside the session"
              detail={[formatMoment(at), count(change.files.length, 'file')].filter(Boolean).join(' · ')}
              changes={totals(change.files)}
            />
          )}
        >
          {kind === 'commit' ? (
            <CommitBody commit={commit} recorded={archive.turns.length > 0} />
          ) : (
            <VStack gap={2} paddingBlockEnd={4}>
              <Text color="secondary" display="block">These changes appeared between two prompts. The recording can't say who made them.</Text>
              <FileList files={change.files} />
            </VStack>
          )}
        </Fold>
      ))}
    </VStack>
  );
}

/** Who wrote the text and how much of the branch it covers. */
function WritingNote({archive, status}) {
  if (status.state === 'shared') {
    const own = ownPromptsText(archive);
    return (
      <VStack gap={1}>
        <Text type="supporting" display="block" className="written">{sharedNote(archive)}</Text>
        {own ? <Text type="supporting" display="block" className="written">{own}</Text> : null}
      </VStack>
    );
  }
  return (
    <VStack gap={3}>
      {status.state === 'none' ? null : <Text type="supporting" display="block" className="written">{authorText(archive)}</Text>}
      {status.state === 'current' ? null : (
        <section className="todo">
          <VStack gap={0.5}>
            <Text display="block" weight="semibold">{status.text}</Text>
            <Text type="supporting" display="block">{status.detail}</Text>
          </VStack>
          {archive.writing.of === 0 ? null : <Command text="/agent-recap" />}
        </section>
      )}
    </VStack>
  );
}

function Intent({items, isShared}) {
  return (
    <Panel title="Intent" hint="What this branch set out to do.">
      <ul className="overview">
        {items.map((item, index) => (
          <li key={index}>
            <Text>{item.text}</Text>{' '}
            {isShared ? null : (
              <Text type="supporting">{item.turns.length ? <PromptRefs turns={item.turns} /> : 'Its prompts are no longer on this page'}</Text>
            )}
          </li>
        ))}
      </ul>
    </Panel>
  );
}

/** A few words of the conversation, so the page tells the story and not only its outline. */
function Excerpt({highlight, isShared}) {
  if (isShared) {
    const [first] = highlight.excerpts;
    return first ? <span className="said"><span className={first.from}><b>{first.from === 'reply' ? 'Agent' : 'Prompt'}</b> <span className="clamp">{first.text}</span></span></span> : null;
  }
  const {prompt, reply} = keyExchange(highlight) || {};
  if (!prompt && !reply) return null;
  return (
    <span className="said">
      {prompt ? <span className="prompt"><b>You</b> <span className="clamp">{prompt}</span></span> : null}
      {reply ? <span className="reply"><b>Claude</b> <span className="clamp">{reply}</span></span> : null}
    </span>
  );
}

/** What the branch comes to in code: every file, and the changes to the chosen one. */
function Code({commits, onReveal}) {
  const files = useMemo(() => branchFiles(commits), [commits]);
  const [path, setPath] = useState(null);
  if (!files.length) return null;
  const file = files.find((item) => item.path === path) || files[0];
  return (
    <section className="columns after">
      <Panel title={files.length === 1 ? 'File changed' : `${formatNumber(files.length)} files changed`}>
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
      </Panel>
      <Panel title="Changes" key={file.path}>
        <FileChanges
          file={file}
          titleOf={({commit}) => <Link type="inherit" hasUnderline href={commit.href} onClick={() => onReveal([`commit/${commit.hash}`])}>{commit.title || commit.short}</Link>}
        />
      </Panel>
    </section>
  );
}

function Highlights({highlights, isShared}) {
  return (
    <Panel title="How it got here" hint={highlights.length ? 'The highlights: decisions and turning points, in order.' : undefined}>
      {highlights.length ? (
        <ol className="rows plain">
          {highlights.map((highlight) => (
            <li key={highlight.id} className="moment opens">
              <span className="moment-number" aria-hidden="true">{highlight.number}</span>
              <VStack gap={1}>
                <HStack gap={2} align="center" wrap="wrap">
                  <Heading level={3}>
                    <Link type="inherit" color="primary" isStandalone href={highlight.href} className="moment-link">{highlight.title}</Link>
                  </Heading>
                  {highlight.pinned ? <Token size="sm" color="gray" label="Pinned by you" /> : null}
                </HStack>
                {highlight.reason ? <Text display="block">{highlight.reason}</Text> : null}
                {isShared ? (
                  <Text type="supporting" display="block">{[...sharedFacts(highlight), commitsText(highlight)].join(' · ')}</Text>
                ) : (
                  <Text type="supporting" display="block">
                    {turnsText(highlight.turns)}
                    {` · ${formatDays(highlight.turns[0].started_at, highlight.turns.at(-1).started_at)}`}
                    {highlight.edited.length ? ` · ${editedText(highlight)}` : ''}
                  </Text>
                )}
                <Excerpt highlight={highlight} isShared={isShared} />
                <Signals signals={highlight.signals} isShort />
              </VStack>
              <Icon icon="chevronRight" size="sm" />
            </li>
          ))}
        </ol>
      ) : <Text color="secondary" display="block">{isShared ? 'No highlights were shared.' : 'There are no highlights to show for these prompts.'}</Text>}
    </Panel>
  );
}

function Commits({archive, open, onToggle}) {
  return (
    <VStack gap={6}>
      <Panel title="Commits" hint={archive.commits.length ? `Open one to see its ${archive.turns.length ? 'prompts and ' : ''}files.` : undefined}>
        {archive.commits.length ? null : <Text color="secondary" display="block">{noCommitsReason(archive)}</Text>}
        <Story archive={archive} open={open} onToggle={onToggle} />
      </Panel>
      {archive.loose.length ? (
        <Panel title="Prompts with no commit found">
          <PromptLinks turns={archive.loose} />
        </Panel>
      ) : null}
      {archive.generatedAt ? <Text type="supporting">Built {formatMoment(archive.generatedAt)}</Text> : null}
    </VStack>
  );
}

/** Why there is no story here, and what to do about it. */
function Unrecorded({notice, canRecord}) {
  if (!canRecord) return <Banner status="info" title={notice.title} description={notice.detail || undefined} />;
  return (
    <section className="todo">
      <VStack gap={0.5}>
        <Text display="block" weight="semibold">{notice.title}</Text>
        <Text type="supporting" display="block">
          {notice.detail} To see the prompts behind a branch, type this in Claude Code. It asks before recording, and brings in past sessions it can still find.
        </Text>
      </VStack>
      <Command text="/agent-recap" />
    </section>
  );
}

export function BranchPage({archive, open, onToggle, onReveal, missingTarget}) {
  const {branch, commits, counts, summary, intent, highlights, isShared} = archive;
  const notice = noPromptsNotice(archive);
  const status = writingStatus(archive);
  const isWritten = Boolean(status) && status.state !== 'none';
  const facts = [
    branch.owner,
    branch.base && `from ${branch.base}`,
    periodText(archive) || formatRange(branch.started_at, branch.ended_at),
  ].filter(Boolean);
  const stats = counts.commits || counts.prompts ? <Stats counts={counts} /> : null;
  const also = alsoShared(archive);
  const recovered = branch.recovered && !notice ? (
    <Banner status="info" title="Some sessions were recovered afterwards" description="They come from Claude Code's own logs and may be incomplete." />
  ) : null;

  const head = (
    <VStack gap={2}>
      <Path repo={archive.repo}>Branch</Path>
      <Heading level={1} id="page-title" tabIndex={-1} className="branch-name">{branch.name}</Heading>
      <Text color="secondary" display="block">{facts.join(' · ')}</Text>
      {also ? <Text type="supporting" display="block" className="written">{also}</Text> : null}
    </VStack>
  );
  const missing = missingTarget ? (
    <Banner status="warning" title="That link points to something not in this recap" description="It may have been rewritten since, or be older than the period shown." />
  ) : null;

  if (!isWritten) {
    return (
      <VStack gap={6}>
      <Intro page="branch" />
      <section className="columns">
        <VStack gap={6}>
          {head}
          {status ? <WritingNote archive={archive} status={status} /> : null}
          {stats}
          {missing}
          {notice ? <Unrecorded notice={notice} canRecord={!branch.recorded} /> : recovered}
        </VStack>
        <Commits archive={archive} open={open} onToggle={onToggle} />
      </section>
      <Code commits={commits} onReveal={onReveal} />
      </VStack>
    );
  }
  // The story in words comes first. Counts and commits follow, for those who want them.
  return (
    <VStack gap={8}>
      <Intro page="branch" />
      <section className="columns">
        <VStack gap={6}>
          {head}
          {missing}
          <VStack gap={2}>
            {summary ? <Text size="lg" as="p" display="block" className="written">{summary}</Text> : null}
            <div className="stats-row">{stats}</div>
            <WritingNote archive={archive} status={status} />
          </VStack>
          {intent.length ? <Intent items={intent} isShared={isShared} /> : null}
        </VStack>
        <Highlights highlights={highlights} isShared={isShared} />
      </section>
      <Code commits={commits} onReveal={onReveal} />
      <section className="after">
        <VStack gap={6}>
          {recovered}
          <Commits archive={archive} open={open} onToggle={onToggle} />
        </VStack>
      </section>
    </VStack>
  );
}
