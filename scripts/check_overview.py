#!/usr/bin/env python3
"""현황 화면 확인 표: 화면 폭 × 데이터·실패 상황 조합으로 현황을 열어 보고, 문제가 있는 줄만 FAIL 로 찍는다.

실패 상황은 브라우저 안에서 해당 API 응답만 바꿔 만든다. 서버에는 요청 말고 아무것도 하지 않는다.
보는 것은 깨짐(페이지 가로 스크롤, 폭 0 열, 넘친 칸, 화면 밖 패널, 눈금 중복·없음, 콘솔 오류)이며 숫자가 맞는지는 보지 않는다.
selenium 과 chromium·chromedriver(/usr/bin) 가 필요하다.

    python scripts/check_overview.py [Tracer 주소, 기본 http://127.0.0.1:8135/] [스크린샷 폴더, 기본 임시 폴더]

FAIL 이 하나라도 있으면 종료 코드 1.
"""
import os, sys, tempfile, time
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
BASE = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8135/"
SHOTS = sys.argv[2] if len(sys.argv) > 2 else tempfile.mkdtemp(prefix="check_overview-")
os.makedirs(SHOTS, exist_ok=True)
J = "{headers:{'Content-Type':'application/json'}}"
def through(fn): return f"return __f(i,o).then(r=>r.json()).then(a=>new Response(JSON.stringify(({fn})(a)),{J}));"
CASES = {
  "정상": "",
  "요약 실패": "if(u.startsWith('/api/overview'))return Promise.resolve(new Response('x',{status:500}));",
  "목록 실패": "if(u.startsWith('/api/traces'))return Promise.resolve(new Response('x',{status:500}));",
  "요약·목록 실패": "if(u.startsWith('/api/overview')||u.startsWith('/api/traces'))return Promise.resolve(new Response('x',{status:500}));",
  "전부 실패": "if(u.startsWith('/api/'))return Promise.resolve(new Response('x',{status:500}));",
  "지표 없음": f"if(u.startsWith('/api/metrics/llm'))return Promise.resolve(new Response('[]',{J}));",
  "0건": f"if(u.startsWith('/api/traces'))return Promise.resolve(new Response('[]',{J}));if(u.startsWith('/api/overview'))" + through("a=>({...a,requests:0,p50_ms:null,p90_ms:null,error_requests:0,error_ratio:0,rule_counts:{},services:[]})"),
  "1건": "if(u.startsWith('/api/traces'))" + through("a=>a.slice(0,1)"),
  "같은 300ms": "if(u.startsWith('/api/traces'))" + through("a=>a.map(t=>({...t,total_ms:300}))"),
  "요약 실패·취소만 오류": "if(u.startsWith('/api/overview'))return Promise.resolve(new Response('x',{status:500}));if(u.startsWith('/api/traces'))" + through("a=>a.map(t=>t.error?{...t,cancelled:true}:t)"),
}
WIDTHS = [1440, 1280, 1200, 1150, 1101, 1100, 960, 900, 640, 390]
PROBE = """
const de=document.documentElement, out={};
out.pageX = de.scrollWidth > de.clientWidth + 1;
out.lamp = document.querySelector('.ov-lamp b')?.textContent || null;
out.items = [...document.querySelectorAll('.ov-items li b')].map(x=>x.textContent);
out.kpi = [...document.querySelectorAll('.ov-kpi')].map(x=>x.querySelector('b').textContent+' | '+x.querySelector('small').textContent);
out.empty = !!document.querySelector('.state, .empty') && !document.querySelector('.ov-state') ? document.getElementById('view').innerText.split('\\n').slice(3,5).join(' / ') : null;
// 표: 폭 0 열, 내용이 칸을 넘는 칸(줄임표로 자르는 구간 이름 칸은 뺀다), 표가 스크롤 상자 밖으로 나감
out.zeroCols = [...document.querySelectorAll('.ov-t thead th')].filter(t=>t.getBoundingClientRect().width < 8).map(t=>t.textContent);
out.overflowCells = [...document.querySelectorAll('.ov-t td:not(.ov-name)')].filter(t=>t.scrollWidth > t.clientWidth + 1).map(t=>t.textContent.trim()).slice(0,4);
out.outside = [...document.querySelectorAll('.ov-panel')].filter(p=>p.getBoundingClientRect().right > de.clientWidth + 1).length;
out.xt = [...document.querySelectorAll('#ovTime text.xl')].map(x=>x.textContent);
out.yt = [...document.querySelectorAll('#ovTime text.yl')].map(x=>x.textContent);
out.svcScroll = (()=>{const x=document.querySelector('.ov-x');return x? x.scrollWidth > x.clientWidth + 1 : false})();
out.note = document.querySelector('.ov .note')?.textContent || null;
return out;"""
def drv(w, inj, dark=False):
    o = webdriver.ChromeOptions(); o.binary_location = "/usr/bin/chromium"
    for a in ["--headless=new", "--no-sandbox", "--disable-gpu"]: o.add_argument(a)
    o.set_capability("goog:loggingPrefs", {"browser": "ALL"})
    d = webdriver.Chrome(service=Service("/usr/bin/chromedriver"), options=o)
    d.execute_cdp_cmd("Emulation.setDeviceMetricsOverride", {"width": w, "height": 2400, "deviceScaleFactor": 1, "mobile": w < 500})
    if dark: d.execute_cdp_cmd("Emulation.setEmulatedMedia", {"features": [{"name": "prefers-color-scheme", "value": "dark"}]})
    d.execute_cdp_cmd("Page.addScriptToEvaluateOnNewDocument", {"source": "const __f=window.fetch.bind(window);window.fetch=(i,o)=>{const u=typeof i==='string'?i:i.url;" + inj + "return __f(i,o);};"})
    return d
fails = 0
def check(tag, r, logs, d, W=1280):
    global fails
    bad = []
    if r["lamp"] is None and r["empty"] is None: bad.append("현황이 그려지지 않음")
    if r["pageX"]: bad.append("페이지가 옆으로 스크롤됨")
    if r["zeroCols"]: bad.append(f"폭 0 열 {r['zeroCols']}")
    if r["overflowCells"]: bad.append(f"칸 넘침 {r['overflowCells']}")
    if r["svcScroll"] and W > 640: bad.append("서비스 표가 옆으로 스크롤됨(오류율이 가려짐)")
    if r["outside"]: bad.append(f"패널이 화면 밖 {r['outside']}개")
    if len(r["xt"]) != len(set(r["xt"])): bad.append(f"x눈금 중복 {r['xt']}")
    if r["xt"] and len([y for y in r["yt"] if not y.isdigit()]) == 0: bad.append("요청 영역 y눈금 없음")
    if logs: bad.append(f"콘솔 오류 {logs[:2]}")
    fails += bool(bad)
    print(("FAIL " if bad else "ok   ") + tag, "|", "; ".join(bad) if bad else "")
for w in WIDTHS:
    for dark in ((False, True) if w in (1440, 390) else (False,)):
        d = drv(w, "", dark); d.get(BASE + "#/overview"); time.sleep(2.5)
        check(f"{w}{' 어두움' if dark else ''} 정상", d.execute_script(PROBE), [l["message"][:120] for l in d.get_log("browser") if l["level"] == "SEVERE"], d, w)
        d.save_screenshot(f"{SHOTS}/w{w}{'d' if dark else ''}.png"); d.quit()
for name, inj in CASES.items():
    d = drv(1280, inj); d.get(BASE + "#/overview"); time.sleep(3)
    r = d.execute_script(PROBE)
    print(f"--- {name}: 상태={r['lamp']} 항목={r['items']} 빈화면={r['empty']} 알림={r['note']}")
    print("    숫자칸:", r["kpi"])
    logs = [l["message"][:120] for l in d.get_log("browser") if l["level"] == "SEVERE" and "status of 500" not in l["message"]]
    check(f"1280 {name}", r, logs, d)
    if name in ("0건", "요약·목록 실패"):
        b = d.find_elements("css selector", ".ov-range button[data-r='7d']")
        if b: b[0].click(); time.sleep(0.5)
        print("    7일 누른 뒤 주소:", d.execute_script("return location.hash"))
    d.save_screenshot(f"{SHOTS}/case-" + name.replace(" ", "_").replace("·", "-") + ".png"); d.quit()
d = drv(1280, ""); d.get(BASE + "index.html?fixtures=1#/overview"); time.sleep(3)
r = d.execute_script(PROBE); print("--- 고정 자료: 상태", r["lamp"], r["items"]); check("1280 고정 자료", r, [l["message"][:120] for l in d.get_log("browser") if l["level"] == "SEVERE"], d); d.quit()
print("FAIL 수:", fails, "| 스크린샷:", SHOTS)
sys.exit(1 if fails else 0)
