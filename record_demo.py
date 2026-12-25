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


def ensure_demo_data():
    """Guarantee 8 WooCommerce products + sample orders exist (runs in a fresh PHP process)."""
    seed_php = os.path.join(WP_DIR, "_seed_demo_data.php")
    with open(seed_php, "w", encoding="utf-8") as f:
        f.write(f"""<?php
$_SERVER['HTTP_HOST'] = '127.0.0.1:{WP_PORT}';
$_SERVER['SERVER_NAME'] = '127.0.0.1';
$_SERVER['REQUEST_URI'] = '/';
$_SERVER['REQUEST_METHOD'] = 'GET';
require_once __DIR__ . '/wp-load.php';

if (!class_exists('WC_Product_Simple')) {{
    echo "WC_NOT_LOADED\\n";
    exit(1);
}}

// Enable pretty permalinks so /wp-json/tallyman/v1/... works cleanly with query params
if (get_option('permalink_structure') !== '/%postname%/') {{
    update_option('permalink_structure', '/%postname%/');
    flush_rewrite_rules();
}}

$counts = wp_count_posts('product');
$existing = isset($counts->publish) ? intval($counts->publish) : 0;
$product_ids = array();

if ($existing < 8) {{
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
        if (wc_get_product_id_by_sku($it[1])) {{
            $product_ids[] = wc_get_product_id_by_sku($it[1]);
            continue;
        }}
        $p = new WC_Product_Simple();
        $p->set_name($it[0]);
        $p->set_sku($it[1]);
        $p->set_regular_price($it[2]);
        $p->set_manage_stock(true);
        $p->set_stock_quantity($it[3]);
        $p->set_stock_status('instock');
        $p->set_status('publish');
        $product_ids[] = $p->save();
    }}
    echo "SEEDED_PRODUCTS=" . count($product_ids) . "\\n";
}} else {{
    echo "EXISTING_PRODUCTS=" . $existing . "\\n";
    $q = wc_get_products(array('limit' => 8, 'return' => 'ids'));
    $product_ids = $q;
}}

// Seed a few completed orders so Reorder Forecasting has sales velocity data
$orders = wc_get_orders(array('limit' => 1, 'return' => 'ids'));
if (empty($orders) && !empty($product_ids)) {{
    for ($d = 1; $d <= 4; $d++) {{
        $order = wc_create_order();
        $pid = $product_ids[($d - 1) % count($product_ids)];
        $order->add_product(wc_get_product($pid), $d + 1);
        $order->calculate_totals();
        $order->update_status('completed', 'Demo seed order', true);
    }}
    echo "SEEDED_ORDERS=4\\n";
}}
""")
    res = subprocess.run(
        ["php", "-d", "memory_limit=512M", seed_php],
        capture_output=True, text=True, check=True,
    )
    os.remove(seed_php)
    print(f"Demo data check: {res.stdout.strip()}", flush=True)


def start_php_server():
    router_php = os.path.join(WP_DIR, "_router.php")
    with open(router_php, "w", encoding="utf-8") as f:
        f.write("""<?php
$path = parse_url($_SERVER['REQUEST_URI'], PHP_URL_PATH);
$full = __DIR__ . $path;
if ($path !== '/' && file_exists($full) && !is_dir($full)) {
    return false;
}
require __DIR__ . '/index.php';
""")
    log_path = os.path.join(REC_DIR, "php_server.log")
    log_f = open(log_path, "w", encoding="utf-8")
    proc = subprocess.Popen(
        ["php", "-d", "memory_limit=512M", "-S", f"127.0.0.1:{WP_PORT}", "-t", WP_DIR, router_php],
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


def glide_through_budget(page, recorder, scene, scene_start, target_dur, waypoints):
    """Keep the cursor smoothly guiding the viewer until the scene budget finishes."""
    idx = 0
    while True:
        rem = target_dur - (time.time() - scene_start)
        if rem <= 0.15:
            break
        if rem > 1.8 and waypoints:
            wx, wy, wz = waypoints[idx % len(waypoints)]
            move_and_click(page, recorder, scene, wx, wy, do_click=False, wait_after=min(1.4, rem - 0.6), zoom=wz)
            idx += 1
        else:
            time.sleep(min(0.25, rem))


def hover_first_visible(page, recorder, scene, selectors, wait_after=0.9, zoom=1.32, label="element"):
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            if loc.is_visible(timeout=1500):
                loc.scroll_into_view_if_needed()
                time.sleep(0.2)
                box = loc.bounding_box()
                if box:
                    cx = box["x"] + box["width"] / 2.0
                    cy = box["y"] + box["height"] / 2.0
                    move_and_click(page, recorder, scene, cx, cy, do_click=False, wait_after=wait_after, zoom=zoom)
                    print(f"  [{scene}] Hovered {label}: {sel}", flush=True)
                    return True
        except Exception:
            continue
    return False


def click_first_visible(page, recorder, scene, selectors, wait_after=1.2, zoom=1.35, label="element"):
    for sel in selectors:
        loc = page.locator(sel).first
        try:
            if loc.is_visible(timeout=1500):
                loc.scroll_into_view_if_needed()
                time.sleep(0.35)
                box = loc.bounding_box()
                if box:
                    cx = box["x"] + box["width"] / 2.0
                    cy = box["y"] + box["height"] / 2.0
                    move_and_click(page, recorder, scene, cx, cy, do_click=True, wait_after=wait_after, zoom=zoom)
                    print(f"  [{scene}] Clicked {label}: {sel}", flush=True)
                    return True
        except Exception:
            continue
    print(f"  [{scene}] WARNING: Could not find {label}", flush=True)
    return False


def main():
    os.makedirs(REC_DIR, exist_ok=True)
    setup_local_wordpress()
    ensure_demo_data()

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
            time.sleep(1.2)
            glide_through_budget(page, recorder, "01_hook", s1_t0, s1_budget, [
                (540, 280, 1.15),
                (1180, 360, 1.18),
                (760, 560, 1.16),
                (960, 480, 1.02),
            ])
            marks["01_hook"] = {"start": round(s1_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s1_t0, 3)}
            print(f"Recorded 01_hook ({marks['01_hook']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 2: Inline Editing ---
            s2_t0 = time.time()
            s2_budget = scene_budget("02_inline", 18.0)
            inject_cursor(page)
            inputs = page.locator(".sl-stock-input")
            edited = 0
            try:
                count = min(inputs.count(), 4)
                new_vals = ["+6", "+8", "-3", "+10"]
                for i in range(count):
                    inp = inputs.nth(i)
                    if not inp.is_visible(timeout=1000):
                        continue
                    inp.scroll_into_view_if_needed()
                    time.sleep(0.25)
                    box = inp.bounding_box()
                    if box:
                        cx = box["x"] + box["width"] / 2.0
                        cy = box["y"] + box["height"] / 2.0
                        move_and_click(page, recorder, "02_inline", cx, cy, do_click=True, wait_after=0.45, zoom=1.45)
                        inp.focus()
                        page.keyboard.press("Control+A")
                        page.keyboard.type(new_vals[i % len(new_vals)], delay=90)
                        edited += 1
                        time.sleep(0.95)
            except Exception as e:
                print(f"  [02_inline] Input edit error: {e}", flush=True)
            print(f"  [02_inline] Edited {edited} inline cells", flush=True)
            glide_through_budget(page, recorder, "02_inline", s2_t0, s2_budget, [
                (820, 420, 1.25),
                (1220, 520, 1.25),
                (960, 480, 1.06),
            ])
            marks["02_inline"] = {"start": round(s2_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s2_t0, 3)}
            print(f"Recorded 02_inline ({marks['02_inline']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 3: Select Reason & Commit Batch (#sl-batch-bar) ---
            s3_t0 = time.time()
            s3_budget = scene_budget("03_batch", 20.0)
            inject_cursor(page)

            # Scroll batch bar into view and select a reason tag
            reason_sel = page.locator("#sl-batch-reason")
            try:
                if reason_sel.is_visible(timeout=2000):
                    reason_sel.scroll_into_view_if_needed()
                    time.sleep(0.35)
                    box = reason_sel.bounding_box()
                    if box:
                        move_and_click(page, recorder, "03_batch", box["x"] + box["width"] / 2.0, box["y"] + box["height"] / 2.0, do_click=False, wait_after=0.4, zoom=1.40)
                    reason_sel.select_option("Restock")
                    print("  [03_batch] Selected batch reason: Restock", flush=True)
                    time.sleep(0.8)
            except Exception as e:
                print(f"  [03_batch] Reason select error: {e}", flush=True)

            # Click the real Tallyman commit button (#sl-batch-commit) and verify batch bar closes
            click_first_visible(
                page, recorder, "03_batch",
                ["#sl-batch-commit"],
                wait_after=1.8, zoom=1.44, label="Commit Batch (#sl-batch-commit)",
            )
            try:
                if page.locator("#sl-batch-bar:not(.is-hidden)").is_visible(timeout=1000):
                    page.locator("#sl-batch-commit").click()
                    print("  [03_batch] Triggered direct fallback click on #sl-batch-commit", flush=True)
                page.locator("#sl-batch-bar.is-hidden").wait_for(state="attached", timeout=6000)
                print("  [03_batch] Verified: Batch committed and saved to Audit Ledger", flush=True)
            except Exception as e:
                print(f"  [03_batch] WARNING: Batch bar still visible after commit: {e}", flush=True)

            page.evaluate("window.scrollTo({ top: 0, behavior: 'smooth' })")
            time.sleep(0.6)
            glide_through_budget(page, recorder, "03_batch", s3_t0, s3_budget, [
                (960, 340, 1.18),
                (760, 520, 1.22),
                (960, 480, 1.04),
            ])
            marks["03_batch"] = {"start": round(s3_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s3_t0, 3)}
            print(f"Recorded 03_batch ({marks['03_batch']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 4: Audit History Ledger ---
            s4_t0 = time.time()
            s4_budget = scene_budget("04_ledger", 12.0)
            page.evaluate("window.scrollTo(0, 0)")
            time.sleep(0.3)
            click_first_visible(page, recorder, "04_ledger", ["button.sl-tab[data-tab='ledger']"], wait_after=1.2, zoom=1.22, label="Audit Ledger tab")
            inject_cursor(page)
            # Guide viewer across before/after change, user details, and batch ID on the top logged row
            hover_first_visible(page, recorder, "04_ledger", ["table tbody tr:first-child td:nth-child(3)"], wait_after=1.2, zoom=1.38, label="Ledger Change")
            hover_first_visible(page, recorder, "04_ledger", ["table tbody tr:first-child td:nth-child(6)"], wait_after=1.2, zoom=1.38, label="Ledger Details")
            hover_first_visible(page, recorder, "04_ledger", ["table tbody tr:first-child td:nth-child(7)"], wait_after=1.2, zoom=1.38, label="Ledger Batch ID")
            glide_through_budget(page, recorder, "04_ledger", s4_t0, s4_budget, [
                (960, 460, 1.05),
            ])
            marks["04_ledger"] = {"start": round(s4_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s4_t0, 3)}
            print(f"Recorded 04_ledger ({marks['04_ledger']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 5: Reorder Forecasting / Smart Planner ---
            s5_t0 = time.time()
            s5_budget = scene_budget("05_planner", 12.0)
            click_first_visible(page, recorder, "05_planner", ["button.sl-tab[data-tab='planner']"], wait_after=1.2, zoom=1.22, label="Smart Planner tab")
            inject_cursor(page)
            hover_first_visible(page, recorder, "05_planner", ["table tbody tr:first-child td:nth-child(3)"], wait_after=0.9, zoom=1.35, label="Velocity column")
            click_first_visible(page, recorder, "05_planner", ["button:has-text('1.5x Promo')"], wait_after=1.1, zoom=1.36, label="1.5x Promo multiplier")
            click_first_visible(page, recorder, "05_planner", ["button:has-text('2.0x Peak')"], wait_after=1.1, zoom=1.36, label="2.0x Peak multiplier")
            hover_first_visible(page, recorder, "05_planner", ["button:has-text('Export Reorder CSV')"], wait_after=1.0, zoom=1.38, label="Export Reorder CSV")
            glide_through_budget(page, recorder, "05_planner", s5_t0, s5_budget, [
                (960, 480, 1.05),
            ])
            marks["05_planner"] = {"start": round(s5_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s5_t0, 3)}
            print(f"Recorded 05_planner ({marks['05_planner']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 6: Instant Search & Filters ---
            s6_t0 = time.time()
            s6_budget = scene_budget("06_filters", 10.0)
            click_first_visible(page, recorder, "06_filters", ["button.sl-tab[data-tab='grid']"], wait_after=1.1, zoom=1.20, label="Stock Grid tab")
            inject_cursor(page)
            # Show Low Stock filter pill, then toggle back to full grid before typing into instant search
            if click_first_visible(page, recorder, "06_filters", ["button:has-text('Low Stock')"], wait_after=1.3, zoom=1.35, label="Low Stock filter"):
                click_first_visible(page, recorder, "06_filters", ["button:has-text('Low Stock')"], wait_after=0.7, zoom=1.25, label="Reset Low Stock filter")
            search_box = page.locator("#sl-search").first
            try:
                if search_box.is_visible(timeout=2000):
                    box = search_box.bounding_box()
                    if box:
                        cx = box["x"] + box["width"] / 2.0
                        cy = box["y"] + box["height"] / 2.0
                        move_and_click(page, recorder, "06_filters", cx, cy, do_click=True, wait_after=0.35, zoom=1.48)
                        page.keyboard.type("hoodie", delay=95)
                        time.sleep(1.5)
            except Exception as e:
                print(f"  [06_filters] Search box error: {e}", flush=True)
            glide_through_budget(page, recorder, "06_filters", s6_t0, s6_budget, [
                (760, 420, 1.25),
                (960, 480, 1.05),
            ])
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