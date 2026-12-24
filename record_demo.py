import glob
import json
import os
import shutil
import subprocess
import time
import urllib.request
import zipfile
from playwright.sync_api import sync_playwright

WORK_DIR = "/kaggle/working/tallyman_demo"
REC_DIR = os.path.join(WORK_DIR, "raw_recording_v2")
AUDIO_DIR = os.path.join(WORK_DIR, "audio")
WP_DIR = "/kaggle/working/wp_site"
WP_PORT = 18888
WP_URL = f"http://127.0.0.1:{WP_PORT}"

VIEW_W = 1920
VIEW_H = 1080

CURSOR_JS = """
(() => {
  if (document.getElementById('tm-demo-cursor')) return;
  const cur = document.createElement('div');
  cur.id = 'tm-demo-cursor';
  cur.style.cssText = `
    position: fixed; left: 960px; top: 540px; width: 26px; height: 26px;
    pointer-events: none; z-index: 2147483647; transform: translate(-3px, -2px);
    transition: left 0.42s cubic-bezier(0.22, 1, 0.36, 1), top 0.42s cubic-bezier(0.22, 1, 0.36, 1);
  `;
  cur.innerHTML = `<svg width="26" height="26" viewBox="0 0 24 24" fill="none">
    <path d="M4 3L19 12L12.2 13.6L9.4 20.5L4 3Z" fill="#0f172a" stroke="#ffffff" stroke-width="2" stroke-linejoin="round"/>
  </svg>`;
  document.body.appendChild(cur);

  window.__tmMove = (x, y) => {
    cur.style.left = x + 'px';
    cur.style.top = y + 'px';
  };
  window.__tmClick = (x, y) => {
    cur.style.left = x + 'px';
    cur.style.top = y + 'px';
    const r = document.createElement('div');
    r.style.cssText = `
      position: fixed; left: ${x}px; top: ${y}px; width: 18px; height: 18px;
      border-radius: 999px; border: 2px solid #2563eb; background: rgba(37,99,235,0.22);
      pointer-events: none; z-index: 2147483646; transform: translate(-50%,-50%) scale(0.4);
      opacity: 1; transition: transform 0.38s ease-out, opacity 0.38s ease-out;
    `;
    document.body.appendChild(r);
    requestAnimationFrame(() => {
      r.style.transform = 'translate(-50%,-50%) scale(2.6)';
      r.style.opacity = '0';
    });
    setTimeout(() => r.remove(), 420);
  };
})();
"""


def download_and_extract(url, dest_dir, label):
    zip_path = os.path.join("/tmp", f"{label}.zip")
    print(f"Downloading {label}...", flush=True)
    req = urllib.request.Request(url, headers={"User-Agent": "TallymanDemoBuilder/1.0"})
    with urllib.request.urlopen(req, timeout=120) as resp, open(zip_path, "wb") as out:
        shutil.copyfileobj(resp, out)
    with zipfile.ZipFile(zip_path, "r") as zf:
        zf.extractall(dest_dir)
    os.remove(zip_path)


def setup_local_wordpress():
    marker = os.path.join(WP_DIR, ".tallyman_ready")
    if os.path.isfile(marker):
        cfg_path = os.path.join(WP_DIR, "wp-config.php")
        if os.path.isfile(cfg_path):
            with open(cfg_path, "r", encoding="utf-8") as f:
                cfg = f.read()
            if "127.0.0.1:8888" in cfg:
                with open(cfg_path, "w", encoding="utf-8") as f:
                    f.write(cfg.replace("127.0.0.1:8888", f"127.0.0.1:{WP_PORT}"))
        print("Local WordPress + WooCommerce + Tallyman already installed.", flush=True)
        return

    if os.path.isdir(WP_DIR):
        shutil.rmtree(WP_DIR)
    os.makedirs("/tmp/wp_extract", exist_ok=True)

    download_and_extract("https://wordpress.org/latest.zip", "/tmp/wp_extract", "wordpress")
    shutil.move("/tmp/wp_extract/wordpress", WP_DIR)
    shutil.rmtree("/tmp/wp_extract", ignore_errors=True)

    plugins_dir = os.path.join(WP_DIR, "wp-content", "plugins")
    download_and_extract(
        "https://downloads.wordpress.org/plugin/sqlite-database-integration.latest-stable.zip",
        plugins_dir,
        "sqlite-database-integration",
    )
    download_and_extract(
        "https://downloads.wordpress.org/plugin/woocommerce.latest-stable.zip",
        plugins_dir,
        "woocommerce",
    )
    download_and_extract(
        "https://downloads.wordpress.org/plugin/tallyman.latest-stable.zip",
        plugins_dir,
        "tallyman",
    )

    db_copy = os.path.join(plugins_dir, "sqlite-database-integration", "db.copy")
    db_php = os.path.join(WP_DIR, "wp-content", "db.php")
    with open(db_copy, "r", encoding="utf-8") as f:
        db_code = f.read()
    db_code = db_code.replace(
        "{SQLITE_IMPLEMENTATION_FOLDER_PATH}",
        os.path.join(WP_DIR, "wp-content", "plugins", "sqlite-database-integration"),
    ).replace("{SQLITE_PLUGIN}", "sqlite-database-integration/load.php")
    with open(db_php, "w", encoding="utf-8") as f:
        f.write(db_code)

    wp_config = f"""<?php
define('DB_NAME', 'wordpress');
define('DB_USER', 'root');
define('DB_PASSWORD', '');
define('DB_HOST', 'localhost');
define('DB_CHARSET', 'utf8mb4');
define('DB_COLLATE', '');
define('WP_HOME', '{WP_URL}');
define('WP_SITEURL', '{WP_URL}');
define('WP_DEBUG', false);
$table_prefix = 'wp_';
if ( ! defined('ABSPATH') ) {{
    define('ABSPATH', __DIR__ . '/');
}}
require_once ABSPATH . 'wp-settings.php';
"""
    with open(os.path.join(WP_DIR, "wp-config.php"), "w", encoding="utf-8") as f:
        f.write(wp_config)

    tallyman_main = "tallyman/tallyman.php"
    for cand in glob.glob(os.path.join(plugins_dir, "tallyman", "*.php")):
        with open(cand, "r", encoding="utf-8", errors="ignore") as f:
            if "Plugin Name:" in f.read(4096):
                tallyman_main = "tallyman/" + os.path.basename(cand)
                break

    bootstrap_php = os.path.join(WP_DIR, "_bootstrap.php")
    with open(bootstrap_php, "w", encoding="utf-8") as f:
        f.write(f"""<?php
$_SERVER['HTTP_HOST'] = '127.0.0.1:{WP_PORT}';
$_SERVER['SERVER_NAME'] = '127.0.0.1';
$_SERVER['REQUEST_URI'] = '/';
$_SERVER['REQUEST_METHOD'] = 'GET';
define('WP_INSTALLING', true);
require_once __DIR__ . '/wp-load.php';
require_once ABSPATH . 'wp-admin/includes/upgrade.php';
require_once ABSPATH . 'wp-admin/includes/plugin.php';

if (!is_blog_installed()) {{
    wp_install('Tallyman Demo', 'admin', 'admin@example.com', true, '', 'password');
}}

update_option('siteurl', '{WP_URL}');
update_option('home', '{WP_URL}');

activate_plugin('woocommerce/woocommerce.php');
activate_plugin('{tallyman_main}');

delete_transient('_wc_activation_redirect');
update_option('woocommerce_onboarding_profile', array('skipped' => true, 'completed' => true));
update_option('woocommerce_task_list_hidden', 'yes');
update_option('woocommerce_task_list_complete', 'yes');

if (class_exists('WC_Install')) {{
    WC_Install::install();
}}

if (class_exists('WC_Product_Simple')) {{
    $items = array(
        array('Classic Cotton Hoodie', 'HD-101', '54.00', 18),
        array('Merino Crewneck Sweater', 'SW-204', '89.00', 4),
        array('Canvas Utility Tote', 'BG-309', '32.00', 42),
        array('Insulated Travel Mug', 'MG-412', '28.00', 7),
        array('Slim Chino Trousers', 'PT-515', '68.00', 25),
        array('Leather Card Wallet', 'WL-618', '45.00', 3),
        array('Heavyweight Tee Pack', 'TS-721', '38.00', 60),
        array('Waterproof Trail Jacket', 'JK-824', '129.00', 9),
    );
    foreach ($items as $it) {{
        $p = new WC_Product_Simple();
        $p->set_name($it[0]);
        $p->set_sku($it[1]);
        $p->set_regular_price($it[2]);
        $p->set_manage_stock(true);
        $p->set_stock_quantity($it[3]);
        $p->set_stock_status('instock');
        $p->set_status('publish');
        $p->save();
    }}
}}
echo "BOOTSTRAP_OK\\n";
""")

    print("Installing WordPress + WooCommerce + Tallyman and seeding products...", flush=True)
    subprocess.run(["php", "-d", "memory_limit=512M", bootstrap_php], check=True)
    os.remove(bootstrap_php)

    with open(marker, "w", encoding="utf-8") as f:
        f.write("ready\n")
    print("Local WordPress setup complete.", flush=True)


def start_php_server():
    log_path = os.path.join(REC_DIR, "php_server.log")
    log_f = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        ["php", "-d", "memory_limit=512M", "-S", f"127.0.0.1:{WP_PORT}", "-t", WP_DIR],
        stdout=log_f,
        stderr=log_f,
    )
    deadline = time.time() + 20
    while time.time() < deadline:
        if proc.poll() is not None:
            break
        try:
            with urllib.request.urlopen(f"{WP_URL}/wp-login.php", timeout=2) as r:
                if r.status == 200:
                    return proc
        except Exception:
            time.sleep(0.4)
    proc.terminate()
    log_f.close()
    with open(log_path, "r", encoding="utf-8", errors="ignore") as f:
        err_log = f.read().strip()
    raise RuntimeError(f"Local PHP server failed to start on port {WP_PORT}. Log:\n{err_log}")


def inject_cursor(page):
    try:
        page.evaluate(CURSOR_JS)
    except Exception:
        pass


class EventRecorder:
    def __init__(self, rec_t0):
        self.rec_t0 = rec_t0
        self.events = []

    def log(self, scene, kind, x, y, zoom=1.0):
        self.events.append({
            "t": round(time.time() - self.rec_t0, 3),
            "scene": scene,
            "kind": kind,
            "nx": round(max(0.0, min(1.0, x / VIEW_W)), 4),
            "ny": round(max(0.0, min(1.0, y / VIEW_H)), 4),
            "zoom": zoom,
        })


def move_and_click(page, recorder, scene, x, y, do_click=True, wait_after=0.7, zoom=1.35):
    try:
        page.evaluate(f"window.__tmMove && window.__tmMove({x}, {y})")
    except Exception:
        pass
    recorder.log(scene, "move", x, y, zoom=zoom)
    page.mouse.move(x, y, steps=16)
    time.sleep(0.38)
    if do_click:
        try:
            page.evaluate(f"window.__tmClick && window.__tmClick({x}, {y})")
        except Exception:
            pass
        recorder.log(scene, "click", x, y, zoom=zoom)
        page.mouse.click(x, y)
    time.sleep(wait_after)


def click_tab_by_text(page, recorder, scene, keywords):
    for kw in keywords:
        loc = page.locator(f"a:has-text('{kw}'), button:has-text('{kw}')").first
        try:
            if loc.is_visible(timeout=1500):
                box = loc.bounding_box()
                if box:
                    cx = box["x"] + box["width"] / 2.0
                    cy = box["y"] + box["height"] / 2.0
                    move_and_click(page, recorder, scene, cx, cy, do_click=True, wait_after=1.4, zoom=1.22)
                    return cx, cy
        except Exception:
            continue
    return VIEW_W * 0.5, VIEW_H * 0.25


def wait_for_scene_budget(scene_start, target_dur):
    elapsed = time.time() - scene_start
    rem = target_dur - elapsed
    if rem > 0.05:
        time.sleep(rem)


def main():
    os.makedirs(REC_DIR, exist_ok=True)
    setup_local_wordpress()

    timings_path = os.path.join(AUDIO_DIR, "timings.json")
    timings = {}
    if os.path.isfile(timings_path):
        with open(timings_path, "r", encoding="utf-8") as f:
            timings = json.load(f)

    def scene_budget(name, default_sec):
        return float(timings.get(name, {}).get("duration", default_sec)) + 0.45

    marks = {}
    zoom_plan = {}
    php_proc = start_php_server()

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(headless=True)

            auth_ctx = browser.new_context(viewport={"width": VIEW_W, "height": VIEW_H})
            auth_page = auth_ctx.new_page()
            auth_page.goto(f"{WP_URL}/wp-login.php", wait_until="domcontentloaded", timeout=30000)
            auth_page.fill("#user_login", "admin")
            auth_page.fill("#user_pass", "password")
            auth_page.click("#wp-submit")
            auth_page.wait_for_url("**/wp-admin/**", timeout=30000)
            storage_state = auth_ctx.storage_state()
            auth_ctx.close()

            context = browser.new_context(
                viewport={"width": VIEW_W, "height": VIEW_H},
                storage_state=storage_state,
                record_video_dir=REC_DIR,
                record_video_size={"width": VIEW_W, "height": VIEW_H},
            )
            page = context.new_page()
            rec_t0 = time.time()
            recorder = EventRecorder(rec_t0)

            print("Opening Tallyman in local WordPress (1920x1080)...", flush=True)
            page.goto(f"{WP_URL}/wp-admin/admin.php?page=tallyman", wait_until="networkidle", timeout=30000)
            time.sleep(1.5)
            inject_cursor(page)

            # --- Scene 1: Hook & Dashboard Overview ---
            s1_t0 = time.time()
            s1_budget = scene_budget("01_hook", 12.0)
            recorder.log("01_hook", "wide", VIEW_W * 0.5, VIEW_H * 0.5, zoom=1.0)
            time.sleep(1.5)
            move_and_click(page, recorder, "01_hook", 620, 320, do_click=False, wait_after=1.6, zoom=1.18)
            move_and_click(page, recorder, "01_hook", 1180, 440, do_click=False, wait_after=1.8, zoom=1.18)
            recorder.log("01_hook", "wide", VIEW_W * 0.5, VIEW_H * 0.5, zoom=1.0)
            wait_for_scene_budget(s1_t0, s1_budget)
            marks["01_hook"] = {"start": round(s1_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s1_t0, 3)}
            print(f"Recorded 01_hook ({marks['01_hook']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 2: Inline Editing ---
            s2_t0 = time.time()
            s2_budget = scene_budget("02_inline", 18.0)
            inject_cursor(page)
            inputs = page.locator("table input[type='number'], table input[type='text']")
            try:
                count = min(inputs.count(), 4)
                for i in range(count):
                    box = inputs.nth(i).bounding_box()
                    if box:
                        cx = box["x"] + box["width"] / 2.0
                        cy = box["y"] + box["height"] / 2.0
                        move_and_click(page, recorder, "02_inline", cx, cy, do_click=True, wait_after=0.6, zoom=1.48)
                        page.keyboard.press("ArrowUp")
                        time.sleep(0.35)
                        page.keyboard.press("ArrowUp")
                        time.sleep(0.9)
            except Exception:
                move_and_click(page, recorder, "02_inline", 820, 460, do_click=False, wait_after=2.0, zoom=1.38)
            recorder.log("02_inline", "wide", VIEW_W * 0.5, VIEW_H * 0.5, zoom=1.06)
            wait_for_scene_budget(s2_t0, s2_budget)
            marks["02_inline"] = {"start": round(s2_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s2_t0, 3)}
            print(f"Recorded 02_inline ({marks['02_inline']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 3: Bulk Adjustments & One-Click Save ---
            s3_t0 = time.time()
            s3_budget = scene_budget("03_batch", 20.0)
            inject_cursor(page)
            checks = page.locator("table tbody input[type='checkbox']")
            try:
                ccount = min(checks.count(), 3)
                for i in range(ccount):
                    box = checks.nth(i).bounding_box()
                    if box:
                        move_and_click(page, recorder, "03_batch", box["x"] + box["width"] / 2.0, box["y"] + box["height"] / 2.0, do_click=True, wait_after=0.6, zoom=1.45)
            except Exception:
                pass

            # Try clicking Save / Apply button if visible
            for label in ["Save", "Apply", "Update", "Commit"]:
                btn = page.locator(f"button:has-text('{label}'), input[type='submit'][value*='{label}' i]").first
                try:
                    if btn.is_visible(timeout=1200):
                        box = btn.bounding_box()
                        if box:
                            move_and_click(page, recorder, "03_batch", box["x"] + box["width"] / 2.0, box["y"] + box["height"] / 2.0, do_click=True, wait_after=1.8, zoom=1.42)
                            break
                except Exception:
                    continue
            recorder.log("03_batch", "wide", VIEW_W * 0.5, VIEW_H * 0.5, zoom=1.04)
            wait_for_scene_budget(s3_t0, s3_budget)
            marks["03_batch"] = {"start": round(s3_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s3_t0, 3)}
            print(f"Recorded 03_batch ({marks['03_batch']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 4: Audit History Ledger ---
            s4_t0 = time.time()
            s4_budget = scene_budget("04_ledger", 16.0)
            click_tab_by_text(page, recorder, "04_ledger", ["Ledger", "History", "Audit", "Log"])
            inject_cursor(page)
            time.sleep(1.0)
            move_and_click(page, recorder, "04_ledger", 720, 420, do_click=False, wait_after=2.2, zoom=1.35)
            move_and_click(page, recorder, "04_ledger", 1180, 480, do_click=False, wait_after=2.2, zoom=1.35)
            recorder.log("04_ledger", "wide", VIEW_W * 0.5, VIEW_H * 0.5, zoom=1.04)
            wait_for_scene_budget(s4_t0, s4_budget)
            marks["04_ledger"] = {"start": round(s4_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s4_t0, 3)}
            print(f"Recorded 04_ledger ({marks['04_ledger']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 5: Reorder Forecasting / Planner ---
            s5_t0 = time.time()
            s5_budget = scene_budget("05_planner", 16.0)
            click_tab_by_text(page, recorder, "05_planner", ["Forecast", "Planner", "Reorder"])
            inject_cursor(page)
            time.sleep(1.0)
            move_and_click(page, recorder, "05_planner", 760, 440, do_click=False, wait_after=2.2, zoom=1.35)
            move_and_click(page, recorder, "05_planner", 1220, 500, do_click=False, wait_after=2.2, zoom=1.35)
            recorder.log("05_planner", "wide", VIEW_W * 0.5, VIEW_H * 0.5, zoom=1.04)
            wait_for_scene_budget(s5_t0, s5_budget)
            marks["05_planner"] = {"start": round(s5_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s5_t0, 3)}
            print(f"Recorded 05_planner ({marks['05_planner']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 6: Instant Search & Filters ---
            s6_t0 = time.time()
            s6_budget = scene_budget("06_filters", 13.0)
            click_tab_by_text(page, recorder, "06_filters", ["Inventory", "Stock", "Products"])
            inject_cursor(page)
            search_box = page.locator("input[type='search'], input[placeholder*='Search' i]").first
            try:
                if search_box.is_visible(timeout=2000):
                    box = search_box.bounding_box()
                    if box:
                        cx = box["x"] + box["width"] / 2.0
                        cy = box["y"] + box["height"] / 2.0
                        move_and_click(page, recorder, "06_filters", cx, cy, do_click=True, wait_after=0.5, zoom=1.50)
                        page.keyboard.type("hoodie", delay=110)
                        time.sleep(1.8)
            except Exception:
                move_and_click(page, recorder, "06_filters", 560, 260, do_click=False, wait_after=1.8, zoom=1.35)
            recorder.log("06_filters", "wide", VIEW_W * 0.5, VIEW_H * 0.5, zoom=1.05)
            wait_for_scene_budget(s6_t0, s6_budget)
            marks["06_filters"] = {"start": round(s6_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s6_t0, 3)}
            print(f"Recorded 06_filters ({marks['06_filters']['recorded_dur']:.2f}s)", flush=True)

            video_path = page.video.path()
            context.close()
            browser.close()
    finally:
        php_proc.terminate()
        try:
            php_proc.wait(timeout=5)
        except Exception:
            php_proc.kill()

    final_raw = os.path.join(REC_DIR, "demo_raw_1440p.webm")
    if os.path.abspath(video_path) != os.path.abspath(final_raw):
        shutil.move(video_path, final_raw)

    with open(os.path.join(REC_DIR, "scene_marks.json"), "w", encoding="utf-8") as f:
        json.dump(marks, f, indent=2)
    with open(os.path.join(REC_DIR, "zoom_plan.json"), "w", encoding="utf-8") as f:
        json.dump(zoom_plan, f, indent=2)
    with open(os.path.join(REC_DIR, "events.json"), "w", encoding="utf-8") as f:
        json.dump(recorder.events, f, indent=2)

    print(f"Saved 1920x1080 raw recording, scene_marks, and {len(recorder.events)} cursor events to {REC_DIR}", flush=True)


if __name__ == "__main__":
    main()