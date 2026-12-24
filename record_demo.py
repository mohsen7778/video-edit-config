import json
import os
import shutil
import time
import urllib.parse
from playwright.sync_api import sync_playwright

WORK_DIR = "/kaggle/working/tallyman_demo"
REC_DIR = os.path.join(WORK_DIR, "raw_recording_v2")
AUDIO_DIR = os.path.join(WORK_DIR, "audio")

VIEW_W = 1280
VIEW_H = 720

def build_playground_url():
    seed_php = (
        "<?php require_once '/wordpress/wp-load.php'; "
        "delete_transient('_wc_activation_redirect'); "
        "update_option('woocommerce_onboarding_profile', array('skipped' => true, 'completed' => true)); "
        "update_option('woocommerce_task_list_hidden', 'yes'); "
        "update_option('woocommerce_task_list_complete', 'yes'); "
        "if (class_exists('WC_Product_Simple')) { "
        "$items = array("
        "array('Classic Cotton Hoodie', 'HD-101', '54.00', 18), "
        "array('Merino Crewneck Sweater', 'SW-204', '89.00', 4), "
        "array('Canvas Utility Tote', 'BG-309', '32.00', 42), "
        "array('Insulated Travel Mug', 'MG-412', '28.00', 7), "
        "array('Slim Chino Trousers', 'PT-515', '68.00', 25), "
        "array('Leather Card Wallet', 'WL-618', '45.00', 3), "
        "array('Heavyweight Tee Pack', 'TS-721', '38.00', 60), "
        "array('Waterproof Trail Jacket', 'JK-824', '129.00', 9)"
        "); "
        "foreach ($items as $it) { "
        "$p = new WC_Product_Simple(); "
        "$p->set_name($it[0]); $p->set_sku($it[1]); $p->set_regular_price($it[2]); "
        "$p->set_manage_stock(true); $p->set_stock_quantity($it[3]); "
        "$p->set_stock_status('instock'); $p->set_status('publish'); $p->save(); "
        "} } ?>"
    )
    blueprint = {
        "landingPage": "/wp-admin/admin.php?page=tallyman",
        "preferredVersions": {"php": "8.2", "wp": "latest"},
        "steps": [
            {"step": "login", "username": "admin", "password": "password"},
            {
                "step": "installPlugin",
                "pluginData": {"resource": "wordpress.org/plugins", "slug": "woocommerce"},
                "options": {"activate": True},
            },
            {
                "step": "installPlugin",
                "pluginData": {"resource": "wordpress.org/plugins", "slug": "tallyman"},
                "options": {"activate": True},
            },
            {"step": "runPHP", "code": seed_php},
        ],
    }
    encoded = urllib.parse.quote(json.dumps(blueprint, separators=(",", ":")))
    return f"https://playground.wordpress.net/?mode=seamless#{encoded}"

CURSOR_JS = """
(() => {
  if (document.getElementById('tm-demo-cursor')) return;
  const cur = document.createElement('div');
  cur.id = 'tm-demo-cursor';
  cur.style.cssText = `
    position: fixed; left: 640px; top: 360px; width: 22px; height: 22px;
    pointer-events: none; z-index: 2147483647; transform: translate(-3px, -2px);
    transition: left 0.45s cubic-bezier(0.22, 1, 0.36, 1), top 0.45s cubic-bezier(0.22, 1, 0.36, 1);
  `;
  cur.innerHTML = `<svg width="22" height="22" viewBox="0 0 24 24" fill="none">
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
      position: fixed; left: ${x}px; top: ${y}px; width: 16px; height: 16px;
      border-radius: 999px; border: 2px solid #2563eb; background: rgba(37,99,235,0.22);
      pointer-events: none; z-index: 2147483646; transform: translate(-50%,-50%) scale(0.4);
      opacity: 1; transition: transform 0.38s ease-out, opacity 0.38s ease-out;
    `;
    document.body.appendChild(r);
    requestAnimationFrame(() => {
      r.style.transform = 'translate(-50%,-50%) scale(2.4)';
      r.style.opacity = '0';
    });
    setTimeout(() => r.remove(), 420);
  };
})();
"""


def get_wp_frame(page):
    for frame in page.frames:
        if "wp-admin" in (frame.url or ""):
            return frame
    return page.main_frame


def inject_cursor(frame):
    try:
        frame.evaluate(CURSOR_JS)
    except Exception:
        pass


def move_and_click(frame, page, x, y, do_click=True, wait_after=0.6):
    try:
        frame.evaluate(f"window.__tmMove && window.__tmMove({x}, {y})")
    except Exception:
        pass
    page.mouse.move(x, y, steps=14)
    time.sleep(0.35)
    if do_click:
        try:
            frame.evaluate(f"window.__tmClick && window.__tmClick({x}, {y})")
        except Exception:
            pass
        page.mouse.click(x, y)
    time.sleep(wait_after)


def click_tab_by_text(frame, page, keywords):
    for kw in keywords:
        loc = frame.locator(f"a:has-text('{kw}'), button:has-text('{kw}')").first
        try:
            if loc.is_visible(timeout=1500):
                box = loc.bounding_box()
                if box:
                    cx = box["x"] + box["width"] / 2.0
                    cy = box["y"] + box["height"] / 2.0
                    move_and_click(frame, page, cx, cy, do_click=True, wait_after=1.2)
                    return cx / VIEW_W, cy / VIEW_H
        except Exception:
            continue
    return 0.5, 0.25


def wait_for_scene_budget(scene_start, target_dur):
    elapsed = time.time() - scene_start
    rem = target_dur - elapsed
    if rem > 0.05:
        time.sleep(rem)


def main():
    os.makedirs(REC_DIR, exist_ok=True)
    timings_path = os.path.join(AUDIO_DIR, "timings.json")
    timings = {}
    if os.path.isfile(timings_path):
        with open(timings_path, "r", encoding="utf-8") as f:
            timings = json.load(f)

    def scene_budget(name, default_sec):
        return float(timings.get(name, {}).get("duration", default_sec)) + 0.35

    marks = {}
    zoom_plan = {}

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            viewport={"width": VIEW_W, "height": VIEW_H},
            record_video_dir=REC_DIR,
            record_video_size={"width": VIEW_W, "height": VIEW_H},
        )
        page = context.new_page()
        rec_t0 = time.time()

        print("Loading WordPress Playground + Tallyman...", flush=True)
        page.goto(build_playground_url(), wait_until="domcontentloaded", timeout=120000)

        # Wait for WordPress admin + Tallyman to actually finish booting
        wp_frame = page.main_frame
        loaded = False
        boot_start = time.time()
        deadline = boot_start + 180
        last_log = 0.0

        redirected_from_woo = False
        while time.time() < deadline:
            wp_frame = get_wp_frame(page)
            frame_url = wp_frame.url or ""
            if ("wc-admin" in frame_url or "setup-wizard" in frame_url) and not redirected_from_woo:
                redirected_from_woo = True
                try:
                    wp_frame.evaluate("window.location.href = '/wp-admin/admin.php?page=tallyman';")
                except Exception:
                    pass
                time.sleep(2.0)
                continue

            if "page=tallyman" in frame_url:
                try:
                    body = wp_frame.locator("#wpbody-content").first
                    if body.is_visible(timeout=1500):
                        txt = (body.inner_text(timeout=1500) or "").strip()
                        if len(txt) > 40:
                            loaded = True
                            print(f"WordPress + Tallyman ready in {time.time() - boot_start:.1f}s ({frame_url})", flush=True)
                            break
                except Exception:
                    pass

            elapsed = time.time() - boot_start
            if elapsed - last_log >= 10.0:
                print(f"  Still booting WordPress + WooCommerce + Tallyman... ({elapsed:.0f}s)", flush=True)
                last_log = elapsed
            time.sleep(1.5)

        if not loaded:
            debug_png = os.path.join(REC_DIR, "debug_boot_failed.png")
            page.screenshot(path=debug_png)
            context.close()
            browser.close()
            raise RuntimeError(f"WordPress Playground did not finish loading within 180s. Saved screenshot to {debug_png}")

        time.sleep(2.5)
        inject_cursor(wp_frame)

        # --- Scene 1: Hook (Overview) ---
        s1_t0 = time.time()
        s1_budget = scene_budget("01_hook", 5.5)
        move_and_click(wp_frame, page, 640, 260, do_click=False, wait_after=1.0)
        move_and_click(wp_frame, page, 480, 380, do_click=False, wait_after=1.0)
        wait_for_scene_budget(s1_t0, s1_budget)
        marks["01_hook"] = {"start": round(s1_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s1_t0, 3)}
        zoom_plan["01_hook"] = [
            {"t_start": 1.2, "t_end": max(2.8, s1_budget - 1.0), "zoom": 1.22, "cx": 0.50, "cy": 0.42}
        ]
        print(f"Recorded 01_hook ({marks['01_hook']['recorded_dur']:.2f}s)", flush=True)

        # --- Scene 2: Batch / Bulk Stock Updates ---
        s2_t0 = time.time()
        s2_budget = scene_budget("02_batch", 12.0)
        inject_cursor(wp_frame)
        # Try interacting with first visible number/text input in the table
        inputs = wp_frame.locator("table input[type='number'], table input[type='text']")
        try:
            count = min(inputs.count(), 2)
            for i in range(count):
                box = inputs.nth(i).bounding_box()
                if box:
                    move_and_click(wp_frame, page, box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, do_click=True, wait_after=0.5)
                    page.keyboard.press("ArrowUp")
                    time.sleep(0.4)
        except Exception:
            move_and_click(wp_frame, page, 560, 360, do_click=False, wait_after=1.2)
        wait_for_scene_budget(s2_t0, s2_budget)
        marks["02_batch"] = {"start": round(s2_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s2_t0, 3)}
        zoom_plan["02_batch"] = [
            {"t_start": 1.0, "t_end": max(3.5, s2_budget - 1.2), "zoom": 1.30, "cx": 0.52, "cy": 0.48}
        ]
        print(f"Recorded 02_batch ({marks['02_batch']['recorded_dur']:.2f}s)", flush=True)

        # --- Scene 3: Audit History Ledger ---
        s3_t0 = time.time()
        s3_budget = scene_budget("03_ledger", 9.0)
        cx3, cy3 = click_tab_by_text(wp_frame, page, ["Ledger", "History", "Audit", "Log"])
        inject_cursor(wp_frame)
        move_and_click(wp_frame, page, 620, 400, do_click=False, wait_after=1.2)
        wait_for_scene_budget(s3_t0, s3_budget)
        marks["03_ledger"] = {"start": round(s3_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s3_t0, 3)}
        zoom_plan["03_ledger"] = [
            {"t_start": 1.0, "t_end": max(3.0, s3_budget - 1.0), "zoom": 1.28, "cx": 0.50, "cy": 0.45}
        ]
        print(f"Recorded 03_ledger ({marks['03_ledger']['recorded_dur']:.2f}s)", flush=True)

        # --- Scene 4: Reorder Forecasting / Planner ---
        s4_t0 = time.time()
        s4_budget = scene_budget("04_planner", 9.0)
        click_tab_by_text(wp_frame, page, ["Forecast", "Planner", "Reorder"])
        inject_cursor(wp_frame)
        move_and_click(wp_frame, page, 640, 380, do_click=False, wait_after=1.2)
        wait_for_scene_budget(s4_t0, s4_budget)
        marks["04_planner"] = {"start": round(s4_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s4_t0, 3)}
        zoom_plan["04_planner"] = [
            {"t_start": 1.0, "t_end": max(3.0, s4_budget - 1.0), "zoom": 1.28, "cx": 0.50, "cy": 0.46}
        ]
        print(f"Recorded 04_planner ({marks['04_planner']['recorded_dur']:.2f}s)", flush=True)

        # --- Scene 5: Filters & Quick Search ---
        s5_t0 = time.time()
        s5_budget = scene_budget("05_filters", 7.0)
        click_tab_by_text(wp_frame, page, ["Inventory", "Stock", "Products"])
        inject_cursor(wp_frame)
        search_box = wp_frame.locator("input[type='search'], input[placeholder*='Search' i]").first
        scx, scy = 0.35, 0.25
        try:
            if search_box.is_visible(timeout=2000):
                box = search_box.bounding_box()
                if box:
                    scx = (box["x"] + box["width"] / 2) / VIEW_W
                    scy = (box["y"] + box["height"] / 2) / VIEW_H
                    move_and_click(wp_frame, page, box["x"] + box["width"] / 2, box["y"] + box["height"] / 2, do_click=True, wait_after=0.4)
                    page.keyboard.type("hoodie", delay=90)
                    time.sleep(0.8)
        except Exception:
            move_and_click(wp_frame, page, 420, 220, do_click=False, wait_after=1.0)
        wait_for_scene_budget(s5_t0, s5_budget)
        marks["05_filters"] = {"start": round(s5_t0 - rec_t0, 3), "recorded_dur": round(time.time() - s5_t0, 3)}
        zoom_plan["05_filters"] = [
            {"t_start": 0.8, "t_end": max(2.5, s5_budget - 1.0), "zoom": 1.30, "cx": scx, "cy": scy}
        ]
        print(f"Recorded 05_filters ({marks['05_filters']['recorded_dur']:.2f}s)", flush=True)

        video_path = page.video.path()
        context.close()
        browser.close()

    final_raw = os.path.join(REC_DIR, "demo_raw_1440p.webm")
    if os.path.abspath(video_path) != os.path.abspath(final_raw):
        shutil.move(video_path, final_raw)

    with open(os.path.join(REC_DIR, "scene_marks.json"), "w", encoding="utf-8") as f:
        json.dump(marks, f, indent=2)
    with open(os.path.join(REC_DIR, "zoom_plan.json"), "w", encoding="utf-8") as f:
        json.dump(zoom_plan, f, indent=2)

    print(f"Saved raw recording and metadata to {REC_DIR}", flush=True)


if __name__ == "__main__":
    main()