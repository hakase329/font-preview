const $ = (id) => document.getElementById(id);
const el = (tag, props = {}, ...children) => {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
};
const store = {
  get(key, fallback) { try { return localStorage.getItem("fp." + key) ?? fallback; } catch { return fallback; } },
  set(key, value) { try { localStorage.setItem("fp." + key, value); } catch { /* 保存できなくても動作に影響しない */ } },
};

const KINDS = { japanese: "日本語", latin: "英字", symbol: "記号", other: "多国語" };
const FIRST_TAB = { japanese: "text", latin: "text", symbol: "glyph", other: "lang" };
const FEATURE_NAMES = {
  palt: "詰め組み", pkna: "仮名の詰め組み", kern: "カーニング", liga: "標準合字", dlig: "任意合字", calt: "文脈依存の字形",
  clig: "文脈依存の合字", hlig: "歴史的合字", hist: "歴史的字形", smcp: "スモールキャップス", c2sc: "大文字→スモールキャップス",
  frac: "分数", afrc: "上下分数", numr: "分子", dnom: "分母", sups: "上付き", subs: "下付き", sinf: "科学用下付き", ordn: "序数",
  lnum: "ライニング数字", onum: "オールドスタイル数字", pnum: "プロポーショナル数字", tnum: "等幅数字", zero: "スラッシュゼロ",
  halt: "半角組み", hwid: "半角字形", fwid: "全角字形", pwid: "プロポーショナル字形", twid: "三分字形", qwid: "四分字形",
  hkna: "横組み用仮名", vkna: "縦組み用仮名", ruby: "ルビ用字形", trad: "旧字体", tnam: "人名用旧字体", expt: "エキスパート字形",
  jp78: "JIS78字形", jp83: "JIS83字形", jp90: "JIS90字形", jp04: "JIS2004字形", nlck: "印刷標準字体", ital: "イタリック",
  swsh: "スワッシュ", salt: "代替字形", titl: "タイトル用", case: "大文字用記号", nalt: "注釈字形(丸囲みなど)", vpal: "縦組み詰め", vhal: "縦組み半角",
};
const DEFAULT_ON = new Set(["kern", "liga", "clig", "calt"]);
const SYMBOL_SETS = [
  ["矢印", "←↑→↓↔↕↖↗↘↙⇐⇒⇔⇧⟵⟶➔➜➡⬅⬆⬇"], ["図形", "■□▢▲△▶▷▼▽◀◁◆◇○◎●◯★☆♠♡♢♣♤♥♦♧"],
  ["数学", "±×÷≠≈≡≤≥∞∂∑∏√∫∴∵∈∋⊂⊃∪∩∧∨¬∀∃∠⊥"], ["単位・通貨", "℃℉Å‰№℡™©®¢£¥€₩₹₿㎏㎜㎡㍍㌔㌢"],
  ["囲み文字", "①②③⑩⑳❶❷❸ⒶⒷⓐⓑ㊀㊤㊥㊦㈱㈲㊙"], ["約物", "、。・…‥「」『』【】〔〕《》〈〉々〆〒〓※†‡§¶–—‘’“”"],
  ["罫線・ブロック", "─│┌┐└┘├┤┬┴┼═║╔╗╚╝╭╮╰╯▀▄█▌▐░▒▓"], ["記号・装飾", "☀☁☂☃☎☑☒☠☢☣☮☯☺♨♪♫♭♯⚓⚙⚠⚡✂✈✉✓✔✖✚✿❀❄❤❦"],
  ["絵文字", "😀😂😍🤔😭👍🙏🎉🔥💯🐱🐶🌸🍣🚀🏠📱💡🔒🔍"],
];
const PAGE = 400;
const WIDTH_NAMES = { mono: "等幅", alnum: "英数字のみ等幅", proportional: "プロポーショナル" };
/** [見出し, 文字, 日本語フォントだけに出すか] */
const CONFUSABLE_SETS = [
  ["ゼロとオー", "0OoDQ"], ["イチ・エル・アイ・パイプ", "1lI|!i"], ["バックスラッシュ・円", "\\¥/"],
  ["引用符", "'`´‘’\"“”"], ["ハイフン・線", "-–—−_~"], ["点", ".,:;"], ["括弧", "(){}[]<>"],
  ["数字と英字", "5S2Z8B6b9gq"],
  ["長音・漢数字・線", "ー一―−-", true], ["カタカナと漢字", "ニ二ロ口カ力タ夕エ工ハ八ト卜", true],
  ["かなの区別", "へヘソンシツ", true], ["濁点・半濁点", "ばぱびぴぶぷべぺぼぽ", true], ["全角と半角", "0０Oo1１A Ａ|｜", true],
];
const CODE_LIGATURES = "-> => == != === !== <= >= && || :: ++ // /* */ </ |> www";
const CODE_SAMPLE = String.raw`// 0O oO 1lI| \n \\ C:\new\table.txt
function parse(line, idx = 0) {
  const O0 = 0x0F, l1 = [1, 10, 100], I = \`\${idx}: "\${line}"\`;
  if (l1[idx] !== O0 || line == null) return { ok: false };
  return line.split(/\s*[|;,]\s*/).map((s) => s.trim());
}`.replaceAll("\\`", "`").replaceAll("\\$", "$");
const CODE_SAMPLE_JA = `
/* 半角2文字と全角1文字の桁揃え
 * |abcdefgh|
 * |あいうえ|
 * |漢字ｶﾅab|  */`;

let samples, fonts = [], current = null, tab = "text", selection = 0, loadedFace = null;
const drafts = new Map(); // フォントID → 未保存のコメント
const settings = { features: {}, axes: {} };

async function api(path, options) {
  let res;
  try { res = await fetch(path, options); } catch { throw new Error("サーバーに接続できません"); }
  const body = await res.json().catch(() => null);
  if (!res.ok || !body) throw new Error(body?.error || `サーバーエラー (${res.status})`);
  return body;
}
function fatal(error) { $("fatal").hidden = !error; $("fatal").textContent = error ? error.message : ""; }

/* ---------- 収録文字の判定 ---------- */
const INVISIBLE = /[\s\u200b-\u200f\u2060\ufe00-\ufe0f]/u;
function has(code) {
  const r = current.ranges;
  let lo = 0, hi = r.length / 2 - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if (code < r[mid * 2]) hi = mid - 1; else if (code > r[mid * 2 + 1]) lo = mid + 1; else return true;
  }
  return false;
}
const covered = (ch) => INVISIBLE.test(ch) || has(ch.codePointAt(0));
function coverage(text) {
  const chars = [...new Set(text)].filter((c) => !INVISIBLE.test(c));
  const missing = chars.filter((c) => !covered(c));
  return { total: chars.length, ok: chars.length - missing.length, missing };
}
/** 収録されていない部分に印を付ける。印が無いと代替フォントの字と区別できない。 */
function marked(text) {
  const out = document.createDocumentFragment();
  let run = "", ok = true;
  const flush = () => { if (run) out.append(ok ? run : el("span", { className: "no", title: "このフォントに無い文字", textContent: run })); run = ""; };
  for (const ch of text) {
    const next = INVISIBLE.test(ch) ? ok : covered(ch);
    if (next !== ok) { flush(); ok = next; }
    run += ch;
  }
  flush();
  return out;
}
const hex = (code) => "U+" + code.toString(16).toUpperCase().padStart(4, "0");

/* ---------- 一覧 ---------- */
const versionText = (v) => v.replace(/^version\s*/i, "").split(";")[0].trim();
/** 日本語のファミリー名があるのにフルネームが英語だけのフォントでは、日本語名を優先する */
function displayName(f) {
  // 可変フォントのスタイル名は初期値(Thinなど)でしかなく、表示中の太さと食い違うので出さない
  if (f.family && f.axes.some((a) => a.tag === "wght")) return f.family + (/italic/i.test(f.style) ? " Italic" : "");
  if (f.family && f.family !== f.familyEn && !f.fullName.includes(f.family)) return `${f.family} ${f.style}`.trim();
  return f.fullName || f.family || f.file;
}
function renderList() {
  const query = $("search").value.trim().toLowerCase();
  const shown = fonts.filter((f) => [f.family, f.familyEn, f.style, f.fullName, f.file].join(" ").toLowerCase().includes(query));
  $("list").replaceChildren(...shown.map((f) => {
    const button = el("button", { type: "button" },
      el("strong", { textContent: displayName(f) }),
      el("small", { textContent: [KINDS[f.kind], f.widths?.kind === "mono" && "等幅", versionText(f.version) && "v" + versionText(f.version), f.hasComment && "コメントあり"].filter(Boolean).join(" ・ ") }));
    button.title = f.file;
    button.dataset.id = f.id;
    button.setAttribute("aria-current", String(f.id === current?.id));
    button.onclick = () => select(f.id);
    return button;
  }));
  if (!shown.length) $("list").append(el("p", { className: "small", style: "padding:0 1rem", textContent: "該当するフォントがありません" }));
}
function sideDetails(id, title, items) {
  $(id).hidden = !items.length;
  $(id).querySelector("summary").textContent = `${title} (${items.length})`;
  $(id).querySelector("ul").replaceChildren(...items);
}
async function refresh() {
  $("reload").disabled = true;
  try {
    const data = await api("api/fonts");
    fatal(null);
    fonts = data.fonts;
    $("notice").hidden = !data.sample;
    $("notice").textContent = `フォントがまだ無いため、サンプルを表示しています。${data.fontDir} に置いて「更新」を押すと切り替わります。`;
    sideDetails("errors", "読み取れないファイル", data.errors.map((e) => el("li", { textContent: `${e.file}: ${e.error}` })));
    sideDetails("orphans", "ファイルが無くなったフォントのコメント", data.orphans.map((o) =>
      el("li", {}, `${o.label} (${o.file})`, el("div", { className: "old", textContent: o.comment }))));
    const same = fonts.find((f) => f.id === current?.id);
    renderList();
    if (!same || same.token !== current.token) {
      const target = same || fonts.find((f) => f.id === store.get("font")) || fonts[0];
      if (target) await select(target.id);
      else {
        current = null; $("main").hidden = $("info").hidden = true;
        $("notice").hidden = false; $("notice").textContent = `表示できるフォントがありません。${data.fontDir} を確認してください。`;
      }
    }
  } catch (e) { fatal(e); } finally { $("reload").disabled = false; }
}

/* ---------- フォントの選択 ---------- */
/** ファイルの不備でブラウザに拒まれたら、サーバーで補正した表示用コピーを試す。 */
async function loadFace(font, family, descriptors) {
  for (const repaired of [false, true]) {
    const res = await fetch(`font/${font.id}?v=${font.token}${repaired ? "&repair=1" : ""}`);
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const data = await res.arrayBuffer(); // 通信の失敗と、フォントの不備を区別するために分けて読む
    try { return { face: await new FontFace(family, data, descriptors).load(), repaired }; }
    catch (e) { if (repaired) throw e; }
  }
}
async function select(id) {
  const ticket = ++selection;
  let font;
  try { font = await api("api/fonts/" + id); fatal(null); } catch (e) { if (ticket === selection) fatal(e); return; }
  if (ticket !== selection) return; // 読み込み中に別のフォントが選ばれた
  const updating = current?.id === id;
  current = font;
  store.set("font", id);
  $("main").hidden = $("info").hidden = false;
  if (!updating) tab = FIRST_TAB[font.kind];
  $("name").textContent = displayName(font);
  $("sub").textContent = [KINDS[font.kind], font.version && "v" + versionText(font.version), font.file + (font.faces > 1 ? ` の ${font.face + 1}/${font.faces} 番目` : "")].filter(Boolean).join(" ・ ");
  settings.features = {}; settings.axes = {};
  renderControls(); renderMeta(); renderComment(); renderList(); renderPanel();
  if (!updating) $("main").scrollTop = 0;

  $("repaired").hidden = true;
  $("load").className = ""; $("load").textContent = "フォントを読み込み中…";
  const family = `preview-${font.id}-${font.token}`;
  const wght = font.axes.find((a) => a.tag === "wght");
  try {
    const { face, repaired } = await loadFace(font, family, wght ? { weight: `${wght.min} ${wght.max}` } : {});
    if (ticket !== selection) return;
    if (loadedFace) document.fonts.delete(loadedFace);
    document.fonts.add(loadedFace = face);
    document.documentElement.style.setProperty("--f", `"${family}"`);
    measureRuler();
    $("repaired").hidden = !repaired;
    $("repaired").textContent = ["補正して表示しています。このフォントファイルは文字と字形の対応表などに不備があり、そのままではブラウザで表示できません。字形は元のままで、元のファイルも変更していません。", ...font.damage].join("\n・");
    $("load").textContent = "";
  } catch {
    if (ticket !== selection) return;
    document.documentElement.style.setProperty("--f", "sans-serif");
    $("load").className = "bad";
    $("load").textContent = "ブラウザがこのフォントを読み込めませんでした。下の表示は代替フォントです";
  }
}

/* ---------- 表示設定 ---------- */
function applyStyle() {
  const s = document.documentElement.style;
  const show = (id, unit) => { $(id + "Out").textContent = $(id).value + unit; };
  s.setProperty("--size", $("size").value + "px"); show("size", "px");
  s.setProperty("--leading", $("leading").value); show("leading", "");
  s.setProperty("--tracking", $("tracking").value + "em"); show("tracking", "em");
  s.setProperty("--axes", Object.entries(settings.axes).map(([t, v]) => `"${t}" ${v}`).join(", ") || "normal");
  s.setProperty("--features", Object.entries(settings.features).map(([t, on]) => `"${t}" ${on ? 1 : 0}`).join(", ") || "normal");
  $("main").classList.toggle("inverted", $("invert").checked);
  measureRuler();
  for (const id of ["size", "leading", "tracking"]) store.set(id, $(id).value);
}
function renderControls() {
  const inputs = {};
  const nodes = current.axes.map((a) => {
    // 既定値がThinのフォントもあるので、太さはできるだけ400から始める
    const value = a.tag === "wght" ? Math.min(Math.max(400, a.min), a.max) : a.default;
    settings.axes[a.tag] = value;
    const out = el("output", { textContent: value });
    const input = el("input", { type: "range", min: a.min, max: a.max, step: a.max - a.min > 20 ? 1 : 0.01 });
    input.value = value;
    input.oninput = () => { settings.axes[a.tag] = +input.value; out.textContent = input.value; applyStyle(); };
    inputs[a.tag] = input;
    return el("label", {}, a.tag === "wght" ? "太さ" : a.tag === "wdth" ? "幅" : a.name, input, out);
  });
  if (current.instances.length) {
    const pick = el("select", {}, el("option", { value: "", textContent: "選択" }),
      ...current.instances.map((i, n) => el("option", { value: n, textContent: i.name || `#${n + 1}` })));
    pick.onchange = () => {
      const coords = current.instances[pick.value]?.coords || {};
      for (const [tag, v] of Object.entries(coords)) if (inputs[tag]) { inputs[tag].value = v; inputs[tag].oninput(); }
    };
    nodes.push(el("label", {}, "スタイル", pick));
  }
  $("axes").replaceChildren(...nodes);
  $("featureBox").hidden = !current.features.length;
  $("features").replaceChildren(...current.features.map((tag) => {
    const box = el("input", { type: "checkbox", checked: DEFAULT_ON.has(tag) });
    box.onchange = () => { settings.features[tag] = box.checked; applyStyle(); };
    const name = FEATURE_NAMES[tag] || (/^ss\d\d$/.test(tag) ? "デザインセット" + +tag.slice(2) : /^cv\d\d$/.test(tag) ? "字形バリエーション" + +tag.slice(2) : "");
    return el("label", {}, box, ` ${name || tag}${name ? ` (${tag})` : ""}`);
  }));
  applyStyle();
}

/* ---------- 表示内容 ---------- */
function renderPanel() {
  for (const b of document.querySelectorAll("[role=tab]")) {
    b.setAttribute("aria-selected", String(b.dataset.tab === tab));
    b.tabIndex = b.dataset.tab === tab ? 0 : -1;
  }
  $("panel").setAttribute("aria-labelledby", "tab-" + tab);
  $("options").replaceChildren();
  $("panel").replaceChildren();
  ({ text: panelText, lang: panelLang, glyph: panelGlyph, code: panelCode, free: panelFree })[tab]();
  $("options").hidden = !$("options").childNodes.length;
}
function checkbox(label, key, initial, onchange) {
  const box = el("input", { type: "checkbox", checked: store.get(key, initial) === "1" });
  box.onchange = () => { store.set(key, box.checked ? "1" : "0"); onchange(); };
  return [box, el("label", {}, box, " " + label)];
}
function panelText() {
  const japanese = current.kind === "japanese";
  const works = [...samples.japanese.map((w) => ({ ...w, lang: "ja" })), ...samples.latin.map((w) => ({ ...w, lang: "en" }))];
  const wanted = store.get(japanese ? "work.ja" : "work.other");
  const pick = el("select", {}, ...works.map((w) => el("option", { value: w.id, textContent: `${w.title} (${w.author})` })));
  pick.value = works.some((w) => w.id === wanted) ? wanted : japanese ? "wagahai" : "alice";
  const body = el("div");
  const [ruby, rubyLabel] = checkbox("ルビ", "ruby", "0", draw);
  const [vertical, verticalLabel] = checkbox("縦書き", "vertical", "0", draw);
  function draw() {
    const work = works.find((w) => w.id === pick.value);
    const ja = work.lang === "ja";
    rubyLabel.hidden = verticalLabel.hidden = !ja;
    const cov = coverage(work.paragraphs.flat().map((t) => (typeof t === "string" ? t : t[0] + (ruby.checked ? t[1] : ""))).join(""));
    body.replaceChildren();
    if (cov.missing.length) body.append(el("p", { className: "warn", textContent: `この文章の${cov.total}字種のうち${cov.missing.length}字種がありません: ${cov.missing.slice(0, 40).join(" ")}${cov.missing.length > 40 ? " …" : ""}` }));
    const prose = el("div", { className: "f prose" + (ja && vertical.checked ? " vertical" : ""), lang: work.lang });
    for (const para of work.paragraphs) {
      prose.append(el("p", {}, ...para.map((t) => typeof t === "string" ? marked(t)
        : ruby.checked ? el("ruby", {}, marked(t[0]), el("rt", {}, marked(t[1]))) : marked(t[0]))));
    }
    body.append(prose, el("p", { className: "source" }, work.credit + " — ", el("a", { href: work.url, target: "_blank", rel: "noreferrer", textContent: "全文" })));
  }
  pick.onchange = () => { store.set(japanese ? "work.ja" : "work.other", pick.value); draw(); };
  $("options").append(el("label", {}, "作品 ", pick), rubyLabel, verticalLabel);
  $("panel").append(body);
  draw();
}
function panelLang() {
  const rows = samples.languages.map((l) => ({ ...l, cov: coverage(l.text) }));
  const good = rows.filter((l) => l.cov.ok === l.cov.total);
  if (current.kind === "other") good.sort((a, b) => (a.script === "ラテン") - (b.script === "ラテン"));
  // 句読点だけが一致しても「一部対応」とは言えないので、文字(\p{L})で判定する
  const part = rows.filter((l) => l.cov.missing.length && [...l.text].some((c) => /\p{L}/u.test(c) && has(c.codePointAt(0))))
    .sort((a, b) => b.cov.ok / b.cov.total - a.cov.ok / a.cov.total);
  const none = rows.filter((l) => !good.includes(l) && !part.includes(l));
  const row = (l) => el("div", { className: "lang" },
    el("h4", {}, l.name, el("span", { textContent: l.script }), l.cov.missing.length
      ? el("span", { className: "part", textContent: `一部のみ ${l.cov.ok}/${l.cov.total}字種` }) : el("span", { textContent: "表示できます" })),
    el("p", { className: "f", lang: l.lang, dir: ["ar", "fa", "ur", "he"].includes(l.lang) ? "rtl" : "ltr" }, marked(l.text)));
  $("panel").append(el("p", { className: "small", style: "color:inherit;margin-bottom:1rem", textContent: `${rows.length}言語中、サンプル文をすべて表示できるのは${good.length}言語、一部だけは${part.length}言語です。波線はこのフォントに無い文字です。` }));
  $("panel").append(...good.map(row), ...part.map(row));
  if (none.length) $("panel").append(el("details", { className: "unsupported" },
    el("summary", { textContent: `表示できない言語 (${none.length})` }), el("p", { textContent: none.map((l) => l.name).join("、") })));
  $("panel").append(el("p", { className: "source", textContent: "文章: 世界人権宣言 第1条の各国語訳(Unicode UDHRプロジェクト)" }));
}
function panelGlyph() {
  const sets = SYMBOL_SETS.map(([name, chars]) => [name, [...chars]]).map(([name, chars]) => [name, chars, chars.filter(covered)]).filter(([, , ok]) => ok.length);
  for (const [name, chars, ok] of sets) {
    $("panel").append(el("div", { className: "block" }, el("h4", {}, name, el("span", { textContent: `${ok.length}/${chars.length}` })),
      el("p", { className: "f", textContent: ok.join("") })));
  }
  if (current.ligatures.length) {
    const grid = el("div", { className: "words" });
    $("panel").append(el("div", { className: "block" }, el("h4", {}, "名前で呼び出せるアイコン", el("span", { textContent: `${current.ligatures.length}個` })), grid));
    paged(grid, current.ligatures.length, 60, (n) => el("div", {}, el("div", { className: "f", textContent: current.ligatures[n] }), el("small", { textContent: current.ligatures[n] })));
  }
  // 収録文字の一覧。アイコンは私用領域に入るため、記号フォントでは私用領域から並べる
  const ranges = [];
  for (let i = 0; i < current.ranges.length; i += 2) ranges.push([Math.max(current.ranges[i], 0x21), current.ranges[i + 1]]);
  const usable = ranges.filter(([a, b]) => a <= b);
  if (current.kind === "symbol") usable.sort((x, y) => (y[0] >= 0xe000 && y[0] <= 0xf8ff) - (x[0] >= 0xe000 && x[0] <= 0xf8ff) || x[0] - y[0]);
  const total = usable.reduce((n, [a, b]) => n + b - a + 1, 0);
  const at = (n) => { for (const [a, b] of usable) { if (n <= b - a) return a + n; n -= b - a + 1; } };
  const grid = el("div", { className: "grid" });
  const status = el("span", { textContent: `${total.toLocaleString()}字 / 押すとコピー` });
  $("panel").append(el("div", { className: "block" }, el("h4", {}, "収録文字", status), grid));
  paged(grid, total, PAGE, (n) => {
    const code = at(n), ch = String.fromCodePoint(code);
    const button = el("button", { type: "button", title: hex(code) }, el("span", { className: "f", textContent: ch }), el("small", { textContent: hex(code) }));
    button.onclick = async () => {
      try { await navigator.clipboard.writeText(ch); status.textContent = `${hex(code)} をコピーしました`; }
      catch { status.textContent = `${hex(code)} はコピーできませんでした(httpsかlocalhostでのみ使えます)`; }
    };
    return button;
  });
}
function paged(grid, total, size, make) {
  let shown = 0;
  const more = el("button", { type: "button", className: "more" });
  const add = () => {
    const end = Math.min(shown + size, total);
    const part = document.createDocumentFragment();
    for (; shown < end; shown++) part.append(make(shown));
    grid.append(part);
    more.hidden = shown >= total;
    more.textContent = `さらに表示 (残り${(total - shown).toLocaleString()})`;
  };
  more.onclick = add;
  grid.after(more);
  add();
}
function measureRuler() {
  const px = +$("size").value;
  for (const line of document.querySelectorAll(".ruler .f")) {
    const range = document.createRange();
    range.selectNodeContents(line);
    const width = range.getBoundingClientRect().width / [...line.textContent].length;
    line.parentNode.previousSibling.querySelector(".width").textContent = Math.round(width * 1000 / px);
  }
}
function panelCode() {
  const { widths: w, code, kind } = current;
  const japanese = kind === "japanese";
  const block = (title, note, ...children) => $("panel").append(el("div", { className: "block" }, el("h4", {}, title, note ? el("span", { textContent: note }) : ""), ...children));

  const verdicts = [];
  const add = (name, text, caution = false) => verdicts.push(el("dt", { textContent: name }), el("dd", { className: caution ? "caution" : "", textContent: text }));
  if (w) {
    add("英数字の幅", { mono: "等幅(英数字・記号がすべて同じ幅)", alnum: "英数字は等幅、一部の半角記号だけ幅が違う", proportional: "プロポーショナル" + (w.digitsEqual ? "(数字どうしは同じ幅)" : "") }[w.kind], w.kind !== "mono");
    if (w.kana) add("かな・漢字の幅", [`かなは${WIDTH_NAMES[w.kana]}`, w.kanji && `漢字は${WIDTH_NAMES[w.kanji]}`].filter(Boolean).join("、"), w.kana !== "mono");
    if (w.ratio) add("半角と全角の比", Math.abs(w.ratio - 2) < 0.005 ? "1 : 2(桁が揃う)" : `1 : ${w.ratio}(全角1文字と半角2文字は揃わない)`, Math.abs(w.ratio - 2) >= 0.005);
  } else add("英数字の幅", kind === "symbol" ? "記号フォントのため判定しません" : "英数字が揃っていないため判定できません");
  if (covered("\\")) {
    const other = japanese ? "円記号とみられる形" : "バックスラッシュではない形";
    const text = { backslash: "バックスラッシュ", yen: "円記号(¥と同じ字形)", won: "ウォン記号(₩と同じ字形)", other }[code.backslash];
    add("\\ (U+005C)", text || "判定できません", code.backslash !== "backslash");
  } else add("\\ (U+005C)", "収録されていません", true);
  if (code.zeroMarked !== null) {
    const zero = current.features.includes("zero");
    add("0 と O", code.zeroMarked ? "0に斜線や点がある" : "0に斜線や点は無い" + (zero ? "(OpenType機能の「スラッシュゼロ」で切り替え可)" : ""), !code.zeroMarked);
  }
  if (code.same.length) add("まったく同じ字形", code.same.map((s) => [...s].map((c) => `${c} (${hex(c.codePointAt(0))})`).join(" と ")).join("\n"), true);
  block("判定", "フォントのデータから自動判定。最終確認は下の表示で", el("dl", { className: "verdict" }, ...verdicts));

  const rows = ["i", "W", "0", "|", ".", ...(japanese ? ["ｱ", "あ", "漢"] : [])].filter(covered);
  block("文字幅", "同じ文字を10個(全角は5個)並べています。右端の線が揃えば等幅", el("div", { className: "ruler" }, ...rows.flatMap((c) => [
    el("small", {}, `${c}  `, el("span", { className: "width" })),
    el("div", {}, el("span", { className: "f", textContent: c.repeat("あ漢".includes(c) ? 5 : 10) })),
  ])), el("p", { className: "source", textContent: "数字は表示中の太さでの1文字の幅(文字サイズ=1000)" }));
  measureRuler();

  for (const [title, chars, jaOnly] of CONFUSABLE_SETS) {
    if (jaOnly && !japanese) continue;
    const list = [...chars].filter((c) => c !== " ");
    block(title, "", el("div", { className: "compare" }, ...list.map((c) => el("div", { title: hex(c.codePointAt(0)) },
      el("div", { className: "f" }, marked(c)), el("small", { textContent: hex(c.codePointAt(0)) })))),
    el("p", { className: "f inline" }, marked(list.join(""))));
  }
  block("記号の並び・合字", "合字はOpenType機能の「標準合字」「文脈依存の字形」で切り替え", el("p", { className: "f code" }, marked(CODE_LIGATURES)));
  block("コード例", "16px", el("pre", { className: "f code sample", lang: japanese ? "ja" : "en" }, marked(CODE_SAMPLE + (japanese ? CODE_SAMPLE_JA : ""))));
}
function panelFree() {
  const fallback = current.kind === "japanese" ? "あのイーハトーヴォのすきとおった風 Aa 0123" : "The quick brown fox jumps over the lazy dog. 0123456789";
  const input = el("input", { type: "text", value: store.get("free", "") || fallback });
  input.setAttribute("aria-label", "表示する文字");
  const body = el("div");
  const draw = () => {
    const text = input.value || fallback;
    body.replaceChildren(...[12, 14, 16, 20, 24, 32, 48, 72, 96].map((px) => {
      const line = el("p", { className: "f" }, marked(text));
      line.style.fontSize = px + "px"; line.style.lineHeight = "1.35";
      return el("div", { className: "step" }, el("small", { textContent: px + "px" }), line);
    }));
  };
  const reset = el("button", { type: "button", textContent: "デフォルトに戻す" });
  const update = () => {
    // デフォルトと同じなら保存しない。フォントの種類に合ったデフォルト文が出るようにするため
    store.set("free", input.value === fallback ? "" : input.value);
    reset.disabled = input.value === fallback;
    draw();
  };
  input.oninput = update;
  reset.onclick = () => { input.value = fallback; update(); input.focus(); };
  reset.disabled = input.value === fallback;
  $("options").append(input, reset);
  $("panel").append(body);
  draw();
}

/* ---------- 情報とコメント ---------- */
function renderMeta() {
  const f = current;
  const link = (u) => /^https?:\/\//i.test(u) ? el("a", { href: u, target: "_blank", rel: "noreferrer", textContent: u }) : u;
  const size = f.size >= 1048576 ? (f.size / 1048576).toFixed(1) + " MB" : Math.ceil(f.size / 1024) + " KB";
  const rows = [
    ["フォント名", [...new Set([f.family, f.familyEn])].filter(Boolean).join("\n")], ["スタイル", f.axes.length ? `可変 (初期値: ${f.style})` : f.style], ["バージョン", f.version],
    ["PostScript名", f.psName], ["太さ", f.axes.some((a) => a.tag === "wght") ? "" : f.weight && `${f.weight} ${f.weightName}`],
    ["可変軸", f.axes.map((a) => `${a.name} (${a.tag}) ${a.min}–${a.max}`).join("\n")],
    ["収録数", `${f.charCount.toLocaleString()}字${f.kanjiCount ? `(うち漢字 ${f.kanjiCount.toLocaleString()}字)` : ""} / ${(f.glyphCount ?? 0).toLocaleString()}グリフ`],
    ["特徴", [f.widths && WIDTH_NAMES[f.widths.kind], f.italic && "イタリック", f.vertical && "縦書き情報あり", f.color.length && `カラー (${f.color.join(", ")})`].filter(Boolean).join("、")],
    ["ファイル", `${f.file}\n${f.format} (${f.outline}) / ${size}\n${new Date(f.mtime * 1000).toLocaleString("ja-JP")}`],
    ["デザイナー", f.designer], ["メーカー", f.manufacturer], ["説明", f.description], ["著作権", f.copyright], ["ライセンス", f.license],
    ["ライセンスURL", f.licenseUrl], ["URL", f.vendorUrl || f.designerUrl],
  ];
  $("meta").replaceChildren(...rows.filter(([, v]) => v).flatMap(([k, v]) => [el("dt", { textContent: k }), el("dd", { className: "long" }, link(String(v)))]));
}
function setState(text, bad = false) { $("saveState").textContent = text; $("saveState").className = bad ? "bad" : ""; }
function renderComment() {
  const draft = drafts.get(current.id);
  $("comment").value = draft ?? current.comment;
  setState(draft === undefined ? "" : "未保存の変更があります");
  renderCommentMeta();
}
function renderCommentMeta() {
  const c = current;
  $("commentMeta").textContent = c.comment && c.updatedAt
    ? `${new Date(c.updatedAt).toLocaleString("ja-JP")} に保存` + (c.commentVersion && c.commentVersion !== c.version ? `(当時のバージョン: ${versionText(c.commentVersion)})` : "") : "";
}
async function save() {
  if (!current || $("save").disabled) return;
  const font = current, text = $("comment").value;
  $("save").disabled = true; setState("保存中…");
  try {
    const saved = await api(`api/fonts/${font.id}/comment`, { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ comment: text }) });
    Object.assign(font, saved);
    const listed = fonts.find((f) => f.id === font.id);
    if (listed) listed.hasComment = Boolean(saved.comment);
    // 保存中に書き足された分は未保存のまま残す
    if ((drafts.get(font.id) ?? text) === text) drafts.delete(font.id);
    renderList();
    if (current.id === font.id) {
      Object.assign(current, saved);
      renderCommentMeta();
      setState(drafts.has(font.id) ? "未保存の変更があります" : "保存しました");
    }
  } catch (e) {
    drafts.set(font.id, drafts.get(font.id) ?? text);
    if (current.id === font.id) setState(e.message, true);
  } finally { $("save").disabled = false; }
}

/* ---------- 起動 ---------- */
for (const id of ["size", "leading", "tracking"]) { $(id).value = store.get(id, $(id).value); $(id).oninput = applyStyle; }
$("invert").onchange = applyStyle;
$("search").oninput = renderList;
$("reload").onclick = refresh;
$("save").onclick = save;
$("comment").oninput = () => {
  if ($("comment").value === current.comment) { drafts.delete(current.id); setState(""); }
  else { drafts.set(current.id, $("comment").value); setState("未保存の変更があります"); }
};
$("comment").onkeydown = (e) => { if ((e.ctrlKey || e.metaKey) && (e.key === "s" || e.key === "Enter")) { e.preventDefault(); save(); } };
const tabs = [...document.querySelectorAll("[role=tab]")];
for (const b of tabs) {
  b.onclick = () => { tab = b.dataset.tab; renderPanel(); };
  b.onkeydown = (e) => {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[e.key];
    if (step) { const next = tabs[(tabs.indexOf(b) + step + tabs.length) % tabs.length]; next.click(); next.focus(); }
  };
}
addEventListener("beforeunload", (e) => { if (drafts.size) e.preventDefault(); });
try {
  samples = await api("static/samples.json");
  await refresh();
} catch (e) { fatal(e); }
