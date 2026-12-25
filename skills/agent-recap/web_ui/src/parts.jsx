import {useMemo, useState} from 'react';
import {Breadcrumbs, BreadcrumbItem} from '@astryxdesign/core/Breadcrumbs';
import {Button} from '@astryxdesign/core/Button';
import {Collapsible} from '@astryxdesign/core/Collapsible';
import {Heading} from '@astryxdesign/core/Heading';
import {HStack} from '@astryxdesign/core/HStack';
import {Icon} from '@astryxdesign/core/Icon';
import {IconButton} from '@astryxdesign/core/IconButton';
import {Link} from '@astryxdesign/core/Link';
import {Section} from '@astryxdesign/core/Section';
import {Text} from '@astryxdesign/core/Text';
import {Token} from '@astryxdesign/core/Token';
import {VStack} from '@astryxdesign/core/VStack';
import {creditText, endText, labelName, missingDiffReason} from './lib/archive.js';
import {isShown} from './lib/story.js';
import {parseDiff} from './lib/diff.js';
import {count, formatMoment, formatNumber} from './lib/format.js';
import {turnRefs} from './lib/highlights.js';
import {REPO_HREF} from './lib/route.js';
import {requirements} from './lib/summary.js';
import {oneLine, parseText} from './lib/text.js';
import {toolsAndSkills} from './lib/tools.js';

const LONG_DIFF = 400;
const LONG_TEXT = 6000;

export function Changes({added, removed}) {
  return (
    <span className="changes">
      <span className="added">+{formatNumber(added)}</span> <span className="removed">−{formatNumber(removed)}</span>
    </span>
  );
}

/** Always in sight on a branch's pages: how the reader got here, and the way to the stops on either side. */
export function PathBar({repo, trail, position, previous = null, next = null, onStep}) {
  return (
    <div className="path-bar">
      <div className="path-inner">
        {onStep ? (
          <span className="path-steps">
            <IconButton size="sm" label={previous ? `Back to ${previous.name}` : 'Nothing before this'} icon={<Icon icon="chevronLeft" />} isDisabled={!previous} onClick={() => onStep(previous)} />
            <IconButton size="sm" variant={next ? 'primary' : 'secondary'} label={next ? `On to ${next.name}` : 'Nothing after this'} icon={<Icon icon="chevronRight" />} isDisabled={!next} onClick={() => onStep(next)} />
          </span>
        ) : null}
        <Breadcrumbs label="You are here" className="path">
          <BreadcrumbItem href={REPO_HREF}>{repo || 'All branches'}</BreadcrumbItem>
          {trail.map(({label, number, href}, index) => (
            <BreadcrumbItem key={index} {...(index === trail.length - 1 ? {isCurrent: true} : {href})}>
              <span className="crumb" title={label}>
                {number ? <span className="crumb-number">{number}</span> : null}
                <span className="crumb-label">{label}</span>
              </span>
            </BreadcrumbItem>
          ))}
        </Breadcrumbs>
        {position ? <span className="path-position">{position}</span> : null}
      </div>
    </div>
  );
}

/** A page with something to say instead of something to show. */
export function Notice({title, detail, path, children}) {
  return (
    <VStack gap={3} maxWidth="60ch">
      {path}
      <Heading level={1} id="page-title" tabIndex={-1} className="written">{title}</Heading>
      <Text color="secondary" display="block" className="written">{detail}</Text>
      {children}
    </VStack>
  );
}

/** `hint` says what the part is for, in one plain sentence. */
export function Panel({title, hint, children}) {
  return (
    <VStack gap={2} as="section" className="panel">
      <VStack gap={0.5}>
        <Heading level={2}>{title}</Heading>
        {hint ? <Text color="secondary" display="block">{hint}</Text> : null}
      </VStack>
      {children}
    </VStack>
  );
}

/** A yes or no the reader chose, kept for their next visit. */
export function useRemembered(key) {
  const [isOn, setOn] = useState(() => {
    try {
      return window.localStorage.getItem(key) === 'yes';
    } catch {
      return false;
    }
  });
  const choose = (value) => {
    setOn(value);
    try {
      window.localStorage.setItem(key, value ? 'yes' : 'no');
    } catch {
      // Storage can be turned off. The choice then lasts until the page is left.
    }
  };
  return [isOn, choose];
}

/** A row that opens. What's inside is built only while it is open. */
export function Fold({trigger, isOpen, onToggle, children, ...props}) {
  return (
    <Collapsible className="fold" trigger={trigger} isOpen={isOpen} onOpenChange={onToggle} {...props}>
      {isOpen ? children : null}
    </Collapsible>
  );
}

export function Diff({file, commit}) {
  const rows = useMemo(
    // The first hunk marker says nothing unless it names a function.
    () => parseDiff(file.diff).filter((row, index) => index || row.kind !== 'hunk' || row.code),
    [file.diff],
  );
  const [all, setAll] = useState(false);
  const reason = missingDiffReason(file, commit);
  if (reason) return <VStack paddingBlockEnd={3}><Text color="secondary" display="block">{reason}</Text></VStack>;
  const shown = all ? rows : rows.slice(0, LONG_DIFF);
  return (
    <VStack gap={2} paddingBlockEnd={3}>
      <pre className="diff" tabIndex={0} role="region" aria-label={`Changes in ${file.path}`} data-scrolls="">
        <code>
          {shown.map((row, index) => (
            <span key={index} className={`line ${row.kind}`}>
              <span className="number" aria-hidden="true">{row.newLine ?? row.oldLine ?? ''}</span>
              <span className="sign">{{add: '+', delete: '−', hunk: '⋯'}[row.kind] || ' '}</span>
              <span>{row.code || ' '}</span>
            </span>
          ))}
        </code>
      </pre>
      {shown.length < rows.length ? (
        <HStack><Button size="sm" label={`Show all ${rows.length} lines`} onClick={() => setAll(true)} /></HStack>
      ) : null}
    </VStack>
  );
}

const fileName = (path) => path.split('/').pop();

/** Files as buttons that choose what the panel beside them shows. */
export function FileChips({files, selected, onSelect, label}) {
  if (!files.length) return null;
  return (
    <ul className="chips" aria-label={label}>
      {files.map(({path}) => (
        <li key={path}>
          <button type="button" className="chip" aria-pressed={path === selected} title={path} onClick={() => onSelect(path)}>{fileName(path)}</button>
        </li>
      ))}
    </ul>
  );
}

/** Every change made to one file, each under what `titleOf` says it came from. */
export function FileChanges({file, titleOf, note}) {
  return (
    <VStack gap={2}>
      <span className="row">
        <span className="grow">
          <Text type="code" display="block">{file.path}</Text>
          {note ? <Text type="supporting" display="block">{note}</Text> : null}
        </span>
        {isShown(file) ? <Changes {...file} /> : null}
      </span>
      {file.changes.map((change, index) => (
        <VStack key={index} gap={1}>
          <Text type="supporting" display="block">{titleOf(change)}</Text>
          <Diff file={change.file} commit={change.commit} />
        </VStack>
      ))}
    </VStack>
  );
}

export function FileList({files, commit, openFirst = false}) {
  const [open, setOpen] = useState(() => {
    const first = openFirst ? files.findIndex((file) => file.diff) : -1;
    return new Set(first < 0 ? [] : [first]);
  });
  const toggle = (index, isOpen) => setOpen((previous) => {
    const next = new Set(previous);
    if (isOpen) next.add(index);
    else next.delete(index);
    return next;
  });
  return (
    <VStack gap={0} className="rows">
      {files.map((file, index) => {
        const notes = [
          file.status !== 'modified' && file.status,
          file.old_path && `from ${file.old_path}`,
          creditText(file.credit),
        ].filter(Boolean);
        return (
          <Fold
            key={`${file.path}-${index}`}
            isOpen={open.has(index)}
            onToggle={(isOpen) => toggle(index, isOpen)}
            trigger={
              <span className="row">
                <span className="grow">
                  <Text type="code" display="block">{file.path}</Text>
                  {notes.length ? <Text type="supporting" display="block">{notes.join(' · ')}</Text> : null}
                </span>
                {file.omitted ? <Text type="supporting">Not shown</Text> : <Changes {...file} />}
              </span>
            }
          >
            <Diff file={file} commit={commit} />
          </Fold>
        );
      })}
    </VStack>
  );
}

const spanOf = (span, index) => {
  if (span.kind === 'code') return <code key={index} className="inline-code">{span.text}</code>;
  if (span.kind === 'bold') return <strong key={index}>{span.text}</strong>;
  return span.text;
};

function RecordedText({text, limit}) {
  const [all, setAll] = useState(false);
  const isLong = text.length > limit && !all;
  const blocks = useMemo(() => parseText(isLong ? `${text.slice(0, limit)}…` : text), [text, limit, isLong]);
  return (
    <VStack gap={3}>
      {blocks.map((block, index) => block.kind === 'code' ? (
        <pre key={index} className="diff" tabIndex={0} role="region" aria-label="Code" data-scrolls="">
          <code>{block.code}</code>
        </pre>
      ) : (
        <Text key={index} as="p" display="block" className="recorded" weight={block.kind === 'heading' ? 'semibold' : undefined}>
          {block.spans.map(spanOf)}
        </Text>
      ))}
      {isLong ? <HStack><Button size="sm" label="Show all of it" onClick={() => setAll(true)} /></HStack> : null}
    </VStack>
  );
}

/** One side of an exchange. `title` and `level` are for pages that show several. */
export function Message({from, text, missing, title, level = 2, limit = LONG_TEXT, children}) {
  return (
    <Section variant="muted" padding={4} className={`message ${from}`}>
      <VStack gap={2}>
        <Heading level={level}>{title || (from === 'prompt' ? 'You' : 'Claude')}</Heading>
        {text ? <RecordedText text={text} limit={limit} /> : <Text color="secondary" display="block">{missing}</Text>}
        {children}
      </VStack>
    </Section>
  );
}

/** "Prompts 4–6, 9", each part a link. */
export function PromptRefs({turns}) {
  if (!turns.length) return null;
  return (
    <span className="refs">
      {turns.length === 1 ? null : 'Prompts\u00a0'}
      {turnRefs(turns).map((ref, index) => (
        <span key={ref.id}>
          {index ? ', ' : ''}
          <Link type="inherit" hasUnderline href={ref.href} label={ref.name}>{turns.length === 1 ? ref.name : ref.text}</Link>
        </span>
      ))}
    </span>
  );
}

/** Signals in words, each with the prompts it was seen in unless `isShort`. */
export function Signals({signals, says = true, isShort = false}) {
  if (!signals.length) return null;
  return (
    <ul className="signals">
      {signals.map((signal) => (
        <li key={signal.kind}>
          <Token size="sm" color={signal.color} label={signal.text} />
          {isShort && signal.recorded ? null : (
            <Text type="supporting">
              {isShort ? null : <PromptRefs turns={signal.turns} />}
              {says && !signal.recorded ? `${isShort ? '' : ' · '}agent's reading` : ''}
            </Text>
          )}
        </li>
      ))}
    </ul>
  );
}

export function TurnTokens({turn}) {
  return (
    <>
      {endText(turn) ? <Token size="sm" color="orange" label={endText(turn)} /> : null}
      {turn.state === 'open' ? <Token size="sm" color="blue" label="In progress" /> : null}
      {turn.incomplete ? <Token size="sm" color="yellow" label="Not fully recorded" /> : null}
      {turn.label ? <Token size="sm" color="gray" label={labelName(turn.label)} /> : null}
    </>
  );
}

export function PromptLinks({turns}) {
  return (
    <ul className="rows plain">
      {turns.map((turn) => (
        <li key={turn.id}>
          <VStack gap={1} paddingBlock={2}>
            <Link href={turn.href} isStandalone>
              <span className="clamp">{oneLine(turn.prompt) || 'Empty prompt'}</span>
            </Link>
            <HStack gap={2} align="center" wrap="wrap">
              <Text type="supporting">
                Prompt {turn.number} · {formatMoment(turn.started_at)}
                {turn.files.length ? ` · ${count(turn.files.length, 'file')}` : ''}
              </Text>
              <TurnTokens turn={turn} />
            </HStack>
          </VStack>
        </li>
      ))}
    </ul>
  );
}

/** The skills and tools the agent used over some prompts, with how often. */
export function ToolsAndSkills({turns}) {
  const {skills, tools} = toolsAndSkills(turns);
  if (!skills.length && !tools.length) return null;
  const token = (color) => ({name, uses}) => <li key={name}><Token size="sm" color={color} label={`${name} ${uses}`} /></li>;
  return (
    <Panel title={!skills.length ? 'Tools used' : tools.length ? 'Tools and skills used' : 'Skills used'}>
      <ul className="tokens">
        {skills.map(token('purple'))}
        {tools.map(token('gray'))}
      </ul>
    </Panel>
  );
}

/** A branch's summary: its functional requirements as a list, or the paragraph it is. */
export function Summary({text, size}) {
  const items = requirements(text);
  if (!items) return <Text size={size} as="p" display="block" className="written">{text}</Text>;
  return (
    <ul className="requirements">
      {items.map((item, index) => (
        <li key={index}>
          <Text className="written">{item.text}</Text>
          {item.isFinished ? null : <>{' '}<Token size="sm" color="orange" label="Not finished" /></>}
        </li>
      ))}
    </ul>
  );
}
