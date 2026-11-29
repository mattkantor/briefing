// The letter editor: TipTap (pinned, from esm.sh; one @tiptap/pm so there is a single ProseMirror),
// autosave, Write/Preview, and the rail tabs. The server cleans every save to the email allowlist.
import { Editor, Node, mergeAttributes } from "https://esm.sh/@tiptap/core@2.27.3?deps=@tiptap/pm@2.27.3";
import StarterKit from "https://esm.sh/@tiptap/starter-kit@2.27.3?deps=@tiptap/core@2.27.3,@tiptap/pm@2.27.3";
import Link from "https://esm.sh/@tiptap/extension-link@2.27.3?deps=@tiptap/core@2.27.3,@tiptap/pm@2.27.3";
import Image from "https://esm.sh/@tiptap/extension-image@2.27.3?deps=@tiptap/core@2.27.3,@tiptap/pm@2.27.3";

const Callout = Node.create({
  name: "callout",
  group: "block",
  content: "paragraph+",
  defining: true,
  parseHTML: () => [{ tag: "div[data-callout]" }],
  renderHTML: ({ HTMLAttributes }) => ["div", mergeAttributes(HTMLAttributes, { "data-callout": "" }), 0],
  addCommands() {
    return { toggleCallout: () => ({ commands }) => commands.toggleWrap(this.name) };
  },
});

const $ = (id) => document.getElementById(id);
const el = $("editor");
const locked = el.dataset.locked === "1";
const subject = $("subject");
const preview = $("preview");
const state = $("save-state");
const words = $("words");
const csrf = JSON.parse(document.body.getAttribute("hx-headers"))["X-CSRFToken"];

const editor = new Editor({
  element: el,
  editable: !locked,
  extensions: [
    StarterKit.configure({ heading: { levels: [2, 3] }, code: false, codeBlock: false, horizontalRule: false, strike: false }),
    Link.configure({ openOnClick: false, autolink: true, protocols: ["mailto"] }),
    Image.configure({ inline: false }),
    Callout,
  ],
  content: $("body-src").value,
  editorProps: { attributes: { class: "outline-none min-h-[28rem]", "aria-label": "Letter", role: "textbox", "aria-multiline": "true" } },
});

// --- autosave ---
let dirty = false, timer = null, inflight = null, stale = false;
let status = el.dataset.status;  // the server refuses a save if the issue changed status since (e.g. a draft landed)

function countWords() {
  const n = (editor.getText().match(/\S+/g) || []).length;
  words.textContent = `${n} word${n === 1 ? "" : "s"}`;
}

async function save() {
  if (locked || stale || !dirty) return !stale;
  clearTimeout(timer);
  dirty = false;
  state.textContent = "Saving…";
  const body = new FormData();
  body.append("body", editor.getHTML());
  body.append("subject", subject.value);
  body.append("preview", preview.value);
  body.append("status", status);
  try {
    inflight = fetch(el.dataset.save, { method: "POST", body, headers: { "X-CSRFToken": csrf } });
    const r = await inflight;
    const data = await r.json();
    if (r.status === 409) {  // locked or changed underneath: retrying could overwrite a newer letter
      stale = true;
      dirty = true;
      state.textContent = `Not saved: ${data.error}. Copy your changes, then reload.`;
      return false;
    }
    if (!r.ok) throw new Error(data.error || r.statusText);
    status = data.status;
    state.textContent = `Saved ${data.saved}`;
    htmx.trigger(document.body, "refresh");  // the checklist: an edit unapproves and makes the test stale
    return true;
  } catch (err) {
    dirty = true;
    state.textContent = `Not saved: ${err.message}. Retrying…`;
    timer = setTimeout(save, 5000);
    return false;
  }
}

function changed() {
  if (locked) return;
  dirty = true;
  state.textContent = "Unsaved changes";
  clearTimeout(timer);
  timer = setTimeout(save, 1500);
}

editor.on("update", () => { changed(); countWords(); });
subject.addEventListener("input", changed);
preview.addEventListener("input", changed);
window.addEventListener("beforeunload", (e) => { if (dirty) { e.preventDefault(); e.returnValue = ""; } });
countWords();

// Send test and Approve act on the saved letter: save first.
document.body.addEventListener("htmx:confirm", (evt) => {
  if (!evt.detail.elt.hasAttribute("data-flush") || !dirty) return;
  evt.preventDefault();
  save().then((ok) => ok && evt.detail.issueRequest(true));
});

// --- toolbar ---
const run = {
  bold: (c) => c.toggleBold(),
  italic: (c) => c.toggleItalic(),
  h2: (c) => c.toggleHeading({ level: 2 }),
  h3: (c) => c.toggleHeading({ level: 3 }),
  bullet: (c) => c.toggleBulletList(),
  ordered: (c) => c.toggleOrderedList(),
  quote: (c) => c.toggleBlockquote(),
  callout: (c) => c.toggleCallout(),
  undo: (c) => c.undo(),
  redo: (c) => c.redo(),
  link: (c) => {
    const prev = editor.getAttributes("link").href || "";
    const href = window.prompt("Link address (leave empty to remove the link)", prev);
    if (href === null) return c;
    return href.trim() ? c.extendMarkRange("link").setLink({ href: href.trim() }) : c.extendMarkRange("link").unsetLink();
  },
  image: (c) => {
    const src = window.prompt("Image address (must start with https://)");
    if (!src) return c;
    if (!src.trim().startsWith("https://")) { window.alert("Email needs an https:// image address."); return c; }
    const alt = window.prompt("Describe the image for people who can't see it", "") || "";
    return c.setImage({ src: src.trim(), alt });
  },
};
const active = { bold: "bold", italic: "italic", link: "link", bullet: "bulletList", ordered: "orderedList", quote: "blockquote", callout: "callout" };

document.querySelectorAll("#toolbar [data-cmd]").forEach((b) => {
  b.addEventListener("click", () => run[b.dataset.cmd](editor.chain().focus()).run());
});
function syncToolbar() {
  document.querySelectorAll("#toolbar [data-cmd]").forEach((b) => {
    const k = b.dataset.cmd;
    const on = k === "h2" ? editor.isActive("heading", { level: 2 }) : k === "h3" ? editor.isActive("heading", { level: 3 }) : active[k] && editor.isActive(active[k]);
    b.setAttribute("aria-pressed", on ? "true" : "false");
  });
}
editor.on("selectionUpdate", syncToolbar);
editor.on("transaction", syncToolbar);

// --- Write / Preview ---
const frame = $("preview-frame");
function mode(p) {
  $("write").classList.toggle("hidden", p);
  frame.classList.toggle("hidden", !p);
  $("mode-write").className = `rounded px-2.5 py-0.5 ${p ? "text-muted" : "bg-desk text-ink"}`;
  $("mode-preview").className = `rounded px-2.5 py-0.5 ${p ? "bg-desk text-ink" : "text-muted"}`;
  document.querySelectorAll("#toolbar [data-cmd]").forEach((b) => (b.disabled = p || locked));
}
$("mode-write").addEventListener("click", () => mode(false));
$("mode-preview").addEventListener("click", async () => {
  await save();
  frame.src = `${frame.dataset.src}?t=${Date.now()}`;
  mode(true);
});

// --- rail tabs ---
const TABS = [["tab-check", "pane-check"], ["tab-fields", "pane-fields"], ["tab-articles", "pane-articles"]];
function tab(which) {
  for (const [t, p] of TABS) {
    const on = t === which;
    $(p).classList.toggle("hidden", !on);
    $(t).classList.toggle("tab-on", on);
    $(t).setAttribute("aria-selected", String(on));
  }
}
for (const [t] of TABS) $(t).addEventListener("click", () => tab(t));

// --- focus mode: hide the client list and the checklist so the letter gets the room ---
const focusBtn = $("focus-toggle");
function setFocus(on) {
  document.body.classList.toggle("focus", on);
  focusBtn.setAttribute("aria-pressed", String(on));
  focusBtn.textContent = on ? "Exit focus" : "Focus";
  try { localStorage.setItem("editor-focus", on ? "1" : ""); } catch {}  // a per-browser convenience only
}
focusBtn.addEventListener("click", () => setFocus(!document.body.classList.contains("focus")));
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && document.body.classList.contains("focus")) setFocus(false);
});
try { if (localStorage.getItem("editor-focus")) setFocus(true); } catch {}
