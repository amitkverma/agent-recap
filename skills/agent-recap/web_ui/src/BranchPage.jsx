import {Banner} from '@astryxdesign/core/Banner';
import {Button} from '@astryxdesign/core/Button';
import {Heading} from '@astryxdesign/core/Heading';
import {HStack} from '@astryxdesign/core/HStack';
import {Icon} from '@astryxdesign/core/Icon';
import {Link} from '@astryxdesign/core/Link';
import {Text} from '@astryxdesign/core/Text';
import {Token} from '@astryxdesign/core/Token';
import {TreeList} from '@astryxdesign/core/TreeList';
import {VStack} from '@astryxdesign/core/VStack';
import {noCommitFilesReason, noCommitsReason, noPromptsNotice, periodText, totals} from './lib/archive.js';
import {count, formatDays, formatMoment, formatNumber, formatRange} from './lib/format.js';
import {editedText, turnsText, writingStatus} from './lib/highlights.js';
import {branchFiles, filesName, isShown, keyExchange} from './lib/story.js';
import {commitsText, ownPromptsText, sharedFacts, sharedNote} from './lib/shared.js';
import {documentRows, needsJira} from './lib/documents.js';
import {moduleTree} from './lib/modules.js';
import {emptyText} from './lib/steps.js';
import {Diagram} from './Diagram.jsx';
import {Command, Intro} from './Help.jsx';
import {Changes, FileList, Fold, Panel, PromptLinks, PromptRefs, Signals, Summary, ToolsAndSkills} from './parts.jsx';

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

function Story({archive, events = archive.story, open, onToggle}) {
  return (
    <VStack gap={0} className="rows">
      {events.map(({kind, key, at, commit, change}) => (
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

/** Whose text a shared branch shows, or that there is none yet. */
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
  if (status.state !== 'none') return null;
  return (
    <section className="todo">
      <VStack gap={0.5}>
        <Text display="block" weight="semibold">{status.text}</Text>
        <Text type="supporting" display="block">{status.detail}</Text>
      </VStack>
      {archive.writing.of === 0 ? null : <Command text="/agent-recap" />}
    </section>
  );
}

const DocumentName = ({item}) => (item.url
  ? <Link type="inherit" hasUnderline isExternalLink href={item.url}>{item.name}</Link>
  : <>{item.name} <Text type="supporting">{item.reason}</Text></>);

/** The documents and tickets behind the branch. Every row stays, so what is missing shows too. */
function Documents({archive, hasAdrs = true}) {
  const rows = documentRows(archive)?.filter(({kind}) => hasAdrs || kind !== 'adr');
  if (!rows) return null;
  return (
    <Panel title="Documents" hint="Changed on this branch, or named in its commits and prompts.">
      <dl className="documents">
        {rows.map(({kind, label, items, more}) => (
          <div key={kind}>
            <dt>{label}</dt>
            {items.map((item) => <dd key={item.title} title={item.title}><DocumentName item={item} /></dd>)}
            {more ? <dd><Text type="supporting">and {more} more</Text></dd> : null}
            {items.length ? null : <dd><Text type="supporting">None found</Text></dd>}
          </div>
        ))}
      </dl>
      {needsJira(rows) ? (
        <Text type="supporting" display="block">To link tickets, run <code>git config agent-recap.jira https://your-company.atlassian.net</code> in this repo, then reload.</Text>
      ) : null}
    </Panel>
  );
}

function Adrs({archive}) {
  const adrs = documentRows(archive)?.find(({kind}) => kind === 'adr');
  if (!adrs) return null;
  return (
    <Panel title="ADRs" hint="Architecture decision records changed on this branch, or named in it.">
      {adrs.items.length ? (
        <ul className="requirements">
          {adrs.items.map((item) => <li key={item.title} title={item.title}><Text><DocumentName item={item} /></Text></li>)}
          {adrs.more ? <li><Text type="supporting">and {adrs.more} more</Text></li> : null}
        </ul>
      ) : <Text color="secondary" display="block">None found.</Text>}
    </Panel>
  );
}

/** Texts that each name the prompts they come from. */
function Sourced({items, isShared}) {
  return (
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
  );
}

/** One part of the design, which says so when there is nothing in it. */
function Part({archive, title, hint, isEmpty, children}) {
  return (
    <Panel title={title} hint={hint}>
      {isEmpty ? <Text color="secondary" display="block">{emptyText(archive)}</Text> : children}
    </Panel>
  );
}

function moduleRow({id, name, text, status, file, children}) {
  return {
    id,
    label: (
      <span className="module">
        <span className="module-name">{name}</span>
        {text ? <span className="module-text">{text}</span> : null}
        {status ? <Token size="sm" color={status === 'Deleted' ? 'red' : status === 'New' ? 'green' : 'gray'} label={status} /> : null}
      </span>
    ),
    endContent: file ? <Changes {...file} /> : undefined,
    isExpanded: true,
    ...(children.length ? {children: children.map(moduleRow)} : {}),
  };
}

/** The changed files as a tree, each with what it is for beside it where the write-up says so. */
function ModuleChanges({archive}) {
  const {items, left} = moduleTree(archive);
  return (
    <Panel title="Module changes" hint="The files this branch changed, and what the main ones are for.">
      {items.length ? <TreeList className="modules" density="compact" aria-label="Module changes" items={items.map(moduleRow)} /> : <Text color="secondary" display="block">{noCommitsReason(archive) || 'No files changed.'}</Text>}
      {left ? <Text type="supporting" display="block">{count(left, 'more file')} changed. <Link type="inherit" hasUnderline href={archive.filesHref}>See them all</Link></Text> : null}
    </Panel>
  );
}

const Interfaces = ({items}) => (
  <ul className="interfaces">
    {items.map(({name, text, code}, index) => (
      <li key={index}>
        <Heading level={3} className="interface-name">{name}</Heading>
        <Text display="block">{text}</Text>
        {code ? <pre className="diff" tabIndex={0} role="region" aria-label={`Code of ${name}`} data-scrolls=""><code>{code}</code></pre> : null}
      </li>
    ))}
  </ul>
);

const MOST_FILES = 8;

/** The files the branch changed, in short. The last step has every one, with its changes. */
function FileSummary({archive, stats}) {
  const files = branchFiles(archive.commits);
  return (
    <Panel title="File changes">
      <div className="stats-row">{stats}</div>
      {files.length ? (
        <>
          <ul className="file-names">
            {files.slice(0, MOST_FILES).map((file) => (
              <li key={file.path}>
                <Text type="code">{file.path}</Text>
                {isShown(file) ? <Changes {...file} /> : <Text type="supporting">Not shown</Text>}
              </li>
            ))}
          </ul>
          <div><Button size="sm" label={files.length > MOST_FILES ? `See all ${files.length} files` : 'See the changes'} href={archive.filesHref} /></div>
        </>
      ) : <Text color="secondary" display="block">{noCommitsReason(archive) || 'No files changed.'}</Text>}
    </Panel>
  );
}

function RequirementsStep({archive, status}) {
  const {summary, design} = archive;
  return (
    <section className="columns even">
      <VStack gap={6}>
        <Panel title="Functional requirements" hint="What the product must do after this branch.">
          {summary ? <Summary text={summary} /> : <Text color="secondary" display="block">No summary.</Text>}
        </Panel>
        <Part archive={archive} title="Non-functional requirements" hint="How well it must do it: speed, limits, safety." isEmpty={!design?.quality.length}>
          <ul className="requirements">{design?.quality.map((text, index) => <li key={index}><Text className="written">{text}</Text></li>)}</ul>
        </Part>
        <Documents archive={archive} hasAdrs={false} />
        <WritingNote archive={archive} status={status} />
      </VStack>
      <VStack gap={6}>
        <Part archive={archive} title="Decisions and rationale" hint="What was chosen, and why." isEmpty={!design?.decisions.length}>
          <Sourced items={design?.decisions || []} />
        </Part>
        <Adrs archive={archive} />
      </VStack>
    </section>
  );
}

function DesignStep({archive}) {
  const {design} = archive;
  const {diagram, architecture, interfaces = []} = design || {};
  return (
    <VStack gap={8}>
      <Part archive={archive} title="Architecture" hint="The main parts, and how work goes from one to the next." isEmpty={!architecture && !diagram}>
        {diagram ? <Diagram diagram={diagram} /> : null}
        {architecture ? <Summary text={architecture} /> : null}
      </Part>
      <ModuleChanges archive={archive} />
      <Part archive={archive} title="Components and interfaces" hint="What other code calls or depends on." isEmpty={!interfaces.length}>
        <Interfaces items={interfaces} />
      </Part>
    </VStack>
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

function Highlights({highlights, isShared}) {
  return (
    <Panel title="Key milestones" hint={highlights.length ? 'The highlights: decisions and turning points, in order.' : undefined}>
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
      {archive.generatedAt ? <Text type="supporting">Built {formatMoment(archive.generatedAt)}</Text> : null}
    </VStack>
  );
}

/** What a link to a commit, or to a change between prompts, leads to on a branch with a story. */
function Linked({archive, events, open, onToggle}) {
  const title = events.some((event) => event.kind === 'commit') ? (events.length === 1 ? 'Commit' : 'Commits') : 'Change between prompts';
  return (
    <section className="after linked">
      <VStack gap={2}>
        <HStack gap={3} align="center">
          <Heading level={2}>{title}</Heading>
          <Button size="sm" label="Close" href={archive.storyHref} />
        </HStack>
        <Story archive={archive} events={events} open={open} onToggle={onToggle} />
      </VStack>
    </section>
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

/** A branch nobody wrote up is one page. A written one is told in steps, and `step` is the one to show. */
export function BranchPage({archive, step, open, onToggle, linked, missingTarget}) {
  const {branch, counts, intent, highlights, isShared} = archive;
  const notice = noPromptsNotice(archive);
  const status = writingStatus(archive);
  const facts = [
    branch.owner,
    branch.base && `from ${branch.base}`,
    periodText(archive) || formatRange(branch.started_at, branch.ended_at),
  ].filter(Boolean);
  const stats = counts.commits || counts.prompts ? <Stats counts={counts} /> : null;
  const recovered = branch.recovered && !notice ? (
    <Banner status="info" title="Some sessions were recovered afterwards" description="They come from Claude Code's own logs and may be incomplete." />
  ) : null;
  const missing = missingTarget ? (
    <Banner status="warning" title="That link points to something not in this recap" description="It may have been rewritten since, or be older than the period shown." />
  ) : null;

  if (!step) {
    return (
      <VStack gap={6}>
      <Intro page="branch" />
      <section className="columns">
        <VStack gap={6}>
          <VStack gap={2}>
            <Heading level={1} id="page-title" tabIndex={-1} className="branch-name">{branch.name}</Heading>
            <Text color="secondary" display="block">{facts.join(' · ')}</Text>
          </VStack>
          {status ? <WritingNote archive={archive} status={status} /> : null}
          {stats}
          {/* With nothing to draw a timeline from, its last step needs another way in. */}
          {counts.files && !archive.turns.length ? <div><Button label={`See ${filesName(counts.files)}`} href={archive.filesHref} /></div> : null}
          <Documents archive={archive} />
          <ToolsAndSkills turns={archive.turns} />
          {missing}
          {notice ? <Unrecorded notice={notice} canRecord={!branch.recorded} /> : recovered}
        </VStack>
        <Commits archive={archive} open={open} onToggle={onToggle} />
      </section>
      </VStack>
    );
  }
  // A commit shows only when a link leads to it.
  const events = archive.story.filter((event) => linked.includes(event.key));
  return (
    <VStack gap={6}>
      <Intro page="branch" />
      <VStack gap={1}>
        <Heading level={1} id="page-title" tabIndex={-1}>{step.name}</Heading>
        <Text color="secondary" display="block">{[branch.name, ...facts].join(' · ')}</Text>
      </VStack>
      {missing}
      {archive.design || isShared || step.page === 'change' ? null : (
        <section className="todo">
          <VStack gap={0.5}>
            <Text display="block" weight="semibold">This recap is from before it had a design</Text>
            <Text type="supporting" display="block">To add the parts marked “Not written yet”, have it written again. Pinned highlights and your own wording stay.</Text>
          </VStack>
          <Command text="/agent-recap start over" />
        </section>
      )}
      {step.page === 'branch' ? <RequirementsStep archive={archive} status={status} /> : null}
      {step.page === 'design' ? <DesignStep archive={archive} /> : null}
      {step.page === 'change' ? (
        <section className="columns">
          <VStack gap={6}>
            <FileSummary archive={archive} stats={stats} />
            {intent.length ? <Panel title="Intent" hint="What this branch set out to do."><Sourced items={intent} isShared={isShared} /></Panel> : null}
            <ToolsAndSkills turns={archive.turns} />
            {recovered}
          </VStack>
          <Highlights highlights={highlights} isShared={isShared} />
        </section>
      ) : null}
      {events.length ? <Linked archive={archive} events={events} open={open} onToggle={onToggle} /> : null}
    </VStack>
  );
}
