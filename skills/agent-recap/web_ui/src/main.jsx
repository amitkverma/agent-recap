import {Component, StrictMode} from 'react';
import {createRoot} from 'react-dom/client';
import {Theme} from '@astryxdesign/core/theme';
import {neutralTheme} from '@astryxdesign/theme-neutral/built';
import '@astryxdesign/core/reset.css';
import '@astryxdesign/core/astryx.css';
import '@astryxdesign/theme-neutral/theme.css';
import './app.css';
import App from './App.jsx';

/** A fault in one page must say so, not leave the window blank. */
class Safety extends Component {
  state = {failed: false};

  static getDerivedStateFromError() {
    return {failed: true};
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <section className="page">
        <h1>This page ran into a problem</h1>
        <p>Your recording is not affected. <a href="./">Reload the page</a>, or run /agent-recap again.</p>
      </section>
    );
  }
}

createRoot(document.getElementById('root')).render(
  <StrictMode>
    <Theme theme={neutralTheme} mode="system">
      <Safety><App /></Safety>
    </Theme>
  </StrictMode>,
);
