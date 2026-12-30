"""Optional UI smoke test: requires Python playwright and chromium on PATH, no network or user data."""
from pathlib import Path
from shutil import which
from playwright.sync_api import sync_playwright
import json,tempfile,os
base=Path(__file__).resolve().parents[1]
with sync_playwright() as p:
 b=p.chromium.launch(executable_path=os.environ.get("CHROMIUM_EXECUTABLE") or which("chromium"),args=["--no-sandbox","--disable-gpu","--disable-dev-shm-usage"])
 for w in [320,390,1100]:
  c=b.new_context(viewport={"width":w,"height":820},accept_downloads=True,offline=True)
  pg=c.new_page()
  net=[]; errors=[]
  pg.on("pageerror",lambda e: errors.append(str(e)))
  pg.on("request",lambda req: net.append(req.url) if req.url.startswith(("http:","https:")) else None)
  pg.goto((base/"通知对照台.html").as_uri())
  pg.locator("#load").click()
  pg.locator("#run").click()
  assert pg.locator("#status").inner_text()=="改期"
  assert pg.locator("#diff .row").count()==2
  assert pg.locator("#evnext mark").count()>=4
  pg.locator("#sim").click()
  assert "模拟结果" in pg.locator("#mock").inner_text()
  pg.locator("#undo").click()
  assert "已撤销" in pg.locator("#mock").inner_text()
  with pg.expect_download() as d: pg.locator("#export").click()
  assert json.loads(Path(d.value.path()).read_text())["previewOnly"] is True
  for ix,expected in [(1,"不同事项"),(3,"待确认")]:
   pg.select_option("#sample",str(ix));pg.locator("#load").click();pg.locator("#run").click()
   assert pg.locator("#status").inner_text()==expected and pg.locator("#sim").is_disabled() and pg.locator("#export").is_disabled()
  pg.locator("#same").check();pg.locator("#run").click()
  assert pg.locator("#status").inner_text()=="变更"
  pg.fill("#next","【器材借还】地点：<em>展厅</em>")
  assert not pg.locator("#same").is_checked() and pg.locator("#out").is_hidden()
  pg.locator("#same").check();pg.locator("#run").click()
  assert pg.locator("#evnext em").count()==0 and "<em>" in pg.locator("#evnext").inner_text()
  assert not pg.evaluate("document.documentElement.scrollWidth > innerWidth")
  pg.locator("#clear").click()
  assert pg.locator("#out").is_hidden() and pg.locator("#old").input_value()==""
  assert not net and not errors,(net,errors)
  c.close()
  print(f"{w}px: file:// offline; compare/evidence/simulate/undo/export/guard/no markup/no overflow/clear PASS")
 b.close()