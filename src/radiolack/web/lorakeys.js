// The settings' Keys part (docs/design/plugins.md, LoRa's keys): the keys
// typed for LoRa, by their names and kinds, which are all that the engine
// ever sends, and the form that adds or replaces one, on the computer that
// runs Radiolack alone. A key typed leaves the page's form with the message
// that carries it, once kept, and as soon as the form or the settings close.

/** @typedef {import('./stream.js').LoraKeys} LoraKeys */
/** @typedef {import('./stream.js').LoraKey} LoraKey */

/** @type {Record<string, string>} */
const KINDS = { meshtastic: 'Meshtastic channel' };
export const ONCE_SAVED = 'Once saved, a key is never shown again.';
export const ELSEWHERE = 'Keys are added and removed on the computer that runs Radiolack.';

/** @param {string} kind  a key's kind, as the list says it */
export function kindName(kind) {
  return KINDS[kind] ?? 'Key';
}

/**
 * The change that Save sends, or why it cannot: the engine checks the rest.
 * @param {string} name
 * @param {string} key  as typed
 * @param {number | null} replaced  the id of the key that it replaces, or null for a new one
 * @returns {{change: Record<string, unknown>} | {error: string}}
 */
export function keyChange(name, key, replaced) {
  if (!name.trim()) return { error: "Type the channel's name, as in its application." };
  if (!key.trim()) return { error: 'Type its key.' };
  const typed = { kind: 'meshtastic', name: name.trim(), key: key.trim() };
  return { change: replaced === null ? { add: typed } : { replace: replaced, with: typed } };
}

/**
 * An element with its class and text.
 * @template {keyof HTMLElementTagNameMap} K
 * @param {K} tag
 * @param {string} [className]
 * @param {string} [text]
 * @returns {HTMLElementTagNameMap[K]}
 */
function el(tag, className, text) {
  const node = document.createElement(tag);
  if (className) node.className = className;
  if (text !== undefined) node.textContent = text;
  return node;
}

/**
 * A button of the part.
 * @param {string} text
 * @param {() => void} press
 * @param {string} [className]
 */
function button(text, press, className = 'btn') {
  const node = el('button', className, text);
  node.type = 'button';
  node.addEventListener('click', press);
  return node;
}

/**
 * A labelled field of the form.
 * @param {string} id
 * @param {string} label
 * @param {string} hint
 * @param {'text' | 'password'} type
 */
function field(id, label, hint, type) {
  const row = el('div', 'field');
  const name = el('label', '', label);
  name.htmlFor = id;
  const input = el('input');
  input.type = type;
  input.id = id;
  input.placeholder = hint;
  input.autocomplete = 'off';
  input.spellcheck = false;
  row.append(name, input);
  return { row, input };
}

/** The Keys part, one element kept across the settings' draws, so that what is typed stays. */
export class KeysPart {
  /** @type {(change: Record<string, unknown>) => boolean} */
  #send;
  /** @type {LoraKeys} */
  #state = { keys: [], limit: 0 };
  /** @type {boolean} */
  #remote = false;
  /**
   * The form open: the id of the key that it replaces, or null for a new
   * one, its fields, and the name that Save sent, until the engine answers.
   * @type {{replaced: number | null, name: HTMLInputElement, key: HTMLInputElement, sent: string | null} | null}
   */
  #form = null;
  /** @type {number | null} */
  #removing = null;     // the key whose Remove was pressed once
  #list = el('div', 'key-list');
  #foot = el('div');
  #status = el('p', 'note');

  /** @param {(change: Record<string, unknown>) => boolean} send  sends a `lora_keys` message, false when it cannot */
  constructor(send) {
    this.#send = send;
    this.element = el('fieldset', 'setting-group lora-keys');
    this.#status.setAttribute('role', 'status');
    this.element.append(el('legend', '', 'Keys'), this.#list, this.#foot, this.#status);
    this.element.addEventListener('keydown', (event) => {
      if (!this.#form) return;
      if (event.key === 'Escape') {
        event.stopPropagation();        // the form alone, not the settings
        this.#closeForm(true);
      } else if (event.key === 'Enter' && event.target instanceof HTMLInputElement) {
        event.preventDefault();
        this.#save();
      }
    });
    this.#draw();
  }

  /** @param {boolean} remote  whether this page is a paired device's, which changes no key */
  setRemote(remote) {
    if (remote === this.#remote) return;
    this.#remote = remote;
    this.close();
  }

  /** @param {LoraKeys} state  the engine's keys, by name and kind */
  setState(state) {
    this.#state = state;
    const form = this.#form;
    if (form && form.sent !== null && state.keys.some((one) => one.name === form.sent)) {
      this.#closeForm(true);
      return;
    }
    if (form && form.replaced !== null && !state.keys.some((one) => one.id === form.replaced)) {
      this.#closeForm(false);
      this.#say('That key was removed.');
      return;
    }
    if (form && form.sent !== null) {     // the stream came back without it
      form.sent = null;
      this.#say('Not saved: press Save again.');
    }
    const focused = this.#list.contains(document.activeElement);
    this.#removing = null;
    this.#drawList();
    if (!this.#form) this.#drawFoot();
    // The list was drawn again under the focus, by Remove.
    if (focused) this.#foot.querySelector('button')?.focus();
  }

  /** @param {string} message  why the engine refused the latest change */
  refused(message) {
    if (this.#form) this.#form.sent = null;
    this.#say(`Refused: ${message}`);
  }

  /** The settings close: what was typed is forgotten. */
  close() {
    this.#removing = null;
    this.#closeForm(false);
  }

  #draw() {
    this.#drawList();
    this.#drawFoot();
    this.#say('');
  }

  /** @param {string} text */
  #say(text) {
    this.#status.textContent = text;
    this.#status.hidden = !text;
  }

  #drawList() {
    const rows = this.#state.keys.map((key) => {
      const row = el('div', 'key');
      const name = el('div', '', key.name);
      name.append(el('small', '', kindName(key.kind)));
      row.append(name);
      if (this.#remote) return row;
      const replace = button('Replace', () => this.#open(key));
      replace.setAttribute('aria-label', `Replace ${key.name}`);
      const asked = this.#removing === key.id;
      const remove = button(asked ? 'Remove it' : 'Remove', () => this.#remove(key));
      remove.dataset.remove = String(key.id);
      remove.setAttribute('aria-label', asked ? `Press again to remove ${key.name}` : `Remove ${key.name}`);
      row.append(replace, remove);
      return row;
    });
    this.#list.replaceChildren(...(rows.length ? rows : [el('p', 'note', 'No key.')]));
  }

  #drawFoot() {
    if (this.#remote) {
      this.#foot.replaceChildren(el('p', 'note', ELSEWHERE));
      return;
    }
    const add = button('Add a key…', () => this.#open(null));
    add.disabled = this.#state.keys.length >= this.#state.limit;
    if (add.disabled) add.title = `${this.#state.limit} keys at most`;
    this.#foot.replaceChildren(add);
  }

  /** @param {LoraKey | null} replaced */
  #open(replaced) {
    this.#removing = null;
    this.#drawList();
    this.#say('');
    const name = field('lora-key-name', 'Channel name', 'As in its application', 'text');
    const key = field('lora-key-key', 'Key', 'Base64', 'password');
    if (replaced) name.input.value = replaced.name;
    const form = el('div', 'key-form');
    form.setAttribute('role', 'group');
    form.setAttribute('aria-label', replaced ? `Replace ${replaced.name}` : 'Add a key');
    const acts = el('div', 'actions');
    acts.append(button('Cancel', () => this.#closeForm(true)), button('Save', () => this.#save(), 'btn primary'));
    form.append(name.row, key.row, el('p', 'note', ONCE_SAVED), acts);
    this.#form = { replaced: replaced?.id ?? null, name: name.input, key: key.input, sent: null };
    this.#foot.replaceChildren(form);
    (replaced ? key.input : name.input).focus();
  }

  /** @param {boolean} focus  whether Add a key… takes the focus */
  #closeForm(focus) {
    if (this.#form) this.#form.key.value = '';
    this.#form = null;
    this.#draw();
    if (focus) this.#foot.querySelector('button')?.focus();
  }

  #save() {
    const form = this.#form;
    if (!form || form.sent !== null) return;
    const checked = keyChange(form.name.value, form.key.value, form.replaced);
    if ('error' in checked) {
      this.#say(checked.error);
      return;
    }
    if (!this.#send(checked.change)) {
      this.#say('Not saved: Radiolack does not answer.');
      return;
    }
    form.sent = form.name.value.trim();
    this.#say('Saving…');
  }

  /** @param {LoraKey} key */
  #remove(key) {
    if (this.#removing !== key.id) {
      // A second press removes it: nothing shows it again.
      this.#removing = key.id;
      this.#drawList();
      /** @type {HTMLElement | null} */ (this.#list.querySelector(`[data-remove="${key.id}"]`))?.focus();
      return;
    }
    if (!this.#send({ remove: key.id })) this.#say('Not removed: Radiolack does not answer.');
  }
}
