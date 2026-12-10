// The "experimental" notice at the top of every Gerrit page.
// Core/setup/configure.py installs this file into Gerrit's plugins folder;
// Gerrit shows it in its built-in "banner" slot. Edit the text below to
// change the notice, or delete this file (and configure.py's mention of
// it) to remove it.

const BANNER_TEXT = 'PhyslibFrontier is an early-stage experiment. Features may change or break without notice.';

class PhyslibExperimentalBanner extends HTMLElement {
  connectedCallback() {
    if (this.shadowRoot) return;
    const root = this.attachShadow({mode: 'open'});
    const style = document.createElement('style');
    style.textContent = `
      p {
        margin: 0;
        padding: 7px 16px;
        text-align: center;
        font-size: 0.875rem;
        line-height: 1.4;
        color: var(--primary-text-color, #1f1f1f);
        background: color-mix(in oklch, #b06d00 14%, var(--background-color-primary, #ffffff));
        border-bottom: 1px solid color-mix(in oklch, #b06d00 35%, transparent);
      }
      strong { color: #b06d00; }
    `;
    const notice = document.createElement('p');
    notice.setAttribute('role', 'note');
    const label = document.createElement('strong');
    label.textContent = 'Experimental.';
    notice.append(label, ' ' + BANNER_TEXT);
    root.append(style, notice);
  }
}

customElements.define('physlib-experimental-banner', PhyslibExperimentalBanner);

Gerrit.install(plugin => {
  plugin.registerCustomComponent('banner', 'physlib-experimental-banner');
});
