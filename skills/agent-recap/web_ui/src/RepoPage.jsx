import {useEffect, useMemo, useRef} from 'react';
import {AppShell} from '@astryxdesign/core/AppShell';
import {Banner} from '@astryxdesign/core/Banner';
import {Button} from '@astryxdesign/core/Button';
import {Heading} from '@astryxdesign/core/Heading';
import {HStack} from '@astryxdesign/core/HStack';
import {Link} from '@astryxdesign/core/Link';
import {SegmentedControl, SegmentedControlItem} from '@astryxdesign/core/SegmentedControl';
import {Skeleton} from '@astryxdesign/core/Skeleton';
import {Text} from '@astryxdesign/core/Text';
import {TextInput} from '@astryxdesign/core/TextInput';
import {Token} from '@astryxdesign/core/Token';
import {VStack} from '@astryxdesign/core/VStack';
import {count, formatDate, formatNumber} from './lib/format.js';
import {builtText, countsText, featuredBranch, filterBranches, lastPeriod, noMatchText, olderText, PERIODS, periodName, repoNotices} from './lib/repo.js';
import {featureName} from './lib/story.js';
import {Command, Intro} from './Help.jsx';
import {Panel} from './parts.jsx';
import {RepoTimeline} from './RepoTimeline.jsx';

const LIST_LIMIT = 50;
const TITLE_ID = 'page-title';

/** For a button that is about to disappear, which would otherwise leave focus nowhere. */
const focusOn = (id) => document.getElementById(id)?.focus({preventScroll: true});

const COLORS = {open: 'green', quiet: 'orange', merged: 'purple', deleted: 'red'};

function BranchRow({branch}) {
  return (
    <li className="branch-row">
      <VStack gap={1}>
        <HStack gap={2} align="center" wrap="wrap">
          <Link id={`row-${branch.id}`} type="inherit" color="primary" isStandalone href={branch.href} className="branch-link">{branch.name}</Link>
          {branch.current ? <Token size="sm" color="blue" label="Current branch" /> : null}
        </HStack>
        {branch.summary ? <Text display="block" className="clamp">{branch.summary}</Text> : null}
        {branch.nameNote || !branch.summary ? (
          <Text type="supporting" display="block">
            {[branch.nameNote, !branch.summary && (branch.recorded ? 'Not summarised yet' : count(branch.commits || 0, 'commit'))].filter(Boolean).join(' · ')}
          </Text>
        ) : null}
      </VStack>
      <VStack gap={1} className="branch-facts">
        <HStack><Token size="sm" color={COLORS[branch.status] || 'gray'} label={branch.statusText} /></HStack>
        <Text type="supporting">{branch.recordedText}</Text>
      </VStack>
      <VStack gap={1} className="branch-facts">
        <Text>{branch.ownerText}</Text>
        <Text type="supporting">{branch.activeText}</Text>
      </VStack>
    </li>
  );
}

/** The branch most people came for, so nobody has to read the timeline to start. */
function Featured({title, branch}) {
  const {summary, highlights} = branch;
  return (
    <section className="featured" aria-labelledby="featured-title">
      <VStack gap={3}>
        <VStack gap={1}>
          <Text type="supporting" display="block" id="featured-title">{title}</Text>
          <HStack gap={2} align="center" wrap="wrap">
            <Heading level={2}>{featureName(branch.name)}</Heading>
            <Token size="sm" color={COLORS[branch.status] || 'gray'} label={branch.statusText} />
            <Text type="code" color="secondary">{branch.name}</Text>
          </HStack>
        </VStack>
        {summary ? <Text display="block" className="written">{summary}</Text> : !branch.recorded ? null : (
          <VStack gap={2}>
            <Text display="block" className="written">This branch has no summary yet. To get one, type this in Claude Code while on the branch:</Text>
            <Command text="/agent-recap" />
          </VStack>
        )}
        <HStack gap={3} align="center" wrap="wrap">
          <Button variant="primary" label={summary ? 'Read its story' : 'Open branch'} href={branch.href} />
          <Text type="supporting">{[branch.recordedText, branch.activeText].join(' · ')}</Text>
        </HStack>
      </VStack>
      {highlights.length ? (
        <VStack gap={1}>
          <Text type="supporting" display="block">Highlights</Text>
          <ol className="featured-highlights">
            {highlights.map((highlight) => (
              <li key={highlight.id}>
                <a href={highlight.href}><span className="moment-number" aria-hidden="true">{highlight.number}</span>{highlight.title}</a>
              </li>
            ))}
          </ol>
        </VStack>
      ) : null}
    </section>
  );
}

function BranchList({repo, list, onList}) {
  const {branches, statuses} = repo;
  const {query, isLong} = list;
  // The chosen status may have no branches in another period.
  const status = statuses.some((item) => item.status === list.status) ? list.status : 'all';
  const found = useMemo(() => filterBranches(branches, {query, status}), [branches, query, status]);
  const shown = isLong ? found : found.slice(0, LIST_LIMIT);
  const search = useRef(null);
  // The button that opens the rest goes away, so focus moves to the first row it opened.
  const opened = useRef(null);
  useEffect(() => {
    if (opened.current) document.getElementById(opened.current)?.focus();
    opened.current = null;
  }, [isLong]);
  const isFiltered = Boolean(query.trim()) || status !== 'all';
  return (
    <Panel title="All branches" hint="Every branch active in this period. Select one to open it.">
      <HStack gap={4} align="center" wrap="wrap" className="list-controls">
        <TextInput
          ref={search}
          label="Search branches"
          isLabelHidden
          placeholder="Search name, owner or summary"
          startIcon="search"
          hasClear
          value={query}
          onChange={(value) => onList({query: value})}
        />
        {statuses.length > 1 ? (
          <SegmentedControl label="Show branches that are" value={status} onChange={(value) => onList({status: value})}>
            <SegmentedControlItem value="all" label="All" />
            {statuses.map((item) => <SegmentedControlItem key={item.status} value={item.status} label={item.name} />)}
          </SegmentedControl>
        ) : null}
      </HStack>
      <Text type="supporting" display="block" role="status">
        {isFiltered ? `${formatNumber(found.length)} of ${count(branches.length, 'branch')}` : `${countsText(repo)}.${branches.length > 1 ? (branches.some((branch) => branch.shared) ? ' Yours, recorded and shared ones come first.' : ' Yours and recorded ones come first.') : ''}`}
      </Text>
      {found.length ? (
        <ul className="rows plain">
          {shown.map((branch) => <BranchRow key={branch.id} branch={branch} />)}
        </ul>
      ) : (
        <VStack gap={2} paddingBlock={3}>
          <Text display="block" className="written">{noMatchText({query, status})}</Text>
          <HStack><Button size="sm" label="Show all branches" onClick={() => {
            onList({query: '', status: 'all'});
            search.current?.focus();
          }} /></HStack>
        </VStack>
      )}
      {shown.length < found.length ? (
        <HStack><Button size="sm" label={`Show all ${formatNumber(found.length)}`} onClick={() => {
          opened.current = `row-${found[LIST_LIMIT].id}`;
          onList({isLong: true});
        }} /></HStack>
      ) : null}
    </Panel>
  );
}

function RepoBody({repo, list, onList, onDays}) {
  const notices = repoNotices(repo);
  const isEmpty = notices.some((notice) => notice.kind === 'empty');
  const longer = PERIODS.find((days) => days > repo.days);
  const older = olderText(repo);
  const featured = featuredBranch(repo);
  return (
    <>
      {notices.map((notice) => (
        <Banner
          key={notice.kind}
          status={notice.kind === 'no-main' ? 'warning' : 'info'}
          title={notice.title}
          description={notice.detail}
          endContent={notice.kind === 'empty' && longer
            ? <Button size="sm" label={`Show ${lastPeriod(longer)}`} onClick={() => {
              focusOn(TITLE_ID);
              onDays(longer);
            }} />
            : notice.kind === 'unrecorded' ? <Command text="/agent-recap" /> : undefined}
        />
      ))}
      {featured ? <Featured {...featured} /> : null}
      {isEmpty ? null : (
        <Panel title="Timeline" hint="What is being built, and by whom. Each line leaves the main branch where the work began and rejoins it when merged. Numbers are highlights.">
          <RepoTimeline repo={repo} />
        </Panel>
      )}
      {repo.branches.length ? <BranchList repo={repo} list={list} onList={onList} /> : null}
      {!repo.branches.length && !isEmpty && !older ? (
        <Text display="block">No other branch was active in {lastPeriod(repo.days)}.</Text>
      ) : null}
      <VStack gap={1}>
        {older ? <Text color="secondary" display="block">{older}</Text> : null}
        {isEmpty && repo.main ? (
          <Text display="block"><Link hasUnderline href={repo.main.href}>Open {repo.main.name}</Link></Text>
        ) : null}
        <Text type="supporting" display="block">{builtText(repo)}. Reload to bring it up to date.</Text>
      </VStack>
    </>
  );
}

function Loading() {
  return (
    <VStack gap={6}>
      <Skeleton height={260} />
      <VStack gap={3}>
        {[0, 1, 2].map((index) => <Skeleton key={index} height={48} index={index + 1} />)}
      </VStack>
    </VStack>
  );
}

export function RepoPage({repo, name, days, onDays, problem, onRetry, list, onList, place, isArrival}) {
  const isFirstDraw = useRef(true);
  useEffect(() => {
    document.title = name ? `${name} · Agent Recap` : 'Agent Recap';
  }, [name]);

  useEffect(() => {
    if (!isFirstDraw.current || !isArrival) return;
    isFirstDraw.current = false;
    window.scrollTo(0, repo ? place.scroll || 0 : 0);
    const back = [place.focus, place.branch && `row-${place.branch}`].map((id) => id && document.getElementById(id)).find(Boolean);
    (back || document.getElementById(TITLE_ID))?.focus({preventScroll: true});
    // Only arriving moves focus.
  }, []);

  // After a reload the place can only be found once the data is back.
  const isPlaced = useRef(Boolean(repo && isArrival));
  useEffect(() => {
    if (!repo || isPlaced.current) return undefined;
    // The timeline measures itself first, and takes its height a moment later.
    const timer = setTimeout(() => {
      isPlaced.current = true;
      if (place.scroll) window.scrollTo(0, place.scroll);
    });
    return () => clearTimeout(timer);
  }, [repo]);

  return (
    <AppShell height="auto" variant="section" contentPadding={0}>
      <section className="page" data-page="repo" aria-busy={!repo && !problem}>
        <VStack gap={6}>
          <HStack gap={4} align="end" justify="between" wrap="wrap">
            <VStack gap={1}>
              <Heading level={1} id={TITLE_ID} tabIndex={-1} className="branch-name">{name || 'This repo'}</Heading>
              {/* Always one line, so the control beside it stays put while another period loads. */}
              <Text color="secondary" display="block" role="status">
                {repo ? <span title={formatDate(repo.fetchedAt)}>{repo.fetched}</span> : problem ? 'Not loaded' : `Reading ${lastPeriod(days)}…`}
              </Text>
            </VStack>
            <SegmentedControl label="Period to show" value={String(days)} onChange={(value) => onDays(Number(value))}>
              {PERIODS.map((period) => <SegmentedControlItem key={period} value={String(period)} label={periodName(period)} />)}
            </SegmentedControl>
          </HStack>
          <Intro page="repo" />
          {repo ? <RepoBody repo={repo} list={list} onList={onList} onDays={onDays} /> : null}
          {problem ? (
            <Banner
              status="error"
              title={problem.title}
              description={problem.detail}
              endContent={onRetry ? <Button size="sm" label="Try again" onClick={() => {
                focusOn(TITLE_ID);
                onRetry();
              }} /> : undefined}
            />
          ) : null}
          {repo || problem ? null : <Loading />}
        </VStack>
      </section>
    </AppShell>
  );
}
