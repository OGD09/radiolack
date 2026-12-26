// The settings' Keys part (docs/design/plugins.md, LoRa's keys): the keys
// typed for LoRa, by their names and kinds, which are all that the engine
// ever sends, and the form that adds or replaces one, on the computer that
// runs Radiolack alone. A key typed leaves the page's form with the message
// that carries it, once kept, and as soon as the form or the settings close.
// While the engine has not answered, the form stays open, and says so when
// the connection was lost meanwhile.

/** @typedef {import('./stream.js').LoraKeys} LoraKeys */
/** @typedef {import('./stream.js').LoraKey} LoraKey */

/**
 * A field of the form: its key in the message, its label, its hint, whether
 * it is a secret, and what Save says while it is empty.
 * @typedef {{key: string, label: string, hint: string, secret: boolean, missing: string}} KeyField
 */

const HEX_KEY = '32 hexadecimal digits';
/** @type {KeyField} */
const DEVICE_NAME = { key: 'name', label: 'Name', hint: 'Yours, shown in the list', secret: false,
  missing: 'Type a name for the device.' };

/**
 * The kinds of keys (lorakeys.py): how the list says one, the form's button
 * that chooses its format, the second row's that tells it from the format's
 * other kind, its fields, the name first, and a note of its own.
 * @type {Record<string, {name: string, format: string, way?: string, fields: KeyField[], note?: string}>}
 */
export const KINDS = {
  meshtastic: { name: 'Meshtastic channel', format: 'Meshtastic', fields: [
    { key: 'name', label: 'Channel name', hint: 'As in its application', secret: false,
      missing: "Type the channel's name, as in its application." },
    { key: 'key', label: 'Key', hint: 'Base64', secret: true, missing: 'Type its key.' },
  ] },
  lorawan_session: { name: 'LoRaWAN device, session keys', format: 'LoRaWAN', way: 'Session keys', fields: [
    DEVICE_NAME,
    { key: 'address', label: 'Device address', hint: '8 hexadecimal digits', secret: false,
      missing: "Type the device's address." },
    { key: 'network_key', label: 'NwkSKey', hint: HEX_KEY, secret: true, missing: 'Type its NwkSKey.' },
    { key: 'application_key', label: 'AppSKey', hint: HEX_KEY, secret: true, missing: 'Type its AppSKey.' },
  ] },
  lorawan_join: { name: 'LoRaWAN device, AppKey', format: 'LoRaWAN', way: 'AppKey', fields: [
    DEVICE_NAME,
    { key: 'dev_eui', label: 'DevEUI', hint: '16 hexadecimal digits', secret: false, missing: "Type the device's DevEUI." },
    { key: 'app_key', label: 'AppKey', hint: HEX_KEY, secret: true, missing: 'Type its AppKey.' },
  ], note: 'Reads the device once its next join is heard whole.' },
};
const FIRST_KIND = 'meshtastic';
export const ONCE_SAVED = 'Once saved, a key is never shown again.';
export const ELSEWHERE = 'Keys are added and removed on the computer that runs Radiolack.';
export const UNANSWERED = 'No answer: the connection was lost. Press Save again.';
export const FORGOTTEN = 'The connection was lost before the latest key was answered: type it again.';

/** @param {string} kind  a key's kind, as the list says it */
export function kindName(kind) {
  return KINDS[kind]?.name ?? 'Key';
}

/**
 * The change that Save sends, or why it cannot: the engine checks the rest.
 * @param {string} kind
 * @param {Record<string, string>} typed  the kind's fields, as typed
 * @param {number | null} replaced  the id of the key that it replaces, or null for a new one
 * @returns {{change: Record<string, unknown>} | {error: string}}
 */
export function keyChange(kind, typed, replaced) {
  /** @type {Record<string, string>} */
  const given = { kind };
  for (const { key, missing } of KINDS[kind].fields) {
    given[key] = (typed[key] ?? '').trim();
    if (!given[key]) return { error: missing };
  }
  return { change: replaced === null ? { add: given } : { replace: replaced, with: given } };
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

/**
 * What Save sent: the key's name, and whether no key had it then.
 * @typedef {{name: string, fresh: boolean}} Asked
 */

/**
 * The form open: the key that it replaces, by its id and name, or null for
 * a new one, its kind, its fields by their key, what Save sent until the
 * engine answers, and what it sent before the connection was lost, until
 * the next one gives the keys.
 * @typedef {{replaced: {id: number, name: string} | null, kind: string, inputs: Map<string, HTMLInputElement>,
 *   sent: Asked | null, unanswered: Asked | null}} Form
 */

/** The Keys part, one element kept across the settings' draws, so that what is typed stays. */
export class KeysPart {
  /** @type {(change: Record<string, unknown>) => boolean} */
  #send;
  /** @type {LoraKeys} */
  #state = { keys: [], limit: 0 };
  /** @type {boolean} */
  #remote = false;
  /** @type {boolean} */
  #heard = false;       // whether this connection gave the keys: their ids may be others once Radiolack starts again
  /** @type {Form | null} */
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

  /** Whether a key is held: the local outputs then write what it decrypts. */
  get held() { return this.#state.keys.length > 0; }

  /** @param {LoraKeys} state  the engine's keys, by name and kind */
  setState(state) {
    const again = !this.#heard;
    this.#heard = true;
    this.#state = state;
    const form = this.#form;
    if (form && this.#saved(form, again)) {
      this.#closeForm(true);
      return;
    }
    if (form?.replaced) {
      const { id, name } = form.replaced;
      const key = state.keys.find((one) => (again ? one.name === name : one.id === id));
      if (!key) {
        this.#closeForm(false);
        this.#say('That key was removed.');
        return;
      }
      form.replaced = { id: key.id, name: key.name };
    }
    if (form && again) form.unanswered = null;
    const focused = this.#list.contains(document.activeElement);
    this.#removing = null;
    this.#drawList();
    if (!this.#form) this.#drawFoot();
    // The list was drawn again under the focus, by Remove.
    if (focused) this.#foot.querySelector('button')?.focus();
  }

  /**
   * Whether the keys just received hold what the form sent. On the
   * connection that carried it, they answer it. On the next one, a name
   * that no key had shows that it was kept; a key replaced under its own
   * name shows nothing.
   * @param {Form} form
   * @param {boolean} again  whether the connection is a new one
   */
  #saved({ replaced, sent, unanswered }, again) {
    const asked = again ? unanswered : sent;
    return !!asked && this.#state.keys.some((one) => one.name === asked.name
      && (asked.fresh || (!again && one.id === replaced?.id)));
  }

  /** The connection was lost: what was sent may not have arrived, and the form keeps what was typed. */
  lost() {
    this.#heard = false;
    if (!this.#form?.sent) return;
    this.#form.unanswered = this.#form.sent;
    this.#form.sent = null;
    this.#say(UNANSWERED);
  }

  /** @param {string} message  why the engine refused the latest change */
  refused(message) {
    if (this.#form) this.#form.sent = null;
    this.#say(`Refused: ${message}`);
  }

  /** The settings close: what was typed is forgotten, which the part says next if Save had no answer. */
  close() {
    this.#removing = null;
    const forgotten = this.#form ? this.#form.unanswered : this.#status.textContent === FORGOTTEN;
    this.#closeForm(false);
    if (forgotten) this.#say(FORGOTTEN);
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

  /**
   * @param {LoraKey | null} replaced
   * @param {string} [kind]  the new key's
   * @param {string} [typed]  the name typed so far
   */
  #open(replaced, kind = replaced?.kind ?? FIRST_KIND, typed = replaced?.name ?? '') {
    this.#forget();
    this.#removing = null;
    this.#drawList();
    this.#say('');
    /** @type {Map<string, HTMLInputElement>} */
    const inputs = new Map();
    const rows = KINDS[kind].fields.map(({ key, label, hint, secret }) => {
      const { row, input } = field(`lora-key-${key.replace('_', '-')}`, label, hint, secret ? 'password' : 'text');
      inputs.set(key, input);
      return row;
    });
    const name = /** @type {HTMLInputElement} */ (inputs.get('name'));
    name.value = typed;
    const form = el('div', 'key-form');
    form.setAttribute('role', 'group');
    form.setAttribute('aria-label', replaced ? `Replace ${replaced.name}` : 'Add a key');
    const acts = el('div', 'actions');
    acts.append(button('Cancel', () => this.#closeForm(true)), button('Save', () => this.#save(), 'btn primary'));
    const { format, way, note } = KINDS[kind];
    if (!replaced) {        // a key replaced stays of its kind
      /** @type {Map<string, string>} */
      const formats = new Map();
      for (const [each, described] of Object.entries(KINDS)) {
        if (!formats.has(described.format)) formats.set(described.format, each);
      }
      formats.set(format, kind);
      form.append(this.#choices('Format', formats, kind, () => ''));
      if (way) {
        const ways = Object.entries(KINDS).filter(([, one]) => one.format === format);
        rows.splice(1, 0, this.#choices('Keys', new Map(ways.map(([each, one]) => [one.way ?? '', each])), kind,
          () => name.value));
      }
    }
    form.append(...rows, ...(note ? [el('p', 'note', note)] : []), el('p', 'note', ONCE_SAVED), acts);
    this.#form = { replaced: replaced && { id: replaced.id, name: replaced.name }, kind, inputs, sent: null,
      unanswered: null };
    this.#foot.replaceChildren(form);
    (replaced ? /** @type {HTMLInputElement} */ (inputs.get(KINDS[kind].fields[1].key)) : name).focus();
  }

  /**
   * A row of buttons that change the new key's kind.
   * @param {string} label
   * @param {Map<string, string>} kinds  each button's kind by its text
   * @param {string} chosen  the kind open
   * @param {() => string} typed  the name that the other kind's form begins with
   */
  #choices(label, kinds, chosen, typed) {
    const row = el('div', 'segmented');
    row.setAttribute('role', 'group');
    row.setAttribute('aria-label', label);
    for (const [text, kind] of kinds) {
      const choice = button(text, () => {
        if (kind !== chosen) this.#open(null, kind, typed());
      }, '');
      choice.setAttribute('aria-pressed', String(kind === chosen));
      row.append(choice);
    }
    return row;
  }

  /** What was typed leaves the form's fields. */
  #forget() {
    for (const input of this.#form?.inputs.values() ?? []) input.value = '';
  }

  /** @param {boolean} focus  whether Add a key… takes the focus */
  #closeForm(focus) {
    this.#forget();
    this.#form = null;
    this.#draw();
    if (focus) this.#foot.querySelector('button')?.focus();
  }

  #save() {
    const form = this.#form;
    if (!form || form.sent !== null) return;
    const typed = Object.fromEntries([...form.inputs].map(([key, input]) => [key, input.value]));
    const checked = keyChange(form.kind, typed, form.replaced?.id ?? null);
    if ('error' in checked) {
      this.#say(checked.error);
      return;
    }
    if (!this.#heard || !this.#send(checked.change)) {
      this.#say('Not saved: Radiolack does not answer.');
      return;
    }
    const name = typed.name.trim();
    form.sent = { name, fresh: !this.#state.keys.some((one) => one.name === name) };
    form.unanswered = null;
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
    if (!this.#heard || !this.#send({ remove: key.id })) this.#say('Not removed: Radiolack does not answer.');
  }
}
