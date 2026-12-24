import {Banner} from '@astryxdesign/core/Banner';
import {Heading} from '@astryxdesign/core/Heading';
import {HStack} from '@astryxdesign/core/HStack';
import {Link} from '@astryxdesign/core/Link';
import {Text} from '@astryxdesign/core/Text';
import {VStack} from '@astryxdesign/core/VStack';
import {noCommitFilesReason, noCommitsReason, noPromptsNotice, periodText, totals} from './lib/archive.js';
import {count, formatMoment, formatNumber, formatRange} from './lib/format.js';
import {eventHref} from './lib/route.js';
import {Changes, FileList, Fold, Panel, PromptLinks} from './parts.jsx';

const OVERVIEW_LIMIT = 8;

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
          <Heading level={4}>Earlier prompts not in a commit</Heading>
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

export function BranchPage({archive, open, onToggle, onReveal, missingTarget}) {
  const {branch, commits, counts} = archive;
  const notice = noPromptsNotice(archive);
  const facts = [
    branch.owner,
    branch.base && `from ${branch.base}`,
    periodText(archive) || formatRange(branch.started_at, branch.ended_at),
  ].filter(Boolean);
  return (
    <section className="columns">
      <VStack gap={6}>
        <VStack gap={2}>
          {archive.repo ? <Text type="supporting">{archive.repo}</Text> : null}
          <Heading level={1} id="page-title" tabIndex={-1} className="branch-name">{branch.name}</Heading>
          <Text color="secondary" display="block">{facts.join(' · ')}</Text>
        </VStack>
        {counts.commits || counts.prompts ? <Stats counts={counts} /> : null}
        {missingTarget ? (
          <Banner status="warning" title="That link points to something not in this recap" description="It may have been rewritten since, or be older than the period shown." />
        ) : null}
        {notice ? (
          <Banner status="info" title={notice.title} description={notice.detail || undefined} />
        ) : branch.recovered ? (
          <Banner status="info" title="Some sessions were recovered afterwards" description="They come from Claude Code's own logs and may be incomplete." />
        ) : null}
        {commits.length ? (
          <Panel title="What changed">
            <ul className="overview">
              {commits.slice(0, OVERVIEW_LIMIT).map((commit) => (
                <li key={commit.hash}>
                  <Link color="primary" isStandalone href={eventHref(`commit/${commit.hash}`)} onClick={() => onReveal([`commit/${commit.hash}`])}>
                    {commit.title || commit.short}
                  </Link>
                </li>
              ))}
            </ul>
            {commits.length > OVERVIEW_LIMIT ? (
              <Text type="supporting">and {count(commits.length - OVERVIEW_LIMIT, 'more commit')}</Text>
            ) : null}
          </Panel>
        ) : null}
      </VStack>
      <VStack gap={6}>
        <Panel title="Commits">
          {commits.length ? null : <Text color="secondary" display="block">{noCommitsReason(archive)}</Text>}
          <Story archive={archive} open={open} onToggle={onToggle} />
        </Panel>
        {archive.loose.length ? (
          <Panel title="Prompts not in a commit">
            <PromptLinks turns={archive.loose} />
          </Panel>
        ) : null}
        {archive.generatedAt ? <Text type="supporting">Built {formatMoment(archive.generatedAt)}</Text> : null}
      </VStack>
    </section>
  );
}
