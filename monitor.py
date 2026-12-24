import json, os, re, urllib.parse, urllib.request
from datetime import datetime
from zoneinfo import ZoneInfo
from playwright.sync_api import sync_playwright

URL = "https://portal.zuj.edu.jo/faces/ui/pages/guest/scheduleCourses/index.xhtml"
CHOICES = ["البكالوريوس", "صباحي", "جامعة الزيتونة",
           "العلوم الطبية التطبيقية", "العلاج الطبيعي"]
# رقم المادة: رقم الشعبة
TARGETS = {"1101224": "2", "1101222": "4", "0201192": "2", "1101266": "4",
           "1101227": "2", "1101264": "8", "1101360": "5"}
TOKEN = os.environ["TG_TOKEN"]
CHAT = os.environ["TG_CHAT"]

def clean(s):
    return " ".join(s.replace("ـ", "").split())

def notify(msg):
    data = urllib.parse.urlencode({"chat_id": CHAT, "text": msg}).encode()
    try:
        urllib.request.urlopen(f"https://api.telegram.org/bot{TOKEN}/sendMessage", data, timeout=20)
        return True
    except Exception as e:
        print("ما انبعت تنبيه تيليجرام:", type(e).__name__)
        return False

def choose(page, index, wanted):
    page.locator(".ui-selectonemenu").nth(index).click()
    items = page.locator(".ui-selectonemenu-panel:visible li")
    items.first.wait_for()
    for i in range(items.count()):
        if clean(items.nth(i).inner_text()) == clean(wanted):
            items.nth(i).click()
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1000)
            return
    raise RuntimeError("الخيار مش موجود: " + wanted)

READ = """() => {
  const t = [...document.querySelectorAll('table')].find(t => t.tHead && t.tHead.innerText.includes('رمز المقرر'));
  if (!t) return null;
  const text = c => { const x = c.cloneNode(true);
    x.querySelectorAll('.ui-column-title').forEach(e => e.remove()); return x.textContent.trim(); };
  const head = [...t.tHead.querySelectorAll('th')].map(h => h.innerText.trim());
  return [...t.tBodies[0].rows].map(r => Object.fromEntries([...r.cells].map((c, i) => [head[i], text(c)])));
}"""

def fetch(browser):
    page = browser.new_page(viewport={"width": 1400, "height": 900})
    try:
        page.goto(URL, wait_until="networkidle", timeout=60000)
        for i, wanted in enumerate(CHOICES):
            choose(page, i, wanted)
        page.get_by_text("بحث", exact=True).first.click()
        page.wait_for_load_state("networkidle")
        page.wait_for_timeout(2000)
        rows = []
        while True:
            rows += page.evaluate(READ) or []
            nxt = page.locator(".ui-paginator-next:not(.ui-state-disabled)")
            if not nxt.count():
                return rows
            nxt.first.click()
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1000)
    finally:
        page.close()

def main():
    try:
        with open("state.json", encoding="utf-8") as f:
            last = json.load(f)
    except FileNotFoundError:
        last = {}
    with sync_playwright() as p:
        browser = p.chromium.launch()
        rows = fetch(browser)
        browser.close()
    lines, found = [], set()
    for r in rows:
        code = re.sub(r"\D", "", r.get("رمز المقرر", "")).zfill(7)
        sec = r.get("الشعبة", "").strip()
        if TARGETS.get(code) != sec:
            continue
        found.add(code)
        name, kind, status = r.get("اسم المقرر", code), r.get("النشاط", ""), r.get("الحالة", "")
        key = "|".join([code, sec, kind, r.get("الوقت", "")])
        is_open = "مفتوح" in clean(status)
        if is_open and not last.get(key):
            is_open = notify(f"فتحت: {name} شعبة {sec} ({kind})")
        last[key] = is_open
        lines.append(f"- **{name}** شعبة {sec} ({kind}): {status}")
    if not found:
        raise SystemExit(f"ما لقيت ولا شعبة، عدد الأسطر المقروءة: {len(rows)}")
    lines += [f"- ما لقيت {c} شعبة {TARGETS[c]}" for c in set(TARGETS) - found]
    now = datetime.now(ZoneInfo("Asia/Amman")).strftime("%d/%m %H:%M")
    report = f"آخر فحص: {now}\n\n" + "\n".join(lines) + "\n"
    with open("status.md", "w", encoding="utf-8") as f:
        f.write("# حالة شعبي\n\n" + report)
    with open("state.json", "w", encoding="utf-8") as f:
        json.dump(last, f, ensure_ascii=False)
    if os.getenv("GITHUB_EVENT_NAME") == "workflow_dispatch":
        notify(report.replace("**", ""))

if __name__ == "__main__":
    main()
