import {useState} from 'react';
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
import {FileChanges, FileChips, Message, Panel, Path, PromptRefs, Signals, TurnTokens} from './parts.jsx';

// Several messages share this page, so each shows less at first than on its own page.
const MESSAGE_LIMIT = 1500;

function Exchange({turn, skipped, selected, onSelect}) {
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
        title={<>You · <Link type="inherit" color="primary" hasUnderline href={turn.href}>Prompt {turn.number}</Link></>}
        text={turn.prompt}
        missing="This prompt had no text."
      >
        <HStack gap={2} align="center" wrap="wrap">
          <Text type="supporting">{formatMoment(turn.started_at)}</Text>
          <TurnTokens turn={turn} />
        </HStack>
      </Message>
      <Message from="reply" level={4} limit={MESSAGE_LIMIT} text={turn.reply} missing={noReplyReason(turn)}>
        <FileChips files={turn.files} selected={selected} onSelect={onSelect} label={`Files changed in prompt ${turn.number}`} />
      </Message>
    </>
  );
}

/** The way up, and the buttons to the highlights beside this one. */
export function HighlightPath({archive, highlight, onStep}) {
  const previous = archive.highlights[highlight.index - 1];
  const next = archive.highlights[highlight.index + 1];
  return (
    <HStack gap={3} align="center" justify="between" wrap="wrap">
      <Path repo={archive.repo} branch={{name: archive.branch.name, href: archive.href}}>{`Highlight ${highlight.number}`}</Path>
      <HStack gap={2}>
        {previous ? <Button size="sm" label="Previous highlight" href={previous.href} onClick={onStep}>Previous</Button> : null}
        {next ? <Button size="sm" label="Next highlight" href={next.href} onClick={onStep}>Next</Button> : null}
      </HStack>
    </HStack>
  );
}

export function HighlightPage({archive, highlight, isOldLink, onStep}) {
  const {highlights} = archive;
  const {turns, files} = highlight;
  const facts = [
    turnsText(turns),
    formatDays(turns[0].started_at, turns.at(-1).started_at),
    files.length && count(files.length, 'file'),
  ].filter(Boolean);
  const main = mainChange(highlight);
  const [chosen, setChosen] = useState({});
  // A choice made on another highlight doesn't carry over.
  const selected = (chosen.id === highlight.id && chosen.path) || main.file?.path || files[0]?.path;
  const file = files.find((item) => item.path === selected);
  const select = (path) => {
    setChosen({id: highlight.id, path});
    // On a narrow screen the change sits below the whole conversation.
    requestAnimationFrame(() => document.getElementById('change')?.scrollIntoView({block: 'nearest'}));
  };

  return (
    <VStack gap={6}>
      <VStack gap={3}>
        <HighlightPath archive={archive} highlight={highlight} onStep={onStep} />
        <HStack gap={3} align="center" wrap="wrap">
          <Heading level={1} id="page-title" tabIndex={-1} className="written">{highlight.title}</Heading>
          {highlight.pinned ? <Token size="sm" color="gray" label="Pinned by you" /> : null}
        </HStack>
        {highlight.reason ? <Text size="lg" as="p" display="block" className="written">{highlight.reason}</Text> : null}
        <Text type="supporting" display="block">
          Highlight {highlight.number} of {highlights.length} · {facts.join(' · ')} · {highlightAuthor(highlight)}
        </Text>
        {isOldLink ? <Text display="block">The highlight this link was made for has since become part of this one.</Text> : null}
        {highlight.gone ? <Text display="block">{goneText(highlight)}</Text> : null}
      </VStack>
      {files.length || highlight.signals.length ? (
        <section className="strip-bar">
          <FileChips files={files} selected={selected} onSelect={select} label="Files changed" />
          <Signals signals={highlight.signals} />
        </section>
      ) : null}
      {/* A new highlight starts fresh here, while Previous and Next above keep their focus. */}
      <section className="columns" key={highlight.id}>
        <Panel title="Conversation">
          {conversation(highlight).map(({turn, skipped}) => <Exchange key={turn.id} turn={turn} skipped={skipped} selected={selected} onSelect={select} />)}
        </Panel>
        <section id="change" className="beside">
          <Panel title="What it changed">
            {file ? (
              <FileChanges
                file={file}
                titleOf={({turn}) => <PromptRefs turns={[turn]} />}
                note={file.path === main.file?.path ? 'The main change, picked by the agent' : undefined}
              />
            ) : <Text color="secondary" display="block">{main.reason}</Text>}
          </Panel>
        </section>
      </section>
    </VStack>
  );
}
