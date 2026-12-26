// ScholiumRunner, continued: pictures in answers (a local image file shown in the transcript, and larger over the window)
// and the paper's figures and tables an answer names, which open in the reader

Object.assign(ScholiumRunner, {
  IMAGE_TYPES: /\.(?:png|jpe?g|gif|webp|bmp|svg|avif)$/i,

  // Fig. 3, Figure 3a, Figs. 3, FIG. 3, Table 2, Tab. 2, TABLE II, 图 3, 表 2 in an answer: the word (17, or 18 for 图 and
  // 表, which count after 如, 见 and the like or after no Chinese character, so that 示意图 1 and 代表 2 stay text), the
  // number (19) and a panel's letter (20). Groups of inlineMarkdown's pattern
  // and 図 3, 圖 3, 그림 3, Abb. 3, Tabelle 2, Figura 3, Tableau 2, Рис. 3 in answers in other languages
  FIGURE_REF: "(?:(?<![A-Za-zА-Яа-я])([Ff]ig(?:ure|ura)?s?\\.?|FIG(?:URE)?S?\\.?|[Tt]ab(?:le|elle|ellen|leau|leaux|la|ela)s?|[Tt]abs?\\.|TABLES?|Abb(?:ildung(?:en)?|\\.)|[Рр]ис(?:ун[а-я]+|\\.)|[Тт]абл(?:иц[а-я]*|\\.))"
              + "|(?:(?<![\\u4e00-\\u9fff])|(?<=[如见在从由与和及的中据照比较即参看見從與據參过過对對到于於以])|(?<=[补補]充(?:材料)?))(图|圖|図|表|(?<![가-힣])(?:표|그림)))"
              + "\\s*([A-Z]?\\d+(?:[.\\-–]\\d+)?|[A-Z]\\.\\d+|[IVX]{1,6}(?![A-Za-z]))(?!\\.?\\d)([a-z](?![A-Za-z]))?",

  // a caption's label at the start of a sentence: "Figure 3: …", "FIG. 3. …", "Table II. …", "图 3 …"; "Figure 3 shows …"
  // is none, nor is "图 3 所示 …" (CAPTION_RE of the script)
  CAPTION: new RegExp("^\\s*((?:[Ee]xtended\\s+[Dd]ata|EXTENDED\\s+DATA|[Ss]uppl(?:ementary|emental|\\.)?|SUPPL(?:EMENTARY|EMENTAL|\\.)?)\\s+|(?:[补補]充(?:材料)?|扩展数据|擴展數據)\\s*)?"
                      + "(TABLEAU|TABELLE|TABELA|TABLA|ABB(?:ILDUNG)?\\.?|РИС(?:УНОК)?\\.?|ТАБЛ(?:ИЦА)?\\.?|[Ff][Ii][Gg](?:[Uu][Rr][EeAa])?[Ss]?\\.?|[Aa]bb(?:ildung)?\\.?|[Tt][Aa][Bb](?:[Ll][Ee]|elle|leau|la|ela)?\\.?|[Рр]ис(?:унок)?\\.?|[Тт]абл(?:ица)?\\.?|[图圖図表표]|그림)"
                      + "\\s*([A-Z]?\\d+(?:[.\\-–]\\d+)?|[A-Z]\\.\\d+|[IVX]{1,6}(?![A-Za-z]))(?![.\\-–]?\\d)"
                      + "(?!\\s*(?:所[示展]|给出|給出|列出|展示|显示|顯示|表明|说明了|說明了|描述了|比较了|比較了|对比了|對比了|汇总了|匯總了|总结了|總結了|反映[了出]|描绘了|描繪了|绘制了|繪製了|可以|可知|则|則|(?:分别|分別|进一步|進一步)(?:为|為|是|给出|給出|显示|顯示|展示|表示|对应|對應|列出|描述|说明|說明|比较|比較|表明)|(?:[左右上下][侧側图圖半边邊方]|中间|中間)(?:部分)?(?:为|為|是|给出|給出|显示|顯示|展示|表示|所示)|可见|可見|中(?![国國文心间間])|是|为|為|的|[和与與及]\\s*(?:[图圖表]|\\d)|は|に|の|を|が|と|から|에|은|는|을|의|과|와))"
                      + "\\s*(?:[:.|：．]|[–—]\\s|\\((?:[Cc][Oo][Ll][Oo][Uu]?[Rr] [Oo][Nn][Ll][Ii][Nn][Ee]|[Oo][Nn][Ll][Ii][Nn][Ee] [Cc][Oo][Ll][Oo][Uu]?[Rr])|\\s+[A-ZÀ-ÞА-Я一-鿿぀-ヿ가-힣]|(?:(?<=[.\\-–]\\d)|(?<=[.\\-–]\\d\\d))(?=[一-鿿])|$)"),

  // the key of the figure or table a caption names, or null
  captionKey(text) {
    const m = this.CAPTION.exec(text);
    return m && this.figureKey(m[2], this.moreFigures(m[1] || "", m[3]));
  },

  figureKey(word, number) {
    return (/^(?:t|табл|表|표)/i.test(String(word)) ? "table " : "figure ") + String(number).replace(/–/g, "-").toUpperCase();
  },

  // Only the last few words can qualify a figure. Read across emphasis without flattening the whole paragraph.
  figurePrefix(node, limit = 48) {
    const children = node.childNodes || node.children;
    if (!children?.length) return (node.textContent || "").slice(-limit);
    let text = "";
    for (let i = children.length - 1; i >= 0 && text.length < limit; i--) {
      text = this.figurePrefix(children[i], limit - text.length) + text;
    }
    return text;
  },

  // the number of a figure behind the words that make it another one than the paper's own of that number: S4 of Supplementary
  // Fig. 4, E2 of Extended Data Fig. 2. before: the text up to its name
  moreFigures(before, number) {
    const m = /^\d/.test(number) && /(extended\s+data|扩展数据|擴展數據)?(\bsuppl(?:ementary|emental|\.)?|补充(?:材料)?|補充(?:材料)?)?\s*$/i.exec(before);
    return m && (m[1] || m[2]) ? (m[1] ? "E" : "S") + number : number;
  },

  // the paper's figures and tables by label ("figure 3", "table II"): { page, rects, text (its caption) }. Where extract
  // found them, unless an earlier caption (e.g. on a rotated page) comes before that image of the same number
  paperFigures(list, sentences) {
    const out = new Map();
    for (const f of Array.isArray(list) ? list : []) {
      if (!f || !(f.page > 0) || typeof f.number !== "string" || !["figure", "table"].includes(f.kind)) continue;
      const key = this.figureKey(f.kind, f.number);
      if (!out.has(key)) out.set(key, { page: f.page, rects: this.positionRects(f.rect ? [f.rect] : null), text: "" });
    }
    for (const s of sentences.values()) {
      const key = this.captionKey(s.text);
      if (!key) continue;
      const had = out.get(key);
      if (!had || s.page < had.page) out.set(key, { page: s.page, rects: s.rects, text: s.text });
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
    // The reader caches a picture by URL. A replacement PDF reuses the filename, even for a different picture.
    const crop = this.cites && /[\\/](?:figure|table)-[^\\/]+\.png$/i.test(path)
      && this.inside(PathUtils.join(this.outDir(this.cites.key), "figures"), path);
    if (crop && this.cites.stale) return null;
    const version = crop && this.cites.pdfHash ? "?v=" + this.cites.pdfHash : "";
    try { return { path, url: PathUtils.toFileURI(path) + version }; } catch (e) { return null; }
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
