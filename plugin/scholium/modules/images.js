// ScholiumRunner, continued: pictures in answers (a local image file shown in the transcript, and larger over the window)
// and the paper's figures and tables an answer names, which open in the reader

Object.assign(ScholiumRunner, {
  IMAGE_TYPES: /\.(?:png|jpe?g|gif|webp|bmp|svg|avif)$/i,

  // Fig. 3, Figure 3a, Figs. 3, FIG. 3, Table 2, Tab. 2, TABLE II, 图 3, 表 2 in an answer: the word (17, or 18 for 图 and
  // 表, which count after 如, 见 and the like or after no Chinese character, so that 示意图 1 and 代表 2 stay text), the
  // number (19) and a panel's letter (20). Groups of inlineMarkdown's pattern
  FIGURE_REF: "(?:(?<![A-Za-z])(Figures?|Figs?\\.?|FIGURES?|FIGS?\\.?|Tables?|Tabs?\\.|TABLES?)"
              + "|(?:(?<![\\u4e00-\\u9fff])|(?<=[如见在从由与和及的中据照比较即参看]))(图|表))"
              + "\\s*([A-Z]?\\d+(?:\\.\\d+)?|[A-Z]\\.\\d+|[IVX]{1,6}(?![A-Za-z]))(?!\\.?\\d)([a-z](?![A-Za-z]))?",

  // a caption's label at the start of a sentence: "Figure 3: …", "FIG. 3. …", "Table II. …", "图 3 …"; "Figure 3 shows …"
  // is none
  CAPTION: /^\s*(?:([Ff][Ii][Gg](?:[Uu][Rr][Ee])?[Ss]?\.?|[Tt][Aa][Bb](?:[Ll][Ee])?\.?)|(图|表))\s*([A-Z]?\d+(?:\.\d+)?|[A-Z]\.\d+|[IVX]{1,6}(?![A-Za-z]))(?!\.?\d)\s*(?:[:.|：．]|\s+[A-Z一-鿿]|$)/,

  figureKey(word, number) {
    return (/^(?:t|表)/i.test(String(word)) ? "table " : "figure ") + String(number).toUpperCase();
  },

  // the paper's figures and tables by label ("figure 3", "table II"): { page, rects, text (its caption) }. Where extract
  // found them (sentences.json's figures, the first place of a label), else at their caption among the sentences
  paperFigures(list, sentences) {
    const out = new Map();
    for (const f of Array.isArray(list) ? list : []) {
      if (!f || !(f.page > 0) || typeof f.number !== "string" || !["figure", "table"].includes(f.kind)) continue;
      const key = this.figureKey(f.kind, f.number);
      if (!out.has(key)) out.set(key, { page: f.page, rects: this.positionRects(f.rect ? [f.rect] : null), text: "" });
    }
    for (const s of sentences.values()) {
      const m = this.CAPTION.exec(s.text);
      if (!m) continue;
      const key = this.figureKey(m[1] || m[2], m[3]);
      const had = out.get(key);
      if (!had) out.set(key, { page: s.page, rects: s.rects, text: s.text });
      else if (!had.text && had.page === s.page) had.text = s.text;
    }
    return out;
  },

  // a figure or table the paper being drawn has (withCites), or null
  paperFigure(word, number) {
    const f = this.cites && this.cites.figures && this.cites.figures.get(this.figureKey(word, number));
    return f ? Object.assign({ key: this.cites.key }, f) : null;
  },

  // the words that name a figure or table, which open it in the reader, with its card as a cited sentence's has
  figureNode(doc, text, f) {
    const node = doc.createElement("span");
    node.className = "scholium-figref";
    node.setAttribute("data-page", String(f.page));
    node.textContent = text;
    this.citeTarget(node, f.key, { page: f.page, rects: f.rects, text: f.text, texts: f.text ? [f.text] : [] });
    return node;
  },

  // a local image file an answer names, of a picture's type: a path (absolute, or relative to the conversation's folder,
  // imageBase) or a file:/// address; { path, url } or null. A file of a shared folder (\\server\…, file://server/…) is
  // not loaded
  imageFile(src) {
    let s = String(src || "").trim();
    if (/^file:/i.test(s)) {
      const m = /^file:\/\/\/([^?#]*)$/i.exec(s);
      if (!m) return null;
      try { s = decodeURIComponent(m[1]); } catch (e) { return null; }
      if (!/^[A-Za-z]:/.test(s)) s = "/" + s;
    }
    const win = Services.appinfo.OS === "WINNT";
    let path = null;
    if (/^[A-Za-z]:[\\/]/.test(s)) path = win ? s.replace(/\//g, "\\") : null;
    else if (/^[\\/]{2}/.test(s) || /^[A-Za-z][\w+.-]*:/.test(s)) return null;
    else if (s.startsWith("/")) path = win ? null : s;
    else if (this.imageBase) {
      const parts = s.split(/[\\/]+/).filter(p => p && p !== ".");
      if (!parts.length || parts.includes("..")) return null;
      try { path = PathUtils.join(this.imageBase, ...parts); } catch (e) { return null; }
    }
    if (!path || !this.IMAGE_TYPES.test(path)) return null;
    try { return { path, url: PathUtils.toFileURI(path) }; } catch (e) { return null; }
  },

  // ![text](address): a local image file as a picture that opens larger on a click (openImageViewer), its text and name
  // in its place when it cannot be shown; any other address (a web image is not loaded) as a link with the text. For a
  // note, a mark with the file's path (noteMarkup)
  imageNode(doc, alt, src) {
    const label = String(alt || "").trim() || String(src || "").split(/[\\/]/).pop() || String(src || "");
    const file = this.imageFile(src);
    if (this.noteTex) {   // for a note, which gets the picture itself (noteMarkup, embedImages)
      if (!file) return doc.createTextNode(this.text("imageInNote", label));
      const span = doc.createElement("span");
      span.className = "scholium-note-image";
      span.setAttribute("data-path", file.path);
      span.textContent = label;
      return span;
    }
    if (!file) return this.linkNode(doc, src, label);
    const img = doc.createElement("img");
    img.className = "scholium-image";
    img.setAttribute("src", file.url);
    img.setAttribute("alt", label);
    img.title = this.text("imageOpen", label);
    const open = () => { this.openImageViewer(doc, { url: file.url, path: file.path, label }); };
    img.addEventListener("click", open);
    this.keyButton(img, open);
    img.addEventListener("error", () => {
      const missing = doc.createElement("span");
      missing.className = "scholium-image-missing";
      missing.textContent = this.text("imageMissing", label);
      missing.title = file.path;
      try { img.replaceWith(missing); } catch (e) {}
    });
    return img;
  },

  // the picture of an area asked about, small, above the words
  quoteImage(doc, q) {
    const node = this.imageNode(doc, this.quoteLabel(q), q.image);
    node.className += " scholium-quote-image";
    return node;
  },

  // a picture over the Zotero window, fitted to it (a small one made larger); a click on it shows it at its own size and
  // back. Esc, × or a click beside it closes it, and the focus goes back where it was. One at a time
  openImageViewer(doc, image) {
    this.closeImageViewer();
    const win = doc.defaultView;
    const el = (tag, cls, text) => {
      const e = doc.createElement(tag);
      e.className = cls;
      if (text) e.textContent = text;
      return e;
    };
    const root = el("div", "scholium-viewer");
    root.setAttribute("role", "dialog");
    root.setAttribute("aria-modal", "true");
    root.setAttribute("aria-label", image.label);
    root.setAttribute("tabindex", "-1");
    const stage = el("div", "scholium-viewer-stage");
    const img = el("img", "scholium-viewer-image");
    img.setAttribute("src", image.url);
    img.setAttribute("alt", image.label);
    img.title = this.text("imageActual");
    // fitted: the size that fills the space it has, whatever its own (a picture without one keeps the stylesheet's limits)
    const fit = () => {
      img.style.width = img.style.height = "";
      const w = img.naturalWidth, h = img.naturalHeight;
      if (root.className !== "scholium-viewer" || !(w > 0) || !(h > 0)) return;
      const r = stage.getBoundingClientRect();
      if (!(r.width > 0) || !(r.height > 0)) return;
      const s = Math.min(r.width / w, r.height / h);
      img.style.width = Math.floor(w * s) + "px";
      img.style.height = Math.floor(h * s) + "px";
    };
    img.addEventListener("load", fit);
    img.addEventListener("click", () => {
      root.className = root.className === "scholium-viewer" ? "scholium-viewer actual" : "scholium-viewer";
      fit();
    });
    stage.append(img);
    const bar = el("div", "scholium-viewer-bar");
    const path = el("span", "scholium-viewer-path", image.path);
    path.title = image.path;
    bar.append(el("span", "scholium-viewer-name", image.label), path,
               this.iconButton(doc, "close", this.text("imageClose"), () => { this.closeImageViewer(); }));
    root.append(stage, bar);
    for (const n of [root, stage]) n.addEventListener("click", e => { if (e && e.target === n) this.closeImageViewer(); });
    const v = { doc, win, root, before: doc.activeElement, onResize: fit };
    v.onKey = e => {
      if (e.isComposing || e.key !== "Escape") return;
      e.preventDefault();
      e.stopPropagation();
      this.closeImageViewer();
    };
    try { win.addEventListener("keydown", v.onKey, true); } catch (e) {}
    try { win.addEventListener("resize", v.onResize); } catch (e) {}
    doc.documentElement.append(root);
    this.viewer = v;
    fit();
    try { root.focus(); } catch (e) {}
    return root;
  },

  // the viewer closes; with `win`, only the one over that window
  closeImageViewer(win = null) {
    const v = this.viewer;
    if (!v || (win && v.win !== win)) return;
    this.viewer = null;
    try { v.win.removeEventListener("keydown", v.onKey, true); } catch (e) {}
    try { v.win.removeEventListener("resize", v.onResize); } catch (e) {}
    try { v.root.remove(); } catch (e) {}
    try { if (v.before && v.before.isConnected) v.before.focus(); } catch (e) {}
  },
});
