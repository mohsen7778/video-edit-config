import glob
import json
import os
import shutil
import subprocess
import time
import urllib.request
import zipfile
import cv2
import numpy as np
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


def generate_mock_product_images(out_dir="/tmp/tm_mock_thumbs"):
    """Generate 8 crisp studio-style product thumbnail PNGs locally (no network dependency)."""
    os.makedirs(out_dir, exist_ok=True)
    specs = [
        ("HD-101", (245, 236, 224), (72, 58, 44), "hoodie"),
        ("SW-204", (232, 238, 248), (52, 74, 118), "sweater"),
        ("BG-309", (226, 242, 234), (44, 102, 74), "tote"),
        ("MG-412", (248, 232, 236), (142, 54, 72), "mug"),
        ("PT-515", (238, 234, 246), (82, 62, 128), "pants"),
        ("WL-618", (246, 238, 222), (124, 78, 36), "wallet"),
        ("TS-721", (224, 242, 248), (38, 106, 134), "tee"),
        ("JK-824", (230, 236, 232), (48, 86, 66), "jacket"),
    ]
    for sku, bg_bgr, fg_bgr, kind in specs:
        img = np.full((300, 300, 3), bg_bgr, dtype=np.uint8)
        # Subtle inner studio frame
        cv2.rectangle(img, (12, 12), (288, 288), (255, 255, 255), 3, cv2.LINE_AA)
        if kind in ("hoodie", "sweater", "tee", "jacket"):
            torso = np.array([[95, 90], [205, 90], [215, 235], [85, 235]], np.int32)
            l_sleeve = np.array([[95, 90], [50, 145], [75, 168], [98, 132]], np.int32)
            r_sleeve = np.array([[205, 90], [250, 145], [225, 168], [202, 132]], np.int32)
            cv2.fillPoly(img, [torso, l_sleeve, r_sleeve], fg_bgr, cv2.LINE_AA)
            cv2.ellipse(img, (150, 90), (26, 18), 0, 0, 180, bg_bgr, -1, cv2.LINE_AA)
            if kind == "hoodie":
                cv2.ellipse(img, (150, 88), (34, 28), 0, 180, 360, fg_bgr, 10, cv2.LINE_AA)
            elif kind == "jacket":
                cv2.line(img, (150, 106), (150, 235), (245, 245, 245), 4, cv2.LINE_AA)
        elif kind == "tote":
            cv2.ellipse(img, (150, 105), (38, 42), 0, 180, 360, fg_bgr, 10, cv2.LINE_AA)
            cv2.rectangle(img, (86, 105), (214, 238), fg_bgr, -1, cv2.LINE_AA)
        elif kind == "mug":
            cv2.rectangle(img, (104, 88), (196, 232), fg_bgr, -1, cv2.LINE_AA)
            cv2.ellipse(img, (196, 158), (28, 34), 0, -90, 90, fg_bgr, 11, cv2.LINE_AA)
            cv2.rectangle(img, (98, 76), (202, 92), (45, 45, 50), -1, cv2.LINE_AA)
        elif kind == "pants":
            l_leg = np.array([[100, 75], [148, 75], [142, 242], [104, 242]], np.int32)
            r_leg = np.array([[152, 75], [200, 75], [196, 242], [158, 242]], np.int32)
            cv2.fillPoly(img, [l_leg, r_leg], fg_bgr, cv2.LINE_AA)
            cv2.rectangle(img, (100, 75), (200, 118), fg_bgr, -1, cv2.LINE_AA)
        elif kind == "wallet":
            cv2.rectangle(img, (72, 108), (228, 212), fg_bgr, -1, cv2.LINE_AA)
            cv2.rectangle(img, (176, 146), (234, 174), (245, 245, 245), -1, cv2.LINE_AA)
            cv2.circle(img, (194, 160), 6, fg_bgr, -1, cv2.LINE_AA)
        cv2.putText(img, sku, (102, 274), cv2.FONT_HERSHEY_SIMPLEX, 0.72, fg_bgr, 2, cv2.LINE_AA)
        cv2.imwrite(os.path.join(out_dir, f"{sku}.png"), img)
    return out_dir


def ensure_demo_data():
    """Guarantee 8 WooCommerce products with mock images, backdated sales orders, and clean stock."""
    thumb_dir = generate_mock_product_images()
    seed_php = os.path.join(WP_DIR, "_seed_demo_data.php")
    with open(seed_php, "w", encoding="utf-8") as f:
        f.write(f"""<?php
$_SERVER['HTTP_HOST'] = '127.0.0.1:{WP_PORT}';
$_SERVER['SERVER_NAME'] = '127.0.0.1';
$_SERVER['REQUEST_URI'] = '/';
$_SERVER['REQUEST_METHOD'] = 'GET';
require_once __DIR__ . '/wp-load.php';
require_once ABSPATH . 'wp-admin/includes/image.php';

if (!class_exists('WC_Product_Simple')) {{
    echo "WC_NOT_LOADED\\n";
    exit(1);
}}

if (get_option('permalink_structure') !== '/%postname%/') {{
    update_option('permalink_structure', '/%postname%/');
    flush_rewrite_rules();
}}

$items = array(
    array('Classic Cotton Hoodie', 'HD-101', '54.00', 18),
    array('Merino Crewneck Sweater', 'SW-204', '89.00', 12),
    array('Canvas Utility Tote', 'BG-309', '32.00', 39),
    array('Insulated Travel Mug', 'MG-412', '28.00', 17),
    array('Slim Chino Trousers', 'PT-515', '68.00', 25),
    array('Leather Card Wallet', 'WL-618', '45.00', 3),
    array('Heavyweight Tee Pack', 'TS-721', '38.00', 60),
    array('Waterproof Trail Jacket', 'JK-824', '129.00', 4),
);

$product_ids = array();
$upload_dir = wp_upload_dir();
$thumb_dir = '{thumb_dir}';

foreach ($items as $it) {{
    $pid = wc_get_product_id_by_sku($it[1]);
    if ($pid) {{
        $p = wc_get_product($pid);
    }} else {{
        $p = new WC_Product_Simple();
        $p->set_name($it[0]);
        $p->set_sku($it[1]);
        $p->set_regular_price($it[2]);
        $p->set_manage_stock(true);
        $p->set_stock_quantity($it[3]);
        $p->set_stock_status('instock');
        $p->set_status('publish');
        $pid = $p->save();
    }}

    // Attach crisp local mock product thumbnail if missing
    if (!$p->get_image_id()) {{
        $src = $thumb_dir . '/' . $it[1] . '.png';
        if (file_exists($src)) {{
            wp_mkdir_p($upload_dir['path']);
            $dest = $upload_dir['path'] . '/' . strtolower($it[1]) . '.png';
            copy($src, $dest);
            $attach_id = wp_insert_attachment(array(
                'post_mime_type' => 'image/png',
                'post_title' => $it[0],
                'post_content' => '',
                'post_status' => 'inherit',
            ), $dest, $pid);
            if (!is_wp_error($attach_id)) {{
                $meta = wp_generate_attachment_metadata($attach_id, $dest);
                wp_update_attachment_metadata($attach_id, $meta);
                $p->set_image_id($attach_id);
                $p->save();
            }}
        }}
    }}
    $product_ids[] = $pid;
}}

// Seed backdated completed orders across the last 14 days so Smart Planner has real sales velocity
$orders = wc_get_orders(array('limit' => 20, 'return' => 'ids'));
if (count($orders) < 8 && !empty($product_ids)) {{
    $days_ago_list = array(13, 11, 9, 7, 5, 4, 2, 1);
    for ($i = 0; $i < count($days_ago_list); $i++) {{
        $order = wc_create_order();
        $pid1 = $product_ids[$i % count($product_ids)];
        $pid2 = $product_ids[($i + 3) % count($product_ids)];
        $order->add_product(wc_get_product($pid1), 3 + ($i % 3));
        $order->add_product(wc_get_product($pid2), 2 + ($i % 2));
        $dt = gmdate('Y-m-d H:i:s', time() - ($days_ago_list[$i] * 86400));
        $order->set_date_created($dt);
        $order->calculate_totals();
        $order->update_status('completed', 'Demo seed order', true);
        $order->save();
        if (class_exists('Automattic\\WooCommerce\\Admin\\API\\Reports\\Orders\\Stats\\DataStore')) {{
            Automattic\\WooCommerce\\Admin\\API\\Reports\\Orders\\Stats\\DataStore::sync_order($order->get_id());
        }}
        if (class_exists('Automattic\\WooCommerce\\Admin\\API\\Reports\\Products\\DataStore')) {{
            Automattic\\WooCommerce\\Admin\\API\\Reports\\Products\\DataStore::sync_order_products($order->get_id());
        }}
    }}
    echo "SEEDED_ORDERS=8\\n";
}}

// Reset clean starting stock AFTER orders so Low Stock (<=5) always has 2 real matches (3 and 4)
foreach ($items as $it) {{
    $pid = wc_get_product_id_by_sku($it[1]);
    if ($pid) {{
        $p = wc_get_product($pid);
        $p->set_manage_stock(true);
        $p->set_stock_quantity($it[3]);
        $p->set_stock_status('instock');
        $p->save();
    }}
}}
echo "DEMO_READY=" . count($product_ids) . "\\n";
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


def wait_until(scene_start, offset_sec):
    rem = (scene_start + offset_sec) - time.time()
    if rem > 0.02:
        time.sleep(rem)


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
                device_scale_factor=1.5,
                storage_state=storage_state,
                record_video_dir=REC_DIR,
                record_video_size={"width": int(VIEW_W * 1.5), "height": int(VIEW_H * 1.5)},
            )
            page = context.new_page()
            rec_t0 = time.time()
            recorder = EventRecorder(rec_t0)

            print("Opening Tallyman in local WordPress (1920x1080)...", flush=True)
            page.goto(f"{WP_URL}/wp-admin/admin.php?page=tallyman", wait_until="networkidle", timeout=30000)
            time.sleep(1.5)
            inject_cursor(page)

            # --- Scene 1: Hook & Dashboard Overview ---
            # Script: "Managing WooCommerce stock... Meet Tallyman. It's a fast native inventory manager..."
            s1_t0 = time.time()
            s1_budget = scene_budget("01_hook", 10.0)
            recorder.log("01_hook", "wide", VIEW_W * 0.5, VIEW_H * 0.5, zoom=1.0)
            wait_until(s1_t0, s1_budget * 0.42)
            move_and_click(page, recorder, "01_hook", 540, 290, do_click=False, wait_after=0.5, zoom=1.14)
            wait_until(s1_t0, s1_budget * 0.68)
            move_and_click(page, recorder, "01_hook", 1040, 290, do_click=False, wait_after=0.5, zoom=1.14)
            wait_until(s1_t0, s1_budget * 0.88)
            move_and_click(page, recorder, "01_hook", 960, 500, do_click=False, wait_after=0.2, zoom=1.02)
            wait_until(s1_t0, s1_budget)
            marks["01_hook"] = {"start": round(s1_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s1_t0, 3)}
            print(f"Recorded 01_hook ({marks['01_hook']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 2: Inline Editing ---
            # Script: "Skip opening dozens of product pages. Update stock inline using quick plus or minus math..."
            s2_t0 = time.time()
            s2_budget = scene_budget("02_inline", 11.0)
            inject_cursor(page)
            wait_until(s2_t0, s2_budget * 0.16)
            inputs = page.locator(".sl-stock-input")
            edited = 0
            try:
                count = min(inputs.count(), 4)
                new_vals = ["+6", "+8", "-3", "+10"]
                cues = [0.18, 0.34, 0.50, 0.66]
                for i in range(count):
                    wait_until(s2_t0, s2_budget * cues[i])
                    inp = inputs.nth(i)
                    if not inp.is_visible(timeout=1000):
                        continue
                    inp.scroll_into_view_if_needed()
                    time.sleep(0.15)
                    box = inp.bounding_box()
                    if box:
                        cx = box["x"] + box["width"] / 2.0
                        cy = box["y"] + box["height"] / 2.0
                        move_and_click(page, recorder, "02_inline", cx, cy, do_click=True, wait_after=0.25, zoom=1.45)
                        inp.focus()
                        page.keyboard.press("Control+A")
                        page.keyboard.type(new_vals[i % len(new_vals)], delay=75)
                        edited += 1
            except Exception as e:
                print(f"  [02_inline] Input edit error: {e}", flush=True)
            print(f"  [02_inline] Edited {edited} inline cells", flush=True)
            wait_until(s2_t0, s2_budget * 0.84)
            move_and_click(page, recorder, "02_inline", 960, 480, do_click=False, wait_after=0.2, zoom=1.10)
            wait_until(s2_t0, s2_budget)
            marks["02_inline"] = {"start": round(s2_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s2_t0, 3)}
            print(f"Recorded 02_inline ({marks['02_inline']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 3: Select Reason & Commit Batch (#sl-batch-bar) ---
            # Script: "Every edit stages automatically in the bottom batch bar. Pick a reason like Restock and click Update Stock..."
            s3_t0 = time.time()
            s3_budget = scene_budget("03_batch", 11.0)
            inject_cursor(page)
            hover_first_visible(page, recorder, "03_batch", ["#sl-batch-bar"], wait_after=0.4, zoom=1.32, label="Staged Batch Bar")

            # Cue: "Pick a reason like Restock" (~36%)
            wait_until(s3_t0, s3_budget * 0.36)
            reason_sel = page.locator("#sl-batch-reason")
            try:
                if reason_sel.is_visible(timeout=2000):
                    reason_sel.scroll_into_view_if_needed()
                    time.sleep(0.2)
                    box = reason_sel.bounding_box()
                    if box:
                        move_and_click(page, recorder, "03_batch", box["x"] + box["width"] / 2.0, box["y"] + box["height"] / 2.0, do_click=False, wait_after=0.3, zoom=1.40)
                    reason_sel.select_option("Restock")
                    print("  [03_batch] Selected batch reason: Restock", flush=True)
            except Exception as e:
                print(f"  [03_batch] Reason select error: {e}", flush=True)

            # Cue: "or discard anytime" (~50%) -> briefly highlight Discard safety net
            wait_until(s3_t0, s3_budget * 0.50)
            hover_first_visible(page, recorder, "03_batch", ["button:has-text('Discard')"], wait_after=0.35, zoom=1.40, label="Discard button")

            # Cue: "then click Update Stock to commit your entire batch" (~64%)
            wait_until(s3_t0, s3_budget * 0.64)
            click_first_visible(
                page, recorder, "03_batch",
                ["#sl-batch-commit"],
                wait_after=0.9, zoom=1.44, label="Commit Batch (#sl-batch-commit)",
            )
            try:
                page.locator("#sl-batch-bar.is-hidden").wait_for(state="attached", timeout=4000)
                print("  [03_batch] Verified: Batch committed and saved to Audit Ledger", flush=True)
            except Exception:
                try:
                    page.locator("#sl-batch-commit").click(timeout=2000)
                    page.locator("#sl-batch-bar.is-hidden").wait_for(state="attached", timeout=4000)
                    print("  [03_batch] Verified after fallback click", flush=True)
                except Exception as e:
                    print(f"  [03_batch] WARNING: Batch bar still visible after commit: {e}", flush=True)

            # Cue: "with zero page reloads!" (~82%) -> scroll back up to updated totals
            wait_until(s3_t0, s3_budget * 0.82)
            page.evaluate("window.scrollTo({ top: 0, behavior: 'smooth' })")
            move_and_click(page, recorder, "03_batch", 960, 300, do_click=False, wait_after=0.2, zoom=1.08)
            wait_until(s3_t0, s3_budget)
            marks["03_batch"] = {"start": round(s3_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s3_t0, 3)}
            print(f"Recorded 03_batch ({marks['03_batch']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 4: Audit History Ledger ---
            # Script: "Never guess why... The Audit Ledger automatically logs... before and after counts plus user details and batch IDs!"
            s4_t0 = time.time()
            s4_budget = scene_budget("04_ledger", 12.0)
            page.evaluate("window.scrollTo(0, 0)")
            time.sleep(0.2)
            click_first_visible(page, recorder, "04_ledger", ["button.sl-tab[data-tab='ledger']"], wait_after=0.7, zoom=1.20, label="Audit Ledger tab")
            inject_cursor(page)

            wait_until(s4_t0, s4_budget * 0.36)
            hover_first_visible(page, recorder, "04_ledger", ["table tbody tr:first-child td:nth-child(3)"], wait_after=0.35, zoom=1.38, label="Ledger Before/After Change")
            wait_until(s4_t0, s4_budget * 0.54)
            hover_first_visible(page, recorder, "04_ledger", ["table tbody tr:first-child td:nth-child(6)"], wait_after=0.35, zoom=1.38, label="Ledger User Details")
            wait_until(s4_t0, s4_budget * 0.68)
            hover_first_visible(page, recorder, "04_ledger", ["table tbody tr:first-child td:nth-child(7)"], wait_after=0.3, zoom=1.38, label="Ledger Batch ID")
            wait_until(s4_t0, s4_budget * 0.80)
            hover_first_visible(page, recorder, "04_ledger", ["input[placeholder*='Search SKU']", "select"], wait_after=0.4, zoom=1.32, label="Ledger Search & Source Filter")
            wait_until(s4_t0, s4_budget)
            marks["04_ledger"] = {"start": round(s4_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s4_t0, 3)}
            print(f"Recorded 04_ledger ({marks['04_ledger']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 5: Reorder Forecasting / Smart Planner ---
            # Script: "Stay ahead of stockouts with Smart Planner. Check daily sales velocity and stock runway or test promo and peak demand multipliers to export your reorder list in seconds!"
            s5_t0 = time.time()
            s5_budget = scene_budget("05_planner", 12.0)
            click_first_visible(page, recorder, "05_planner", ["button.sl-tab[data-tab='planner']"], wait_after=0.8, zoom=1.20, label="Smart Planner tab")
            inject_cursor(page)
            # Trigger Recalculate silently via JS if velocity is stale so real numbers populate immediately
            try:
                page.evaluate("document.querySelector('button[id*=\"recalc\"], button:has-text(\"Recalculate\")')?.click()")
            except Exception:
                pass
            wait_until(s5_t0, s5_budget * 0.28)
            hover_first_visible(page, recorder, "05_planner", ["table tbody tr:first-child td:nth-child(3)"], wait_after=0.4, zoom=1.36, label="Velocity & Runway")
            wait_until(s5_t0, s5_budget * 0.50)
            click_first_visible(page, recorder, "05_planner", ["button:has-text('1.5x Promo')"], wait_after=0.5, zoom=1.36, label="1.5x Promo multiplier")
            wait_until(s5_t0, s5_budget * 0.68)
            click_first_visible(page, recorder, "05_planner", ["button:has-text('2.0x Peak')"], wait_after=0.5, zoom=1.36, label="2.0x Peak multiplier")
            wait_until(s5_t0, s5_budget * 0.84)
            hover_first_visible(page, recorder, "05_planner", ["button:has-text('Export Reorder CSV')"], wait_after=0.3, zoom=1.38, label="Export Reorder CSV")
            wait_until(s5_t0, s5_budget)
            marks["05_planner"] = {"start": round(s5_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s5_t0, 3)}
            print(f"Recorded 05_planner ({marks['05_planner']['recorded_dur']:.2f}s)", flush=True)

            # --- Scene 6: Instant Search & Filters ---
            # Script: "Finding any product takes milliseconds. Filter your grid by stock health or category or type any product name or SKU into the instant search bar!"
            s6_t0 = time.time()
            s6_budget = scene_budget("06_filters", 10.0)
            click_first_visible(page, recorder, "06_filters", ["button.sl-tab[data-tab='grid']"], wait_after=0.6, zoom=1.18, label="Stock Grid tab")
            inject_cursor(page)

            # Cue: "Filter your grid by stock health" (~22%)
            wait_until(s6_t0, s6_budget * 0.22)
            low_clicked = click_first_visible(page, recorder, "06_filters", ["button:has-text('Low Stock')"], wait_after=0.9, zoom=1.34, label="Low Stock filter")
            wait_until(s6_t0, s6_budget * 0.48)
            if low_clicked:
                click_first_visible(page, recorder, "06_filters", ["button:has-text('Low Stock')"], wait_after=0.4, zoom=1.20, label="Reset Low Stock filter")

            # Cue: "or sort by risk export your grid to CSV" (~50%)
            hover_first_visible(page, recorder, "06_filters", ["button:has-text('Export CSV')"], wait_after=0.35, zoom=1.32, label="Export CSV")

            # Cue: "or type any product name or SKU into the instant search bar!" (~64%)
            wait_until(s6_t0, s6_budget * 0.64)
            search_box = page.locator("#sl-search").first
            try:
                if search_box.is_visible(timeout=2000):
                    box = search_box.bounding_box()
                    if box:
                        cx = box["x"] + box["width"] / 2.0
                        cy = box["y"] + box["height"] / 2.0
                        move_and_click(page, recorder, "06_filters", cx, cy, do_click=True, wait_after=0.25, zoom=1.45)
                        page.keyboard.type("hoodie", delay=85)
            except Exception as e:
                print(f"  [06_filters] Search box error: {e}", flush=True)
            wait_until(s6_t0, s6_budget * 0.85)
            move_and_click(page, recorder, "06_filters", 760, 420, do_click=False, wait_after=0.2, zoom=1.16)
            wait_until(s6_t0, s6_budget)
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