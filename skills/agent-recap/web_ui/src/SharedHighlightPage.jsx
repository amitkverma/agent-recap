import {Heading} from '@astryxdesign/core/Heading';
import {Link} from '@astryxdesign/core/Link';
import {Section} from '@astryxdesign/core/Section';
import {Text} from '@astryxdesign/core/Text';
import {VStack} from '@astryxdesign/core/VStack';
import {HighlightPath} from './HighlightPage.jsx';
import {formatMoment} from './lib/format.js';
import {excerptTitle, noSharedCommitsReason, sharedFacts, sharedNote} from './lib/shared.js';
import {Panel} from './parts.jsx';

/** Exactly as typed: unlike a prompt recorded here, someone else's words get no formatting. */
function Excerpt({excerpt}) {
  return (
    <Section variant="muted" padding={4} className={`message ${excerpt.from}`}>
      <VStack gap={2}>
        <Heading level={3}>{excerptTitle(excerpt)}</Heading>
        <blockquote className="recorded"><Text>{excerpt.text}</Text></blockquote>
      </VStack>
    </Section>
  );
}

function FoundCommits({highlight}) {
  const {commits} = highlight;
  if (!commits.length) return <Text color="secondary" display="block">{noSharedCommitsReason(highlight)}</Text>;
  return (
    <VStack gap={3}>
      <ul className="overview">
        {commits.map((commit) => (
          <li key={commit.hash}>
            {commit.href ? <Link isStandalone color="primary" href={commit.href}>{commit.title || commit.short}</Link> : <Text type="code">{commit.short}</Text>}
            <Text type="supporting" display="block">
              {commit.href ? [commit.short, formatMoment(commit.at), commit.author].filter(Boolean).join(' · ') : "Not among this branch's commits"}
            </Text>
          </li>
        ))}
      </ul>
      <Text type="supporting" display="block">Matched by their changed lines. That doesn't confirm what the text says.</Text>
    </VStack>
  );
}

/** A highlight from a file someone else committed: its words, and what this clone has to go with them. */
export function SharedHighlightPage({archive, highlight, onStep}) {
  const {title, reason, excerpts, paths} = highlight;
  return (
    <VStack gap={6}>
      <VStack gap={3}>
        <HighlightPath archive={archive} highlight={highlight} onStep={onStep} />
        <Heading level={1} id="page-title" tabIndex={-1} className="written">{title}</Heading>
        {reason ? <Text size="lg" as="p" display="block" className="written">{reason}</Text> : null}
        <Text type="supporting" display="block">
          {[`Highlight ${highlight.number} of ${archive.highlights.length}`, ...sharedFacts(highlight)].join(' · ')}
        </Text>
        <Text type="supporting" display="block" className="written">{sharedNote(archive)}</Text>
      </VStack>
      <section className="columns" key={highlight.id}>
        <Panel title="Excerpts">
          {excerpts.length
            ? excerpts.map((excerpt, index) => <Excerpt key={index} excerpt={excerpt} />)
            : <Text color="secondary" display="block">No excerpts were shared for this highlight.</Text>}
        </Panel>
        <VStack gap={6}>
          <Panel title="Commits found here"><FoundCommits highlight={highlight} /></Panel>
          <Panel title="Files it names">
            {paths.length ? (
              <ul className="overview">{paths.map((path, index) => <li key={index}><Text type="code">{path}</Text></li>)}</ul>
            ) : <Text color="secondary" display="block">It names no files.</Text>}
          </Panel>
        </VStack>
      </section>
    </VStack>
  );
}
