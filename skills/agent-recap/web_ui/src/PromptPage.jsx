import {useState} from 'react';
import {Breadcrumbs, BreadcrumbItem} from '@astryxdesign/core/Breadcrumbs';
import {Button} from '@astryxdesign/core/Button';
import {Heading} from '@astryxdesign/core/Heading';
import {HStack} from '@astryxdesign/core/HStack';
import {Link} from '@astryxdesign/core/Link';
import {Text} from '@astryxdesign/core/Text';
import {Token} from '@astryxdesign/core/Token';
import {VStack} from '@astryxdesign/core/VStack';
import {labelMeaning, noFilesReason, noReplyReason} from './lib/archive.js';
import {count, formatDuration, formatMoment, formatTokens} from './lib/format.js';
import {BRANCH_HREF, eventHref, highlightHref, promptHref} from './lib/route.js';
import {FileList, Fold, Message, Panel, TurnTokens} from './parts.jsx';

function OutsideChanges({changes, when}) {
  const [isOpen, setOpen] = useState(false);
  const files = changes.flatMap((change) => change.files);
  if (!files.length) return null;
  return (
    <VStack gap={0} className="rows">
      <Fold
        isOpen={isOpen}
        onToggle={setOpen}
        trigger={<Text>{count(files.length, 'file')} changed between prompts, {when} this one</Text>}
      >
        <FileList files={files} />
      </Fold>
    </VStack>
  );
}

export function PromptPage({archive, turn, onStep}) {
  const {turns, outside, branch} = archive;
  const previous = turns[turn.index - 1];
  const next = turns[turn.index + 1];
  const tools = Object.entries(turn.tools || {}).sort((a, b) => b[1] - a[1]);
  const facts = [
    formatMoment(turn.started_at),
    formatDuration(turn.started_at, turn.ended_at),
    turn.model,
    turn.tokens ? `${formatTokens(turn.tokens)} tokens` : '',
  ].filter(Boolean);
  const isLast = turn.index === turns.length - 1;

  return (
    <VStack gap={6}>
      <VStack gap={3}>
        <HStack gap={3} align="center" justify="between" wrap="wrap">
          <Breadcrumbs label="Path">
            <BreadcrumbItem href={BRANCH_HREF}>{branch.name}</BreadcrumbItem>
            <BreadcrumbItem isCurrent>{`Prompt ${turn.number}`}</BreadcrumbItem>
          </Breadcrumbs>
          <HStack gap={2}>
            {previous ? <Button size="sm" label="Previous prompt" href={promptHref(previous.id)} onClick={onStep}>Previous</Button> : null}
            {next ? <Button size="sm" label="Next prompt" href={promptHref(next.id)} onClick={onStep}>Next</Button> : null}
          </HStack>
        </HStack>
        <HStack gap={3} align="center" wrap="wrap">
          <Heading level={1} id="page-title" tabIndex={-1}>Prompt {turn.number} of {turns.length}</Heading>
          <TurnTokens turn={turn} />
          {turn.source === 'recovered' ? <Token size="sm" color="gray" label="Recovered" /> : null}
        </HStack>
        <Text color="secondary" display="block">{facts.join(' · ')}</Text>
        {turn.highlight ? (
          <Text display="block" className="written">
            Part of highlight {turn.highlight.number}: <Link type="inherit" hasUnderline href={highlightHref(turn.highlight.id)}>{turn.highlight.title}</Link>
          </Text>
        ) : null}
        {labelMeaning(turn.label) ? <Text display="block">{labelMeaning(turn.label)}</Text> : null}
        {turn.source === 'recovered' ? (
          <Text display="block">This session was recovered from Claude Code's own logs, so it may be incomplete.</Text>
        ) : null}
        {turn.shared ? (
          <Text display="block">Another session was working in the same folder, so some changes may belong to it.</Text>
        ) : null}
      </VStack>
      {/* A new prompt starts fresh here, while Previous and Next above keep their focus. */}
      <section className="columns" key={turn.id}>
        <VStack gap={4}>
          <OutsideChanges when="before" changes={outside.filter((change) => change.slot === turn.index)} />
          <Message from="prompt" text={turn.prompt} missing="This prompt had no text." />
          <Message from="reply" text={turn.reply} missing={noReplyReason(turn)} />
          {isLast ? <OutsideChanges when="after" changes={outside.filter((change) => change.slot > turn.index)} /> : null}
        </VStack>
        <VStack gap={6}>
          <Panel title="Files changed">
            {turn.incomplete && turn.files.length ? (
              <Text display="block">This prompt's changes could not be fully recorded, so some may be missing here.</Text>
            ) : null}
            {turn.files.length
              ? <FileList files={turn.files} openFirst />
              : <Text color="secondary" display="block">{noFilesReason(turn)}</Text>}
          </Panel>
          {turn.commits.length ? (
            <Panel title={turn.commits.length === 1 ? 'Commit' : 'Commits'}>
              <ul className="overview">
                {turn.commits.map((commit) => (
                  <li key={commit.hash}>
                    <Link isStandalone color="primary" href={eventHref(`commit/${commit.hash}`)}>{commit.title || commit.short}</Link>
                    {' '}<Text type="code" color="secondary">{commit.short}</Text>
                  </li>
                ))}
              </ul>
            </Panel>
          ) : null}
          {turn.tests?.length ? (
            <Panel title="Tests">
              <ul className="rows plain">
                {turn.tests.map((test, index) => (
                  <li key={index}>
                    <span className="row padded">
                      <span className="grow"><Text type="code">{test.command}</Text></span>
                      <HStack gap={2}>
                        {test.failed ? <Token size="sm" color="red" label={`${test.failed} failed`} /> : null}
                        {test.passed ? <Token size="sm" color="green" label={`${test.passed} passed`} /> : null}
                        {!test.failed && !test.passed ? <Text type="supporting">No counts recorded</Text> : null}
                      </HStack>
                    </span>
                  </li>
                ))}
              </ul>
            </Panel>
          ) : null}
          {tools.length ? (
            <Panel title="Tools used">
              <HStack gap={2} wrap="wrap">
                {tools.map(([name, uses]) => <Token key={name} size="sm" color="gray" label={`${name} ${uses}`} />)}
              </HStack>
            </Panel>
          ) : null}
          {turn.subagents?.length ? (
            <Panel title="Subagents">
              <ul className="overview">
                {turn.subagents.map((agent, index) => (
                  <li key={agent.id ?? index}>
                    <Text>{agent.description || 'No description recorded'}</Text>
                    {agent.type ? <>{' '}<Text type="supporting">{agent.type}</Text></> : null}
                  </li>
                ))}
              </ul>
            </Panel>
          ) : null}
        </VStack>
      </section>
    </VStack>
  );
}
