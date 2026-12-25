import {useEffect, useRef, useState} from 'react';
import {Button} from '@astryxdesign/core/Button';
import {Dialog, DialogHeader} from '@astryxdesign/core/Dialog';
import {Heading} from '@astryxdesign/core/Heading';
import {HStack} from '@astryxdesign/core/HStack';
import {Kbd} from '@astryxdesign/core/Kbd';
import {Layout, LayoutContent} from '@astryxdesign/core/Layout';
import {Text} from '@astryxdesign/core/Text';
import {Token} from '@astryxdesign/core/Token';
import {VStack} from '@astryxdesign/core/VStack';
import {COMMANDS, KEYS, STEPS, stepOf} from './lib/help.js';
import {REPO_HREF} from './lib/route.js';

const SEEN_KEY = 'agent-recap-intro-seen';
const OPEN_HELP = 'agent-recap-help';

/** The pages' own keys rest while the help is open. */
export const isHelpOpen = () => Boolean(document.querySelector('dialog[open]'));

/** Something to type in Claude Code, with a button to copy it. */
export function Command({text}) {
  const [state, setState] = useState('');
  useEffect(() => {
    if (!state) return undefined;
    const timer = setTimeout(() => setState(''), 2000);
    return () => clearTimeout(timer);
  }, [state]);
  const copy = async () => {
    try {
      await navigator.clipboard.writeText(text);
      setState('Copied');
    } catch {
      setState('Select it to copy');
    }
  };
  return (
    <span className="command">
      <code>{text}</code>
      <Button size="sm" variant="ghost" label={`Copy ${text}`} onClick={copy}>{state || 'Copy'}</Button>
      <span className="unseen" role="status">{state}</span>
    </span>
  );
}

/** The three levels, as numbered steps. `page` marks the one the reader is on. */
function Steps({page}) {
  return (
    <ol className="steps">
      {STEPS.map((step, index) => (
        <li key={step.page} className={step.page === page ? 'here' : undefined} aria-current={step.page === page ? 'step' : undefined}>
          <span className="step-number" aria-hidden="true">{index + 1}</span>
          <span>
            <Text display="block" weight="semibold">{step.title}{step.page === page ? <span className="step-here"> · you are here</span> : null}</Text>
            <Text type="supporting" display="block">{step.text}</Text>
          </span>
        </li>
      ))}
    </ol>
  );
}

function HelpDialog({isOpen, onOpenChange}) {
  return (
    <Dialog isOpen={isOpen} onOpenChange={onOpenChange} width={680} maxHeight="85dvh">
      <Layout
        header={<DialogHeader title="How Agent Recap works" subtitle="It records your prompts to Claude Code, and shows what each branch became and why." onOpenChange={onOpenChange} />}
        content={
          <LayoutContent>
            <VStack gap={6} paddingBlockEnd={4}>
              <VStack gap={2}>
                <Heading level={3}>Find your way</Heading>
                <Steps />
              </VStack>
              <VStack gap={2}>
                <Heading level={3}>Things to ask in Claude Code</Heading>
                <Text color="secondary" display="block">This page only shows. Changes are made by typing one of these in Claude Code, inside your repo.</Text>
                <ul className="rows plain">
                  {COMMANDS.map(({text, does}) => (
                    <li key={text} className="command-row">
                      <Command text={text} />
                      <Text type="supporting" display="block">{does}</Text>
                    </li>
                  ))}
                </ul>
              </VStack>
              <VStack gap={2}>
                <Heading level={3}>What to trust</Heading>
                <Text display="block">Prompts, replies, code changes, stops and test results are recorded facts. The summary, intent and highlights were written by an agent from them, and can be wrong. Follow their links to check.</Text>
              </VStack>
              <VStack gap={2}>
                <Heading level={3}>Keyboard</Heading>
                <ul className="keys">
                  {KEYS.map(({keys, does}) => (
                    <li key={does}>
                      <span className="key-caps">{keys.map((key) => <Kbd key={key} keys={key} />)}</span>
                      <Text>{does}</Text>
                    </li>
                  ))}
                </ul>
              </VStack>
              <Text type="supporting" display="block">Everything stays on this computer. The page works only while /agent-recap is running it.</Text>
            </VStack>
          </LayoutContent>
        }
      />
    </Dialog>
  );
}

/** The bar on top of every page: the way home, and help. */
export function Header() {
  const [isOpen, setOpen] = useState(false);
  const isSample = import.meta.env.DEV;
  useEffect(() => {
    const show = () => setOpen(true);
    const onKeyDown = (event) => {
      if (event.key !== '?' || event.ctrlKey || event.metaKey || event.altKey || event.target.closest?.('input, textarea')) return;
      event.preventDefault();
      show();
    };
    window.addEventListener('keydown', onKeyDown);
    window.addEventListener(OPEN_HELP, show);
    return () => {
      window.removeEventListener('keydown', onKeyDown);
      window.removeEventListener(OPEN_HELP, show);
    };
  }, []);
  return (
    <header className="top">
      <span className="top-inner">
        <HStack gap={3} align="center">
          <a className="brand" href={REPO_HREF} aria-label="Agent Recap, all branches">
            <svg width="22" height="22" viewBox="0 0 22 22" aria-hidden="true">
              <path d="M3 5H19M6 5C6 12 8 15 12 15H14" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" />
              <circle cx="16.5" cy="15" r="3" fill="currentColor" />
            </svg>
            Agent Recap
          </a>
          {isSample ? <Token size="sm" color="blue" label="Sample data" /> : null}
        </HStack>
        <Button size="sm" variant="ghost" label="How it works" onClick={() => setOpen(true)} />
      </span>
      <HelpDialog isOpen={isOpen} onOpenChange={setOpen} />
    </header>
  );
}

function wasSeen() {
  try {
    return window.localStorage.getItem(SEEN_KEY) === 'yes';
  } catch {
    return false;
  }
}

/** For a first visit: what the page is for and where in it the reader is. Gone for good once closed. */
export function Intro({page}) {
  const [isShown, setShown] = useState(() => !wasSeen());
  const box = useRef(null);
  if (!isShown) return null;
  const close = () => {
    try {
      window.localStorage.setItem(SEEN_KEY, 'yes');
    } catch {
      // Storage can be turned off. It then comes back on the next visit.
    }
    // The button goes away with the box, so focus goes to the page's title.
    document.getElementById('page-title')?.focus({preventScroll: true});
    setShown(false);
  };
  return (
    <section className="intro" ref={box} aria-label="How to use this page">
      <HStack gap={3} align="center" justify="between" wrap="wrap">
        <Heading level={2}>See what was built, and why</Heading>
        <HStack gap={2}>
          <Button size="sm" variant="ghost" label="Learn more" onClick={() => window.dispatchEvent(new Event(OPEN_HELP))} />
          <Button size="sm" label="Got it" onClick={close} />
        </HStack>
      </HStack>
      <Steps page={stepOf(page)} />
    </section>
  );
}
