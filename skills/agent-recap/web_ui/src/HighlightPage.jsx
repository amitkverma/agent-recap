import {useState} from 'react';
import {Breadcrumbs, BreadcrumbItem} from '@astryxdesign/core/Breadcrumbs';
import {Button} from '@astryxdesign/core/Button';
import {Heading} from '@astryxdesign/core/Heading';
import {HStack} from '@astryxdesign/core/HStack';
import {Link} from '@astryxdesign/core/Link';
import {Text} from '@astryxdesign/core/Text';
import {Token} from '@astryxdesign/core/Token';
import {VStack} from '@astryxdesign/core/VStack';
import {noReplyReason} from './lib/archive.js';
import {count, formatDays, formatMoment} from './lib/format.js';
import {conversation, goneText, highlightAuthor, mainChange, turnsText} from './lib/highlights.js';
import {BRANCH_HREF, highlightHref, promptHref} from './lib/route.js';
import {Changes, Diff, Fold, Message, Panel, PromptRefs, Signals, TurnTokens} from './parts.jsx';

// Several messages share this page, so each shows less at first than on its own page.
const MESSAGE_LIMIT = 1500;

function SignalGroups({signals}) {
  const recorded = signals.filter((signal) => signal.recorded);
  const judged = signals.filter((signal) => !signal.recorded);
  return (
    <HStack gap={8} wrap="wrap">
      <VStack gap={1}>
        <Heading level={2} className="small-heading">Recorded</Heading>
        {recorded.length
          ? <Signals signals={recorded} />
          : <Text color="secondary" display="block">No stops, test results or large changes stand out here.</Text>}
      </VStack>
      {judged.length ? (
        <VStack gap={1}>
          <Heading level={2} className="small-heading">The agent's reading</Heading>
          <Signals signals={judged} says={false} />
        </VStack>
      ) : null}
    </HStack>
  );
}

function MainChange({highlight}) {
  const {turn, file, reason} = mainChange(highlight);
  if (reason) return <Text color="secondary" display="block">{reason}</Text>;
  return (
    <VStack gap={2}>
      <span className="row">
        <span className="grow">
          <Text type="code" display="block">{file.path}</Text>
          <Text type="supporting" display="block"><PromptRefs turns={[turn]} /> · picked by the agent</Text>
        </span>
        {file.omitted ? null : <Changes {...file} />}
      </span>
      <Diff file={file} />
    </VStack>
  );
}

function Files({files}) {
  const [open, setOpen] = useState('');
  return (
    <VStack gap={0} className="rows">
      {files.map(({path, added, removed, changes}) => (
        <Fold
          key={path}
          isOpen={open === path}
          onToggle={(isOpen) => setOpen(isOpen ? path : '')}
          trigger={
            <span className="row">
              <span className="grow"><Text type="code" display="block">{path}</Text></span>
              {changes.every(({file}) => file.omitted) ? <Text type="supporting">Not shown</Text> : <Changes added={added} removed={removed} />}
            </span>
          }
        >
          {changes.map(({turn, file}) => (
            <VStack key={turn.id} gap={1}>
              <Text type="supporting"><PromptRefs turns={[turn]} /></Text>
              <Diff file={file} />
            </VStack>
          ))}
        </Fold>
      ))}
    </VStack>
  );
}

function Exchange({turn, skipped}) {
  return (
    <>
      {skipped ? (
        <Text type="supporting" display="block" className="skipped">
          {count(skipped, 'prompt')} in between {skipped === 1 ? 'is' : 'are'} not part of this highlight
        </Text>
      ) : null}
      <Message
        from="prompt"
        level={3}
        limit={MESSAGE_LIMIT}
        title={<Link type="inherit" color="primary" hasUnderline href={promptHref(turn.id)}>Prompt {turn.number}</Link>}
        text={turn.prompt}
        missing="This prompt had no text."
      >
        <HStack gap={2} align="center" wrap="wrap">
          <Text type="supporting">{formatMoment(turn.started_at)}</Text>
          <TurnTokens turn={turn} />
        </HStack>
      </Message>
      <Message from="reply" level={4} limit={MESSAGE_LIMIT} text={turn.reply} missing={noReplyReason(turn)}>
        {turn.files.length ? (
          <Text type="supporting" display="block">
            Changed {turn.files.slice(0, 3).map((file) => file.path).join(', ')}
            {turn.files.length > 3 ? ` and ${turn.files.length - 3} more` : ''}
          </Text>
        ) : null}
      </Message>
    </>
  );
}

export function HighlightPage({archive, highlight, isOldLink, onStep}) {
  const {highlights, branch} = archive;
  const previous = highlights[highlight.index - 1];
  const next = highlights[highlight.index + 1];
  const {turns, files} = highlight;
  const facts = [
    turnsText(turns),
    formatDays(turns[0].started_at, turns.at(-1).started_at),
    files.length && count(files.length, 'file'),
  ].filter(Boolean);
  const showMain = () => {
    const place = document.getElementById('main-change');
    place?.scrollIntoView({block: 'start'});
    place?.focus({preventScroll: true});
  };

  return (
    <VStack gap={6}>
      <VStack gap={3}>
        <HStack gap={3} align="center" justify="between" wrap="wrap">
          <Breadcrumbs label="Path">
            <BreadcrumbItem href={BRANCH_HREF}>{branch.name}</BreadcrumbItem>
            <BreadcrumbItem isCurrent>{`Highlight ${highlight.number}`}</BreadcrumbItem>
          </Breadcrumbs>
          <HStack gap={2}>
            {previous ? <Button size="sm" label="Previous highlight" href={highlightHref(previous.id)} onClick={onStep}>Previous</Button> : null}
            {next ? <Button size="sm" label="Next highlight" href={highlightHref(next.id)} onClick={onStep}>Next</Button> : null}
          </HStack>
        </HStack>
        <HStack gap={3} align="center" wrap="wrap">
          <Heading level={1} id="page-title" tabIndex={-1} className="written">{highlight.title}</Heading>
          {highlight.pinned ? <Token size="sm" color="gray" label="Pinned by the user" /> : null}
        </HStack>
        {highlight.reason ? <Text size="lg" as="p" display="block" className="written">{highlight.reason}</Text> : null}
        <Text type="supporting" display="block">
          Highlight {highlight.number} of {highlights.length} · {facts.join(' · ')} · {highlightAuthor(highlight)}
        </Text>
        {isOldLink ? <Text display="block">The highlight this link was made for has since become part of this one.</Text> : null}
        {highlight.gone ? <Text display="block">{goneText(highlight)}</Text> : null}
        {/* On a narrow screen the changes sit below the whole conversation. */}
        {files.length ? <HStack className="narrow-only"><Button size="sm" label={mainChange(highlight).file ? 'Go to the main change' : 'Go to the files'} onClick={showMain} /></HStack> : null}
      </VStack>
      <SignalGroups signals={highlight.signals} />
      {/* A new highlight starts fresh here, while Previous and Next above keep their focus. */}
      <section className="columns" key={highlight.id}>
        <Panel title="Conversation">
          {conversation(highlight).map(({turn, skipped}) => <Exchange key={turn.id} turn={turn} skipped={skipped} />)}
        </Panel>
        <VStack gap={6}>
          <VStack id="main-change" tabIndex={-1}>
            <Panel title="Main change"><MainChange highlight={highlight} /></Panel>
          </VStack>
          {files.length ? <Panel title="All files changed"><Files files={files} /></Panel> : null}
        </VStack>
      </section>
    </VStack>
  );
}
