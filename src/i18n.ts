import translations from './en-translations.json';

export type Language = 'vi' | 'en';

const dictionary = translations as Record<string, string>;
const textSources = new WeakMap<Text, { original: string; translated: string }>();
const attributeSources = new WeakMap<Element, Map<string, { original: string; translated: string }>>();
const skippedElements = 'SCRIPT,STYLE,TEXTAREA,CODE,PRE,[contenteditable="true"]';

function normalize(value: string) {
  return value.replace(/\s+/g, ' ').trim();
}

export function translateString(value: string, language: Language) {
  if (language === 'vi') return value;
  const text = normalize(value);
  const direct = dictionary[text];
  if (direct) return direct;
  const dynamic: [RegExp, (match: RegExpMatchArray) => string][] = [
    [/^(\d+) cảnh báo$/u, match => `${match[1]} alerts`],
    [/^· Đồng bộ cuối: (.+)$/u, match => `· Last sync: ${match[1]}`],
    [/^Trang (\d+)\/(\d+)$/u, match => `Page ${match[1]}/${match[2]}`],
    [/^(\d[\d,.]*) đang hoạt động$/u, match => `${match[1]} active`],
    [/^(\d+(?:\.\d+)?)% tổng số workflow$/u, match => `${match[1]}% of all workflows`],
    [/^Chào (.+), một ngày hiệu quả!$/u, match => `Hello ${match[1]}, have a productive day!`],
    [/^Tháng (.+) chưa kết thúc$/u, match => `Month ${match[1]} is still in progress`],
    [/^(.+) so với (.+)$/u, match => `${match[1]} vs. ${match[2]}`],
    [/^Kiểm tra tồn kho (.+)$/u, match => `Check inventory for ${match[1]}`],
    [/^Người tải: (.+)$/u, match => `Uploaded by: ${match[1]}`],
    [/^(\d[\d,]*) đơn chờ xác nhận quá 24 giờ$/u, match => `${match[1]} orders awaiting confirmation for over 24 hours`],
    [/^Tồn kho chạm ngưỡng: (.+)$/u, match => `Low-stock threshold reached: ${match[1]}`],
    [/^Hết hàng: (.+)$/u, match => `Out of stock: ${match[1]}`],
    [/^Doanh thu ngày (\d{2}\/\d{2}) giảm ([\d,.]+)%$/u, match => `Revenue on ${match[1]} down ${match[2]}%`],
    [/^Kiểm tra: (.+?)(?: · Đồng bộ cuối: (.+))?$/u, match => `Checked: ${match[1]}${match[2] ? ` · Last sync: ${match[2]}` : ''}`],
    [/^Đồng bộ: (.+)$/u, match => `Synced: ${match[1]}`],
  ];
  for (const [pattern, translate] of dynamic) {
    const match = text.match(pattern);
    if (match) return translate(match);
  }
  return value;
}

function translateTextNode(node: Text, language: Language) {
  const current = node.data;
  const record = textSources.get(node);
  const original = record && current === record.translated ? record.original : current;
  if (!normalize(original)) {
    textSources.set(node, { original, translated: original });
    return;
  }
  const leading = original.match(/^\s*/)?.[0] || '';
  const trailing = original.match(/\s*$/)?.[0] || '';
  const content = original.slice(leading.length, trailing.length ? original.length - trailing.length : original.length);
  const translated = `${leading}${translateString(content, language)}${trailing}`;
  textSources.set(node, { original, translated });
  if (current !== translated) node.data = translated;
}

function translateAttributes(element: Element, language: Language) {
  if (element.matches(skippedElements)) return;
  let records = attributeSources.get(element);
  if (!records) {
    records = new Map();
    attributeSources.set(element, records);
  }
  for (const name of ['placeholder', 'title', 'aria-label']) {
    if (!element.hasAttribute(name)) continue;
    const current = element.getAttribute(name) || '';
    const previous = records.get(name);
    const original = previous && current === previous.translated ? previous.original : current;
    const translated = translateString(original, language);
    records.set(name, { original, translated });
    if (current !== translated) element.setAttribute(name, translated);
  }
}

function translateSubtree(root: Node, language: Language) {
  if (root.nodeType === Node.TEXT_NODE) {
    const parent = root.parentElement;
    if (parent && !parent.closest(skippedElements)) translateTextNode(root as Text, language);
    return;
  }
  if (!(root instanceof Element || root instanceof Document || root instanceof DocumentFragment)) return;
  if (root instanceof Element) translateAttributes(root, language);
  const walker = document.createTreeWalker(root, NodeFilter.SHOW_TEXT);
  let node: Node | null;
  while ((node = walker.nextNode())) {
    const parent = node.parentElement;
    if (parent && !parent.closest(skippedElements)) translateTextNode(node as Text, language);
  }
  if (root instanceof Element) {
    root.querySelectorAll('*').forEach(element => translateAttributes(element, language));
  }
}

export function applyLocale(language: Language) {
  document.documentElement.lang = language;
  translateSubtree(document.body, language);
  const observer = new MutationObserver(records => {
    for (const record of records) {
      if (record.type === 'characterData') translateTextNode(record.target as Text, language);
      if (record.type === 'attributes' && record.target instanceof Element) translateAttributes(record.target, language);
      record.addedNodes.forEach(node => translateSubtree(node, language));
    }
  });
  observer.observe(document.body, { subtree: true, childList: true, characterData: true, attributes: true, attributeFilter: ['placeholder', 'title', 'aria-label'] });
  return () => observer.disconnect();
}
