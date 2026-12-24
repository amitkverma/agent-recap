import {useEffect, useMemo, useState} from 'react';
import {AppShell} from '@astryxdesign/core/AppShell';
import {Badge} from '@astryxdesign/core/Badge';
import {Button} from '@astryxdesign/core/Button';
import {Dialog, DialogHeader} from '@astryxdesign/core/Dialog';
import {Grid} from '@astryxdesign/core/Grid';
import {HStack} from '@astryxdesign/core/HStack';
import {Icon} from '@astryxdesign/core/Icon';
import {IconButton} from '@astryxdesign/core/IconButton';
import {Layout, LayoutContent} from '@astryxdesign/core/Layout';
import {List, ListItem} from '@astryxdesign/core/List';
import {Section} from '@astryxdesign/core/Section';
import {StatusDot} from '@astryxdesign/core/StatusDot';
import {Text} from '@astryxdesign/core/Text';
import {Heading} from '@astryxdesign/core/Heading';
import {Token} from '@astryxdesign/core/Token';
import {VisuallyHidden} from '@astryxdesign/core/VisuallyHidden';
import {VStack} from '@astryxdesign/core/VStack';
import {
  buildArchive,
  chooseInitialFile,
  formatDuration,
  formatTimestamp,
  formatTokens,
  parseDuration,
  parseTokens,
  selectDiffGroups,
  tallyView,
  toolEntries,
} from './lib/archive.js';

const PREVIEW_LIMITS = {
  intent: 5,
  files: 6,
  transcript: 5,
  sessions: 6,
};

const STATUS_VARIANTS = {
  open: 'success',
  'in review': 'warning',
  merged: 'success',
  closed: 'neutral',
};

const TONE_VARIANTS = {
  seed: 'success',
  commit: 'accent',
  notable: 'warning',
  risk: 'error',
};

const TONE_LABELS = {
  seed: 'Branch created',
  commit: 'Commit',
  notable: 'Milestone',
  risk: 'Risk',
};

const toneLabel = (tone) => TONE_LABELS[tone] || 'Commit';

const STAT_LABELS = [
  ['added', 'Added', '+', 'success'],
  ['removed', 'Removed', '−', 'error'],
  ['files', 'Files', '', 'neutral'],
  ['commits', 'Commits', '', 'neutral'],
  ['prompts', 'Prompts', '', 'neutral'],
  ['responses', 'Responses', '', 'neutral'],
];

const PAGE = {
  background: 'var(--color-background)',
  minHeight: '100vh',
};

const HERO_GRID = {
  gridTemplateColumns: '520px minmax(0, 1fr)',
  minHeight: 'calc(100vh - 184px)',
};

const SUBTLE_RULE = {
  borderInlineStart: '1px solid var(--color-border)',
};

const SOFT_PANEL = {
  background: 'var(--color-surface-muted)',
  borderRadius: 'var(--radius-md)',
};

const TOP_SCROLL = {
  maxHeight: '260px',
  overflow: 'auto',
  paddingInlineEnd: 'var(--spacing-1)',
};

const DIFF_PANEL = {
  ...SOFT_PANEL,
  maxHeight: '240px',
  overflow: 'auto',
  padding: 'var(--spacing-4)',
  borderInlineEnd: '1px solid var(--color-border)',
};

const TIMELINE = {
  borderBlockStart: '1px solid var(--color-border)',
  background: 'var(--color-background)',
  minHeight: '184px',
};

function copyText(value, onCopied) {
  if (!value) return;
  navigator.clipboard?.writeText(value).then(() => onCopied(value)).catch(() => {});
}

function ReferenceToken({value, onCopied}) {
  const isSession = /^session\b/i.test(value);
  const label = isSession ? value : value.slice(value.lastIndexOf('/') + 1);
  return (
    <Token
      label={label}
      color={isSession ? 'purple' : 'blue'}
      size="sm"
      description={`Copy ${value}`}
      onClick={() => copyText(value, onCopied)}
    />
  );
}

function PanelHeading({title, count, previewLimit, onExpand}) {
  const hasOverflow = Boolean(onExpand) && count > previewLimit;
  return (
    <HStack gap={2} align="center" justify="between" wrap="wrap">
      <Heading level={2}>{title}</Heading>
      {hasOverflow ? (
        <Button
          label="View all"
          variant="ghost"
          size="sm"
          endContent={<Badge label={count} />}
          onClick={onExpand}
        />
      ) : null}
    </HStack>
  );
}

function EmptyRow({label}) {
  return <ListItem label={label} isDisabled />;
}

function IntentList({items, expanded, onExpand, onCopied}) {
  const shown = expanded ? items : items.slice(0, PREVIEW_LIMITS.intent);
  return (
    <VStack gap={3}>
      <PanelHeading
        title="Intent"
        count={items.length}
        previewLimit={PREVIEW_LIMITS.intent}
        onExpand={onExpand}
      />
      <VStack gap={2}>
        {shown.length ? shown.map((item, index) => (
          <HStack key={`${item.text}-${index}`} gap={2} align="start">
            <Text color="secondary" aria-hidden="true">→</Text>
            <Text display="block" textWrap="pretty">{item.text}</Text>
            {item.ref ? <ReferenceToken value={item.ref} onCopied={onCopied} /> : null}
          </HStack>
        )) : <Text color="secondary">No intent recorded for this view</Text>}
      </VStack>
    </VStack>
  );
}

function FileList({files, selectedFile, expanded, onExpand, onSelect}) {
  const entries = Object.entries(files || {});
  const shown = expanded ? entries : entries.slice(0, PREVIEW_LIMITS.files);
  return (
    <VStack gap={3}>
      <PanelHeading
        title="Files changed"
        count={entries.length}
        previewLimit={PREVIEW_LIMITS.files}
        onExpand={onExpand}
      />
      <VStack gap={1} style={TOP_SCROLL}>
        {shown.length ? shown.map(([path, counts]) => (
          <Button
            key={path}
            label={path}
            variant={path === selectedFile ? 'secondary' : 'ghost'}
            size="sm"
            onClick={() => onSelect(path)}
            endContent={
              <HStack gap={2} align="center">
                <Text type="code" color="accent" hasTabularNumbers>+{counts[0] || 0}</Text>
                <Text type="code" color="secondary" hasTabularNumbers>−{counts[1] || 0}</Text>
              </HStack>
            }
          />
        )) : <Text color="secondary">No files changed in this view</Text>}
      </VStack>
    </VStack>
  );
}

function MessageBubble({turn, index, onCopied}) {
  const isUser = 'user' in turn;
  const text = isUser ? turn.user : turn.claude;
  return (
    <Section
      key={`${isUser ? 'user' : 'assistant'}-${index}`}
      padding={3}
      variant="muted"
      style={{
        ...SOFT_PANEL,
        borderInlineStart: `3px solid var(${isUser ? '--color-accent' : '--color-success'})`,
      }}
    >
      <VStack gap={2}>
        <Text type="supporting" weight="semibold" display="block">{isUser ? 'USER' : 'CLAUDE'}</Text>
        <Text display="block" textWrap="pretty">{text}</Text>
        {turn.refs?.length ? (
          <HStack gap={1} wrap="wrap">
            {turn.refs.map((ref) => (
              <ReferenceToken key={ref} value={ref} onCopied={onCopied} />
            ))}
          </HStack>
        ) : null}
      </VStack>
    </Section>
  );
}

function TranscriptList({turns, expanded, onExpand, onCopied}) {
  const shown = expanded ? turns : turns.slice(0, PREVIEW_LIMITS.transcript);
  return (
    <VStack gap={3}>
      <PanelHeading
        title="Session excerpts"
        count={turns.length}
        previewLimit={PREVIEW_LIMITS.transcript}
        onExpand={onExpand}
      />
      <VStack gap={3}>
        {shown.length ? shown.map((turn, index) => (
          <MessageBubble key={`${'user' in turn ? 'u' : 'c'}-${index}`} turn={turn} index={index} onCopied={onCopied} />
        )) : <Text color="secondary">No session excerpts for this view</Text>}
      </VStack>
    </VStack>
  );
}

function ToolTokens({label, values}) {
  const entries = toolEntries(values);
  if (!entries.length) return null;
  return (
    <VStack gap={2}>
      <Heading level={3}>{label}</Heading>
      <HStack gap={1} wrap="wrap">
        {entries.map(([name, count]) => (
          <Token key={name} label={count ? `${name} ${count}` : name} color="gray" size="sm" />
        ))}
      </HStack>
    </VStack>
  );
}

function SessionList({sessions, expanded, onExpand, onSelect}) {
  const shown = expanded ? sessions : sessions.slice(0, PREVIEW_LIMITS.sessions);
  return (
    <Section padding={0}>
      <List
        density="balanced"
        hasDividers
        header={
          <PanelHeading
            title="Sessions that shaped this branch"
            count={sessions.length}
            previewLimit={PREVIEW_LIMITS.sessions}
            onExpand={onExpand}
          />
        }
      >
        {shown.length ? shown.map((session) => {
          const cost = [
            toneLabel(session.tone),
            session.tool,
            session.model,
            session.seconds ? formatDuration(session.seconds) : '',
            session.tokens ? `${formatTokens(session.tokens)} tokens` : '',
          ].filter(Boolean).join(' · ');
          return (
            <ListItem
              key={`${session.index}-${session.label}`}
              label={session.label}
              description={cost || 'No session cost recorded'}
              startContent={
                <StatusDot
                  variant={TONE_VARIANTS[session.tone] || 'accent'}
                  label={`${session.label}: ${toneLabel(session.tone)}`}
                />
              }
              onClick={() => onSelect(session.index)}
            />
          );
        }) : <EmptyRow label="No scoped sessions were recorded" />}
      </List>
    </Section>
  );
}

function Stats({view, archive}) {
  const stats = tallyView(view, archive.commitCount, archive.scoped);
  return (
    <HStack gap={4} align="center" wrap="wrap">
      {STAT_LABELS.map(([key, label, prefix, tone], index) => (
        <HStack key={key} gap={3} align="center">
          {index === 4 ? <Text color="secondary" aria-hidden="true">✦</Text> : null}
          <VStack gap={0}>
            <Text
              weight="bold"
              color={tone === 'success' ? 'accent' : tone === 'error' ? 'secondary' : undefined}
              hasTabularNumbers
              display="block"
            >
              {prefix}{stats[key] ?? 0}
            </Text>
            <Text type="supporting" display="block">{label}</Text>
          </VStack>
        </HStack>
      ))}
    </HStack>
  );
}

function SessionMetadata({session}) {
  const tokenCount = parseTokens(session?.tokens);
  const tokens = formatTokens(tokenCount);
  const metadata = [session?.tool, session?.model, session?.duration].filter(Boolean);
  return (
    <HStack gap={2} align="center" wrap="wrap">
      {metadata.map((value, index) => (
        <Token key={`${value}-${index}`} label={value} color="gray" size="sm" />
      ))}
      {tokenCount ? <Text type="supporting">{tokens} tokens</Text> : null}
    </HStack>
  );
}

function DiffPanel({view, selectedFile, onCopied}) {
  const groups = useMemo(() => selectDiffGroups(view, selectedFile), [view, selectedFile]);
  const rows = groups.flatMap((group) => [
    group.from ? {text: group.from, kind: 'meta'} : null,
    ...group.rows.map((row) => ({text: `${row.kind === 'add' ? '+' : row.kind === 'delete' ? '−' : ' '} ${row.code || ' '}`, kind: row.kind})),
  ].filter(Boolean));

  return (
    <VStack gap={3}>
      <HStack gap={2} align="center" wrap="wrap">
        <Heading level={2}>Diff</Heading>
        {selectedFile ? <ReferenceToken value={selectedFile} onCopied={onCopied} /> : null}
      </HStack>
      <Section padding={0} style={DIFF_PANEL}>
        {rows.length ? rows.map((row, index) => (
          <Text
            key={`${row.text}-${index}`}
            type="code"
            color={row.kind === 'add' ? 'accent' : row.kind === 'delete' ? 'secondary' : undefined}
            display="block"
            style={{whiteSpace: 'pre'}}
          >
            {row.text}
          </Text>
        )) : (
          <Text color="secondary" display="block">
            {selectedFile ? 'No lines for this file in the recorded patch.' : 'No diff recorded for this view.'}
          </Text>
        )}
      </Section>
    </VStack>
  );
}

function CommitView({view, selectedFile, onSelectFile, onExpand, onCopied}) {
  return (
    <Grid columns={{minWidth: 420, max: 2, repeat: 'fit'}} gap={6} style={HERO_GRID}>
      <VStack gap={6} style={{paddingInlineEnd: 'var(--spacing-6)'}}>
        <IntentList
          items={view.intent || []}
          onExpand={() => onExpand('intent')}
          onCopied={onCopied}
        />
        <FileList
          files={view.files}
          selectedFile={selectedFile}
          onSelect={onSelectFile}
          onExpand={() => onExpand('files')}
        />
      </VStack>
      <VStack gap={5} style={{...SUBTLE_RULE, paddingInlineStart: 'var(--spacing-6)'}}>
        <TranscriptList
          turns={view.transcript || []}
          onExpand={() => onExpand('transcript')}
          onCopied={onCopied}
        />
        <DiffPanel view={view} selectedFile={selectedFile} onCopied={onCopied} />
      </VStack>
    </Grid>
  );
}

function SummaryView({view, archive, onExpand, onSelectSession}) {
  const sessions = archive.sessions;
  const totalTokens = sessions.reduce((sum, session) => sum + session.tokens, 0) || parseTokens(view.session?.tokens);
  const totalSeconds = sessions.reduce((sum, session) => sum + session.seconds, 0) || parseDuration(view.session?.duration);
  const figures = [
    [totalTokens ? formatTokens(totalTokens) : '—', 'Tokens'],
    [formatDuration(totalSeconds) || view.session?.duration || '—', 'Session time'],
    [toolEntries(view.session?.skills).length, 'Skills used'],
    [toolEntries(view.session?.tools).length, 'Tools used'],
    [toolEntries(view.session?.agents).length, 'Agents used'],
  ];
  return (
    <Grid columns={{minWidth: 420, max: 2, repeat: 'fit'}} gap={6} style={HERO_GRID}>
      <VStack gap={5} style={{paddingInlineEnd: 'var(--spacing-6)'}}>
        <VStack gap={3}>
          <Heading level={2}>Branch summary</Heading>
          <Grid columns={{minWidth: 104, max: 3, repeat: 'fit'}} gap={2}>
            {figures.map(([value, label]) => (
              <Section key={label} variant="muted" padding={3} style={SOFT_PANEL}>
                <VStack gap={1}>
                  <Text type="large" weight="bold" hasTabularNumbers display="block">{value}</Text>
                  <Text type="supporting" display="block">{label}</Text>
                </VStack>
              </Section>
            ))}
          </Grid>
        </VStack>
        <VStack gap={3}>
          <Heading level={2}>What this branch reached for</Heading>
          <ToolTokens label="Skills" values={view.session?.skills} />
          <ToolTokens label="Agents" values={view.session?.agents} />
          <ToolTokens label="Tools" values={view.session?.tools} />
          {!toolEntries(view.session?.skills).length &&
           !toolEntries(view.session?.agents).length &&
           !toolEntries(view.session?.tools).length ? (
            <Text color="secondary">No skills, agents, or tools recorded.</Text>
          ) : null}
        </VStack>
      </VStack>
      <VStack gap={4} style={{...SUBTLE_RULE, paddingInlineStart: 'var(--spacing-6)'}}>
        <SessionList
          sessions={sessions}
          onExpand={() => onExpand('sessions')}
          onSelect={onSelectSession}
        />
      </VStack>
    </Grid>
  );
}

function Timeline({archive, activeIndex, onSelect}) {
  const points = archive.timeline;
  const count = Math.max(points.length - 1, 1);
  return (
    <Section padding={4} style={TIMELINE} aria-label="Commit timeline">
      <VStack gap={4}>
        <Section padding={0} style={{position: 'relative', minHeight: '112px'}}>
          <Section
            padding={0}
            aria-hidden="true"
            style={{
              position: 'absolute',
              insetInline: 0,
              insetBlockStart: '64px',
              borderBlockStart: '2px solid var(--color-border-strong)',
            }}
          />
          {points.map((entry, index) => {
            const left = `${(index / count) * 100}%`;
            const isActive = index === activeIndex;
            const isBelow = index % 3 === 1;
            return (
              <Button
                key={`${entry.label}-${index}`}
                label={entry.label || `Point ${index + 1}`}
                variant="ghost"
                size="sm"
                onClick={() => onSelect(index)}
                style={{
                  position: 'absolute',
                  insetInlineStart: left,
                  insetBlockStart: isBelow ? '76px' : '8px',
                  transform: 'translateX(-50%)',
                  maxWidth: '220px',
                  textAlign: 'center',
                }}
                icon={
                  <StatusDot
                    variant={TONE_VARIANTS[entry.tone] || 'accent'}
                    label={`${entry.label || 'Timeline point'}: ${toneLabel(entry.tone)}`}
                    size={isActive ? 'lg' : 'md'}
                  />
                }
              />
            );
          })}
        </Section>
        <HStack gap={2} align="center" justify="between">
          <IconButton
            label="Previous point on the timeline"
            tooltip="Previous timeline point"
            icon={<Icon icon="chevronLeft" />}
            variant="secondary"
            size="sm"
            isDisabled={activeIndex <= 0}
            onClick={() => onSelect(Math.max(0, activeIndex - 1))}
          />
          <HStack gap={6} align="center" justify="between" style={{flex: 1}}>
            <Text type="supporting">{formatTimestamp(points[0]?.at)}</Text>
            <Text type="supporting">{formatTimestamp(points[Math.floor(points.length / 2)]?.at)}</Text>
            <Text type="supporting">{formatTimestamp(points[points.length - 1]?.at)}</Text>
          </HStack>
          <IconButton
            label="Next point on the timeline"
            tooltip="Next timeline point"
            icon={<Icon icon="chevronRight" />}
            variant="secondary"
            size="sm"
            isDisabled={activeIndex >= points.length - 1}
            onClick={() => onSelect(Math.min(points.length - 1, activeIndex + 1))}
          />
        </HStack>
      </VStack>
    </Section>
  );
}

function ExpandedDialog({kind, view, archive, selectedFile, onClose, onSelectFile, onSelectSession, onCopied}) {
  const titles = {
    intent: 'All intent notes',
    files: 'All changed files',
    transcript: 'All session excerpts',
    sessions: 'All branch sessions',
  };
  let content = null;
  if (kind === 'intent') {
    content = <IntentList items={view.intent || []} expanded onCopied={onCopied} />;
  } else if (kind === 'files') {
    content = (
      <FileList
        files={view.files}
        selectedFile={selectedFile}
        expanded
        onSelect={onSelectFile}
      />
    );
  } else if (kind === 'transcript') {
    content = <TranscriptList turns={view.transcript || []} expanded onCopied={onCopied} />;
  } else if (kind === 'sessions') {
    content = <SessionList sessions={archive.sessions} expanded onSelect={onSelectSession} />;
  }

  return (
    <Dialog isOpen={Boolean(kind)} onOpenChange={(isOpen) => !isOpen && onClose()} variant="fullscreen" purpose="info" padding={0}>
      <Layout
        height="fill"
        header={
          <DialogHeader
            title={titles[kind] || 'Archive details'}
            subtitle={view.label}
            onOpenChange={(isOpen) => !isOpen && onClose()}
          />
        }
        content={<LayoutContent padding={4}>{content}</LayoutContent>}
      />
    </Dialog>
  );
}

function ArchiveScreen({archive}) {
  const initialCommit = archive.views.reduce((last, item, index) => (item.number ? index : last), -1);
  const [activeIndex, setActiveIndex] = useState(initialCommit >= 0 ? initialCommit : Math.max(archive.views.length - 1, 0));
  const [selectedFile, setSelectedFile] = useState('');
  const [dialogKind, setDialogKind] = useState(null);
  const [copied, setCopied] = useState('');
  const view = archive.views[activeIndex] || archive.views[0];

  useEffect(() => {
    setSelectedFile((previous) => chooseInitialFile(view, previous));
  }, [view]);

  useEffect(() => {
    document.title = `${archive.branch} — Session Archive`;
  }, [archive.branch]);

  useEffect(() => {
    const onKeyDown = (event) => {
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      if (event.key === 'ArrowLeft') {
        event.preventDefault();
        setActiveIndex((current) => Math.max(0, current - 1));
      } else if (event.key === 'ArrowRight') {
        event.preventDefault();
        setActiveIndex((current) => Math.min(archive.views.length - 1, current + 1));
      }
    };
    window.addEventListener('keydown', onKeyDown);
    return () => window.removeEventListener('keydown', onKeyDown);
  }, [archive.views.length]);

  useEffect(() => {
    if (!copied) return undefined;
    const timer = window.setTimeout(() => setCopied(''), 1800);
    return () => window.clearTimeout(timer);
  }, [copied]);

  const onSelectSession = (index) => setActiveIndex(index);
  const isSummary = archive.sessions.length > 0 && !view.number;

  return (
    <AppShell height="fill" variant="section" contentPadding={0} style={PAGE}>
      <Layout
        height="fill"
        content={
          <LayoutContent padding={5} label="Session archive content">
            <VStack gap={5}>
              <Grid columns={{minWidth: 420, max: 2, repeat: 'fit'}} gap={6}>
                <VStack gap={3}>
                  <HStack gap={2} align="center" wrap="wrap">
                    <Text color="secondary" aria-hidden="true">⌁</Text>
                    <Heading level={1} textWrap="balance">{archive.branch}</Heading>
                    <Token label={archive.status} color={STATUS_VARIANTS[archive.status] === 'success' ? 'green' : 'gray'} size="md" />
                  </HStack>
                  <Text type="large" color="secondary" display="block" textWrap="pretty">
                    {archive.summary}
                  </Text>
                </VStack>
                <VStack gap={2} style={{...SUBTLE_RULE, paddingInlineStart: 'var(--spacing-6)'}}>
                  <HStack gap={2} align="center" wrap="wrap">
                    <Heading level={2}>Session excerpts</Heading>
                    <SessionMetadata session={view.session || archive.session} />
                  </HStack>
                </VStack>
              </Grid>

              <Stats view={view} archive={archive} />

              <VisuallyHidden as="div" role="status" aria-live="polite" aria-atomic="true">
                {copied ? `Copied ${copied}` : ''}
              </VisuallyHidden>
              {copied ? (
                <Section variant="muted" padding={2} style={SOFT_PANEL}>
                  <Text type="supporting" display="block">Copied {copied}</Text>
                </Section>
              ) : null}

              {isSummary ? (
                <SummaryView
                  view={view}
                  archive={archive}
                  onExpand={setDialogKind}
                  onSelectSession={onSelectSession}
                />
              ) : (
                <CommitView
                  view={view}
                  selectedFile={selectedFile}
                  onSelectFile={setSelectedFile}
                  onExpand={setDialogKind}
                  onCopied={setCopied}
                />
              )}
            </VStack>
          </LayoutContent>
        }
        footer={<Timeline archive={archive} activeIndex={activeIndex} onSelect={setActiveIndex} />}
      />
      <ExpandedDialog
        kind={dialogKind}
        view={view}
        archive={archive}
        selectedFile={selectedFile}
        onClose={() => setDialogKind(null)}
        onSelectFile={setSelectedFile}
        onSelectSession={onSelectSession}
        onCopied={setCopied}
      />
    </AppShell>
  );
}

function LoadState({source, error}) {
  return (
    <AppShell height="fill" variant="section" contentPadding={4}>
      <VStack gap={3} maxWidth="60ch">
        <Heading level={1}>{error ? 'Could not load session archive' : 'Loading session archive'}</Heading>
        <Text color="secondary" display="block">
          {error
            ? `The request for ${source} failed. Check that the JSON file exists and contains valid data.`
            : `Reading ${source}…`}
        </Text>
        {error ? <Text type="code" color="secondary" display="block">{error.message}</Text> : null}
      </VStack>
    </AppShell>
  );
}

export default function App() {
  const source = useMemo(
    () => new URLSearchParams(window.location.search).get('data') || 'data.json',
    [],
  );
  const [archive, setArchive] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    const controller = new AbortController();
    fetch(source, {cache: 'no-store', signal: controller.signal})
      .then((response) => {
        if (!response.ok) throw new Error(`${response.status} ${response.statusText}`);
        return response.json();
      })
      .then((data) => setArchive(buildArchive(data)))
      .catch((reason) => {
        if (reason.name !== 'AbortError') setError(reason);
      });
    return () => controller.abort();
  }, [source]);

  if (error) return <LoadState source={source} error={error} />;
  if (!archive) return <LoadState source={source} />;
  return <ArchiveScreen archive={archive} />;
}
